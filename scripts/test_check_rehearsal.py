"""Negative cases for candidate evidence. No Maven or network required."""
import tempfile
import unittest
from pathlib import Path

from check_rehearsal import MODULES, QQQ, VERSION, check_bom, check_graph


class RehearsalTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        projects = []
        for module in MODULES:
            folder = self.root if module == "qqq-all-parent" else self.root / module
            (folder / "target").mkdir(parents=True)
            model = f"<project><artifactId>{module}</artifactId></project>"
            (folder / "pom.xml").write_text(model)
            projects.append(model)
            kind = "pom" if module in ("qqq-all-parent", "qqq-all-bom") else "jar"
            (folder / "target/dependency-tree.txt").write_text(
                f"{QQQ}{module}:{kind}:{VERSION}\n+- org.example:lib:jar:1.0:compile\n")
        self.effective = self.root / "target/effective-pom.xml"
        self.effective.write_text("<projects>" + "".join(projects) + "</projects>")
        check_graph(self.root)

    def test_missing_module_tree(self):
        (self.root / "qqq-all-app/target/dependency-tree.txt").unlink()
        with self.assertRaises(FileNotFoundError):
            check_graph(self.root)

    def test_snapshot_in_resolved_tree(self):
        with (self.root / "qqq-all-app/target/dependency-tree.txt").open("a") as tree:
            tree.write("+- org.example:transitive:jar:1.0-SNAPSHOT:compile\n")
        with self.assertRaisesRegex(ValueError, "resolved tree"):
            check_graph(self.root)

    def test_snapshot_in_effective_pom(self):
        self.effective.write_text(self.effective.read_text().replace(
            "</project>", "<version>1.0-SNAPSHOT</version></project>", 1))
        with self.assertRaisesRegex(ValueError, "effective POM"):
            check_graph(self.root)

    def test_sbom_cannot_omit_packaged_module(self):
        parent = {"group": "com.kingsrook.qqq", "name": "qqq-all-parent", "version": VERSION}
        bom = {"bomFormat": "CycloneDX", "specVersion": "1.6", "metadata": {"component": parent},
               "components": [dict(parent, name="qqq-all-bom"), dict(parent, name="qqq-all-app")]}
        packaged = {QQQ + "qqq-all-app": VERSION}
        check_bom(bom, packaged)
        bom["components"].pop()
        with self.assertRaisesRegex(ValueError, "qqq-all-app"):
            check_bom(bom, packaged)
