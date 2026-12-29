"""Smoke-check the installed wheel against the checkout used to build it."""
from importlib.metadata import distribution
from pathlib import Path

import cutrepo


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src" / "cutrepo"


def check_copy(source, installed):
    if not installed.is_file() or installed.read_bytes() != source.read_bytes():
        raise SystemExit(f"Missing or stale copy of {source.relative_to(ROOT)} at {installed}")


def main():
    package = Path(cutrepo.__file__).resolve().parent
    if package == SOURCE:
        raise SystemExit("Install the built wheel in a clean environment before checking it.")
    dist = distribution("cutrepo")
    if dist.metadata.get("License-Expression") != "MIT":
        raise SystemExit("Expected License-Expression: MIT in the wheel metadata")
    licenses = [p for p in dist.files or () if str(p).endswith(".dist-info/licenses/LICENSE")]
    if len(licenses) != 1:
        raise SystemExit("Expected one LICENSE in the installed wheel metadata")
    check_copy(ROOT / "LICENSE", licenses[0].locate())
    check_copy(ROOT / "LICENSE", ROOT / "tools/vscode-scm/LICENSE")

    for folder in ("web", "templates"):
        for path in (SOURCE / folder).iterdir():
            if path.is_file():
                check_copy(path, package / path.relative_to(SOURCE))
    print(f"Verified licenses, editor and templates in CutRepo {dist.version}")


if __name__ == "__main__":
    main()
