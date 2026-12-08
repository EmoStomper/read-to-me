# Changelog

The version lives in `manifest.json`. Each release is a git tag `vX.Y.Z` on the commit the marketplace verified.

## 1.0.2 (2026-12-07)

Security fixes from the marketplace review (two private reports, both medium).

- **Another app's copy is never read or replaced.** When Super+R copies to look at something, it used to treat the first clipboard change as its own copy, then put the earlier clipboard back. If another app copied at that same moment (a password manager, for example), its copy could be read aloud or overwritten. Now a change counts as Read to Me's copy only when the new clipboard isn't marked private, the window it pressed keys in still has focus, the clipboard answers and holds still while it is read, and the copy is the kind expected (a link from the address bar, files from a file manager). No clipboard is put back when no key was actually pressed, and every press marks what it copied as seen, so the next Super+R doesn't read it as a fresh copy. A copy that is Read to Me's own but not worth reading (a file://, about: or browser-internal address) still gets the earlier clipboard put back. Wayland doesn't say which app made a copy, so an unmarked copy by another app in the same second and window can't be fully ruled out (see SECURITY.md). The earlier clipboard goes back only while the clipboard still holds exactly that copy. When it can't tell whose copy it is, the newer clipboard is left alone and nothing is read.
- **Hard size limits on clipboard reads and voice downloads.** Clipboard and highlight reads stop at 20 MB (64 MB for an image Read to Me holds to put back) instead of loading whatever the owning app sends; a clipboard over the limit is left untouched and gets a "too large" message. Setup's voice downloads stop at each file's exact expected size, and within 45 minutes in total (or after a minute at under 1 KB/s), before the checksum check; a stopped download is deleted.
- Clipboard and highlight text is checked for a password-manager mark again after it is read, not only before.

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
