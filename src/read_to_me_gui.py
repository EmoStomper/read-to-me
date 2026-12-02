#!/usr/bin/python
"""Read to Me player: a small floating window that shows the sentence being spoken, progress and
controls. Styled from the current Omarchy theme (colors.toml) and follows theme changes live.
Click or drag the progress line to jump anywhere (also after Stop). Drop a file or link on it, or paste
with Ctrl+V. Move it with Super + drag. Closing it doesn't stop reading; Stop closes it (open it again from the
menu to continue where you stopped).

  read-to-me-gui          open (stays open)
  read-to-me-gui --auto   opened by read-to-me: closes itself a few seconds after reading ends
"""
import json, os, random, socket, subprocess, sys, time, tomllib

os.umask(0o077)                                          # anything the player writes is yours only
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango

RUN = (Path(os.environ["XDG_RUNTIME_DIR"]) if os.environ.get("XDG_RUNTIME_DIR")
       else Path.home() / ".cache/read-to-me/run") / "read-to-me"
CLI = str(Path(__file__).resolve().parent.parent / "bin" / "read-to-me")   # next to us, in the plugin
APP_ID = "io.github.emostomper.ReadToMe"
STATE = Path((os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")) / "read-to-me"
POSITIONS = STATE / "positions.json"
VOLUME = STATE / "volume"                     # 0–100, remembered; read-to-me starts mpv at this volume
STOPPED_FOR = 2 * 3600        # offer to resume something stopped within the last 2 hours
THEME = Path((os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")) / "omarchy/current/theme"
FALLBACK = {"background": "#0E2A2E", "foreground": "#EAF6EF", "accent": "#FFB86B",
            "lighter_background": "#1B4247", "dark_foreground": "#7FA8A0"}

ICONS = {  # stroke/fill SVG paths, drawn in the theme colour
    "back": '<path d="M6 5v14M19 5l-9 7 9 7z" fill="none" stroke="{c}" stroke-width="2"/>',
    "fwd": '<path d="M18 5v14M5 5l9 7-9 7z" fill="none" stroke="{c}" stroke-width="2"/>',
    "pause": '<rect x="6" y="5" width="4" height="14" fill="{c}"/><rect x="14" y="5" width="4" height="14" fill="{c}"/>',
    "play": '<path d="M7 4l13 8-13 8z" fill="{c}"/>',
    "stop": '<rect x="4" y="4" width="16" height="16" fill="{c}"/>',
    "muted": '<path d="M11 5L6 9H3v6h3l5 4z" fill="none" stroke="{c}" stroke-width="2"/>'
             '<path d="M16 9l5 6M21 9l-5 6" fill="none" stroke="{c}" stroke-width="2"/>',
    "speaker": '<path d="M11 5L6 9H3v6h3l5 4z" fill="none" stroke="{c}" stroke-width="2"/>'
               '<path d="M15.5 8.5a5 5 0 0 1 0 7" fill="none" stroke="{c}" stroke-width="2"/>',
}


def theme_colors():
    c = dict(FALLBACK)
    try:
        c.update({k: v for k, v in tomllib.loads((THEME / "colors.toml").read_text()).items() if isinstance(v, str)})
    except (OSError, tomllib.TOMLDecodeError):
        pass
    return c


def rgba(hexcol, a):
    """Theme colour (#rgb, #rrggbb or #rrggbbaa) with a new alpha; anything else falls back to grey."""
    h = str(hexcol).strip().lstrip("#")
    if len(h) in (3, 4):
        h = "".join(c * 2 for c in h[:3])
    try:
        r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        r = g = b = 128
    return f"rgba({r},{g},{b},{a})"


def css_for(c):
    fg, bg, ac = c["foreground"], c["background"], c["accent"]
    muted = c.get("dark_foreground", FALLBACK["dark_foreground"])
    return f"""
    window.ra {{ background: {bg}; color: {fg}; border: 2px solid {ac}; border-radius: 0;
                 font-family: "JetBrainsMono Nerd Font", "JetBrains Mono", monospace; }}
    .ra-title {{ font-size: 11px; font-weight: 700; letter-spacing: 0.04em; }}
    .ra-meta {{ font-size: 10.5px; color: {rgba(fg, .68)}; }}
    .ra-meta.paused {{ color: {ac}; }}
    .ra-sentence {{ font-size: 14px; color: {fg}; }}
    .ra-sentence.paused {{ color: {rgba(fg, .62)}; }}
    .ra-track {{ background: {c.get("lighter_background", FALLBACK["lighter_background"])}; min-height: 2px; }}
    .ra-fill {{ background: {ac}; min-height: 2px; }}
    .ra-scrub:hover .ra-track, .ra-scrub.dragging .ra-track {{ min-height: 4px; }}
    .ra-scrub:hover .ra-fill, .ra-scrub.dragging .ra-fill {{ min-height: 4px; }}

    .ra-fill.paused {{ background: {muted}; }}
    .ra-bar {{ background: {ac}; min-width: 2px; }}
    .ra-bar.paused {{ background: {muted}; }}
    button.ra-btn {{ background: {rgba(fg, .04)}; border: 1px solid {rgba(fg, .4)}; border-radius: 0;
                     color: {fg}; min-height: 26px; min-width: 30px; padding: 0; margin: 0; box-shadow: none;
                     font-size: 13px; outline: none; }}
    button.ra-btn:hover {{ background: {rgba(fg, .08)}; border-color: {rgba(fg, .55)}; }}
    button.ra-btn:active {{ background: {rgba(fg, .22)}; }}
    button.ra-play {{ background: {ac}; border-color: {ac}; min-width: 42px; }}
    button.ra-btn > * {{ margin: 0; padding: 0; }}
    button.ra-play:hover {{ background: {ac}; border-color: {fg}; }}
    button.ra-stop {{ font-size: 10.5px; padding: 0 10px; min-height: 26px; }}
    button.ra-mute {{ background: none; border: none; min-width: 20px; min-height: 20px; padding: 0; box-shadow: none; }}
    button.ra-mute:hover {{ background: {rgba(fg, .08)}; }}
    scale.ra-vol {{ padding: 0; margin: 0; min-height: 14px; }}
    scale.ra-vol trough {{ background: {c.get("lighter_background", FALLBACK["lighter_background"])}; min-height: 2px;
                           border: none; border-radius: 0; }}
    scale.ra-vol highlight {{ background: {ac}; min-height: 2px; border: none; border-radius: 0; }}
    scale.ra-vol slider {{ background: {fg}; min-width: 8px; min-height: 8px; margin: -3px; border: none;
                           border-radius: 0; box-shadow: none; }}
    scale.ra-vol:hover trough, scale.ra-vol:hover highlight {{ min-height: 4px; }}
    .ra-drop {{ border: 1px dashed {rgba(fg, .28)}; background: {rgba(fg, .02)}; }}
    .ra-drop.dropping {{ border-color: {ac}; background: {rgba(ac, .08)}; }}
    .ra-drop-title {{ font-size: 13px; }}
    .ra-drop-hint {{ font-size: 10.5px; color: {rgba(fg, .68)}; }}
    """


def icon(name, color, size=14):
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{ICONS[name].format(c=color)}</svg>'
    svg = svg.replace("<svg ", f'<svg width="{size}" height="{size}" ', 1)
    tex = Gdk.Texture.new_from_bytes(GLib.Bytes.new(svg.encode()))
    img = Gtk.Image.new_from_paintable(tex)
    img.set_pixel_size(size)
    img.set_halign(Gtk.Align.CENTER); img.set_valign(Gtk.Align.CENTER)
    return img


def ipc(*command):
    try:
        s = socket.socket(socket.AF_UNIX); s.settimeout(0.4); s.connect(str(RUN / "mpv.sock"))
        s.sendall((json.dumps({"command": list(command)}) + "\n").encode())
        data = b""
        while not data.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk:
                break
            data += chunk
        s.close()
        for line in data.decode().splitlines():
            m = json.loads(line)
            if "error" in m:
                return m.get("data")
    except (OSError, ValueError):
        return None


def playing():
    try:
        os.killpg(int((RUN / "pid").read_text()), 0)
        return (RUN / "mpv.sock").exists()
    except (FileNotFoundError, ValueError, ProcessLookupError, PermissionError):
        return False


def cli(*args):
    subprocess.Popen([CLI, *args], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Player(Gtk.ApplicationWindow):
    def __init__(self, app, auto):
        super().__init__(application=app, title="Read to Me")
        self.auto, self.idle_ticks, self.state = auto, 0, None
        self.opened = time.time()
        self.idx, self.total, self.drag_x, self.hold_until, self.hold_idx = 0, 1, None, 0, 0
        self.load_paused, self.pulse = False, 0
        self.chunks, self.chunks_mtime, self.theme_mtime = [], 0, 0
        self.set_decorated(False)
        self.set_default_size(440, 176); self.set_resizable(False)
        self.add_css_class("ra")
        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), self.css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=150)
        self.set_child(self.stack)
        self.build()

        keys = Gtk.EventControllerKey(); keys.connect("key-pressed", self.on_key); self.add_controller(keys)
        target = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        target.set_gtypes([Gdk.FileList, str])
        target.connect("drop", self.on_drop)
        target.connect("enter", lambda *_: (self.drop.add_css_class("dropping"), Gdk.DragAction.COPY)[1])
        target.connect("leave", lambda *_: self.drop.remove_css_class("dropping"))
        self.add_controller(target)

        self.apply_theme(force=True)
        GLib.timeout_add(250, self.tick)
        GLib.timeout_add(140, self.animate)
        self.tick()

    # ---------- layout (matches the Claude Design mockup) ----------
    def build(self):
        c = theme_colors()
        # reading / paused
        r = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4,
                    margin_top=11, margin_bottom=11, margin_start=13, margin_end=13)
        top = Gtk.Box(spacing=10)
        self.wave = Gtk.Box(spacing=2, valign=Gtk.Align.END, height_request=14, width_request=18)
        self.bars = []
        for h in (6, 13, 9, 14, 5):
            b = Gtk.Box(valign=Gtk.Align.END, height_request=h, css_classes=["ra-bar"]); self.bars.append(b)
            self.wave.append(b)
        self.title = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END, css_classes=["ra-title"])
        self.meta = Gtk.Label(xalign=1, css_classes=["ra-meta"])
        for w in (self.wave, self.title, self.meta):
            top.append(w)
        self.sentence = Gtk.Label(xalign=0, yalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, lines=3,
                                  ellipsize=Pango.EllipsizeMode.END, vexpand=True, css_classes=["ra-sentence"])
        self.sentence.set_max_width_chars(48)
        # progress line inside a 14 px tall hit area so it's easy to grab; click or drag to jump
        track = Gtk.Box(css_classes=["ra-track"], valign=Gtk.Align.CENTER, hexpand=True)
        self.fill = Gtk.Box(css_classes=["ra-fill"]); track.append(self.fill)
        self.track = track
        scrub = Gtk.Box(css_classes=["ra-scrub"], height_request=14, tooltip_text="Click or drag to jump")
        scrub.append(track)
        scrub.set_cursor(Gdk.Cursor.new_from_name("pointer"))
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", lambda g, x, y: self.scrub_to(x))
        drag.connect("drag-update", lambda g, dx, dy: self.scrub_to(g.get_start_point()[1] + dx))
        drag.connect("drag-end", lambda g, dx, dy: self.scrub_done())
        scrub.add_controller(drag)
        self.scrub = scrub
        ctl = Gtk.Box(spacing=6)
        self.btns = {}
        def b(key, tip, args, label=None, ic=None, extra=()):
            btn = Gtk.Button(tooltip_text=tip, css_classes=["ra-btn", *extra], focus_on_click=False,
                             valign=Gtk.Align.CENTER, halign=Gtk.Align.START, vexpand=False, hexpand=False)
            btn.set_size_request(44 if key == "play" else (-1 if key == "stop" else 32), 28)
            btn.update_property([Gtk.AccessibleProperty.LABEL], [tip])
            if label:
                btn.set_label(label)
            btn.connect("clicked", lambda *_: self.act(key, args))
            self.btns[key] = btn; ctl.append(btn); return btn
        b("slower", "Slower", ["--slower"], label="−")
        b("back", "Back a sentence", ["--back"])
        b("play", "Pause / resume (Super+R)", ["--pause"], extra=["ra-play"])
        b("fwd", "Forward a sentence", ["--forward"])
        b("faster", "Faster", ["--faster"], label="+")
        # volume: mute button + slider (scroll over it works too); remembered between readings
        vol = Gtk.Box(spacing=4, hexpand=True, margin_start=6, margin_end=6, valign=Gtk.Align.CENTER)
        self.mute = Gtk.Button(css_classes=["ra-btn", "ra-mute"], focus_on_click=False, tooltip_text="Mute",
                               valign=Gtk.Align.CENTER)
        self.mute.connect("clicked", lambda *_: self.toggle_mute())
        self.vol = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        self.vol.set_draw_value(False); self.vol.set_hexpand(True); self.vol.add_css_class("ra-vol")
        self.vol.set_focus_on_click(False)
        self.vol.update_property([Gtk.AccessibleProperty.LABEL], ["Volume"])
        self.vol.set_value(self.saved_volume())
        self.vol.connect("value-changed", lambda s: self.set_volume(s.get_value()))
        self.unmuted = self.vol.get_value() or 100
        vol.append(self.mute); vol.append(self.vol)
        ctl.append(vol)
        stop = b("stop", "Stop (Super+Shift+R)", ["--stop"], extra=["ra-stop"])
        for w in (top, self.sentence, scrub, ctl):
            r.append(w)
        self.stack.add_named(r, "reading")

        # idle / drop
        i = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10,
                    margin_top=11, margin_bottom=11, margin_start=13, margin_end=13)
        itop = Gtk.Box(spacing=10)
        self.idle_icon = Gtk.Box(); itop.append(self.idle_icon)
        self.idle_title = Gtk.Label(label="Not reading", xalign=0, hexpand=True, css_classes=["ra-title", "ra-meta"])
        itop.append(self.idle_title)
        paste = Gtk.Button(label="Paste ⌃V", tooltip_text="Read the clipboard (link, file or text)",
                           css_classes=["ra-btn", "ra-stop"], focus_on_click=False)
        paste.connect("clicked", lambda *_: cli("--clipboard")); itop.append(paste)
        self.drop = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, vexpand=True,
                            valign=Gtk.Align.FILL, css_classes=["ra-drop"])
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, vexpand=True, valign=Gtk.Align.CENTER)
        inner.append(Gtk.Label(label="Drop a file or link here", css_classes=["ra-drop-title"]))
        self.hint = Gtk.Label(use_markup=True, css_classes=["ra-drop-hint"])
        inner.append(self.hint); self.drop.append(inner)
        i.append(itop); i.append(self.drop)
        self.stack.add_named(i, "idle")

    def set_icons(self, c):
        fg, bg, ac = c["foreground"], c["background"], c["accent"]
        self.vol_icons = {"speaker": icon("speaker", fg, 14), "muted": icon("muted", fg, 14)}
        self.mute.set_child(self.vol_icons["muted" if self.vol.get_value() == 0 else "speaker"])
        for key, name, col, size in (("back", "back", fg, 14), ("fwd", "fwd", fg, 14)):
            self.btns[key].set_child(icon(name, col, size))
        self.play_icons = {"pause": icon("pause", bg), "play": icon("play", bg)}
        box = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        box.append(icon("stop", fg, 10)); box.append(Gtk.Label(label="Stop"))
        self.btns["stop"].set_child(box)
        self.btns["play"].set_child(self.play_icons["pause"])
        child = self.idle_icon.get_first_child()
        if child:
            self.idle_icon.remove(child)
        self.idle_icon.append(icon("speaker", c.get("dark_foreground", fg), 16))
        self.hint.set_markup(f'or highlight text anywhere and press <span foreground="{ac}">Super + R</span>')

    def apply_theme(self, force=False):
        try:
            m = (THEME / "colors.toml").stat().st_mtime
        except OSError:
            m = 0
        if force or m != self.theme_mtime:
            self.theme_mtime = m
            c = theme_colors()
            self.css.load_from_string(css_for(c))
            self.set_icons(c)

    # ---------- volume ----------
    @staticmethod
    def saved_volume():
        try:
            return max(0, min(100, float(VOLUME.read_text())))
        except (OSError, ValueError):
            return 100

    def set_volume(self, v):
        v = round(v)
        ipc("set_property", "volume", v)
        try:
            STATE.mkdir(parents=True, exist_ok=True); VOLUME.write_text(str(v))
        except OSError:
            pass
        if v:
            self.unmuted = v
        self.mute.set_child(self.vol_icons["muted" if v == 0 else "speaker"])
        self.vol.set_tooltip_text(f"Volume {v}%")
        self.mute.set_tooltip_text("Unmute" if v == 0 else "Mute")

    def toggle_mute(self):
        self.vol.set_value(self.unmuted if self.vol.get_value() == 0 else 0)

    # ---------- actions ----------
    def act(self, key, args):
        if key == "stop":
            self.hold_until = 0                          # stop means stop, even mid-load
        if self.state == "loading" and key == "play":    # show the pause right away; it applies when audio starts
            self.load_paused = not self.load_paused
            self.btns["play"].set_child(self.play_icons["play" if self.load_paused else "pause"])
        if self.state == "loading" and key in ("back", "fwd"):   # step from the spot that's loading
            self.jump(max(0, min(self.total - 1, self.idx + (1 if key == "fwd" else -1)))); return
        if self.state != "stopped":
            cli(*args); return
        # stopped: the buttons pick up where you left off instead of doing nothing
        if key == "stop":                                # second Stop dismisses it
            (RUN / "replay.json").unlink(missing_ok=True); self.tick(); return
        target = {"play": self.idx, "back": self.idx - 1, "fwd": self.idx + 1}.get(key)
        if target is not None:
            self.jump(max(0, min(self.total - 1, target)))

    def jump(self, idx):
        try:                                             # already-made audio: instant, no loading state
            sess = json.loads((RUN / "session.json").read_text())
            buffered = playing() and 0 <= idx - sess.get("first", 0) < len(sess.get("starts", []))
        except (OSError, ValueError):
            buffered = False
        if not buffered:
            self.hold_idx, self.hold_until = idx, time.monotonic() + 2   # until the reader writes pending.json
        cli("--seek", str(idx))

    def scrub_target(self, x):
        width = self.track.get_width() or 1
        return max(0, min(self.total - 1, int(x / width * self.total)))

    def scrub_to(self, x):
        if self.state not in ("reading", "paused", "stopped", "loading"):
            return
        self.drag_x = x
        self.scrub.add_css_class("dragging")
        i = self.scrub_target(x)
        self.show(i, preview=True)

    def scrub_done(self):
        if self.drag_x is None:
            return
        i = self.scrub_target(self.drag_x)
        self.drag_x = None
        self.scrub.remove_css_class("dragging")
        self.jump(i)
        self.show(i)

    def show(self, idx, preview=False, meta=None):
        self.sentence.set_label(self.chunks[idx] if idx < len(self.chunks) else "…")
        pct = min(100, 100 * idx // max(1, self.total))
        width = self.track.get_width() or 410
        self.fill.set_size_request(max(1, int(width * idx / max(1, self.total))), -1)
        if preview:
            self.meta.set_label(f"→ {pct}%")
        elif meta:
            self.meta.set_label(meta.format(pct=pct))

    def pending(self):
        try:
            p = json.loads((RUN / "pending.json").read_text())
            if p.get("gen") == int((RUN / "gen").read_text()) and time.time() - p.get("time", 0) < 60:
                return p
        except (OSError, ValueError):
            pass
        return None

    def show_loading(self, idx, paused, title=None):
        self.stack.set_visible_child_name("reading")
        if self.state != "loading":
            self.set_paused(True); self.state = "loading"
        self.load_paused, self.idx = paused, idx
        self.btns["play"].set_child(self.play_icons["play" if paused else "pause"])
        if title is not None:
            self.title.set_label(title or "Reading")
        self.show(idx, meta="LOADING · PAUSED" if paused else "LOADING · {pct}%")

    def stop_pressed(self):
        """Stop was pressed after this player opened."""
        try:
            return json.loads((RUN / "stopped.json").read_text())["time"] > self.opened
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def stopped_session(self):
        """Something stopped part-way recently: (title, chunk) so the player can offer to continue."""
        try:
            rp = json.loads((RUN / "replay.json").read_text())
            saved = json.loads(POSITIONS.read_text()).get(rp.get("pkey") or rp["key"])
        except (OSError, ValueError, KeyError):
            return None
        if not saved or time.time() - saved.get("time", 0) > STOPPED_FOR:
            return None
        return rp.get("title"), saved.get("chunk", 0)

    # ---------- events ----------
    def on_drop(self, _t, value, *_):
        self.drop.remove_css_class("dropping")
        if isinstance(value, Gdk.FileList):
            paths = [f.get_path() for f in value.get_files() if f.get_path()]
            if paths:
                cli("--", *paths)                        # "--": a file named like an option stays a file
        elif isinstance(value, str) and value.strip():
            cli(f"--text={value.strip()}")              # dropped text is read as text, never as options
        return True

    def on_key(self, _c, keyval, _code, state):
        k = Gdk.keyval_name(keyval)
        if k in ("Up", "Down"):
            self.vol.set_value(self.vol.get_value() + (5 if k == "Up" else -5)); return True
        if k == "m":
            self.toggle_mute(); return True
        acts = {"space": "play", "Left": "back", "Right": "fwd", "plus": "faster",
                "equal": "faster", "KP_Add": "faster", "minus": "slower", "KP_Subtract": "slower"}
        flags = {"play": "--pause", "back": "--back", "fwd": "--forward", "faster": "--faster", "slower": "--slower"}
        if k == "Escape":
            self.close()
        elif k == "v" and state & Gdk.ModifierType.CONTROL_MASK:
            cli("--clipboard")
        elif k in acts:
            self.act(acts[k], [flags[acts[k]]])
        else:
            return False
        return True

    # ---------- updates ----------
    def load_chunks(self):
        try:
            m = (RUN / "chunks.json").stat().st_mtime
            if m != self.chunks_mtime:
                self.chunks, self.chunks_mtime = json.loads((RUN / "chunks.json").read_text()), m
        except (FileNotFoundError, json.JSONDecodeError):
            self.chunks = []

    def set_paused(self, paused):
        for b in self.bars:
            b.set_size_request(2, 2) if paused else None
        for w in [self.meta, self.sentence, self.fill, *self.bars]:
            (w.add_css_class if paused else w.remove_css_class)("paused")
        self.btns["play"].set_child(self.play_icons["play" if paused else "pause"])

    def animate(self):
        if self.state == "loading":                      # a slow sweep: working, not speaking yet
            self.pulse = (self.pulse + 1) % len(self.bars)
            for n, bar in enumerate(self.bars):
                bar.set_size_request(2, 10 if n == self.pulse else 3)
        elif self.state == "reading":
            for bar in self.bars:
                bar.set_size_request(2, random.choice((4, 6, 8, 10, 12, 14)))
        return True

    def tick(self):
        self.apply_theme()
        self.load_chunks()
        if self.drag_x is not None:                      # don't fight the user's drag
            return True
        pend = self.pending()
        if pend or time.monotonic() < self.hold_until:   # a jump is loading: say so, at the spot you picked
            self.idle_ticks = 0
            self.show_loading(pend["idx"] if pend else self.hold_idx,
                              bool(pend.get("paused")) if pend else self.load_paused)
            return True
        if not playing():
            if self.auto and self.stop_pressed():        # Stop from the keys, the menu or this player: one press
                self.close()
                return False
            stopped = self.stopped_session()
            if stopped and self.chunks:
                title, self.idx = stopped
                self.total = len(self.chunks)
                self.stack.set_visible_child_name("reading")
                if self.state != "stopped":
                    self.set_paused(True); self.state = "stopped"
                self.title.set_label(title or "Reading")
                self.show(self.idx, meta="STOPPED · {pct}%")
                self.idle_ticks += 1
                if self.auto and self.idle_ticks > 240:  # stopped: stay ~1 min so you can pick it back up
                    self.close()
                return True
            if self.state != "idle":
                self.stack.set_visible_child_name("idle")
                self.idle_title.set_label("Finished" if self.state in ("reading", "paused") else "Not reading")
                self.state = "idle"
            self.idle_ticks += 1
            if self.auto and self.idle_ticks > 24:      # ~6 s after reading ends
                self.close()
            return True
        self.idle_ticks = 0
        try:
            sess = json.loads((RUN / "session.json").read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            return True
        pos, paused = ipc("get_property", "time-pos"), bool(ipc("get_property", "pause"))
        speed = ipc("get_property", "speed") or 1.0
        starts, first = sess.get("starts", []), sess.get("first", 0)
        self.total = sess.get("total") or 1
        i = max((j for j, s in enumerate(starts) if pos is not None and s <= pos + 0.05), default=0)
        self.idx = first + i
        if sess.get("loading") or pos is None:           # starting up: model loading / first sentence
            self.show_loading(self.idx, paused, sess.get("title")); return True
        self.stack.set_visible_child_name("reading")
        new_state = "paused" if paused else "reading"
        if new_state != self.state:
            self.set_paused(paused)
            self.state = new_state
        self.title.set_label(sess.get("title") or "Reading")
        left = sum(len(c) for c in self.chunks[self.idx:]) / 15 / 60 / speed
        self.show(self.idx, meta="PAUSED · {pct}%" if paused
                  else "{pct}% · " + f"{max(1, round(left))} min · {speed:.1f}×")
        return True


class App(Gtk.Application):
    def __init__(self, auto):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.auto = auto

    def do_activate(self):
        win = self.props.active_window or Player(self, self.auto)
        win.present()


if __name__ == "__main__":
    sys.exit(App("--auto" in sys.argv).run(sys.argv[:1]))
