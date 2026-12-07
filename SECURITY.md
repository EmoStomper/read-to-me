# Security

Read to Me handles your clipboard, sends key presses to some windows, and fetches web pages, so security reports are welcome.

**Please report privately:** use GitHub's [private vulnerability reporting](https://github.com/EmoStomper/read-to-me/security/advisories/new) (Security tab → Report a vulnerability). Don't open a public issue for anything that could leak clipboard contents, read secrets aloud, run commands, or damage files or config. You'll get a reply within a week.

What Read to Me promises, and what counts as a bug:

- It never clears your clipboard. It puts back what was there when it copies to look at something, and doesn't copy at all when it couldn't put the clipboard back exactly.
- It never reads or replaces another app's copy. If something else copies while Super+R is copying, or the clipboard is too large to hold, the newer clipboard is left as it is.
- It sends key presses (Ctrl+C, Ctrl+L, Escape) only to browsers and file managers, after checking the focused window. Web terminals in a browser tab are recognised by their title only, so this part is best-effort.
- It doesn't read a clipboard marked as private by a password manager, and doesn't read the clipboard on a single press.
- Highlighted or copied text is never opened as a file.
- The only network traffic is the page you asked it to read and the setup downloads (hash-checked).
- Setup changes no config file without your yes, backs it up first (backups are never overwritten), undoes a change Hyprland rejects, keeps symlinked config files as symlinks, and `--uninstall` reverses it. It deletes only what it created.

Supported: the latest release.
