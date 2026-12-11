#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
printf 'Host Python: '; python3 --version
if ! python3 -c 'import ctypes; ctypes.CDLL("libGL.so.1"); ctypes.CDLL("libglib-2.0.so.0")' >/dev/null 2>&1; then
    if [[ $(id -u) -eq 0 ]]; then
        apt-get update
        apt-get install -y --no-install-recommends libgl1 libglib2.0-0
    elif command -v sudo >/dev/null 2>&1; then
        sudo apt-get update
        sudo apt-get install -y --no-install-recommends libgl1 libglib2.0-0
    else
        printf 'ERROR: install system packages libgl1 and libglib2.0-0, then retry.\n' >&2
        exit 1
    fi
fi
# Codespaces can default to a newer Python without wheels for our frozen ML stack.
# Preserve an existing .venv and credentials; install into an explicit Python 3.12 environment.
if [[ -e .venv312 && ! -x .venv312/bin/python ]]; then
    printf 'ERROR: .venv312 exists but is not a Linux Python environment. Preserve/rename it first.\n' >&2
    exit 1
fi
if [[ -x .venv312/bin/python ]]; then
    .venv312/bin/python -c 'import sys; assert sys.version_info[:2] == (3, 12), "Existing .venv312 is not Python 3.12"'
elif command -v python3.12 >/dev/null 2>&1; then
    python3.12 -m venv .venv312
else
    python3 -m venv .ace-bootstrap
    .ace-bootstrap/bin/python -m pip install uv
    .ace-bootstrap/bin/python -m uv python install 3.12
    .ace-bootstrap/bin/python -m uv venv --python 3.12 --seed .venv312
fi
printf 'Application Python: '; .venv312/bin/python --version
.venv312/bin/python -m pip install --upgrade pip
.venv312/bin/python -m pip install torch==2.7.1 torchvision==0.22.1 --index-url https://download.pytorch.org/whl/cpu
.venv312/bin/python -m pip install -r deployment/requirements.txt
.venv312/bin/python -m pip check
.venv312/bin/python deployment/verify.py
printf '\nReady. Run: .venv312/bin/python deployment/start.py\n'
