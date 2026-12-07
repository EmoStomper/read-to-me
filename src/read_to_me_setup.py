"""read-to-me-setup: finish installing the Read to Me plugin, or remove it. Standard library only.

  read-to-me-setup               check, install the speech engine and voice, add launchers and "Open With",
                                 then offer to add the Super+R keys (one line in ~/.config/hypr/bindings.lua)
  read-to-me-setup --keys        only (re)offer the keys        --no-keys   skip the keys question
  read-to-me-setup --uninstall   remove the keys line, launchers and menu entry; asks before deleting the
                                 speech engine (~1 GB), your settings and saved positions
  read-to-me-setup --yes         take the default answer to every question (for scripts)

Every check runs before anything is changed. Each config file is backed up before it is edited, and the keys
line is rolled back automatically if Hyprland reports an error. Safe to run again at any time.
"""
import hashlib, json, os, re, shutil, subprocess, sys, time, urllib.request
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
HOME = Path.home()
APP = Path((os.environ.get("READ_TO_ME_HOME") or HOME / ".local/share/read-to-me"))
BIN = HOME / ".local/bin"
CONFIG_DIR = Path((os.environ.get("XDG_CONFIG_HOME") or HOME / ".config"))
CFG = CONFIG_DIR / "read-to-me"
STATE = Path((os.environ.get("XDG_STATE_HOME") or HOME / ".local/state")) / "read-to-me"
APPS = HOME / ".local/share/applications"
OLD_APP = HOME / ".local/share/read-aloud"          # the older Read Aloud install (install.sh), before the rename
OLD_CFG = CONFIG_DIR / "read-aloud"
OLD_STATE = STATE.with_name("read-aloud")
DESKTOP = APPS / "read-to-me.desktop"
HYPR = CONFIG_DIR / "hypr"
BINDINGS = HYPR / "bindings.lua"
MENU_EXT = CONFIG_DIR / "omarchy/extensions/omarchy-menu.jsonc"
MODELS_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1"
MODELS = {"kokoro-v1.0.onnx": ("beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a", 325505369),
          "voices-v1.0.bin": ("bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d", 28214398)}
MODELS_DEADLINE = 45 * 60                                # seconds for all voice downloads together
LAUNCHERS = ("read-to-me", "read-to-me-gui", "read-to-me-setup")
MARK = "-- Read to Me keys (managed by read-to-me-setup)"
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
    """Copy a file before editing it; returns the backup's path. Never overwrites an earlier backup."""
    dest, n = path.with_name(f"{path.name}.bak.read-to-me-{STAMP}"), 1
    while dest.exists():
        n += 1
        dest = path.with_name(f"{path.name}.bak.read-to-me-{STAMP}-{n}")
    shutil.copy2(path, dest)
    return dest


def write(path, text):
    """Replace a file's contents atomically. A symlink (dotfiles managers) stays a symlink and its target is
    written; the file's permissions are kept."""
    target = path.resolve()
    tmp = target.with_name(f".{target.name}.read-to-me.tmp")
    tmp.write_text(text)
    if target.exists():
        shutil.copymode(target, tmp)
    os.replace(tmp, target)


def restore(path, saved):
    """Put a backup back byte for byte (line endings included), through a symlink if there is one."""
    shutil.copyfile(saved, path.resolve())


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
        sys.exit(f"This doesn't look like the Read to Me plugin folder: {PLUGIN}")
    m = re.search(r"(\d+)\.(\d+)", run("wl-copy", "--version").stdout)
    if not m or (int(m[1]), int(m[2])) < (2, 3):
        print("    Note: wl-clipboard is older than 2.3, so clipboards Read to Me puts back may show up twice in "
              "clipboard history. Update it with: sudo pacman -Syu wl-clipboard")
    free = shutil.disk_usage(APP.parent if APP.parent.exists() else HOME).free
    if not (APP / "venv").exists() and free < 2 * 1024 ** 3:
        sys.exit("Read to Me needs about 1.2 GB free (speech engine and voice); less than 2 GB is free.")


# ---------------------------------------------------------------- speech engine, voice, launchers

