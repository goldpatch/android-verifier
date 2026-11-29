#!/usr/bin/env bash
# Oracle for notes-room-flag: applies the reference solution to $APP_DIR (default /app).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cd "${APP_DIR:-/app}"
git apply --whitespace=nowarn "$here/solution.patch"
