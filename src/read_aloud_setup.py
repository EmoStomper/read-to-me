"""read-aloud-setup: finish installing the Read Aloud plugin, or remove it. Standard library only.

  read-aloud-setup               check, install the speech engine and voice, add launchers and "Open With",
                                 then offer to add the Super+R keys (one line in ~/.config/hypr/bindings.lua)
  read-aloud-setup --keys        only (re)offer the keys        --no-keys   skip the keys question
  read-aloud-setup --uninstall   remove the keys line, launchers and menu entry; asks before deleting the
                                 speech engine (~1 GB), your settings and saved positions
  read-aloud-setup --yes         take the default answer to every question (for scripts)

Every check runs before anything is changed. Each config file is backed up before it is edited, and the keys
line is rolled back automatically if Hyprland reports an error. Safe to run again at any time.
"""
import hashlib, json, os, re, shutil, subprocess, sys, time, urllib.request
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
HOME = Path.home()
APP = Path((os.environ.get("READ_ALOUD_HOME") or HOME / ".local/share/read-aloud"))
BIN = HOME / ".local/bin"
CONFIG_DIR = Path((os.environ.get("XDG_CONFIG_HOME") or HOME / ".config"))
CFG = CONFIG_DIR / "read-aloud"
STATE = Path((os.environ.get("XDG_STATE_HOME") or HOME / ".local/state")) / "read-aloud"
APPS = HOME / ".local/share/applications"
DESKTOP = APPS / "read-aloud.desktop"
HYPR = CONFIG_DIR / "hypr"
BINDINGS = HYPR / "bindings.lua"
MENU_EXT = CONFIG_DIR / "omarchy/extensions/omarchy-menu.jsonc"
MODELS_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1"
MODELS = {"kokoro-v1.0.onnx": "beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a",
          "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"}
LAUNCHERS = ("read-aloud", "read-aloud-gui", "read-aloud-setup")
MARK = "-- Read Aloud keys (managed by read-aloud-setup)"
KEYS = ("SUPER + R", "SUPER + SHIFT + R", "SUPER + ALT + R")
STAMP = time.strftime("%Y%m%d-%H%M%S")
YES = "--yes" in sys.argv


def say(msg):
    print(f"\033[1;33m==>\033[0m {msg}")


def ask(question, default=True):
    if YES:
        return default                                       # --yes never deletes what you didn't ask to delete
    if not sys.stdin.isatty():
        return False
    hint = "[Y/n]" if default else "[y/N]"
    answer = input(f"{question} {hint} ").strip().lower()
    return default if not answer else answer.startswith("y")


def backup(path):
    """Copy a file before editing it; returns the backup's path."""
    dest = path.with_name(f"{path.name}.bak.read-aloud-{STAMP}")
    shutil.copy2(path, dest)
    return dest


