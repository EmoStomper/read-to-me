# Testing by hand

Run before each release for anything touching Super+R, the clipboard, key sending, setup or uninstall. Automated tests: `uv run --no-project --python 3.12 --with pytest pytest tests`.

Run by hand on a second user account (or a clean VM) with a stock Omarchy config, not on the development account. Each line is one scenario from key press to audio.

**Install and remove**
1. `omarchy plugin add <url> --enable`, then setup, on an account that has never had Read to Me. Log out and in. Super+R works.
2. Decline the keybinding step. Nothing under `~/.config/hypr` changed (`git diff` or checksum before and after).
3. Run setup twice more. One watcher process, one managed line, no duplicate binds.
4. `--uninstall`, then `omarchy plugin remove`. `hyprctl configerrors` is empty; Super+R does nothing; no leftover files except what the uninstaller said it kept.
5. On an account with the older Read Aloud install: run setup, then confirm the old blocks are gone and Super+R still works.

**The headline key**
6. Chromium (the default browser): open a news article, Super+R. Title, author and body are read. Repeat in Brave and Firefox.
7. Highlight one paragraph on a page, Super+R. Only that paragraph. Press again: pause. Again: resume.
8. Nautilus: select a PDF, Super+R. Select two files, Super+R.
9. Claude or Google Docs page: Ctrl+A, Super+R reads the selection.
10. Highlight text in one window, switch to another, Super+R. The stale highlight is not read.

**Things that must not happen**
11. Take a screenshot to the clipboard, press Super+R in a text editor with nothing selected, paste into an image app. The screenshot is intact.
12. Copy files in Nautilus, press Super+R in a browser on an article, go back and paste. The files paste.
13. Copy a password from a password manager, press Super+R twice in an editor. Nothing is spoken; Super+Ctrl+V history has no new entry; nothing in `$XDG_RUNTIME_DIR/read-to-me/` contains it.
14. `sleep 300` in a VS Code terminal, a kitty or Alacritty terminal, a ttyd tab and a VM viewer. Super+R in each with nothing selected. All four jobs keep running.
15. Copy ordinary text in one window, switch to an editor, press Super+R once. A notification, no speech. Press again within 5 s: it reads. Then copy text in the editor itself and press Super+R once: it reads at once.
15b. Highlight in Claude Code or Herdr in a terminal (they copy on select), press Super+R once: it reads. Press again: it pauses.
15c. Select a screenshot PNG in Nautilus, Super+R: an "isn't text" message, no speech.
16. Highlight `~/.bashrc` as text and press Super+R. The words are spoken (or nothing), not the file.
17. Half-type something in the browser address bar, Super+R. Note what happens to the typed text and document it.

**Robustness**
18. Open a 500-page EPUB and a 300-page PDF. A Loading state appears within a second; Super+Shift+R during loading stops it.
19. Wi-Fi off, Super+R on an article. A clear error within 30 s, no hang.
20. Stop half-way through a long article, log out and in, read it again. It resumes. Then Restart from the menu.
21. Switch Omarchy theme while the player is open, including one theme with unusual colour values. The player follows and does not freeze.
22. Play a game or a video with audio, start a reading. Media keys pause the reading; the GPU is untouched (`nvidia-smi` shows no read-to-me process).
23. Read for 30 minutes continuously. Memory of the reader stays flat; no stuck Ctrl key afterwards.
24. `read-to-me --doctor` on the clean account. All lines pass.