def engine():
    say(f"Speech engine in {APP} (Python 3.12, CPU-only onnxruntime, hash-locked packages)")
    APP.mkdir(parents=True, exist_ok=True)
    venv = APP / "venv"
    if not (venv / "bin/python").exists():
        if run("uv", "python", "find", "3.12").returncode:
            print("    uv will download Python 3.12 (about 30 MB) for Read to Me's own environment. "
                  "Your system Python is not changed.")
        subprocess.run(["uv", "venv", "-q", "--python", "3.12", str(venv)], check=True)
    subprocess.run(["uv", "pip", "install", "-q", "--require-hashes", "--only-binary", ":all:", "-r", str(PLUGIN / "requirements.lock")],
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
    deadline = time.monotonic() + MODELS_DEADLINE
    for name, (digest, size) in MODELS.items():
        dest = APP / "models" / name
        if dest.exists() and sha256(dest) == digest:
            continue
        old = OLD_APP / "models" / name                  # the older Read Aloud install already has it
        if old.is_file() and not old.is_symlink() and sha256(old) == digest:
            subprocess.run(["cp", "--reflink=auto", str(old), str(dest)], check=True)
            if sha256(dest) == digest:
                print(f"    {name}: copied from the older Read Aloud install")
                continue
        part = dest.with_suffix(dest.suffix + ".part")
        download(f"{MODELS_URL}/{name}", part, size, deadline)
        if part.stat().st_size != size or sha256(part) != digest:
            part.unlink()
            sys.exit(f"The download of {name} didn't match its checksum, so it was deleted. Try again later.")
        os.replace(part, dest)


def download(url, part, size, deadline):
    """Fetch url into part, never more than `size` bytes and never past `deadline` (time.monotonic()). The
    file on disk is watched while curl writes it, so an oversized answer is stopped even where curl can't
    know the size in advance. On any failure the partial file is deleted."""
    part.unlink(missing_ok=True)
    left = int(deadline - time.monotonic())
    if left <= 0:
        sys.exit("The voice download took too long and was stopped. Try again later.")
    p = subprocess.Popen(["curl", "-fL", "--proto", "=https", "--proto-redir", "=https", "--progress-bar",
                          "--max-filesize", str(size), "--max-time", str(left),
                          "--speed-limit", "1024", "--speed-time", "60", "-o", str(part), url])
    try:
        while p.poll() is None:
            over = part.exists() and part.stat().st_size > size
            if over or time.monotonic() > deadline:
                p.kill(); p.wait(); part.unlink(missing_ok=True)
                sys.exit(f"The download of {part.stem} {'was larger than expected' if over else 'took too long'}, "
                         "so it was stopped and deleted. Try again later.")
            time.sleep(0.2)
    except BaseException:
        if p.poll() is None:
            p.kill(); p.wait()
        part.unlink(missing_ok=True)
        raise
    if p.returncode:
        part.unlink(missing_ok=True)
        if p.returncode in (28, 63):                     # curl's own time and size limits
            sys.exit(f"The download of {part.stem} {'took too long' if p.returncode == 28 else 'was larger than expected'}"
                     ", so it was stopped and deleted. Try again later.")
        raise subprocess.CalledProcessError(p.returncode, ["curl", url])


def ours(link):
    """A launcher we may replace: missing, or a symlink to some copy of Read to Me (or the older Read Aloud install)."""
    if not link.exists() and not link.is_symlink():
        return True
    return link.is_symlink() and bool(re.search(r"read[-_](aloud|to[-_]me)", os.readlink(link)))


def launchers():
    say(f"Launchers in {BIN}")
    BIN.mkdir(parents=True, exist_ok=True)
    for name in LAUNCHERS:
        link, target = BIN / name, PLUGIN / "bin" / name
        if not ours(link):
            print(f"    {link} exists and isn't Read to Me's; left alone. Run {target} directly instead.")
            continue
        if link.is_symlink() and Path(os.readlink(link)) == target:
            continue
        tmp = link.with_name(f".{name}.tmp")
        tmp.unlink(missing_ok=True)
        tmp.symlink_to(target)
        os.replace(tmp, link)
    if str(BIN) not in os.environ.get("PATH", "").split(":"):
        print(f"    Note: {BIN} isn't on your PATH; the keys still work because they use the full path.")


def settings():
    CFG.mkdir(parents=True, exist_ok=True)
    if not (CFG / "config.toml").exists():
        try:
            carry_over_settings()
        except (OSError, UnicodeDecodeError) as e:
            print(f"    Couldn't copy the older install's settings ({e}); using the defaults.")
        if not (CFG / "config.toml").exists():
            shutil.copy(PLUGIN / "config.example.toml", CFG / "config.toml")
    try:
        carry_over_positions()
    except (OSError, ValueError) as e:
        print(f"    Couldn't copy the older install's saved positions ({e}); long articles will start from the top.")


def carry_over_settings():
    """Keep the voice and speed chosen in the older Read Aloud install."""
    old = OLD_CFG / "config.toml"
    if old.is_file() and not old.is_symlink():
        text = old.read_text().replace("Read Aloud", "Read to Me").replace("read-aloud", "read-to-me")
        write(CFG / "config.toml", text)
        print(f"    Settings copied from {old}")


def carry_over_positions():
    """Saved places in long articles and books, unless this install already has its own."""
    old, new = OLD_STATE / "positions.json", STATE / "positions.json"
    if not old.is_file() or old.is_symlink() or new.exists():
        return
    data = json.loads(old.read_text())
    STATE.mkdir(parents=True, exist_ok=True)
    STATE.chmod(0o700)
    fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)
    print(f"    Saved positions copied from {OLD_STATE}")


