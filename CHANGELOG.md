# Changelog

The version lives in `manifest.json`. Each release is a git tag `vX.Y.Z` on the commit the marketplace verified.

## 1.0.1 (2026-12-03)

- **A fresh copy reads on the first Super+R.** Terminal apps that own the mouse (Claude Code, Herdr, tmux) copy a highlight to the clipboard instead of highlighting, so Super+R used to say "Nothing highlighted" and need a second press. A second watcher now notes when, and in which window, text was copied; a copy in the focused window since the last read counts as the highlight, and the newer of the two wins. Password-manager copies and clipboards Read to Me puts back never count. `--doctor` checks the new watcher.
- **Binary files are refused.** A file of unknown type (a screenshot PNG, for example) was read as text; it now gets a short "isn't text" message.

## 1.0.0 (2026-12-01)

First public release, as a community Omarchy plugin.

- **Super+R** reads what you're looking at: a fresh highlight, the browser tab's article, the files selected in a file manager, or (on a second press) the clipboard.
- Safe by design: never clears or loses your clipboard; presses keys only in browsers and file managers, only in the window it checked; refuses password-manager clipboards; text is never opened as a file; Stop works while a document loads, with size and time limits.
- Offline Kokoro speech on the CPU; PDF, EPUB, DOCX, Markdown, HTML and text; resume where you stopped; floating player that follows the Omarchy theme.
- `read-to-me-setup`: hash-locked packages, checksum-verified voice, one keys line added only with your yes (backed up, rolled back on errors), migration from the older Read Aloud install (keys, settings, saved positions and the voice model carry over), `--uninstall`.
- Super+Alt+R menu through Omarchy's own menu; `--set-voice`, `--doctor`, `--version`.
- EPUB reading no longer uses EbookLib (AGPL); all dependencies and licences in `THIRD_PARTY.md`.
