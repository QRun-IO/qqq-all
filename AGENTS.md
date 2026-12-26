# qqq-all

Level: Installed by others

## Before editing

Read [README.md](README.md), [CONTRIBUTING.md](CONTRIBUTING.md) for setup and conventions on this branch.
For vulnerability reports, follow [SECURITY.md](SECURITY.md).

## Where to work

Key files and directories include `qqq-all-app/`, `qqq-all-bom/`, `qqq-all-bom-test/`.
Check the assembled application and BOM consumer. Keep local checks isolated from shared infrastructure.

## Checks

Run `mvn verify` from the Maven project root.
Run `git diff --check` and report failed or skipped checks, including any missing prerequisites.

## Differences

This branch has no root Maven wrapper. Check its Maven and JDK requirements before building.
