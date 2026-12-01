# Security

Read Aloud handles your clipboard, sends key presses to some windows, and fetches web pages, so security reports are welcome.

**Please report privately:** use GitHub's [private vulnerability reporting](https://github.com/EmoStomper/read-aloud/security/advisories/new) (Security tab → Report a vulnerability). Don't open a public issue for anything that could leak clipboard contents, read secrets aloud, run commands, or damage files or config. You'll get a reply within a week.

What Read Aloud promises, and what counts as a bug:

- It never clears your clipboard, and puts back anything it copied to look at.
- It sends key presses (Ctrl+C, Ctrl+L, Escape) only to browsers and file managers, and only to the window it checked.
- It doesn't read a clipboard marked as private by a password manager, and doesn't read the clipboard on a single press.
- Highlighted or copied text is never opened as a file.
- The only network traffic is the page you asked it to read and the setup downloads (hash-checked).
- Setup changes no config file without your yes, backs it up first, and `--uninstall` reverses it.

Supported: the latest release.
