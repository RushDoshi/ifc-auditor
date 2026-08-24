#!/usr/bin/env bash
# ONE command: audit an IFC and open the viewer.
# Usage:  ./audit.sh <file.ifc>
set -e
F="${1:-structural-beam.ifc}"
PY=$(command -v python3 || command -v python)

echo "▶ Auditing $F ..."
"$PY" extract.py "$F" >/dev/null
"$PY" rules.py >/dev/null
"$PY" report.py >/dev/null
echo "✓ Done. Report: audit-report.pdf"
echo "▶ Starting viewer at http://localhost:8000/viewer.html  (Ctrl+C to stop)"

# open the browser automatically (mac/linux/windows), then serve
URL="http://localhost:8000/viewer.html"
( sleep 1; (command -v xdg-open && xdg-open "$URL") || (command -v open && open "$URL") || (command -v start && start "$URL") ) >/dev/null 2>&1 &
"$PY" -m http.server 8000
