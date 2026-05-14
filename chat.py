#!/usr/bin/env python3
"""Terminal Alexa chat client — WhatsApp-style TUI. /exit, /quit or Ctrl+C to quit."""

import json
import os
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from rich.markup import escape
from textual.app import App, ComposeResult
from textual.containers import Horizontal, ScrollableContainer
from textual.widgets import Input, Static
from textual import on, work
from textual.binding import Binding

load_dotenv(Path(__file__).parent / ".env")

SERVER_URL = os.environ.get("ALEXA_SERVER", "http://YOUR_SERVER_IP:8080") + "/api/internal/chat"

TCSS = """
Screen {
    background: #111B21;
}

#header {
    background: #202C33;
    color: #E9EDEF;
    height: 3;
    dock: top;
    padding: 0 2;
    content-align: left middle;
    text-style: bold;
}

#messages {
    height: 1fr;
    overflow-y: auto;
    padding: 1 2;
    background: #111B21;
}

MsgRow {
    height: auto;
    width: 100%;
    margin-bottom: 1;
}

.spacer {
    width: 1fr;
    height: 1;
}

.bubble {
    height: auto;
    padding: 0 1;
}

.bubble-user {
    background: #005C4B;
    color: #E9EDEF;
    border: round #00796B;
}

.bubble-alexa {
    background: #202C33;
    color: #E9EDEF;
    border: round #3D4F58;
}

.bubble-error {
    background: #3D0000;
    color: #FF6B6B;
    border: round #8B0000;
}

.bubble-typing {
    background: #202C33;
    color: #8696A0;
    border: round #3D4F58;
}

#input-bar {
    height: 3;
    background: #202C33;
    dock: bottom;
    padding: 0 1;
}

#chat-input {
    background: #2A3942;
    color: #E9EDEF;
    border: tall #3D4F58;
    width: 1fr;
    padding: 0 1;
}

#chat-input:focus {
    border: tall #00A884;
}
"""


class HistoryInput(Input):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._history: list[str] = []
        self._pos: int = -1
        self._draft: str = ""

    def push(self, text: str) -> None:
        if text and (not self._history or self._history[-1] != text):
            self._history.append(text)
        self._pos = -1
        self._draft = ""

    def on_key(self, event) -> None:
        if event.key == "up":
            if not self._history:
                return
            event.prevent_default()
            if self._pos == -1:
                self._draft = self.value
                self._pos = len(self._history) - 1
            elif self._pos > 0:
                self._pos -= 1
            self.value = self._history[self._pos]
            self.cursor_position = len(self.value)
        elif event.key == "down":
            if self._pos == -1:
                return
            event.prevent_default()
            if self._pos < len(self._history) - 1:
                self._pos += 1
                self.value = self._history[self._pos]
            else:
                self._pos = -1
                self.value = self._draft
            self.cursor_position = len(self.value)


class TypingDots(Static):
    FRAMES = [
        "[bold white]●[/bold white]  [dim]●[/dim]  [dim]●[/dim]",
        "[dim]●[/dim]  [bold white]●[/bold white]  [dim]●[/dim]",
        "[dim]●[/dim]  [dim]●[/dim]  [bold white]●[/bold white]",
    ]

    def __init__(self, **kwargs):
        super().__init__(self.FRAMES[0], markup=True, **kwargs)
        self._frame = 0

    def on_mount(self) -> None:
        self.set_interval(0.4, self._tick)

    def _tick(self) -> None:
        self._frame = (self._frame + 1) % len(self.FRAMES)
        self.update(self.FRAMES[self._frame])


class MsgRow(Horizontal):
    def __init__(self, text: str, kind: str, **kwargs):
        super().__init__(**kwargs)
        self._text = text
        self._kind = kind

    def compose(self) -> ComposeResult:
        ts = datetime.now().strftime("%H:%M")

        if self._kind == "typing":
            yield TypingDots(classes="bubble bubble-typing")
            yield Static(classes="spacer")
            return

        content = f"{escape(self._text)}\n[dim]{ts}[/dim]"

        if self._kind == "user":
            yield Static(classes="spacer")
            yield Static(content, classes="bubble bubble-user", markup=True)
        elif self._kind == "error":
            yield Static(content, classes="bubble bubble-error", markup=True)
            yield Static(classes="spacer")
        else:
            yield Static(content, classes="bubble bubble-alexa", markup=True)
            yield Static(classes="spacer")


class AlexaChat(App):
    CSS = TCSS
    BINDINGS = [
        Binding("ctrl+c", "quit", "Quit"),
        Binding("ctrl+d", "quit", "Quit", priority=True),
    ]

    _typing_row: MsgRow | None = None
    _waiting = False

    def compose(self) -> ComposeResult:
        yield Static("\U0001f399  Alexa", id="header")
        yield ScrollableContainer(id="messages")
        yield Horizontal(
            HistoryInput(placeholder="Napisz wiadomość…", id="chat-input"),
            id="input-bar",
        )

    def on_mount(self) -> None:
        self.query_one("#chat-input", HistoryInput).focus()

    def _push(self, text: str, kind: str) -> None:
        msgs = self.query_one("#messages", ScrollableContainer)
        msgs.mount(MsgRow(text, kind))
        msgs.scroll_end(animate=True)

    def _show_typing(self) -> None:
        msgs = self.query_one("#messages", ScrollableContainer)
        self._typing_row = MsgRow("", "typing")
        msgs.mount(self._typing_row)
        msgs.scroll_end(animate=False)

    def _hide_typing(self) -> None:
        if self._typing_row is not None:
            self._typing_row.remove()
            self._typing_row = None

    @on(Input.Submitted, "#chat-input")
    def handle_input(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        if not text or self._waiting:
            return
        inp = self.query_one("#chat-input", HistoryInput)
        inp.value = ""
        if text.lower() in ("/exit", "/quit"):
            self.exit()
            return
        inp.push(text)
        self._push(text, "user")
        self._waiting = True
        self._show_typing()
        self._fetch(text)

    @work(thread=True)
    def _fetch(self, text: str) -> None:
        try:
            data = json.dumps({"command": text}).encode()
            req = urllib.request.Request(
                SERVER_URL,
                data=data,
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                reply = json.loads(resp.read()).get("response_phrase", "")
            self.call_from_thread(self._on_reply, reply, "alexa")
        except urllib.error.HTTPError as e:
            err = f"HTTP {e.code}: {e.read().decode(errors='replace')}"
            self.call_from_thread(self._on_reply, err, "error")
        except Exception as e:
            self.call_from_thread(self._on_reply, str(e), "error")

    def _on_reply(self, text: str, kind: str) -> None:
        self._hide_typing()
        self._push(text, kind)
        self._waiting = False
        self.query_one("#chat-input", HistoryInput).focus()


def main():
    AlexaChat().run()


if __name__ == "__main__":
    main()
