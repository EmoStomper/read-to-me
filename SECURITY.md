# Security

Read to Me handles your clipboard, sends key presses to some windows, and fetches web pages, so security reports are welcome.

**Please report privately:** use GitHub's [private vulnerability reporting](https://github.com/EmoStomper/read-to-me/security/advisories/new) (Security tab → Report a vulnerability). Don't open a public issue for anything that could leak clipboard contents, read secrets aloud, run commands, or damage files or config. You'll get a reply within a week.

What Read to Me promises, and what counts as a bug:

- It never clears your clipboard. When it copies to look at something, it puts back what was there whenever it can tell the new clipboard is its own copy (see the next point), and doesn't copy at all when it couldn't put the clipboard back exactly. When it can't tell (for example, Firefox showing search words in the address bar), it leaves the newer clipboard as it is rather than risk overwriting another app's copy.
- It doesn't read or replace another app's copy when it can tell: a copy marked private, one made after focus moved, one that changes again while it is read, one that isn't what was expected (a link from the address bar, files from a file manager), or one too large or too slow to read is left as it is, unread. Wayland doesn't say which app made a copy, so an unmarked copy by another app in the same second, in the same window, that looks like the expected copy can't be told apart.
- It sends key presses (Ctrl+C, Ctrl+L, Escape) only to browsers and file managers, after checking the focused window. Web terminals in a browser tab are recognised by their title only, so this part is best-effort.
- It doesn't read a clipboard marked as private by a password manager, and doesn't read the clipboard on a single press.
- Highlighted or copied text is never opened as a file.
- The only network traffic is the page you asked it to read and the setup downloads (hash-checked).
- Setup changes no config file without your yes, backs it up first (backups are never overwritten), undoes a change Hyprland rejects, keeps symlinked config files as symlinks, and `--uninstall` reverses it. It deletes only what it created.

Supported: the latest release.
