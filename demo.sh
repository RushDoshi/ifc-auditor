#!/usr/bin/env bash
# ONE command: launch the AI IFC Auditor demo interface (Ubuntu/Linux/macOS).
# Equivalent of demo.bat, but for non-Windows systems.
set -e
PORT="${DEMO_PORT:-8750}"
URL="http://localhost:${PORT}/"

echo "Starting AI IFC Auditor demo..."
echo "Opening ${URL} in your browser."

# Open the browser a moment after the server has had time to bind the port,
# without blocking the server from starting (mirrors demo.bat's `start ""`).
( sleep 1
  if command -v xdg-open >/dev/null 2>&1; then xdg-open "$URL"
  elif command -v gio >/dev/null 2>&1; then gio open "$URL"
  elif command -v open >/dev/null 2>&1; then open "$URL"   # macOS fallback
  else echo "Could not auto-open a browser — open ${URL} manually."
  fi
) >/dev/null 2>&1 &

python3 server.py
