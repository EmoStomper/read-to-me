# Read Aloud

Offline text-to-speech for [Omarchy](https://omarchy.org). Press **Super + R** and it reads what you're looking at — the article in your browser tab, the document you selected, or the text you highlighted — in a natural [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) voice, with a small floating player you can drag anywhere.

Everything runs on your machine: no accounts, no cloud voices, nothing sent anywhere except fetching the page you asked it to read. Speech runs on the CPU only (3 threads, low priority), so it never competes with games for GPU memory.

> Status: personal beta. Being used daily for feedback before a possible Omarchy plugin release.

## What it reads

| You do | It reads |
|---|---|
| Highlight text anywhere, press **Super + R** | Just that text (stale highlights from other windows are ignored) |
| **Super + R** in Brave | The current tab's article: title, author and body only — no menus, ads, comments or reference lists |
| **Super + R** in Nautilus | The selected file(s) |
| **Super + R** anywhere else | The clipboard: a link, a copied file, or copied text |
| Right-click a file → **Open With → Read Aloud** | PDF, EPUB, DOCX, Markdown, HTML, plain text |
| Drop a file or link on the player, or **Ctrl + V** | That file or link |

Pages that only show content to your logged-in browser (Claude, Google Docs, Notion, …) can't be fetched, so it tells you to **Ctrl + A** and press **Super + R** instead of reading a stub. Brave Speedreader + Ctrl + A works the same way for paywalled articles.

PDFs are read in column order with running headers, footers and page numbers removed; EPUB chapters are read in spine order; headings get a short pause.

## Controls

| Key | Action |
|---|---|
| **Super + R** | Read · press again to pause / resume |
| **Super + Shift + R** | Stop (remembers where you were) |
| **Super + Alt + R** | Menu: pause, back/forward a sentence, faster/slower, restart, voice, show player |
| Media play/pause key | Pause / resume (MPRIS) |
| Click or drag the player's progress line | Jump anywhere — also works after Stop, to get back where you were |

Long articles and books resume where you stopped; *Restart* in the menu starts over.

**Player window** (opens automatically while reading, closes itself when done): the current sentence, progress, time left and speed, plus back / pause / forward / slower / faster, a volume slider (remembered) and stop. It floats, stays on top, doesn't steal focus, follows your Omarchy theme live, and moves with **Super + drag**. When focused: Space pauses, ← → skip sentences, + − change speed, ↑ ↓ volume, M mutes, Esc closes (reading continues).

## Install

```bash
git clone https://github.com/EmoStomper/read-aloud.git ~/Projects/read-aloud
cd ~/Projects/read-aloud
./install.sh --omarchy
```

Needs `mpv wl-clipboard poppler libnotify uv python-gobject gtk4` (the installer tells you what's missing). It creates a Python 3.12 environment in `~/.local/share/read-aloud`, downloads the Kokoro model (~330 MB, SHA-256 verified), links `read-aloud` and `read-aloud-gui` into `~/.local/bin`, and adds the *Open With* entry. `--omarchy` also adds the keybindings, the highlight watcher, the player window rule and the menu, backing up each file it touches. Re-run any time; `git pull` updates the installed copy because the source is symlinked.

## Command line

```bash
read-aloud https://example.com/article      # title + body only
read-aloud report.pdf notes.docx book.epub  # read in order
echo "some text" | read-aloud
read-aloud --print URL                      # show exactly what would be read
read-aloud --out article.wav URL            # save audio instead of playing
read-aloud --pause | --stop | --back | --forward | --faster | --slower | --status | --restart
read-aloud --player                         # open the player window
read-aloud --voices                         # list voices
```

## Configuration

`~/.config/read-aloud/config.toml`:

```toml
voice = "af_heart"        # read-aloud --voices; bf_/bm_ voices use British pronunciation
speed = 1.0               # Faster/Slower in the menu is remembered
threads = 3               # CPU threads for speech (never the GPU)
announce_author = true
skip_code = true
resume = true
selection_max_age = 600   # seconds a highlight counts as fresh
pdf_layout = false
show_player = true
```

Troubleshooting: runs started from a hotkey log to `$XDG_RUNTIME_DIR/read-aloud/last.log`, and any error also shows as a notification.

## Support

Read Aloud is free and always will be. If it saves you time, you can [buy me a coffee on Ko-fi](https://ko-fi.com/emostomper). ☕

## Credits & licenses

Read Aloud is MIT licensed. It installs (does not bundle) [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) (MIT) with the Kokoro-82M model (Apache-2.0) and espeak-ng (GPL-3.0) for phonemes, [trafilatura](https://github.com/adbar/trafilatura) (Apache-2.0) for article extraction, onnxruntime (MIT), python-docx (MIT), EbookLib (AGPL-3.0), Beautiful Soup (MIT) and soundfile (BSD-3).
