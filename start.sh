#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"

python=.venv/bin/python
if [[ ! -x "$python" ]]; then
    cat >&2 <<'HELP'
CutRepo needs a Python 3.10+ environment in .venv. Run from the repository root:
  python3 -m venv .venv
  .venv/bin/python -m pip install -e .
On Ubuntu or Debian, install python3-venv if venv is unavailable.
HELP
    exit 1
fi

"$python" tools/check_startup.py
if [[ ${1:-} == --check ]]; then
    exit 0
fi
exec "$python" -m cutrepo serve examples/moon "$@"
