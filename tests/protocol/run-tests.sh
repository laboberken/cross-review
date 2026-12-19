#!/usr/bin/env sh
# Run the deterministic cross-review protocol suite (POSIX shell path).
#
#   sh tests/protocol/run-tests.sh

set -eu

here=$(cd "$(dirname "$0")" && pwd)
py=$(command -v python || command -v python3) || {
  echo "no python or python3 on PATH" >&2
  exit 2
}
exec "$py" -m unittest discover -s "$here" -p 'test_*.py' -v
