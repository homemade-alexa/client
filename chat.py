#!/usr/bin/env python3
"""Terminal client for alexa server — /exit, /quit or Ctrl+D to quit."""

import json
import os
import sys
import urllib.error
import urllib.request

SERVER_URL = os.environ.get("ALEXA_SERVER", "http://YOUR_SERVER_IP:8080") + "/api/internal/chat"


def chat(command: str) -> str:
    data = json.dumps({"command": command}).encode()
    req = urllib.request.Request(
        SERVER_URL,
        data=data,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read()).get("response_phrase", "")


def main():
    print("Alexa client  (type /exit, /quit or Ctrl+D to quit)\n")
    while True:
        try:
            line = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if not line:
            continue
        if line.lower() in ("/exit", "/quit"):
            break

        try:
            print(chat(line))
        except urllib.error.HTTPError as e:
            print(f"[error HTTP {e.code}] {e.read().decode(errors='replace')}", file=sys.stderr)
        except Exception as e:
            print(f"[error] {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
