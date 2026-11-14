#!/bin/bash
# Read Aloud installer. Safe to re-run (it updates in place).
#
#   ./install.sh            install the reader, player, models and "Open With" entry
#   ./install.sh --omarchy  also add the Super+R keys, autostart watcher, window rule and menu (backs up first)
#
# Source files are symlinked from this checkout, so `git pull` updates the installed copy.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="$HOME/.local/share/read-aloud"
BIN="$HOME/.local/bin"
CFG="$HOME/.config/read-aloud"
MODELS_URL="https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1"
declare -A SHA=(
  [kokoro-v1.0.onnx]=beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a
  [voices-v1.0.bin]=bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d
)
say() { printf '\033[1;33m==>\033[0m %s\n' "$*"; }

# --- requirements --------------------------------------------------------------------------
missing=()
for c in mpv wl-paste wl-copy pdftotext pdfinfo notify-send uv hyprctl; do
  command -v "$c" >/dev/null || missing+=("$c")
done
/usr/bin/python -c 'import gi; gi.require_version("Gtk","4.0")' 2>/dev/null || missing+=("python-gobject+gtk4")
if ((${#missing[@]})); then
  echo "Missing: ${missing[*]}"
  echo "On Arch/Omarchy: sudo pacman -S --needed mpv wl-clipboard poppler libnotify uv python-gobject gtk4"
  exit 1
fi

# --- app files -----------------------------------------------------------------------------
say "Installing to $APP"
mkdir -p "$APP/models" "$BIN" "$CFG" "$HOME/.local/share/applications"
for f in read_aloud.py read_aloud_gui.py; do ln -sfn "$REPO/src/$f" "$APP/$f"; done
for f in read-aloud read-aloud-gui; do ln -sfn "$REPO/bin/$f" "$BIN/$f"; done

say "Python environment (Python 3.12, CPU-only onnxruntime)"
[ -x "$APP/venv/bin/python" ] || uv venv -q --python 3.12 "$APP/venv"
VIRTUAL_ENV="$APP/venv" uv pip install -q -r "$REPO/requirements.txt"

say "Voice model (Kokoro v1.0, ~330 MB, checksum-verified)"
for f in "${!SHA[@]}"; do
  dest="$APP/models/$f"
  if [ -f "$dest" ] && echo "${SHA[$f]}  $dest" | sha256sum -c --quiet 2>/dev/null; then continue; fi
  curl -fL --progress-bar -o "$dest.part" "$MODELS_URL/$f"
  echo "${SHA[$f]}  $dest.part" | sha256sum -c --quiet || { rm -f "$dest.part"; echo "Checksum mismatch for $f"; exit 1; }
  mv "$dest.part" "$dest"
done

[ -f "$CFG/config.toml" ] || cp "$REPO/config.example.toml" "$CFG/config.toml"
sed "s|@BIN@|$BIN|" "$REPO/integrations/desktop/read-aloud.desktop.in" > "$HOME/.local/share/applications/read-aloud.desktop"
update-desktop-database -q "$HOME/.local/share/applications" 2>/dev/null || true

# Read Aloud is an "Open With" option, never the double-click default. For any file type
# where it ended up as the default (no default was set before), hand it to another app.
MIMES=$(sed -n 's/^MimeType=//p' "$HOME/.local/share/applications/read-aloud.desktop" | tr ';' ' ')
for m in $MIMES; do
  [ "$(xdg-mime query default "$m" 2>/dev/null)" = read-aloud.desktop ] || continue
  alt=$(cat /usr/share/applications/mimeinfo.cache "$HOME/.local/share/applications/mimeinfo.cache" 2>/dev/null |
        sed -n "s|^${m}=||p" | tr ';' '\n' | grep -v -e '^$' -e '^read-aloud.desktop$' | head -n1)
  if [ -n "$alt" ]; then xdg-mime default "$alt" "$m"; say "Kept $alt as the default for $m"; fi
done

# --- Omarchy integration (opt-in) ----------------------------------------------------------
if [[ "${1:-}" == "--omarchy" ]]; then
  H="$HOME/.config/hypr"; ts=$(date +%s)
  add_block() {  # file, snippet, marker
    if ! grep -qF "$3" "$1" 2>/dev/null; then
      cp "$1" "$1.bak.$ts"; printf '\n' >> "$1"; cat "$2" >> "$1"; say "Updated ${1/#$HOME/~} (backup .bak.$ts)"
    fi
  }
  add_block "$H/bindings.lua" "$REPO/integrations/hypr/bindings.lua" "Read aloud (selection / page / file)"
  add_block "$H/autostart.lua" "$REPO/integrations/hypr/autostart.lua" "read-aloud --mark-selection"
  add_block "$H/hyprland.lua" "$REPO/integrations/hypr/windows.lua" "emostomper"
  MENU="$HOME/.config/omarchy/extensions/omarchy-menu.jsonc"
  python3 - "$MENU" "$REPO/integrations/omarchy/omarchy-menu.jsonc" "$HOME" "$ts" <<'PY'
import json, re, sys, shutil, os
menu, snippet, home, ts = sys.argv[1:]
strip = lambda s: re.sub(r'^\s*//.*$', '', s, flags=re.M)
entries = json.loads(strip(open(snippet).read()))
text = open(menu).read() if os.path.exists(menu) else "{\n}\n"
have = json.loads(strip(text) or "{}")
new = {k: v for k, v in entries.items() if k not in have}
if new:
    if os.path.exists(menu):
        shutil.copy(menu, f"{menu}.bak.{ts}")
    body = ",\n".join(f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False).replace('~/', home + '/')}" for k, v in new.items())
    text = text.rstrip()
    assert text.endswith("}")
    head = text[:-1].rstrip()
    sep = "," if strip(head).strip().rstrip("{").strip() else ""
    open(menu, "w").write(f"{head}{sep}\n\n  // Read Aloud: Super+Alt+R\n{body}\n}}\n")
    print(f"==> Added {len(new)} Read Aloud menu entries")
PY
  setsid -f wl-paste --primary --watch "$BIN/read-aloud" --mark-selection >/dev/null 2>&1 || true
  hyprctl reload >/dev/null && errs=$(hyprctl configerrors) && [ -n "${errs// }" ] && echo "$errs" || true
fi

say "Done. Try: read-aloud https://en.wikipedia.org/wiki/Text_to_speech   (read-aloud --help)"
[[ "${1:-}" == "--omarchy" ]] || echo "    For Super+R, the player rule and the menu, run: ./install.sh --omarchy"
