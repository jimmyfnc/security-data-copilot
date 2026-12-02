#!/usr/bin/env sh
# Serves the study guide on http://localhost:8765. Open that address in a browser.
# Ollama only accepts browser requests from localhost, which is why this is served
# instead of opened as a file. Press Ctrl+C to stop the server.
cd "$(dirname "$0")" || exit 1
PY="../.venv/bin/python"
[ -x "$PY" ] || PY="python3"
echo "Study guide: http://localhost:8765/"
exec "$PY" -m http.server 8765 --bind 127.0.0.1