MIME_RECORD = STATE / "setup-mime-defaults.json"           # default apps setup pinned, so uninstall can undo it


def open_with():
    """'Open With → Read to Me' for documents. It never replaces the app that opens a type on double-click."""
    say("\"Open With → Read to Me\" for PDF, EPUB, DOCX, Markdown, HTML and text files")
    APPS.mkdir(parents=True, exist_ok=True)
    text = (PLUGIN / "integrations/desktop/read-to-me.desktop.in").read_text().replace("@BIN@", str(BIN))
    mimes = re.search(r"^MimeType=(.*)$", text, re.M).group(1).strip(";").split(";")
    before = {m: run("xdg-mime", "query", "default", m).stdout.strip() for m in mimes}
    write(DESKTOP, text)
    run("update-desktop-database", "-q", str(APPS))
    taken = {m: before[m] for m in mimes if before[m] and before[m] != "read-to-me.desktop"
             and run("xdg-mime", "query", "default", m).stdout.strip() == "read-to-me.desktop"}
    if not taken:
        return
    print("    Adding the menu entry changed which app opens these files on double-click:")
    print("\n".join(f"      {m}: was {app}" for m, app in taken.items()))
    if not ask("    Keep your previous apps as the defaults (this writes them to mimeapps.list)?"):
        return
    mimeapps = CONFIG_DIR / "mimeapps.list"
    if mimeapps.exists():
        print(f"    Backed up {mimeapps.name} to {backup(mimeapps).name}")
    for m, app in taken.items():
        run("xdg-mime", "default", app, m)
    record = json.loads(MIME_RECORD.read_text()) if MIME_RECORD.exists() else {}
    record.update(taken)
    MIME_RECORD.parent.mkdir(parents=True, exist_ok=True)
    MIME_RECORD.write_text(json.dumps(record, indent=1))


def undo_open_with_defaults():
    """Remove the default-app lines setup wrote, if they are still exactly what it wrote."""
    if not MIME_RECORD.exists():
        return
    record = json.loads(MIME_RECORD.read_text())
    mimeapps = CONFIG_DIR / "mimeapps.list"
    if mimeapps.exists():
        lines = mimeapps.read_text().splitlines()
        ours_ = {f"{m}={app}" for m, app in record.items()} | {f"{m}={app};" for m, app in record.items()}
        kept, section = [], ""
        for l in lines:                                  # only in [Default Applications], where setup wrote them
            if l.strip().startswith("["):
                section = l.strip()
            if section == "[Default Applications]" and l.strip() in ours_:
                continue
            kept.append(l)
        if kept != lines:
            backup(mimeapps)
            write(mimeapps, "\n".join(kept) + "\n")
    MIME_RECORD.unlink()


# ---------------------------------------------------------------- the pre-plugin install (install.sh --omarchy)

