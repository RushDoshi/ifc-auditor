@echo off
REM ONE click: launch the AI IFC Auditor demo interface.
REM Opens the browser, then starts the local demo server.
echo Starting AI IFC Auditor demo...
echo Opening http://localhost:8750/ in your browser.
start "" http://localhost:8750/
python server.py
