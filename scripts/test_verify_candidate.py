"""Run candidate checks against disposable copies of the real QQQ All descriptors."""
import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from release_gate import GateError, validate_version
from verify_candidate import QQQ, VERSION, check


ROOT = Path(__file__).resolve().parents[1]


class CandidateTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        for module in ("", "qqq-all-bom", "qqq-all-app", "qqq-all-bom-test"):
            folder = self.root / module
            folder.mkdir(exist_ok=True)
            pom = folder / "pom.xml"
            shutil.copyfile(ROOT / module / "pom.xml", pom)
            (folder / ".flattened-pom.xml").write_text(
                pom.read_text().replace("${revision}", VERSION))
        self.pinfile = self.root / "scripts/candidate-4.3.json"
        self.pinfile.parent.mkdir()
        shutil.copyfile(ROOT / "scripts/candidate-4.3.json", self.pinfile)
        pins = json.loads(self.pinfile.read_text())
        self.packaged = {QQQ + "qqq-all-app": VERSION, **pins["direct"], **pins["transitive"]}

    def make_jar(self):
        target = self.root / "qqq-all-app/target"
        target.mkdir()
        with zipfile.ZipFile(target / "qqq-all-app.jar", "w") as archive:
            for key, pin in self.packaged.items():
                group, name = key.split(":")
                archive.writestr(f"META-INF/maven/{group}/{name}/pom.properties",
                                 f"groupId={group}\nartifactId={name}\nversion={pin}\n")

    def change(self, path, old, new):
        source = self.root / path
        contents = source.read_text()
        self.assertIn(old, contents)
        source.write_text(contents.replace(old, new, 1))

    def test_candidate_passes_but_release_stays_closed(self):
        self.make_jar()
        check(self.root, built=True)
        for version in (VERSION, "4.3.0"):
            with self.assertRaises(GateError):
                validate_version(version)

    def test_revision_override_cannot_hide_snapshot(self):
        self.change("pom.xml", VERSION, "4.1.0-SNAPSHOT")
        with self.assertRaisesRegex(GateError, "Parent revision"):
            check(self.root)

    def test_stale_generated_parent(self):
        self.change(".flattened-pom.xml", f"<revision>{VERSION}", "<revision>4.1.0-SNAPSHOT")
        with self.assertRaisesRegex(GateError, "Parent revision"):
            check(self.root, built=True)

    def test_guava_exception_is_exact(self):
        for path in ("qqq-all-bom/pom.xml", "scripts/candidate-4.3.json"):
            self.change(path, "33.7.2-jre", "33.7.2-SNAPSHOT")
        with self.assertRaisesRegex(GateError, "Guava"):
            check(self.root)

    def test_older_direct_qbit(self):
        self.change("qqq-all-app/pom.xml", "qbit-object-storage</artifactId><version>0.2.0-RC.2",
                    "qbit-object-storage</artifactId><version>0.2.0-RC.1")
        with self.assertRaisesRegex(GateError, "qbit-object-storage"):
            check(self.root)

    def test_profile_cannot_override_versions(self):
        self.change("qqq-all-bom/pom.xml", "<profile>",
                    "<profile><properties><qqq.version>4.1.0</qqq.version></properties>")
        with self.assertRaisesRegex(GateError, "Profile overrides"):
            check(self.root)

    def test_duplicate_pin(self):
        self.change("scripts/candidate-4.3.json", '"version":', '"version":"4.1.0", "version":')
        with self.assertRaisesRegex(GateError, "Duplicate entry"):
            check(self.root)

    def test_older_packaged_core(self):
        self.packaged[QQQ + "qqq-backend-core"] = "4.1.0"
        self.make_jar()
        with self.assertRaisesRegex(GateError, "qqq-backend-core"):
            check(self.root, built=True)

    def test_missing_transitive_qbit(self):
        del self.packaged["com.kingsrook.qbits:qbit-assistant-provider-api"]
        self.make_jar()
        with self.assertRaisesRegex(GateError, "qbit-assistant-provider-api"):
            check(self.root, built=True)
