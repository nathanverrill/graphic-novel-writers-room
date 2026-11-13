#!/bin/sh
# Copy the shared tools/store.py into every sprint tool (see tools/README.md).
set -e
cd "$(dirname "$0")/.."
for t in riff spine nemesis canon forge station easel persona; do
  cp tools/store.py "tools/$t/store.py"
done
echo "store.py synced into 8 tools"
