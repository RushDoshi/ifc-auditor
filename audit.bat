@echo off
REM ONE command: audit an IFC and open the viewer.
REM Usage:  audit.bat <file.ifc>
set F=%1
if "%F%"=="" set F=structural-beam.ifc
echo Auditing %F% ...
python extract.py "%F%"
python rules.py
python report.py
echo Done. Report: audit-report.pdf
echo Starting viewer at http://localhost:8000/viewer.html
start "" http://localhost:8000/viewer.html
python -m http.server 8000
