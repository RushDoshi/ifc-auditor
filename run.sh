#!/usr/bin/env bash
# Usage: ./run.sh <file.ifc>
set -e
F="${1:-structural-beam.ifc}"
echo "▶ Extracting $F ..."; python3 extract.py "$F"
echo "▶ Auditing ...";      python3 rules.py
echo "▶ Building PDF ...";  python3 report.py
echo; echo "▶ View 3D: python3 -m http.server 8000  → http://localhost:8000/viewer.html"
echo "▶ Report : audit-report.pdf"