def old_install_edits():
    """What install.sh --omarchy added: [(file, [line numbers to drop], problem or "")]. Only lines that are
    clearly ours; if something looks hand-edited (a bind split over lines, a rule without a clear end), that file
    is reported and left alone."""
    found = []
    balanced = lambda l: l.count("(") == l.count(")") and l.count("{") == l.count("}")
    b = HYPR / "bindings.lua"
    if b.exists():
        lines = b.read_text().splitlines()
        drop = [i for i, l in enumerate(lines) if MARK not in l and (
            "(managed by read-aloud-setup)" in l or re.match(r"\s*-- (Read Aloud \(|Super\+R: highlighted)", l) or re.match(r"\s*local read_aloud = ", l)
            or re.match(r"\s*o\.bind\(.*(read_aloud|Read Aloud menu)", l))]
        uses = [i for i, l in enumerate(lines) if "read_aloud" in l and i not in drop]
        problem = ("a Read Aloud bind is split over several lines" if any(not balanced(lines[i]) for i in drop) or uses
                   else "")
        found.append((b, drop, problem))
    a = HYPR / "autostart.lua"
    if a.exists():
        lines = a.read_text().splitlines()
        drop = [i for i, l in enumerate(lines) if re.match(r"\s*-- Read Aloud:", l) or "read-aloud --mark-selection" in l]
        found.append((a, drop, "" if all(balanced(lines[i]) for i in drop) else "the watcher line is split"))
    h = HYPR / "hyprland.lua"
    if h.exists():
        lines, drop, problem = h.read_text().splitlines(), [], ""
        for i, l in enumerate(lines):
            if re.match(r"\s*-- (Read Aloud player|take focus when it opens|Small floating, pinned window)", l):
                drop.append(i)
            elif 'o.window("^io\\\\.github\\\\.emostomper\\\\.ReadAloud$"' in l:
                if balanced(l):                          # the whole rule on one line
                    drop.append(i)
                    continue
                end = next((j for j in range(i + 1, min(i + 12, len(lines)))
                            if lines[j].strip() in ("})", "}),")), None)
                body_ok = end is not None and all(re.match(r"\s*[a-z_]+ = ", lines[j]) for j in range(i + 1, end))
                if body_ok:
                    drop.extend(range(i, end + 1))
                else:
                    problem = "the player's window rule looks hand-edited"
        found.append((h, drop, problem))
    if MENU_EXT.exists():
        lines = MENU_EXT.read_text().splitlines()
        drop = [i for i, l in enumerate(lines) if re.match(r'\s*"readaloud[".]', l) or re.match(r"\s*// Read Aloud", l)]
        found.append((MENU_EXT, drop, "" if all(lines[i].rstrip().endswith(("},", "}")) or
                                                lines[i].lstrip().startswith("//") for i in drop)
                      else "a Read Aloud menu entry is split over several lines"))
    return [(f, d, p) for f, d, p in found if d or p]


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
    for f, drop, problem in edits:
        lines = f.read_text().splitlines()
        print(f"  {f.relative_to(HOME) if f.is_relative_to(HOME) else f}:")
        if problem:
            print(f"    (left alone: {problem}; remove the Read Aloud lines from this file by hand)")
            continue
        for i in drop:
            print(f"    - {lines[i]}")
    edits = [(f, d) for f, d, problem in edits if not problem]
    if not edits or not ask("Remove them (each file is backed up first)?"):
        print("    Nothing removed. The old keys keep working until you remove them.")
        return
    before = config_errors()
    backups = []
    for f, drop in edits:
        kept = drop_lines(f.read_text().splitlines(), set(drop))
        if f == MENU_EXT:
            # the last real entry before the closing brace no longer needs its comma
            real = [i for i, l in enumerate(kept) if l.strip() and not l.strip().startswith("//")]
            if len(real) >= 2 and kept[real[-1]].strip() == "}" and kept[real[-2]].rstrip().endswith(","):
                kept[real[-2]] = kept[real[-2]].rstrip()[:-1]
        text = "\n".join(kept).rstrip("\n") + "\n"
        if f == MENU_EXT and not jsonc_ok(text):
            print(f"    Couldn't safely edit {f}; left unchanged. Remove the \"readaloud\" entries by hand.")
            continue
        try:
            saved = backup(f)
            backups.append((f, saved))
            print(f"    {f.name}: backup {saved.name}")
            write(f, text)
        except OSError as e:
            for done, b in backups:
                restore(done, b)
            print(f"Couldn't write {f} ({e.strerror}), so every change was undone. Nothing was removed.")
            return
    run("hyprctl", "reload")
    time.sleep(1)
    after = config_errors()
    if after and after != before:
        for f, saved in backups:
            restore(f, saved)
        run("hyprctl", "reload")
        print(f"Hyprland reported an error after the change, so all of it was undone:\n{after}")
        return
    # the old highlight watcher, started by autostart.lua; the plugin's service runs its own
    run("pkill", "-f", r"wl-paste --primary --watch .*read-aloud --mark-selection")


