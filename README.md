# Read to Me

Offline text-to-speech for [Omarchy](https://omarchy.org). Press **Super + R** and it reads what you're looking at — text you highlight anywhere (a terminal, a Claude Code or other AI chat reply, an editor), the article in your browser tab, or the document you selected — in a natural [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) voice, with a small floating player you can drag anywhere.

*A community plugin by EmoStomper; not made by or affiliated with the Omarchy team.*

Speech is made on your machine: no accounts, no cloud voices, no analytics. The only network traffic is fetching the web page you asked it to read (a link you highlighted, copied or dropped, or your browser's current tab), plus the one-time model download during install. Speech runs on the CPU only (3 threads, low priority), so it never competes with games for GPU memory.

![Read to Me reading a chapter of Alice in Wonderland, with the floating player in the top-right corner](preview.png)

## What it reads

| You do | It reads |
|---|---|
| Highlight text anywhere (a terminal, an AI chat reply, an editor, a PDF viewer), press **Super + R** | Just that text, once (stale highlights from other windows are ignored; middle-click paste still works) |
| Copy text, or highlight in a terminal app that copies on select (Claude Code, Herdr, tmux), press **Super + R** in the same window | That copy, once (a copy counts like a highlight; whichever is newer wins) |
| **Super + R** in a browser (Chromium, Chrome, Brave, Edge, Vivaldi, Firefox, Zen, LibreWolf) | The current tab's article: title, author and body only — no menus, ads, comments or reference lists. Tested most in Brave; the others use the same keys, and if one misbehaves please [open an issue](https://github.com/EmoStomper/read-to-me/issues/new?template=bug.yml) |
| **Super + R** in a file manager (Nautilus, Thunar, Nemo, Dolphin, PCManFM, Caja) | The selected file(s) |
| **Super + R** anywhere else, nothing freshly highlighted or copied here | Tells you what's on the clipboard (a link, files, or how many words, never the content) and reads it if you press **Super + R** again within 5 seconds |
| Right-click a file → **Open With → Read to Me** | PDF, EPUB, DOCX, Markdown, HTML, plain text (images and other binary files are refused) |
| Drop a file or link on the player, or **Ctrl + V** | That file or link |

**Safety by design.** Read to Me only presses keys for you (Ctrl+C, and Ctrl+L for the tab's address) in browsers and file managers, and only after checking which window is focused. Terminals, editors, VMs, remote desktops and games never get keys, so highlight there instead. Web terminals inside a browser tab (ttyd, Cockpit, Jupyter and similar) are skipped when their tab title gives them away; if yours doesn't, highlight there too. It never clears your clipboard: when it copies something to look at it, your earlier clipboard is put back (text, a screenshot, or a plain list of files), and formatted text comes back as plain text. If the clipboard holds anything it couldn't put back exactly (a password, files copied in a file manager, app data such as layers or nodes, an image together with text), it doesn't copy at all; highlight the text instead. Clipboards copied by a password manager are never read. Highlighted text that looks like a file path is read as text, never opened.

Pages that only show content to your logged-in browser (Claude, Google Docs, Notion, …) can't be fetched, so it tells you to **Ctrl + A** and press **Super + R** instead of reading a stub. Brave Speedreader + Ctrl + A works the same way for paywalled articles.

PDFs are read in column order with running headers, footers and page numbers removed; EPUB chapters are read in spine order; headings get a short pause.

## Controls

| Key | Action |
|---|---|
| **Super + R** | Read · press again to pause / resume |
| **Super + Shift + R** | Stop (remembers where you were) |
| **Super + Alt + R** | Menu (Omarchy's own): pause, back/forward a sentence, faster/slower, restart, voice, show player |
| Media play/pause key | Pause / resume (MPRIS) |
| Click or drag the player's progress line | Jump anywhere — also works after Stop, to get back where you were |

Long articles and books resume where you stopped; *Restart* in the menu starts over.

| The Super + Alt + R menu | Choosing a voice |
|---|---|
| ![The Read to Me menu: read, clipboard, pause, stop, back and forward a sentence, faster, slower, restart, what's playing, show player, voice](docs/screenshots/menu.png) | ![The voice picker with six voices: Heart, Bella, Michael, Fenrir, Emma and George](docs/screenshots/voice.png) |

**What is kept on your machine.** Resume positions (`~/.local/state/read-to-me/positions.json`) store a hash of the source, the sentence number and a time: no titles, paths or links. Entries older than 90 days are dropped, and at most 200 are kept. The text being read sits in `$XDG_RUNTIME_DIR/read-to-me` (memory only, cleared at logout; Read to Me also removes it once it's older than 2 hours, the next time it runs). Files are readable by you only. Your media controls (MPRIS) show the title of what's being read, like any music player.

**Player window** (opens automatically while reading, closes itself when done or when you press Stop; *Show player* in the menu brings it back to continue where you stopped): the current sentence, progress, time left and speed, plus back / pause / forward / slower / faster, a volume slider (remembered) and stop. It floats, stays on top, doesn't steal focus, follows your Omarchy theme live, and moves with **Super + drag**. When focused: Space pauses, ← → skip sentences, + − change speed, ↑ ↓ volume, M mutes, Esc closes (reading continues).

## Install

Read to Me is a community plugin, installed with Omarchy's own plugin manager. First the system packages it uses:

```bash
sudo pacman -S --needed mpv wl-clipboard poppler libnotify uv curl python-gobject gtk4
```

Then add the plugin and run its setup once:

```bash
omarchy plugin add https://github.com/EmoStomper/read-to-me --enable
~/.config/omarchy/plugins/io.github.emostomper.read-to-me/bin/read-to-me-setup
```

Setup checks everything before it changes anything, then:

- creates a Python 3.12 environment in `~/.local/share/read-to-me` from hash-locked packages, and downloads the Kokoro voice (~330 MB, SHA-256 verified). About 1.2 GB in all.
- links `read-to-me`, `read-to-me-gui` and `read-to-me-setup` into `~/.local/bin`, and adds *Open With → Read to Me* for documents. If adding it would change which app opens a file type on double-click, setup asks to keep your previous app (and `--uninstall` undoes that). For a type no other app opens, Read to Me may become the app that does.
- **asks** before adding the keys. If you say yes, it adds one line to `~/.config/hypr/bindings.lua` that loads the plugin's [`hypr/read-to-me.lua`](hypr/read-to-me.lua) (Super+R, Super+Shift+R, Super+Alt+R and the player's window rule). It backs the file up first, undoes the change if Hyprland reports an error, and won't touch keys you already use for something else.

The plugin's background service only watches when text gets highlighted (not what), so Super+R can tell a fresh highlight from a stale one. Nothing else runs until you press a key.

Updates: `omarchy plugin update io.github.emostomper.read-to-me`, then run `read-to-me-setup` again (safe to repeat).

## Remove

```bash
read-to-me-setup --uninstall
omarchy plugin remove io.github.emostomper.read-to-me
```

The first removes the keys line, the launchers and the *Open With* entry, and asks before deleting the speech engine and your settings. If you only remove the plugin, the keys line in `bindings.lua` just stops doing anything.

## Command line

```bash
read-to-me https://example.com/article      # title + body only
read-to-me report.pdf notes.docx book.epub  # read in order
echo "some text" | read-to-me
read-to-me --text "some text"                # text is always read as text, never opened as a file
read-to-me --print URL                      # show exactly what would be read
read-to-me --out article.wav URL            # save audio instead of playing
read-to-me --pause | --stop | --back | --forward | --faster | --slower | --status | --restart
read-to-me --player                         # open the player window
read-to-me --voices                         # list voices
read-to-me --set-voice bf_emma              # change the voice
```

## Configuration

`~/.config/read-to-me/config.toml`:

```toml
voice = "af_heart"        # read-to-me --voices; bf_/bm_ voices use British pronunciation
speed = 1.0               # Faster/Slower in the menu is remembered
threads = 3               # CPU threads for speech (never the GPU)
announce_author = true
skip_code = true
resume = true
selection_max_age = 600   # seconds a highlight counts as fresh
pdf_layout = false
show_player = true
```

Troubleshooting: runs started from a hotkey log to `$XDG_RUNTIME_DIR/read-to-me/last.log`, and any error also shows as a notification.

## Help and bugs

Run `read-to-me --doctor` first: it checks the install and says what to fix. Then [open an issue](https://github.com/EmoStomper/read-to-me/issues/new/choose) with its output: the bug form asks what you pressed, where, and in which browser or app. Ideas are welcome there too. Read to Me is tested most in Brave; if it doesn't work as described in Firefox, Zen, Chromium or another browser, please say so in an issue. Security problems: please report privately, see [SECURITY.md](SECURITY.md).

## Support

Read to Me is free and always will be. If it saves you time, you can [buy me a coffee on Ko-fi](https://ko-fi.com/emostomper). ☕

## Credits & licenses

Read to Me is MIT licensed and bundles no third-party code. Setup installs [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) (Apache-2.0) through [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) (MIT), with phonemizer and espeak-ng (both GPL-3.0-or-later) for pronunciation, [trafilatura](https://github.com/adbar/trafilatura) (Apache-2.0) for articles, and a few more libraries. The full list with versions and licences is in [THIRD_PARTY.md](THIRD_PARTY.md).
