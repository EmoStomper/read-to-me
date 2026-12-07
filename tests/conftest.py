"""Tests import src/read_to_me.py with private runtime/state dirs and a fake clipboard. No audio, no Hyprland."""
import importlib, sys
from pathlib import Path
import pytest

SRC = Path(__file__).resolve().parent.parent / "src"


@pytest.fixture
def ra(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.syspath_prepend(str(SRC))
    sys.modules.pop("read_to_me", None)
    mod = importlib.import_module("read_to_me")
    mod.private_dirs()
    monkeypatch.setattr(mod, "notify", lambda msg, title="": FakeDesktop.notes.append(msg))
    monkeypatch.setattr(mod, "wait_for_release", lambda: None)
    monkeypatch.setattr(mod.time, "sleep", lambda s: None)
    FakeDesktop.notes = []
    return mod


class FakeDesktop:
    """A clipboard (type -> bytes), a primary selection, a focused window, and an app that copies on Ctrl+C."""
    notes = []

    def __init__(self, ra, monkeypatch, window=None, selected=b"", url=b"https://example.com/story"):
        self.clip, self.primary, self.keys, self.copies = {}, b"", [], 0
        self.window = window or {"address": "0x1", "class": "chromium", "tags": ["chromium-based-browser*"],
                                 "title": "A page"}
        self.selected, self.url, self.focus_after_first_key = selected, url, None
        monkeypatch.setattr(ra, "sh", self.sh)
        monkeypatch.setattr(ra, "sh_bytes", self.sh_bytes)
        monkeypatch.setattr(ra, "sh_status", self.sh_status)
        self.clipboard_answers = True
        monkeypatch.setattr(ra, "active_window", lambda: dict(self.window))
        monkeypatch.setattr(ra, "is_playing", lambda: False)
        real_run = ra.subprocess.run
        def run(cmd, *a, **kw):
            if cmd[0] == "wl-copy":
                return self.wl_copy(cmd[1:], kw.get("input", b""))
            assert cmd[0] not in ("wl-paste", "hyprctl", "notify-send"), f"test reached the real desktop: {cmd}"
            return real_run(cmd, *a, **kw)
        monkeypatch.setattr(ra.subprocess, "run", run)
        real_send = ra.send_shortcut
        def send(mods, key, win):
            real_send(mods, key, win)        # runs the same-window check against our fake
        monkeypatch.setattr(ra, "send_shortcut", send)
        self.in_address_bar = False

    def wl_copy(self, args, data):
        class R:
            stdout = b""
            returncode = 0
        if "--clear" in args:
            self.clip = {}
            return R
        if "--primary" in args:
            self.primary = data if isinstance(data, bytes) else data.encode()
            return R
        data = data if isinstance(data, bytes) else data.encode()
        mime = args[args.index("--type") + 1] if "--type" in args else "text/plain;charset=utf-8"
        self.clip = {mime: data}
        if "--sensitive" in args:
            self.clip["x-kde-passwordManagerHint"] = b"secret"
        return R

    def sh_status(self, *cmd, timeout=None):
        if not self.clipboard_answers:
            return None
        out = self.sh(*cmd)
        return (0, out, "") if out else (1, "", "Nothing is copied\n")

    def text(self):
        for t, v in self.clip.items():
            if t.startswith("text/plain"):
                return v
        return b""

    def sh_bytes(self, *cmd, timeout=None, cap=None, strict=False):
        if cmd[:2] == ("wl-paste", "--type") or (cmd[0] == "wl-paste" and "--type" in cmd):
            mime = cmd[cmd.index("--type") + 1]
            return self.text() if mime == "text" else self.clip.get(mime, b"")
        raise AssertionError(cmd)

    def sh(self, *cmd, timeout=None, **kw):
        if cmd[0] == "hyprctl" and cmd[1] == "eval":
            lua = cmd[2]
            key = lua.split('key = "')[1].split('"')[0]
            mods = lua.split('mods = "')[1].split('"')[0]
            self.keys.append((mods, key))
            if self.focus_after_first_key:
                self.window = self.focus_after_first_key
            if (mods, key) == ("CTRL", "L"):
                self.in_address_bar = True
            elif (mods, key) == ("CTRL", "C"):
                content = self.url if self.in_address_bar else self.selected
                if content:
                    self.copies += 1
                    self.clip = {"text/plain;charset=utf-8": content}
            elif key == "Escape":
                self.in_address_bar = False
            return "ok"
        if cmd[0] == "wl-paste":
            if "--list-types" in cmd:
                return ("text/plain" if self.primary else "") if "--primary" in cmd else "\n".join(self.clip)
            if "--primary" in cmd:
                return self.primary.decode()
            if "--type" in cmd:
                return self.clip.get(cmd[cmd.index("--type") + 1], b"").decode()
            return self.text().decode()
        if cmd[0] == "wl-copy":
            self.wl_copy(cmd[1:], b"")
            return ""
        raise AssertionError(cmd)


@pytest.fixture
def desk(ra, monkeypatch):
    return lambda **kw: FakeDesktop(ra, monkeypatch, **kw)
