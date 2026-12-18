"""Check Maven's local QQQ All rehearsal output. Never publish artifacts."""
import argparse
import hashlib
import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

from verify_candidate import FIRST_PARTY, QQQ, VERSION, check, compare, expect, field, packaged_versions, unique


MODULES = ("qqq-all-parent", "qqq-all-bom", "qqq-all-bom-test", "qqq-all-app")
APP_JAR = Path("qqq-all-app/target/qqq-all-app.jar")


def artifact_hashes(root):
    # qqq-all-bom-test declares maven.deploy.skip. Its tests run but it is not distributed.
    artifacts = {}
    for name in MODULES:
        if name == "qqq-all-bom-test":
            continue
        folder = root if name == "qqq-all-parent" else root / name
        relative = f"com/kingsrook/qqq/{name}/{VERSION}/{name}-{VERSION}"
        artifacts[relative + ".pom"] = folder / ".flattened-pom.xml"
        if name == "qqq-all-app":
            artifacts[relative + ".jar"] = root / APP_JAR
    result = {}
    for name, path in artifacts.items():
        with path.open("rb") as stream:
            result[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return result


def no_snapshot(label, text):
    if "-SNAPSHOT" in text.upper():
        raise ValueError(f"Snapshot dependency in {label}")


def check_graph(root):
    effective = ET.parse(root / "target/effective-pom.xml").getroot()
    models = unique((field(e, "artifactId"), e) for e in effective.findall("{*}project"))
    expect("Effective reactor", sorted(models), sorted(MODULES))
    for name in MODULES:
        folder = root if name == "qqq-all-parent" else root / name
        source = ET.parse(folder / "pom.xml").getroot()
        no_snapshot(name + " source", ET.tostring(source, encoding="unicode"))
        no_snapshot(name + " effective POM", ET.tostring(models[name], encoding="unicode"))
        tree = (folder / "target/dependency-tree.txt").read_text(encoding="utf-8").strip()
        kind = "pom" if name in ("qqq-all-parent", "qqq-all-bom") else "jar"
        expect(name + " tree root", tree.partition("\n")[0], f"{QQQ}{name}:{kind}:{VERSION}")
        if kind == "jar" and "\n" not in tree:
            raise ValueError(f"Empty dependency graph for {name}")
        no_snapshot(name + " resolved tree", tree)


def check_bom(bom, packaged):
    expect("SBOM format", bom["bomFormat"], "CycloneDX")
    expect("SBOM schema", bom["specVersion"], "1.6")
    parent = bom["metadata"]["component"]
    expect("SBOM parent", (parent["group"], parent["name"], parent["version"]),
           ("com.kingsrook.qqq", "qqq-all-parent", VERSION))
    for component in bom["components"]:
        no_snapshot(component["name"], component.get("version", ""))
    components = unique((c["group"] + ":" + c["name"], c["version"]) for c in bom["components"]
                        if (c.get("group", "") + ":").startswith(FIRST_PARTY))
    compare("SBOM", components, {**packaged, QQQ + "qqq-all-bom": VERSION})


def verify(root, manifest, rebuild):
    check(root, built=True)
    hashes = artifact_hashes(root)
    if rebuild:
        compare("Clean rebuild", hashes, json.loads(manifest.read_text(encoding="utf-8")))
        print("Clean rebuild matched every artifact SHA-256.")
        return
    check_graph(root)
    bom = json.loads((root / "target/bom.json").read_text(encoding="utf-8"))
    check_bom(bom, unique(packaged_versions(root / APP_JAR)))
    with manifest.open("x", encoding="utf-8") as out:
        json.dump(hashes, out, sort_keys=True, indent=2)
    print(f"Checked {len(MODULES)} dependency trees and {len(bom['components'])} SBOM components.")
    for path, digest in sorted(hashes.items()):
        print(f"{digest}  {path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    try:
        verify(Path(__file__).resolve().parents[1], args.manifest, args.rebuild)
    except (ValueError, OSError, KeyError, ET.ParseError) as error:
        sys.exit(f"Candidate verification failed: {error}")