def write(path, text):
    tmp = path.with_name(f".{path.name}.read-aloud.tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def run(*cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


# ---------------------------------------------------------------- checks (nothing changes before these pass)

def preflight():
    missing = [c for c in ("mpv", "wl-paste", "wl-copy", "pdftotext", "pdfinfo", "notify-send", "uv", "hyprctl", "curl")
               if not shutil.which(c)]
    system_python = "/usr/bin/python3" if Path("/usr/bin/python3").exists() else shutil.which("python3") or "python3"
    if run(system_python, "-c", "import gi; gi.require_version('Gtk', '4.0')").returncode:
        missing.append("python-gobject + gtk4")
    if missing:
        print("Missing: " + ", ".join(missing))
        print("On Omarchy/Arch: sudo pacman -S --needed mpv wl-clipboard poppler libnotify uv curl python-gobject gtk4")
        sys.exit(1)
    if not (PLUGIN / "manifest.json").exists():
        sys.exit(f"This doesn't look like the Read Aloud plugin folder: {PLUGIN}")
    free = shutil.disk_usage(APP.parent if APP.parent.exists() else HOME).free
    if not (APP / "venv").exists() and free < 2 * 1024 ** 3:
        sys.exit("Read Aloud needs about 1.2 GB free (speech engine and voice); less than 2 GB is free.")


# ---------------------------------------------------------------- speech engine, voice, launchers

def engine():
    say(f"Speech engine in {APP} (Python 3.12, CPU-only onnxruntime, hash-locked packages)")
    APP.mkdir(parents=True, exist_ok=True)
    venv = APP / "venv"
    if not (venv / "bin/python").exists():
        if run("uv", "python", "find", "3.12").returncode:
            print("    uv will download Python 3.12 (about 30 MB) for Read Aloud's own environment. "
                  "Your system Python is not changed.")
        subprocess.run(["uv", "venv", "-q", "--python", "3.12", str(venv)], check=True)
    subprocess.run(["uv", "pip", "install", "-q", "--require-hashes", "-r", str(PLUGIN / "requirements.lock")],
                   check=True, env={**os.environ, "VIRTUAL_ENV": str(venv)})
    # lets the plugin's service notice when an update changes the packages and setup should run again
    (APP / "installed-lock.sha256").write_text(sha256(PLUGIN / "requirements.lock") + "\n")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def models():
    say("Voice model (Kokoro v1.0, about 330 MB, checksum-verified)")
    (APP / "models").mkdir(parents=True, exist_ok=True)
    for name, digest in MODELS.items():
        dest = APP / "models" / name
        if dest.exists() and sha256(dest) == digest:
            continue
        part = dest.with_suffix(dest.suffix + ".part")
        subprocess.run(["curl", "-fL", "--proto", "=https", "--progress-bar", "-o", str(part), f"{MODELS_URL}/{name}"],
                       check=True)
        if sha256(part) != digest:
            part.unlink()
            sys.exit(f"The download of {name} didn't match its checksum, so it was deleted. Try again later.")
        os.replace(part, dest)


def ours(link):
    """A launcher we may replace: missing, or a symlink to some copy of Read Aloud (old install or this plugin)."""
    if not link.exists() and not link.is_symlink():
        return True
    return link.is_symlink() and bool(re.search(r"read[-_]aloud", os.readlink(link)))


def launchers():
    say(f"Launchers in {BIN}")
    BIN.mkdir(parents=True, exist_ok=True)
    for name in LAUNCHERS:
        link, target = BIN / name, PLUGIN / "bin" / name
        if not ours(link):
            print(f"    {link} exists and isn't Read Aloud's; left alone. Run {target} directly instead.")
            continue
        if link.is_symlink() and Path(os.readlink(link)) == target:
            continue
        tmp = link.with_name(f".{name}.tmp")
        tmp.unlink(missing_ok=True)
        tmp.symlink_to(target)
        os.replace(tmp, link)
    for old in ("read_aloud.py", "read_aloud_gui.py"):            # the pre-plugin install linked code here
        if (APP / old).is_symlink():
            (APP / old).unlink()
    if str(BIN) not in os.environ.get("PATH", "").split(":"):
        print(f"    Note: {BIN} isn't on your PATH; the keys still work because they use the full path.")


def settings():
    CFG.mkdir(parents=True, exist_ok=True)
    if not (CFG / "config.toml").exists():
        shutil.copy(PLUGIN / "config.example.toml", CFG / "config.toml")


def open_with():
    """'Open With → Read Aloud' for documents. Never the double-click default for anything."""
    say("\"Open With → Read Aloud\" for PDF, EPUB, DOCX, Markdown, HTML and text files")
    APPS.mkdir(parents=True, exist_ok=True)
    text = (PLUGIN / "integrations/desktop/read-aloud.desktop.in").read_text().replace("@BIN@", str(BIN))
    write(DESKTOP, text)
    run("update-desktop-database", "-q", str(APPS))
    mimes = re.search(r"^MimeType=(.*)$", text, re.M).group(1).strip(";").split(";")
    stolen = [m for m in mimes if run("xdg-mime", "query", "default", m).stdout.strip() == "read-aloud.desktop"]
    if not stolen:
        return
    mimeapps = CONFIG_DIR / "mimeapps.list"
    if mimeapps.exists():
        print(f"    Backed up {mimeapps} to {backup(mimeapps).name}")
    caches = [Path("/usr/share/applications/mimeinfo.cache"), APPS / "mimeinfo.cache"]
    cache = "\n".join(p.read_text(errors="ignore") for p in caches if p.exists())
    for m in stolen:
        found = re.search(rf"^{re.escape(m)}=(.*)$", cache, re.M)
        alt = [a for a in (found.group(1).split(";") if found else []) if a and a != "read-aloud.desktop"]
        if alt:
            run("xdg-mime", "default", alt[0], m)
            print(f"    Kept {alt[0]} as the default app for {m}")


# ---------------------------------------------------------------- the pre-plugin install (install.sh --omarchy)

OLD_LINE = re.compile(r"read_aloud|read-aloud|Read Aloud|readaloud")


def old_install_edits():
    """What install.sh --omarchy added: [(file, [line numbers to drop])]. Only lines that are clearly ours."""
    found = []
    b = HYPR / "bindings.lua"
    if b.exists():
        lines = b.read_text().splitlines()
        drop = [i for i, l in enumerate(lines) if MARK not in l and (
            re.match(r"\s*-- (Read Aloud|Super\+R: highlighted)", l) or re.match(r"\s*local read_aloud = ", l)
            or re.match(r"\s*o\.bind\(.*(read_aloud|Read Aloud menu)", l))]
        found.append((b, drop))
    a = HYPR / "autostart.lua"
    if a.exists():
        lines = a.read_text().splitlines()
        found.append((a, [i for i, l in enumerate(lines)
                          if re.match(r"\s*-- Read Aloud", l) or "read-aloud --mark-selection" in l]))
    h = HYPR / "hyprland.lua"
    if h.exists():
        lines, drop, inside = h.read_text().splitlines(), [], False
        for i, l in enumerate(lines):
            if re.match(r"\s*-- (Read Aloud player|take focus when it opens|Small floating, pinned window)", l):
                drop.append(i)
            elif 'o.window("^io\\\\.github\\\\.emostomper\\\\.ReadAloud$"' in l:
                inside = True
            if inside:
                drop.append(i)
                if l.strip() == "})":
                    inside = False
        found.append((h, drop))
    if MENU_EXT.exists():
        lines = MENU_EXT.read_text().splitlines()
        found.append((MENU_EXT, [i for i, l in enumerate(lines)
                                 if re.match(r'\s*"readaloud[".]', l) or re.match(r"\s*// Read Aloud", l)]))
    return [(f, d) for f, d in found if d]


def drop_lines(lines, drop):
    """Remove the given lines; where that leaves two blank lines in a row, keep one. Nothing else changes."""
    kept, removed_here = [], False
    for i, line in enumerate(lines):
        if i in drop:
            removed_here = True
            continue
        if removed_here and not line.strip() and kept and not kept[-1].strip():
            continue
        if line.strip():
            removed_here = False
        kept.append(line)
    while removed_here and kept and not kept[-1].strip():
        kept.pop()
    return kept


def jsonc_ok(text):
    stripped = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*', lambda m: m.group(1) or "", text)
    try:
        json.loads(re.sub(r",(\s*[}\]])", r"\1", stripped))
        return True
    except json.JSONDecodeError:
        return False


def migrate():
    edits = old_install_edits()
    if not edits:
        return
    say("Found Read Aloud's older install in your config. These lines will be removed:")
    for f, drop in edits:
        lines = f.read_text().splitlines()
        print(f"  {f.relative_to(HOME) if f.is_relative_to(HOME) else f}:")
        for i in drop:
            print(f"    - {lines[i]}")
    if not ask("Remove them (each file is backed up first)?"):
        print("    Left as they are. The old keys keep working until you remove them.")
        return
    for f, drop in edits:
        kept = drop_lines(f.read_text().splitlines(), set(drop))
        if f == MENU_EXT:
            # the last real entry before the closing brace no longer needs its comma
            real = [i for i, l in enumerate(kept) if l.strip() and not l.strip().startswith("//")]
            if len(real) >= 2 and kept[real[-1]].strip() == "}" and kept[real[-2]].rstrip().endswith(","):
                kept[real[-2]] = kept[real[-2]].rstrip()[:-1]
        text = "\n".join(kept).rstrip("\n") + "\n"
        if f == MENU_EXT:
            if not jsonc_ok(text):
                print(f"    Couldn't safely edit {f}; left unchanged. Remove the \"readaloud\" entries by hand.")
                continue
        print(f"    {f.name}: backup {backup(f).name}")
        write(f, text)
    # the old highlight watcher, started by autostart.lua; the plugin's service runs its own
    run("pkill", "-f", r"wl-paste --primary --watch .*read-aloud --mark-selection")
    run("hyprctl", "reload")


# ---------------------------------------------------------------- keys: one managed line in bindings.lua

def managed_line():
    path = str(PLUGIN / "hypr/read-aloud.lua").replace("\\", "\\\\").replace('"', '\\"')
    return f'pcall(dofile, "{path}") {MARK}'


def keys_present():
    return BINDINGS.exists() and MARK in BINDINGS.read_text()


def key_conflicts():
    """Super+R, Super+Shift+R or Super+Alt+R already bound to something that isn't Read Aloud."""
    try:
        binds = json.loads(run("hyprctl", "binds", "-j").stdout or "[]")
    except json.JSONDecodeError:
        return []
    mods = {64: "SUPER + R", 65: "SUPER + SHIFT + R", 72: "SUPER + ALT + R"}
    return [f"{mods[b['modmask']]} → {b.get('description') or b.get('arg')}" for b in binds
            if b.get("key", "").upper() == "R" and b.get("modmask") in mods
            and not re.search(r"read(ing)? aloud|read-?aloud", f"{b.get('description', '')} {b.get('arg', '')}", re.I)]


def config_errors():
    return run("hyprctl", "configerrors").stdout.strip()


def add_keys():
    if keys_present():
        say("Super+R keys: already set up")
        return
    conflicts = key_conflicts()
    if conflicts:
        print("These keys are already used, so Read Aloud won't add its own:")
        print("\n".join(f"    {c}" for c in conflicts))
        print(f"Free them, then run read-aloud-setup --keys. Or bind other keys to the commands in "
              f"{PLUGIN / 'hypr/read-aloud.lua'}.")
        return
    print("\nRead Aloud uses Super+R (read / pause), Super+Shift+R (stop) and Super+Alt+R (menu).")
    print(f"To add them, setup puts one line at the end of {BINDINGS}:\n    {managed_line()}")
    if not BINDINGS.exists() or not ask("Add it?"):
        print("    Skipped. To add the keys yourself, put that line in your bindings.lua.")
        return
    before = config_errors()
    saved = backup(BINDINGS)
    write(BINDINGS, BINDINGS.read_text().rstrip("\n") + "\n\n" + managed_line() + "\n")
    run("hyprctl", "reload")
    time.sleep(0.5)
    after = config_errors()
    if after and after != before:
        shutil.copy2(saved, BINDINGS)
        run("hyprctl", "reload")
        print(f"Hyprland reported an error, so the change was undone:\n{after}")
        return
    say(f"Super+R keys added (backup: {saved.name})")


def remove_keys():
    if not keys_present():
        return
    saved = backup(BINDINGS)
    lines = BINDINGS.read_text().splitlines()
    kept = drop_lines(lines, {i for i, l in enumerate(lines) if MARK in l})
    write(BINDINGS, "\n".join(kept).rstrip("\n") + "\n")
    run("hyprctl", "reload")
    say(f"Removed the keys line from {BINDINGS} (backup: {saved.name})")


# ---------------------------------------------------------------- uninstall

def uninstall():
    remove_keys()
    for name in LAUNCHERS:
        link = BIN / name
        if link.is_symlink() and ours(link):
            link.unlink()
    if DESKTOP.exists():
        DESKTOP.unlink()
        run("update-desktop-database", "-q", str(APPS))
    say("Removed the launchers and the \"Open With\" entry")
    if APP.exists() and ask(f"Delete the speech engine and voice in {APP} (about 1 GB)?"):
        shutil.rmtree(APP)
    if (CFG.exists() or STATE.exists()) and ask("Delete your Read Aloud settings and saved positions?", default=False):
        shutil.rmtree(CFG, ignore_errors=True)
        shutil.rmtree(STATE, ignore_errors=True)
    print("To remove the plugin itself: omarchy plugin remove io.github.emostomper.read-aloud")


def main():
    args = set(sys.argv[1:])
    if args & {"-h", "--help"}:
        print(__doc__)
        return
    if "--uninstall" in args:
        uninstall()
        return
    if "--keys" in args:
        migrate()
        add_keys()
        return
    preflight()
    engine()
    models()
    launchers()
    settings()
    open_with()
    migrate()
    if "--no-keys" not in args:
        add_keys()
    print("\nDone. Highlight some text and press Super+R, or try: read-aloud https://en.wikipedia.org/wiki/Speech_synthesis")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        sys.exit(f"Setup stopped: {' '.join(map(str, e.cmd))} failed. Nothing after that step was changed.")
    except KeyboardInterrupt:
        sys.exit("\nSetup cancelled.")
