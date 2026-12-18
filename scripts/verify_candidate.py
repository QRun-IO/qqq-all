"""Offline checks for the QQQ All 4.3 candidate. No publication operations."""
import argparse
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from release_gate import GateError, immutable_version


VERSION = "4.3.0-RC.1"
QQQ = "com.kingsrook.qqq:"
FIRST_PARTY = (QQQ, "com.kingsrook.qbits:")
BOM = QQQ + "qqq-all-bom"
CORE = QQQ + "qqq-bom-pom"
GUAVA = "com.google.guava:guava"


def expect(label, actual, expected):
    if actual != expected:
        raise GateError(f"{label} expected {expected!r}, found {actual!r}")


def unique(entries):
    result = {}
    for key, value in entries:
        if key in result:
            raise GateError(f"Duplicate entry {key}")
        result[key] = value
    return result


def compare(label, actual, expected):
    for key in sorted(actual.keys() | expected.keys()):
        expect(f"{label} {key}", actual.get(key), expected.get(key))


def read_pins(path):
    pins = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    expect("Candidate", pins["version"], VERSION)
    expect("Core", pins["managed"].get(CORE), VERSION)
    expect("Guava", pins["managed"].get(GUAVA), "33.7.2-jre")
    for section in ("managed", "direct", "transitive"):
        for key, version in pins[section].items():
            if section == "managed" and key == GUAVA:
                continue
            if not immutable_version(version):
                raise GateError(f"Mutable version for {key}")
            if key.startswith(QQQ) and ":qqq-frontend-" not in key:
                expect(key, version, VERSION)
    if pins["direct"].keys() & pins["transitive"].keys():
        raise GateError("Direct and transitive dependencies overlap")
    return pins


def field(element, name, default=""):
    return element.findtext("{*}" + name, default).strip()


def coordinate(element):
    return field(element, "groupId") + ":" + field(element, "artifactId")


def properties(model):
    return unique((e.tag.split("}")[-1], (e.text or "").strip()) for e in model.findall("{*}properties/*"))


def dependencies(model, managed=False):
    prefix = "{*}dependencyManagement/" if managed else ""
    return unique((coordinate(d), d) for d in model.findall(prefix + "{*}dependencies/{*}dependency"))


def shape(key, dep, imported=False):
    expect(key + " type", field(dep, "type", "jar"), "pom" if imported else "jar")
    expect(key + " scope", field(dep, "scope", "compile"), "import" if imported else "compile")
    expect(key + " classifier", field(dep, "classifier"), "")
    expect(key + " optional", field(dep, "optional", "false"), "false")


def check_models(root, pins, flattened):
    revision = VERSION if flattened else "${revision}"
    filename = ".flattened-pom.xml" if flattened else "pom.xml"

    def model(module):
        path = root / module / filename
        pom = ET.parse(path).getroot()
        for profile in pom.findall("{*}profiles/{*}profile"):
            for tag in ("properties", "dependencies", "dependencyManagement"):
                if profile.find("{*}" + tag) is not None:
                    raise GateError(f"Profile overrides {tag} in {path}")
        parent = pom.find("{*}parent") if module else pom
        if parent is None:
            raise GateError(f"Missing parent in {path}")
        expect(str(path), coordinate(parent), QQQ + "qqq-all-parent")
        expect(str(path), field(parent, "version"), revision)
        if module:
            expect(module, field(pom, "artifactId"), module)
            expect(module, field(pom, "groupId", "com.kingsrook.qqq"), "com.kingsrook.qqq")
            expect(module, field(pom, "version", revision), revision)
        return pom

    parent = model("")
    expect("Parent revision", properties(parent).get("revision"), VERSION)
    expect("Parent managed dependencies", list(dependencies(parent, True)), [])
    bom = model("qqq-all-bom")
    values = properties(bom)
    expect("BOM QQQ version", values.get("qqq.version"), VERSION)
    managed = {}
    for key, dep in dependencies(bom, True).items():
        shape(key, dep, key == CORE)
        pin = field(dep, "version")
        reference = re.fullmatch(r"\$\{([^}]+)\}", pin)
        managed[key] = values.get(reference[1], "") if reference else pin
    compare("BOM", managed, pins["managed"])

    app = model("qqq-all-app")
    for child in (app, model("qqq-all-bom-test")):
        imports = dependencies(child, True)
        expect("BOM imports", list(imports), [BOM])
        shape(BOM, imports[BOM], True)
        expect("BOM import", field(imports[BOM], "version"), "${project.version}")
    direct = {}
    for key, dep in dependencies(app).items():
        if not key.startswith(FIRST_PARTY):
            continue
        shape(key, dep)
        if key in managed or key.startswith(QQQ):
            expect(key + " version override", field(dep, "version"), "")
            direct[key] = managed.get(key, VERSION)
        else:
            direct[key] = field(dep, "version")
    compare("Application", direct, pins["direct"])


def packaged_versions(path):
    with zipfile.ZipFile(path) as jar:
        for entry in jar.infolist():
            parts = entry.filename.split("/")
            if len(parts) != 5 or parts[:2] != ["META-INF", "maven"] or parts[-1] != "pom.properties":
                continue
            key = ":".join(parts[2:4])
            if not key.startswith(FIRST_PARTY):
                continue
            fields = unique(line.split("=", 1) for line in jar.read(entry).decode("ascii").splitlines()
                            if line and not line.startswith(("#", "!")))
            expect(key + " descriptor", fields["groupId"] + ":" + fields["artifactId"], key)
            yield key, fields["version"]


def check(root, built=False):
    pins = read_pins(root / "scripts/candidate-4.3.json")
    check_models(root, pins, False)
    if built:
        check_models(root, pins, True)
        jar = root / "qqq-all-app/target/qqq-all-app.jar"
        expected = {QQQ + "qqq-all-app": VERSION, **pins["direct"], **pins["transitive"]}
        compare("Packaged application", unique(packaged_versions(jar)), expected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--built", action="store_true", help="Also verify flattened POMs and packaged JAR")
    args = parser.parse_args()
    try:
        check(Path(__file__).resolve().parents[1], args.built)
    except (OSError, ValueError, KeyError, ET.ParseError, zipfile.BadZipFile) as error:
        sys.exit(f"Local candidate check failed: {error}")
    print(f"Local {VERSION} checks passed. This check does not authorize publication.")