def old_leftovers():
    """The older install's commands, "Open With" entry and engine, once nothing in the config uses them."""
    if old_install_edits():
        return                                           # its keys are still in use
    gone = []
    for name in ("read-aloud", "read-aloud-gui"):
        link = BIN / name
        if link.is_symlink() and re.search(r"read[-_]aloud", os.readlink(link)):
            link.unlink()
            gone.append(str(link))
    desk = APPS / "read-aloud.desktop"
    if desk.is_file() and not desk.is_symlink() and re.search(r"(?m)^Exec=.*read-aloud", desk.read_text()):
        desk.unlink()
        run("update-desktop-database", str(APPS))
        gone.append(str(desk))
    if gone:
        say("Removed the older Read Aloud install's " + ", ".join(Path(g).name for g in gone))
    parts = [OLD_APP / p for p in ("venv", "models", "__pycache__", "read_aloud.py", "read_aloud_gui.py")]
    if any(p.exists() or p.is_symlink() for p in parts) and ask(
            f"Delete the older install's speech engine and voice in {OLD_APP} (about 1.3 GB; Read to Me has its own)?",
            default=False):
        for p in parts:
            if p.is_symlink() or p.is_file():
                p.unlink()
            elif p.is_dir():
                shutil.rmtree(p)
        try:
            OLD_APP.rmdir()
        except OSError:
            pass                                         # something else is in there; leave it
    elif any(p.exists() for p in parts):
        print(f"    The older install's engine is still in {OLD_APP}; delete it once you're happy with Read to Me.")


# ---------------------------------------------------------------- keys: one managed line in bindings.lua

def managed_line():
    path = str(PLUGIN / "hypr/read-to-me.lua").replace("\\", "\\\\").replace('"', '\\"')
    return f'pcall(dofile, "{path}") {MARK}'


def keys_present():
    return BINDINGS.exists() and MARK in BINDINGS.read_text()


def keys_current():
    return BINDINGS.exists() and managed_line() in BINDINGS.read_text().splitlines()


def refresh_keys_line():
    """The keys line points at another copy of the plugin (moved, or set up from a different folder): point it here."""
    lines = BINDINGS.read_text().splitlines()
    print(f"\nThe Read to Me keys line in {BINDINGS} points at another copy of the plugin. It will become:\n"
          f"    {managed_line()}")
    if not ask("Update it?"):
        print("    Left as it is.")
        return
    before = config_errors()
    saved = backup(BINDINGS)
    write(BINDINGS, "\n".join(managed_line() if MARK in l else l for l in lines).rstrip("\n") + "\n")
    run("hyprctl", "reload")
    time.sleep(1)
    after = config_errors()
    if after and after != before:
        restore(BINDINGS, saved)
        run("hyprctl", "reload")
        print(f"Hyprland reported an error, so the change was undone:\n{after}")
        return
    say(f"Super+R keys now load from {PLUGIN} (backup: {saved.name})")


def key_conflicts():
    """Super+R, Super+Shift+R or Super+Alt+R already bound to something that isn't Read to Me."""
    binds = read_binds()
    if binds is None:
        return None                                      # can't check: don't add keys on top of unknown ones
    mods = {64: "SUPER + R", 65: "SUPER + SHIFT + R", 72: "SUPER + ALT + R"}
    return [f"{mods[b['modmask']]} → {b.get('description') or b.get('arg')}" for b in binds
            if b.get("key", "").upper() == "R" and b.get("modmask") in mods
            and not re.search(r"read(ing)? aloud|read-?aloud|read(ing)? to me|read-to-me", f"{b.get('description', '')} {b.get('arg', '')}", re.I)]


def read_binds():
    try:
        binds = json.loads(run("hyprctl", "binds", "-j").stdout)
        return binds if isinstance(binds, list) else None
    except (json.JSONDecodeError, TypeError):
        return None


NEW_KEYS = {64: "Read to me (highlight / page / file)", 65: "Stop reading to me", 72: "Read to Me menu"}


def any_old_binds():
    """Keys from the older Read Aloud install are still loaded."""
    return any(re.search(r"read(ing)? aloud", b.get("description", ""), re.I) for b in read_binds() or [])


def our_keys_bound():
    """The keys from hypr/read-to-me.lua are loaded (Super+R's description differs from the old install's)."""
    binds = {(b.get("modmask"), b.get("description")) for b in read_binds() or [] if b.get("key", "").upper() == "R"}
    return all((mask, desc) in binds for mask, desc in NEW_KEYS.items())


def config_errors():
    return run("hyprctl", "configerrors").stdout.strip()


