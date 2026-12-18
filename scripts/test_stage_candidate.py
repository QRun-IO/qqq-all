"""Exercise private staging without using a registry or any real credential."""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import stage_candidate as stage


class StagingTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.settings = self.root / "settings.xml"
        self.original = b"<settings><mirrors><mirror><mirrorOf>central</mirrorOf></mirror></mirrors></settings>"
        self.settings.write_bytes(self.original)
        self.repo = self.root / "inputs"
        self.rows = {f"com/kingsrook/lib/v/lib-{i}.pom": hashlib.sha256(b"data").hexdigest()
                     for i in range(109)}
        self.lock = self.root / "lock"
        self.lock.write_text("".join(f"{v}  {k}\n" for k, v in self.rows.items()))
        patcher = patch.object(stage.http.client, "HTTPSConnection")
        self.https = patcher.start()
        self.addCleanup(patcher.stop)
        self.conn = self.https.return_value
        self.response = self.conn.getresponse.return_value.__enter__.return_value
        self.response.status = 200
        self.response.read.return_value = b"data"

    def fetch(self):
        with patch.object(stage, "LOCK", self.lock):
            stage.prepare(self.settings, self.repo, "https://staging.invalid/maven/", "user", "fake-token")

    def test_normal_registry_needs_no_staging_credentials(self):
        stage.prepare(self.settings, self.repo, "", "", "")
        self.assertEqual(self.original, self.settings.read_bytes())
        self.https.assert_not_called()

    def test_incomplete_or_insecure_config(self):
        for url, token in [("http://stage", "t"), ("https://stage", ""), ("", "t"),
                           ("https://user@stage", "t"), ("https://stage?key=value", "t")]:
            with self.assertRaises(ValueError):
                stage.prepare(self.settings, self.repo, url, "user", token)
        self.https.assert_not_called()

    def test_refuses_redirect_and_does_not_install_mirror(self):
        self.response.status = 302
        with self.assertRaises(stage.StageError):
            self.fetch()
        self.assertEqual(self.conn.request.call_count, 1)
        self.assertEqual(self.original, self.settings.read_bytes())

    def test_digest_mismatch_blocks_maven(self):
        self.response.read.return_value = b"changed"
        with self.assertRaises(stage.StageError):
            self.fetch()
        self.assertEqual(self.original, self.settings.read_bytes())

    def test_input_lock(self):
        text = stage.LOCK.read_text(encoding="ascii")
        self.assertEqual(len(stage.inputs(text)), 109)
        for bad in ("", text + text, text.replace("com/kingsrook/", "com/kingsrook/../", 1)):
            with self.assertRaises(ValueError):
                stage.inputs(bad)

    def test_verified_files_and_no_credentials_in_settings(self):
        self.fetch()
        values = self.settings.read_text()
        self.assertIn(self.repo.resolve().as_uri(), values)
        self.assertIn("qrun-io-gitea", values)
        self.assertIn("central", values)
        self.assertNotIn("fake-token", values)
        self.assertNotIn("staging.invalid", values)
        self.assertEqual(len(list(self.repo.rglob("*.sha1"))), 109)
        self.assertEqual(self.conn.request.call_count, 109)
        with patch.object(stage, "LOCK", self.lock):
            stage.check_cache(self.repo)
            (self.repo / next(iter(self.rows))).write_bytes(b"different")
            with self.assertRaises(stage.StageError):
                stage.check_cache(self.repo)
