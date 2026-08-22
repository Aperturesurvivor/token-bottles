#!/bin/zsh
set -euo pipefail

script_dir=${0:A:h}
cd "$script_dir"
exec /usr/bin/python3 server.py --open