def add_keys():
    if keys_present():
        if keys_current():
            say("Super+R keys: already set up")
        else:
            refresh_keys_line()
        return
    conflicts = key_conflicts()
    if conflicts is None:
        print("Couldn't read Hyprland's current keys (is Hyprland running?), so the keys weren't added. "
              "Run read-to-me-setup --keys later.")
        return
    for _ in range(10):                                  # just migrated: give Hyprland a moment to drop old keys
        if not any_old_binds():
            break
        time.sleep(0.3)
    else:
        print("The older Read Aloud install's keys are still loaded. Remove those lines first (run "
              "read-to-me-setup --keys and say yes to removing them), so Super+R doesn't run twice.")
        return
    if conflicts:
        print("These keys are already used, so Read to Me won't add its own:")
        print("\n".join(f"    {c}" for c in conflicts))
        print(f"Free them, then run read-to-me-setup --keys. Or bind other keys to the commands in "
              f"{PLUGIN / 'hypr/read-to-me.lua'}.")
        return
    print("\nRead to Me uses Super+R (read / pause), Super+Shift+R (stop) and Super+Alt+R (menu).")
    print(f"To add them, setup puts one line at the end of {BINDINGS}:\n    {managed_line()}")
    if not BINDINGS.exists() or not ask("Add it?"):
        print("    Skipped. To add the keys yourself, put that line in your bindings.lua.")
        return
    before = config_errors()
    saved = backup(BINDINGS)
    write(BINDINGS, BINDINGS.read_text().rstrip("\n") + "\n\n" + managed_line() + "\n")
    run("hyprctl", "reload")
    bound = False
    for _ in range(10):                                  # Hyprland reloads in the background
        time.sleep(0.3)
        if our_keys_bound():
            bound = True
            break
    after = config_errors()
    if (after and after != before) or not bound:
        restore(BINDINGS, saved)
        run("hyprctl", "reload")
        why = after if after and after != before else "the keys didn't appear in Hyprland after loading the file"
        print(f"The keys didn't work, so the change was undone ({why}).")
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
    cli = PLUGIN / "bin" / "read-to-me"
    if (APP / "venv").exists():                          # stop a reading in progress before its files go
        run(str(cli), "--stop")
    runtime = os.environ.get("XDG_RUNTIME_DIR")          # the last text read (memory only, but clear it now)
    if runtime and (Path(runtime) / "read-to-me").is_dir() and not (Path(runtime) / "read-to-me").is_symlink():
        shutil.rmtree(Path(runtime) / "read-to-me", ignore_errors=True)
    remove_keys()
    for name in LAUNCHERS:
        link = BIN / name
        if link.is_symlink() and ours(link):
            link.unlink()
    if DESKTOP.exists():
        DESKTOP.unlink()
        run("update-desktop-database", "-q", str(APPS))
    say("Removed the launchers and the \"Open With\" entry")
    undo_open_with_defaults()
    engine_parts = [APP / "venv", APP / "models", APP / "installed-lock.sha256"]
    if any(p.exists() for p in engine_parts) and ask(f"Delete the speech engine and voice in {APP} (about 1 GB)?",
                                                     default=False):
        for part in engine_parts:                        # only what setup made; anything else in the folder stays
            if part.is_dir() and not part.is_symlink():
                shutil.rmtree(part)
            elif part.exists() or part.is_symlink():
                part.unlink()
        try:
            APP.rmdir()                                  # only if now empty
        except OSError:
            pass
    if (CFG.exists() or STATE.exists()) and ask("Delete your Read to Me settings and saved positions?", default=False):
        shutil.rmtree(CFG, ignore_errors=True)
        shutil.rmtree(STATE, ignore_errors=True)
    print("To remove the plugin itself: omarchy plugin remove io.github.emostomper.read-to-me")


def config_outside_home():
    """XDG_CONFIG_HOME pointing outside HOME is unusual; it's also how a 'fake HOME' test can hit a real config."""
    try:
        CONFIG_DIR.resolve().relative_to(HOME.resolve())
        return False
    except ValueError:
        return True


def main():
    args = set(sys.argv[1:])
    if args & {"-h", "--help"}:
        print(__doc__)
        return
    if config_outside_home() and not ask(f"Your config folder ({CONFIG_DIR}) is outside your home folder ({HOME}). "
                                         f"Change files there?", default=False):
        sys.exit("Stopped; nothing was changed.")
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
    old_leftovers()
    if "--no-keys" not in args:
        add_keys()
    print("\nDone. Highlight some text and press Super+R, or try: read-to-me https://en.wikipedia.org/wiki/Speech_synthesis")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        sys.exit(f"Setup stopped: {' '.join(map(str, e.cmd))} failed. Nothing after that step was changed.")
    except KeyboardInterrupt:
        sys.exit("\nSetup cancelled.")
