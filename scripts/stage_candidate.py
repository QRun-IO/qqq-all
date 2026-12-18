"""Fetch the reviewed QQQ All inputs with a read-only staging credential."""
import base64
import hashlib
import http.client
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

LOCK = Path(__file__).with_name("candidate-inputs.sha256")


class StageError(ValueError):
    """Details that are safe to include in the public job log."""


def inputs(text):
    rows = {}
    for line in text.splitlines():
        digest, path = line.split("  ")
        if not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("Invalid input digest")
        if not re.fullmatch(r"com/kingsrook/(?:[\w.-]+/)+[\w.-]+\.(jar|pom)", path, re.ASCII):
            raise ValueError("Invalid Maven path")
        if any(part in (".", "..") for part in path.split("/")) or path in rows:
            raise ValueError("Ambiguous Maven path")
        rows[path] = digest
    if len(rows) != 109:
        raise ValueError("Expected 109 candidate inputs")
    return rows


def fetch(conn, prefix, headers, directory, rows):
    for path, digest in rows.items():
        conn.request("GET", prefix + "/" + path, headers=headers)
        with conn.getresponse() as response:
            if response.status != 200:
                raise StageError(f"Staging returned HTTP {response.status} for {path}")
            payload = response.read(32 * 1024 * 1024 + 1)
        if len(payload) > 32 * 1024 * 1024 or hashlib.sha256(payload).hexdigest() != digest:
            raise StageError(f"Invalid staged bytes for {path}")
        target = directory / path
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as f:
            f.write(payload)
        # Maven's strict file transport also checks a SHA-1 sidecar.
        target.with_name(target.name + ".sha1").write_text(
            hashlib.sha1(payload, usedforsecurity=False).hexdigest(), encoding="ascii")


def prepare(settings, directory, url, user, token):
    if not any((url, user, token)):
        print("Using the configured QRun-IO registry.")
        return
    parsed = urlsplit(url)
    if (not user or not token or ":" in user or parsed.scheme != "https" or
            not parsed.hostname or parsed.username is not None or parsed.query or parsed.fragment):
        raise ValueError("Expected an HTTPS registry URL and separate read-only credentials")
    rows = inputs(LOCK.read_text(encoding="ascii"))
    config = ET.parse(settings)
    mirrors = config.find("mirrors")
    if mirrors is None or config.find(".//mirror[mirrorOf='qrun-io-gitea']") is not None:
        raise ValueError("Unexpected candidate Maven settings")
    directory.mkdir()
    auth = base64.b64encode(f"{user}:{token}".encode()).decode("ascii")
    conn = http.client.HTTPSConnection(parsed.hostname, parsed.port, timeout=30)
    try:
        fetch(conn, parsed.path.rstrip("/"), {"Authorization": "Basic " + auth}, directory, rows)
    finally:
        conn.close()
    mirror = ET.SubElement(mirrors, "mirror")
    ET.SubElement(mirror, "id").text = "verified-inputs"
    ET.SubElement(mirror, "mirrorOf").text = "qrun-io-gitea"
    ET.SubElement(mirror, "url").text = directory.resolve().as_uri()
    config.write(settings, encoding="utf-8")
    print(f"Verified {len(rows)} staged inputs before Maven startup.")


def check_cache(cache):
    rows = inputs(LOCK.read_text(encoding="ascii"))
    actual = {}
    for path in (cache / "com/kingsrook").rglob("*"):
        if path.suffix in (".jar", ".pom"):
            with path.open("rb") as f:
                actual[path.relative_to(cache).as_posix()] = hashlib.file_digest(f, "sha256").hexdigest()
    if actual != rows:
        raise StageError("Resolved first-party inputs differ from the reviewed hashes")
    print("All 109 resolved first-party files matched.")


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--check-cache"]:
            check_cache(Path("/tmp/candidate-repo"))
        elif len(sys.argv) == 1:
            prepare(Path("/tmp/candidate-settings.xml"), Path("/tmp/verified-inputs"),
                    os.getenv("QQQ_STAGE_URL", ""), os.getenv("QQQ_STAGE_USER", ""),
                    os.getenv("QQQ_STAGE_TOKEN", ""))
        else:
            raise StageError("Unexpected staging arguments")
    except (OSError, ValueError, http.client.HTTPException, ET.ParseError) as exc:
        # Avoid logging transport errors that may include private connection details.
        print(str(exc) if isinstance(exc, StageError) else
            f"Candidate staging failed ({type(exc).__name__})", file=sys.stderr)
        sys.exit(1)
