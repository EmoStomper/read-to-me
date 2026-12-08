"""read-to-me: read an article, a document, or text aloud with Kokoro TTS (offline, CPU only).

  read-to-me https://example.com/article     article title + body only (menus/ads/comments dropped)
  read-to-me report.pdf notes.docx book.epub file.md file.txt   (several are read in order)
  read-to-me --text "some text"              or pipe text in:  echo hi | read-to-me
  read-to-me --context                       what Super+R does: fresh highlight > browser page > selected files
                                             > clipboard (press twice); pauses/resumes if already reading
  read-to-me --clipboard | --selection       read the clipboard / the highlighted text
  read-to-me --print SRC                     only show the text that would be read
  read-to-me --out talk.wav SRC              save to .wav/.flac instead of playing
Controls while reading:
  --pause  --stop  --faster  --slower  --back  --forward  --status  --restart (ignore saved position)
  --seek N (go to sentence N)  --resume (continue the last thing read, even after --stop)
  --player                                   open the floating player window (read-to-me-gui)
  --menu                                     the Super+Alt+R menu;  --set-voice bf_emma  change the voice
  --doctor                                   check the install (safe to paste into a bug report);  --version
Options: --voice af_heart (see --voices), --speed 1.0. Config: ~/.config/read-to-me/config.toml
"""
import argparse, fcntl, hashlib, json, os, queue, re, signal, socket, subprocess, sys, threading, time
from pathlib import Path

HOME = Path((os.environ.get("READ_TO_ME_HOME") or Path.home() / ".local/share/read-to-me"))
MODEL = HOME / "models" / "kokoro-v1.0.onnx"
VOICES = HOME / "models" / "voices-v1.0.bin"
RUN = (Path(os.environ["XDG_RUNTIME_DIR"]) if os.environ.get("XDG_RUNTIME_DIR")
       else Path.home() / ".cache/read-to-me/run") / "read-to-me"        # never a shared /tmp
STATE = Path((os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")) / "read-to-me"
CONFIG = Path((os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")) / "read-to-me" / "config.toml"
PIDFILE, SOCK, SESSION, SELFILE = RUN / "pid", RUN / "mpv.sock", RUN / "session.json", RUN / "selection.json"
COPYFILE = RUN / "copied.json"                          # when, and in which window, text was last copied
CONSUMED = RUN / "selection-consumed"                    # highlights marked before this time were already read
ARMED = RUN / "armed.json"                               # first Super+R that would read the clipboard: {time, sig}
FINISHED = RUN / "finished"                              # when the last reading ended on its own
LOAD_TIMEOUT = 120                                       # seconds a document may take to open
MAX_TEXT_FILE = 20 * 1024 * 1024                         # plain-text files larger than this are refused
MAX_ZIP_UNPACKED = 200 * 1024 * 1024                     # DOCX/EPUB whose contents unpack larger are refused
MAX_FETCH = 10 * 1024 * 1024                             # web pages larger than this are cut off
KEEP_POSITIONS_DAYS, KEEP_POSITIONS_MAX = 90, 200
POSITIONS = STATE / "positions.json"
PENDING = RUN / "pending.json"                           # a jump that is still loading: {"gen", "idx", "paused"}
READERS = RUN / "readers"                                # one file per live reader's process group
GEN = RUN / "gen"                                        # bumped by every jump/stop; stale loaders give up
STOPPED = RUN / "stopped.json"                           # when Stop was last pressed: the auto-opened player closes
REPLAY = RUN / "replay.json"                             # last text read, so the player can seek/resume after Stop
BIN = Path(__file__).resolve().parent.parent / "bin"     # our launchers, next to src/ in the plugin folder
RATE = 24000
DEFAULTS = {"voice": "af_heart", "speed": 1.0, "threads": 3, "announce_author": True, "skip_code": True,
            "resume": True, "selection_max_age": 600, "pdf_layout": False, "show_player": True}
PAUSE = {"title": 0.8, "heading": 0.6, "para": 0.35, "item": 0.25, "chunk": 0.0}


def write_json(path, obj, **kw):
    """Atomic write: a reader never sees half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, **kw))
    os.replace(tmp, path)


def private_dirs():
    """Runtime and state files are for this user only."""
    for d in (RUN, STATE):
        d.mkdir(parents=True, exist_ok=True)
        os.chmod(d, 0o700)


def load_config():
    cfg = dict(DEFAULTS)
    if CONFIG.exists():
        import tomllib
        try:
            cfg.update(tomllib.loads(CONFIG.read_text()))
        except Exception as e:
            notify(f"Ignoring a bad setting in ~/.config/read-to-me/config.toml: {type(e).__name__}")
    for k in DEFAULTS:
        v = os.environ.get(f"READ_TO_ME_{k.upper()}")
        if v is not None:
            cfg[k] = type(DEFAULTS[k])(v) if not isinstance(DEFAULTS[k], bool) else v.lower() in ("1", "true", "yes")
    return cfg


def notify(msg, title="Read to Me"):
    print(msg, file=sys.stderr)
    if not sys.stderr.isatty():
        import html                                      # notification bodies are markup: show titles as written
        try:
            subprocess.run(["notify-send", "-a", "Read to Me", "-i", "audio-speakers", "--", title,
                            html.escape(msg, quote=False)], check=False)
        except FileNotFoundError:
            pass


class Fail(Exception):
    pass


class TooSlow(BaseException):
    """Raised by the load watchdog; a BaseException so library code's `except Exception` can't swallow it."""


# ---------------------------------------------------------------- extraction -> (title, [(kind, text)])

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/130.0.0.0 Safari/537.36")
CITATION = re.compile(r"\bRetrieved (on )?\d{1,2} \w+ \d{4}|\bRetrieved \w+ \d{1,2}, \d{4}|"
                      r"Archived from the original|^\s*\d+( \d+)* \"|\bdoi:|\bISBN\b", re.I)
END_SECTIONS = re.compile(r"^(references|notes|citations|sources|bibliography|external links|see also|"
                          r"further reading|footnotes|related (articles|stories|posts))\b", re.I)
PROMO = re.compile(r"^\s*((?i:related( stories| articles| coverage)?|read more|read next|also read|more from \w+|see also)"
                   r"|WATCH|LISTEN|RECOMMENDED|DON'T MISS|SIGN UP)\s*[:|]\s*\S")   # in-text links to other articles;
                                                    # the ambiguous labels count only in capitals ("WATCH: ...")
BLOCKED = re.compile(r"just a moment|enable javascript|verify you are (a )?human|access denied|"
                     r"are you a robot|captcha|subscribe to (continue|read)", re.I)


def fetch_config():
    from trafilatura.settings import use_config
    c = use_config()
    c.set("DEFAULT", "INSECURE_SSL_FALLBACK", "off")     # a bad certificate is a failure, never a retry without checks
    c.set("DEFAULT", "MAX_FILE_SIZE", str(MAX_FETCH))
    c.set("DEFAULT", "DOWNLOAD_TIMEOUT", "20")
    return c


def fetch(url):
    import trafilatura, urllib.request
    html = trafilatura.fetch_url(url, config=fetch_config())
    if not html:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
            deadline, data = time.time() + 30, b""
            class HttpOnly(urllib.request.HTTPRedirectHandler):
                def redirect_request(self, req, fp, code, msg, headers, newurl):
                    if not newurl.lower().startswith(("https://", "http://")):
                        return None                      # no ftp:// or file:// redirects
                    return super().redirect_request(req, fp, code, msg, headers, newurl)
            opener = urllib.request.build_opener(HttpOnly)
            with opener.open(req, timeout=20) as r:                       # certificates are checked by default
                while len(data) < MAX_FETCH and time.time() < deadline and (part := r.read(65536)):
                    data += part
            html = data[:MAX_FETCH].decode("utf-8", "ignore")
        except Exception:
            html = None
    if not html:
        raise Fail("Couldn't fetch this page. Select the article text (Ctrl+A in Speedreader) and press Super+R.")
    return html


APP_SITES = re.compile(r"^https?://([^/]*\.)?(claude\.ai|chatgpt\.com|chat\.openai\.com|gemini\.google\.com|"
                       r"docs\.google\.com|drive\.google\.com|mail\.google\.com|notion\.so|discord\.com|"
                       r"web\.whatsapp\.com|app\.slack\.com|figma\.com|outlook\.(live|office)\.com)(/|$)", re.I)
NEED_SELECT = "This page only shows its content in your logged-in browser. Click into it, press Ctrl+A, then Super+R."


def from_url(url, cfg):
    import trafilatura
    if APP_SITES.match(url):
        raise Fail(NEED_SELECT)
    from xml.etree import ElementTree as ET
    html = fetch(url)
    kw = dict(url=url, output_format="xml", include_comments=False, include_tables=False, include_images=False,
              include_links=False, with_metadata=True)
    xml = trafilatura.extract(html, favor_precision=True, **kw)
    if not xml or len(xml) < 800:
        xml = trafilatura.extract(html, favor_recall=True, **kw) or xml
    if not xml:
        raise Fail("No article text found on that page. Select the text and press Super+R.")
    root = ET.fromstring(xml)
    title, author = root.get("title"), root.get("author")
    blocks = []
    if author and cfg["announce_author"]:
        blocks.append(("para", f"By {author}."))
    main = root.find("main") if root.find("main") is not None else root
    parents = {c: p for p in main.iter() for c in p}
    for el in main.iter():
        tag = el.tag
        if tag in ("head",):
            h = "".join(el.itertext()).strip()
            if END_SECTIONS.match(h):
                break                                    # References / External links / See also ...
            blocks.append(("heading", h))
        elif tag == "p" and not _inside(parents, el, ("item", "quote", "cell")):
            t = "".join(el.itertext())
            if not CITATION.search(t) and not PROMO.match(t):
                blocks.append(("para", t))
        elif tag == "item":
            it = "".join(el.itertext()).strip()
            if it[:1] in "↑^" or re.match(r"^\d+\.\s*\^", it) or CITATION.search(it):
                continue                                 # footnote/reference entries
            blocks.append(("item", it))
        elif tag == "quote":
            blocks.append(("para", "".join(el.itertext())))
        elif tag == "code" and not cfg["skip_code"]:
            blocks.append(("para", "Code omitted."))
    body = " ".join(t for _, t in blocks)
    if len(body) < 300 and BLOCKED.search(body or html[:5000]):
        raise Fail("This page blocks automated reading. Select the article text and press Super+R.")
    if len(body) < 200:
        raise Fail(NEED_SELECT)
    return title, blocks


def _inside(parents, el, tags):
    p = parents.get(el)
    while p is not None:
        if p.tag in tags:
            return True
        p = parents.get(p)
    return False


def from_pdf(p, cfg):
    args = ["pdftotext", "-enc", "UTF-8"] + (["-layout"] if cfg["pdf_layout"] else []) + [str(p.resolve()), "-"]
    try:
        out = subprocess.run(args, capture_output=True, text=True, timeout=60).stdout
    except subprocess.TimeoutExpired:
        raise Fail("This PDF took too long to open.")
    pages = [pg.split("\n") for pg in out.split("\f")]
    if not out.strip():
        raise Fail("This PDF has no text layer (it's a scan), so it can't be read aloud.")
    # running headers/footers: edge lines that recur (digits normalised) on >= half the pages
    from collections import Counter
    norm = lambda s: re.sub(r"\d+", "#", s.strip())
    edges = Counter()
    for pg in pages:
        lines = [l for l in pg if l.strip()]
        for l in set(lines[:2] + lines[-2:]):
            edges[norm(l)] += 1
    common = {k for k, n in edges.items() if len(pages) > 3 and n >= len(pages) / 2}
    keep = []
    for pg in pages:
        lines = [l for l in pg if l.strip()]
        for i, l in enumerate(lines):
            edge = i < 2 or i >= len(lines) - 2
            if (edge and norm(l) in common) or re.fullmatch(r"\s*(page\s*)?\d+(\s*(of|/)\s*\d+)?\s*", l, re.I):
                continue
            keep.append(l)
        keep.append("")
    try:
        info = subprocess.run(["pdfinfo", str(p.resolve())], capture_output=True, text=True, timeout=20).stdout
    except subprocess.TimeoutExpired:
        info = ""
    m = re.search(r"^Title:\s*(.+)$", info, re.M)
    title = m.group(1).strip() if m and m.group(1).strip().lower() not in ("", "untitled", "output") else p.stem
    return title, text_blocks("\n".join(keep))


def check_zip(p):
    """DOCX and EPUB are zip files: refuse ones that unpack to something huge before opening them."""
    import zipfile
    try:
        with zipfile.ZipFile(p) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_ZIP_UNPACKED:
                raise Fail(f"{p.name} is too large to read aloud.")
    except zipfile.BadZipFile:
        raise Fail(f"{p.name} is damaged or not really a {p.suffix[1:].upper()} file.")


DOC_PART_MAX = 8 * 1024 * 1024                           # one XML/HTML part larger than this is too much to parse
EPUB_TOTAL_MAX = 40 * 1024 * 1024                        # all chapters of one book together


def from_docx(p, cfg):
    check_zip(p)
    import zipfile
    with zipfile.ZipFile(p) as z:
        try:
            if z.getinfo("word/document.xml").file_size > DOC_PART_MAX:
                raise Fail(f"{p.name} is too large to read aloud.")
        except KeyError:
            raise Fail(f"{p.name} is damaged or not really a DOCX file.")
    import docx
    blocks = []
    for par in docx.Document(str(p)).paragraphs:
        t = par.text.strip()
        if not t:
            continue
        style = (par.style.name or "").lower() if par.style is not None else ""
        kind = "heading" if style.startswith(("heading", "title")) else "item" if "list" in style else "para"
        blocks.append((kind, t))
    return p.stem, blocks


EPUB_ENTRY_MAX = DOC_PART_MAX                            # one chapter file larger than this is skipped


def from_epub(p, cfg):
    """EPUB = a zip: META-INF/container.xml names the package (.opf), whose spine lists the chapters in order.
    Only spine documents are opened, one at a time; navigation, table of contents and cover pages are skipped."""
    check_zip(p)
    import posixpath, zipfile
    from xml.etree import ElementTree as ET
    from bs4 import BeautifulSoup
    local = lambda el: el.tag.rsplit("}", 1)[-1]
    with zipfile.ZipFile(p) as z:
        try:
            container = ET.fromstring(z.read("META-INF/container.xml"))
            opf_path = next(el.get("full-path") for el in container.iter() if local(el) == "rootfile")
            opf = ET.fromstring(z.read(opf_path))
        except (KeyError, StopIteration, ET.ParseError):
            raise Fail(f"{p.name} is damaged or not really an EPUB file.")
        base = posixpath.dirname(opf_path)
        title = next(("".join(el.itertext()).strip() for el in opf.iter() if local(el) == "title"), "") or p.stem
        items = {el.get("id"): el for el in opf.iter() if local(el) == "item"}
        names = set(z.namelist())
        blocks, seen, budget = [], set(), EPUB_TOTAL_MAX
        for ref in (el for el in opf.iter() if local(el) == "itemref"):
            item = items.get(ref.get("idref"))
            if item is None or ref.get("linear") == "no":
                continue
            href = posixpath.normpath(posixpath.join(base, unquote_href(item.get("href", ""))))
            if (item.get("media-type") not in ("application/xhtml+xml", "text/html")
                    or "nav" in (item.get("properties") or "").split()
                    or re.search(r"(^|/)(nav|toc|cover)", href, re.I) or href not in names
                    or href in seen or z.getinfo(href).file_size > EPUB_ENTRY_MAX):
                continue
            seen.add(href)                               # a chapter listed twice is read once
            budget -= z.getinfo(href).file_size
            if budget < 0:
                break                                    # the rest of a huge book is left unread
            soup = BeautifulSoup(z.read(href), "html.parser")
            for t in soup(["script", "style", "nav", "table", "pre", "code", "sup"]):
                t.decompose()
            for el in soup.find_all(["h1", "h2", "h3", "h4", "p", "li", "blockquote"]):
                if el.find(["p", "li"]):
                    continue
                text = el.get_text(" ", strip=True)
                if text:
                    blocks.append(("heading" if el.name[0] == "h" else "item" if el.name == "li" else "para", text))
    return title, blocks


def unquote_href(href):
    from urllib.parse import unquote
    return unquote(href.split("#", 1)[0])


def from_html_file(p, cfg):
    if p.stat().st_size > MAX_FETCH:
        raise Fail(f"{p.name} is too large to read aloud.")
    return from_url_html(p.read_text(errors="ignore"), cfg, p.stem)


def from_url_html(html, cfg, name):
    import trafilatura
    t = trafilatura.extract(html, favor_precision=True) or ""
    return name, text_blocks(t)


def from_markdown(text):
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    blocks = []
    for para in re.split(r"\n\s*\n", text):
        for line in [para] if not re.match(r"^\s*([#>]|[-*+] |\d+\. )", para) else para.split("\n"):
            m = re.match(r"^\s*(#+)\s*(.*)", line)
            if m:
                blocks.append(("heading", m.group(2)))
            elif re.match(r"^\s*([-*+]|\d+\.)\s+", line):
                blocks.append(("item", re.sub(r"^\s*([-*+]|\d+\.)\s+", "", line)))
            else:
                blocks.append(("para", re.sub(r"^\s*>\s?", "", line, flags=re.M)))
    return [(k, re.sub(r"[*_`|]", "", t)) for k, t in blocks]


def text_blocks(t):
    t = re.sub(r"-\n(\w)", r"\1", t)                              # de-hyphenate PDF line breaks
    blocks = []
    for para in re.split(r"\n\s*\n", t):
        lines = [l.strip() for l in para.split("\n") if l.strip()]
        if not lines:
            continue
        # short line without end punctuation followed by more text -> heading
        if len(lines) > 1 and len(lines[0]) < 80 and not re.search(r"[.!?:;,]$", lines[0]):
            blocks.append(("heading", lines[0])); lines = lines[1:]
        blocks.append(("para", " ".join(lines)))
    return blocks


def as_file(src):
    """A Path if src looks like an existing file path, else None (never treats long/multiline text as a path)."""
    if not src or "\n" in src or len(src) > 1024:
        return None
    try:
        p = Path(src).expanduser()
        return p if p.is_file() else None
    except (OSError, ValueError):
        return None


URL = re.compile(r"^https?://\S+$")


def text_or_url(s):
    """Text that is exactly one web link is that page; any other text is read as written (never as a file)."""
    s = s.strip()
    return ("url", s) if URL.match(s) else ("text", s)


def classify_arg(s):
    """Command-line arguments: the user typed them, so a path means that file."""
    if URL.match(s.strip()):
        return ("url", s.strip())
    return ("file", str(as_file(s))) if as_file(s) else ("text", s)


def looks_like_text(p):
    """Plain text, in UTF-8 or close to it: no NUL bytes, and nearly all of the first 64 KB decodes."""
    with open(p, "rb") as f:
        head = f.read(65536)
    if b"\0" in head:
        return False
    bad = head.decode("utf-8", errors="replace").count("\ufffd")
    return bad <= max(2, len(head) // 100)              # a few stray bytes are fine; a binary file isn't


def load_source(kind, src, cfg):
    """(kind, value) -> (title, blocks, key). kind is "url", "file" or "text"."""
    if kind == "url":
        title, blocks = from_url(src, cfg)
        return title, blocks, src
    if kind == "file":
        p = Path(src).expanduser()
        if not p.is_file():
            raise Fail(f"Can't open {p.name}: it isn't a readable file.")
        ext = p.suffix.lower()
        f = {".pdf": from_pdf, ".docx": from_docx, ".epub": from_epub, ".html": from_html_file,
             ".htm": from_html_file}.get(ext)
        if f:
            title, blocks = f(p, cfg)
        else:
            if p.stat().st_size > MAX_TEXT_FILE:
                raise Fail(f"{p.name} is too large to read aloud.")
            if not looks_like_text(p):
                raise Fail(f"{p.name} isn't text Read to Me can read (images, audio and other binary files aren't).")
            text = p.read_text(errors="ignore")
            title, blocks = p.stem, (from_markdown(text) if ext in (".md", ".markdown") else text_blocks(text))
        return title, blocks, str(p.resolve())
    return None, text_blocks(src), "text:" + hashlib.sha1(src.encode()).hexdigest()


# ---------------------------------------------------------------- context (Super+R)

MAX_CLIP = MAX_TEXT_FILE                                  # clipboard/selection text larger than this is refused
MAX_CLIP_IMAGE = 64 * 1024 * 1024                         # a clipboard image larger than this is never copied over


class TooBig(Exception):
    """A desktop tool answered with more than the byte cap; it was stopped and its output thrown away."""


class NoAnswer(Exception):
    """A desktop tool didn't answer in time (only raised where asked for with strict=True)."""


def run_capped(cmd, timeout=5, cap=MAX_CLIP):
    """(returncode, stdout bytes, stderr bytes), or None if the tool didn't finish in time. Output is read as it
    arrives, so neither a huge answer nor a slow one is ever held whole: past `cap` bytes the tool is killed
    and TooBig is raised. The deadline covers the whole run."""
    import selectors
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err, deadline = bytearray(), bytearray(), time.monotonic() + timeout
    sel = selectors.DefaultSelector()
    sel.register(p.stdout, selectors.EVENT_READ, out)
    sel.register(p.stderr, selectors.EVENT_READ, err)
    try:
        while sel.get_map():
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            for key, _ in sel.select(left):
                chunk = os.read(key.fd, 65536)
                if not chunk:
                    sel.unregister(key.fileobj)
                    continue
                buf = key.data
                if buf is out and len(out) + len(chunk) > cap:
                    raise TooBig
                if buf is out or len(err) < 65536:            # stderr is only for messages; keep the start
                    buf += chunk
        try:
            code = p.wait(max(0.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            return None
        return code, bytes(out), bytes(err)
    finally:
        sel.close()
        if p.poll() is None:
            p.kill()
            p.wait()
        p.stdout.close(); p.stderr.close()


def sh(*cmd, timeout=5, cap=MAX_CLIP):
    """Run a desktop tool; a tool that hangs (an unresponsive clipboard owner) counts as no answer. TooBig when
    it answers with more than `cap` bytes."""
    r = run_capped(cmd, timeout, cap)
    return r[1].decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n") if r else ""


def sh_status(*cmd, timeout=5):
    """(return code, stdout, stderr), or None if the tool didn't answer in time."""
    r = run_capped(cmd, timeout, 1024 * 1024)
    return (r[0], r[1].decode("utf-8", "replace"), r[2].decode("utf-8", "replace")) if r else None


def sh_bytes(*cmd, timeout=5, cap=MAX_CLIP, strict=False):
    """stdout bytes; b"" if the tool didn't answer in time, or NoAnswer with strict=True."""
    r = run_capped(cmd, timeout, cap)
    if r is None and strict:
        raise NoAnswer
    return r[1] if r else b""


def active_window():
    try:
        return json.loads(sh("hyprctl", "activewindow", "-j") or "{}")
    except json.JSONDecodeError:
        return {}


# Synthetic keys go only where Ctrl+C means "copy": browsers (Omarchy's own browser tags) and file managers.
# Terminals, IDEs, VM and remote-desktop viewers, games and unknown apps never get keys; highlight there instead.
BROWSER_TAGS = {"chromium-based-browser", "firefox-based-browser"}
FILE_MANAGERS = {"org.gnome.nautilus", "thunar", "nemo", "org.kde.dolphin", "pcmanfm", "pcmanfm-qt", "caja"}
WEB_CONSOLES = re.compile(r"ttyd|proxmox|jupyter|cockpit|code-server|novnc|guacamole|devtools|cloud shell|"
                          r"web terminal|webssh|cloudshell|codespaces|colab|portainer|gitpod|"
                          r"shell in a box|wetty", re.I)
KEY_NAME = re.compile(r"[A-Za-z0-9]*")
ADDRESS = re.compile(r"(file|about|chrome|brave|edge|vivaldi|opera|chrome-extension|moz-extension|view-source|"
                     r"data|blob|ftp|chrome-untrusted|devtools):\S+", re.I)   # non-web pages in a browser's address bar


class FocusChanged(Exception):
    pass


class KeysUnsupported(Exception):
    pass


def window_tags(win):
    return {t.rstrip("*") for t in win.get("tags", [])}


def is_browser(win):
    return bool(window_tags(win) & BROWSER_TAGS)


def is_file_manager(win):
    return win.get("class", "").lower() in FILE_MANAGERS


def keys_allowed(win):
    if is_file_manager(win):
        return True
    return is_browser(win) and not WEB_CONSOLES.search(win.get("title", ""))


def send_shortcut(mods, key, win):
    """Press a shortcut in the window we checked, and only that one. Hyprland itself releases the key 50 ms
    later (as Omarchy's own clipboard bindings do), so it can't stay stuck if this process dies."""
    if not (KEY_NAME.fullmatch(mods) and KEY_NAME.fullmatch(key)):
        raise ValueError("bad key name")
    if active_window().get("address") != win.get("address"):
        raise FocusChanged
    k = f'{{ mods = "{mods}", key = "{key}", state = "%s" }}'
    lua = (f"hl.dispatch(hl.dsp.send_key_state({k % 'down'})) "
           f"hl.timer(function() hl.dispatch(hl.dsp.send_key_state({k % 'up'})) end, "
           f'{{ timeout = 50, type = "oneshot" }})')
    if sh("hyprctl", "eval", lua).strip().startswith("error"):
        raise KeysUnsupported


def wait_for_release(timeout=1.5):
    time.sleep(0.25)                                  # let the user lift Super+R


def clip_types(primary=False, strict=False):
    """The clipboard's types. With strict=True, None when the clipboard didn't answer (as opposed to empty)."""
    try:
        r = sh_status("wl-paste", "--list-types", *(["--primary"] if primary else []))
    except TooBig:
        r = None
    if r is None:
        return None if strict else []
    code, out, err = r
    if code != 0 and strict and not re.search(r"Nothing is copied|No selection", err):
        return None
    return [t.strip() for t in out.splitlines() if t.strip()]     # one per line; LibreOffice names have spaces


def has_text(types):
    return any(t.startswith("text/plain") or t in ("UTF8_STRING", "STRING", "TEXT") for t in types)


def clip_signature(types=None, timeout=5):
    """Changes whenever anything new is copied. Binary content is not read for this, and nothing at all is read
    from a clipboard marked private."""
    types = clip_types() if types is None else types
    readable = has_text(types) and PRIVATE_HINT not in types
    try:
        digest = hashlib.sha256(sh_bytes("wl-paste", "--no-newline", "--type", "text", strict=True,
                                         timeout=timeout)).hexdigest() if readable else ""
    except (TooBig, NoAnswer):
        digest = "unreadable-" + os.urandom(8).hex()     # equal to nothing, not even itself: never "ours"
    return [sorted(types), digest]


def image_changed(saved):
    """The saved image is no longer what the clipboard serves under its type (image-to-image copies keep the
    same type list, so the signature can't see them)."""
    try:
        now = sh_bytes("wl-paste", "--type", saved[0], timeout=2, cap=MAX_CLIP_IMAGE, strict=True)
    except (TooBig, NoAnswer):
        return True
    return now != saved[1]


PRIVATE_HINT = "x-kde-passwordManagerHint"
# Types that only describe where a copy came from; losing them on restore changes nothing a paste uses.
SOURCE_INFO = re.compile(r"^(chromium/x-|text/x-moz-url-priv|application/x-moz-nativehtml|text/_moz_htmlcontext|"
                         r"text/_moz_htmlinfo|application/x-qt-image$|SAVE_TARGETS$|TARGETS$|MULTIPLE$|TIMESTAMP$)")

# Rich-text formats that sit next to plain text when copying from an editor or office app. When the clipboard
# holds only text plus these, the words are put back as plain text (the formatting is lost, never the words).
RICH_TEXT = re.compile(r"^(application/vnd\.oasis\.opendocument\.text|application/rtf$|application/x-qt-richtext$|"
                       r"vscode-editor-data$|application/vnd\.code\.copymetadata$|application/x-openoffice-(embed-source-xml|objectdescriptor-xml|link)\b)")


def is_text_type(t):
    return t.startswith("text/") and t not in ("text/uri-list",) or t in ("UTF8_STRING", "STRING", "TEXT")


class ClipboardUnsafe(Exception):
    """The clipboard holds something Read to Me couldn't put back exactly, so it must not copy over it."""


def clip_save(types):
    """What is on the clipboard now, in a form that can be put back exactly: (mime or "text", bytes), None when
    it is empty, or ClipboardUnsafe when it can't be put back exactly (then no keys are sent). Allowed: text
    (formatting, office and editor formats included, comes back as plain text), a single image, or a plain file
    list. Anything else mixed in is refused."""
    if types is None:
        raise ClipboardUnsafe("no answer")               # the clipboard didn't answer: don't copy over it
    if not types:
        return None
    if PRIVATE_HINT in types and is_private(types):
        raise ClipboardUnsafe("private")                 # a password is never copied over, saved or restored
    kinds = [t for t in types if not SOURCE_INFO.match(t) and t != PRIVATE_HINT]
    try:
        if any(is_text_type(t) for t in kinds) and all(is_text_type(t) or RICH_TEXT.match(t) for t in kinds):
            mime, data = "text", sh_bytes("wl-paste", "--no-newline", "--type", "text")
        elif kinds and all(t.startswith("image/") for t in kinds):
            mime = "image/png" if "image/png" in kinds else kinds[0]
            data = sh_bytes("wl-paste", "--type", mime, timeout=10, cap=MAX_CLIP_IMAGE)
        elif "text/uri-list" in kinds and all(t == "text/uri-list" or is_text_type(t) for t in kinds):
            mime, data = "text/uri-list", sh_bytes("wl-paste", "--type", "text/uri-list")
        else:
            raise ClipboardUnsafe("mixed")               # image + text, files from a file manager, app data...
    except TooBig:
        raise ClipboardUnsafe("too big") from None       # too large to hold and put back: don't copy over it
    if not data:
        raise ClipboardUnsafe("no answer")               # the owning app didn't hand it over in time
    return mime, data


def clip_restore(saved):
    """Put the earlier clipboard back. Marked sensitive so clipboard history doesn't record it a second time.
    wl-copy leaves a process running to serve the clipboard, so its output is not captured (that would wait
    for it). Older wl-clipboard without --sensitive fails at once; only then is it retried without."""
    if not saved:
        return
    mime, data = saved
    args = [] if mime == "text" else ["--type", mime]
    for extra in (["--sensitive"], []):
        try:
            if subprocess.run(["wl-copy", *extra, *args], input=data, timeout=5, start_new_session=True,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
                break
        except subprocess.TimeoutExpired:
            break                                        # it may have worked; never copy a second time
    try:                                                 # what *we* wrote, so is_private can recognise it
        write_json(RUN / "restored.json", {"mime": mime, "sha": hashlib.sha256(data).hexdigest(),
                                           "time": time.time()})
    except OSError:
        pass


def is_private(types):
    """The clipboard is marked sensitive by a password manager, and isn't the copy Read to Me itself put back.
    Read to Me never restores a private clipboard, so a match on the exact bytes it wrote is safe."""
    if PRIVATE_HINT not in types:
        return False
    try:
        mine = json.loads((RUN / "restored.json").read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return True
    if time.time() - mine.get("time", 0) > 3600:
        return True
    try:
        if mine.get("mime") == "text":
            if not has_text(types):
                return True
            data = sh_bytes("wl-paste", "--no-newline", "--type", "text")
        else:
            if has_text(types) or mine.get("mime") not in types:
                return True
            data = sh_bytes("wl-paste", "--type", mine["mime"], timeout=10, cap=MAX_CLIP_IMAGE)
    except TooBig:
        return True                                      # can't check it, so it stays private
    return hashlib.sha256(data).hexdigest() != mine.get("sha")


def grab_via_clipboard(win, steps, mime=None, expect=None, own=None):
    """Press keys that copy something, read what they copied, then put the earlier clipboard back.
    The clipboard is never cleared: if nothing new was copied, it is left exactly as it was. If the earlier
    clipboard can't be put back exactly (private, app data, cut files), no keys are sent: ClipboardUnsafe.
    A new clipboard is read, or the earlier one put back, only when the change can be tied to this copy
    (see copy_landed); when it can't, the newer clipboard is left alone, unread. The earlier clipboard goes
    back only while the clipboard still holds exactly the copy that was checked. `expect(text)` says what
    is worth reading (a web link from the address bar); `own(text)` says what is still recognisably this
    copy though not worth reading (any address, e.g. file:// or about:blank), so the earlier clipboard goes
    back without reading it. Anything else is not ours.
    Wayland doesn't say which app put something on the clipboard, so a copy by another app that isn't marked
    private, lands within that second, in the same focused window, and looks like what was expected can't be
    told apart from ours. SECURITY.md says so."""
    types = clip_types(strict=True)
    saved = clip_save(types)
    before = clip_signature(types)
    sent, sig, got = False, None, b""
    try:
        for mods, key, delay in steps:
            try:
                send_shortcut(mods, key, win)
            except (FocusChanged, KeysUnsupported):
                raise                                    # refused, or Hyprland rejected the whole key script
            except BaseException:
                sent = True                              # the key may have gone out before the error
                raise
            sent = True
            time.sleep(delay)
        landed = copy_landed(win, before, saved, wait=1.0)   # a busy browser can take a moment
        if landed:
            got, sig = read_copy(mime, landed, expect, own)   # sig stays None until every check has passed
    except BaseException:
        if sent and sig is None:
            try:
                landed = copy_landed(win, before, saved, wait=0)
                if landed:
                    sig = read_copy(mime, landed, expect, own)[1]
            except Exception:
                sig = None                               # can't tell what happened: leave the clipboard alone
        raise
    finally:
        if sig and clip_signature() == sig:
            clip_restore(saved)
        if sent:                                         # whatever this press copied, ours or not, counts as seen:
            try:                                         # the next Super+R never reads it without asking
                CONSUMED.write_text(str(time.time() + 1))
            except OSError:
                pass
    return got.decode("utf-8", "ignore").strip()


def copy_landed(win, before, saved, wait):
    """The clipboard's signature once the keys' copy has landed, or None: nothing was copied, or the change
    can't be tied to this copy. It counts as ours only when the new clipboard isn't marked private (a password
    manager copying at the same moment), the window we pressed keys in still has focus, and the clipboard
    held still for a moment (a second change means someone else is copying too)."""
    deadline = time.time() + wait
    while True:
        now = clip_types(strict=True)
        if now is None:
            return None                                  # the clipboard didn't answer: can't tie anything to us
        sig = clip_signature(now, timeout=1)
        if sig != before:
            break
        if time.time() >= deadline:
            time.sleep(0.3)                              # one last look for a late copy
            now = clip_types(strict=True)
            if now is None:
                return None
            sig = clip_signature(now, timeout=1)
            if sig == before and not (saved and saved[0].startswith("image/") and image_changed(saved)):
                return None
            break
        time.sleep(0.05)
    if PRIVATE_HINT in now and is_private(now):
        return None
    if active_window().get("address") != win.get("address"):
        return None
    time.sleep(0.05)
    return sig if clip_signature(timeout=1) == sig else None


def read_copy(mime, sig, expect=None, own=None):
    """(bytes to read, signature to put back over) for the change copy_landed tied to this press. Read only
    when it is the kind asked for (text, or `mime`) and `expect` accepts it; checked again after reading, so a
    change in between is never read. A tied change that isn't worth reading (a file manager copying a rename
    field's text, an image) still gets the earlier clipboard put back, unless `own` is given and rejects it
    (the address bar, where Read to Me's own copy is always an address). Private, unanswered, too large, or
    changed while reading: (b"", None), and the clipboard is left alone."""
    now = clip_types(strict=True)
    if now is None or (PRIVATE_HINT in now and is_private(now)):
        return b"", None
    if (mime is not None and mime not in now) or (mime is None and not has_text(now)):
        return (b"", sig) if own is None else (b"", None)
    try:
        got = sh_bytes("wl-paste", "--no-newline", "--type", mime or "text", strict=True)
    except (TooBig, NoAnswer):
        return b"", None
    after = clip_types(strict=True)
    if after is None or clip_signature(after) != sig or (PRIVATE_HINT in after and is_private(after)):
        return b"", None
    text = got.decode("utf-8", "ignore").strip()
    if expect and not expect(text):
        return (b"", sig) if own is None or own(text) else (b"", None)   # ours, not worth reading: put back
    return got, sig


def uri_files(uris):
    from urllib.parse import unquote, urlparse
    return [unquote(urlparse(u.strip()).path) for u in uris.splitlines() if u.strip().startswith("file://")]


def clipboard_sources():
    """What the clipboard holds, as (sources, short description). Never describes the content itself."""
    types = clip_types()
    if not types:
        raise Fail("Nothing to read. Highlight text, or copy a link or file, then press Super+R.")
    if is_private(types):
        raise Fail("The clipboard is marked private (a password manager copied it), so it won't be read.")
    files, text, sig = [], "", clip_signature(types)
    try:
        if "text/uri-list" in types:
            files = uri_files(sh("wl-paste", "--type", "text/uri-list"))
        if not files and has_text(types):
            text = sh("wl-paste", "--no-newline").strip()
    except TooBig:
        raise Fail("The clipboard is too large to read aloud.") from None
    after = clip_types()
    if after != types or is_private(after) or clip_signature(after) != sig:   # changed while reading: never read it
        raise Fail("The clipboard changed while Read to Me was looking at it. Press Super+R again.")
    if files:
        return [("file", f) for f in files], f"{len(files)} copied file{'s' if len(files) > 1 else ''}"
    if not text:
        raise Fail("The clipboard has nothing that can be read aloud.")
    kind, value = text_or_url(text)
    if kind == "url":
        from urllib.parse import urlparse
        return [(kind, value)], f"the link to {urlparse(value).hostname}"
    words = len(text.split())
    return [(kind, value)], f"the clipboard ({words} word{'s' if words != 1 else ''})"


def consumed_time():
    try:
        return float(CONSUMED.read_text())
    except (FileNotFoundError, ValueError):
        return 0.0


def is_private_copy(text):
    """The text is what a password manager just put on the clipboard (some mirror it to the primary selection
    without marking that copy). Compared by hash in memory only."""
    types = clip_types()
    if PRIVATE_HINT not in types or not is_private(types):
        return False
    try:
        secret = sh_bytes("wl-paste", "--no-newline", "--type", "text", strict=True)
    except (TooBig, NoAnswer):
        return True                                      # can't compare it, so treat the text as private
    secret = secret.replace(b"\r\n", b"\n").replace(b"\r", b"\n")   # as sh() hands back the highlight
    return hashlib.sha256(secret.strip()).digest() == hashlib.sha256(text.strip().encode()).digest()


def fresh_selection(cfg, win):
    if PRIVATE_HINT in clip_types(primary=True):         # KeePassXC also puts passwords on the primary selection
        return ""
    sel = ""
    for _ in range(3):                                  # primary reads are occasionally empty for a moment
        try:
            sel = sh("wl-paste", "--primary", "--no-newline").strip()
        except TooBig:
            return ""                                    # far too large to be a highlight worth reading
        if PRIVATE_HINT in clip_types(primary=True):     # became private while reading
            return ""
        if sel and sel != "Nothing is copied":
            break
        sel = ""; time.sleep(0.08)
    if len(sel) < 2 or is_private_copy(sel):
        return ""                                        # one stray letter from a click isn't a highlight
    try:
        meta = json.loads(SELFILE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        # No watcher running (plugin disabled): we can't tell its age, but never read the same highlight twice.
        # Only a hash is kept, and the selection itself is left alone, so middle-click paste still works.
        digest = hashlib.sha256(sel.encode()).hexdigest()
        marker = RUN / "selection-read.sha256"
        if marker.exists() and marker.read_text().strip() == digest:
            return ""
        marker.write_text(digest)
        return sel
    if meta.get("time", 0) <= consumed_time():
        return ""                                      # already read; middle-click paste still has it
    if time.time() - meta.get("time", 0) > cfg["selection_max_age"]:
        return ""
    if meta.get("address") and win.get("address") and meta["address"] != win["address"]:
        return ""
    return sel


def consumed(sources):
    """Mark everything highlighted or copied up to now as read, so the next Super+R pauses instead of reading it
    again. A second's slack covers the clipboard watcher noting Read to Me's own copy a moment late."""
    CONSUMED.write_text(str(time.time() + 1))
    return sources


def fresh_copy(cfg, win, after=0.0):
    """Text copied in this window since the last read, within selection_max_age: apps that own the mouse in a
    terminal (Claude Code, Herdr, tmux) copy a highlight to the clipboard instead of the primary selection, so
    that copy counts as the highlight. (sources, when) or None. The watcher drops the mark for private copies
    and for clipboards Read to Me put back (both are marked sensitive)."""
    try:
        meta = json.loads(COPYFILE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return None
    t = meta.get("time", 0)
    if t <= max(consumed_time(), after) or time.time() - t > cfg["selection_max_age"]:
        return None
    if meta.get("address") and win.get("address") and meta["address"] != win["address"]:
        return None
    types = clip_types()
    if not types or is_private(types) or not has_text(types):
        return None
    try:
        sources, _ = clipboard_sources()
    except Fail:
        return None
    return sources, t


def mark_selection():
    if not sys.stdin.isatty():                           # a legacy watcher pipes the selection: drain, never hold
        while os.read(0, 65536):
            pass
    if os.environ.get("CLIPBOARD_STATE") == "sensitive" or PRIVATE_HINT in clip_types(primary=True):
        SELFILE.unlink(missing_ok=True)                  # a private selection never counts as a fresh highlight
        return
    write_json(SELFILE, {"time": time.time(), "address": active_window().get("address")})


def armed_for_clipboard():
    """A first Super+R offered the clipboard less than 6 s ago, and the clipboard hasn't changed since."""
    try:
        armed = json.loads(ARMED.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return False
    ARMED.unlink(missing_ok=True)
    return time.time() - armed.get("time", 0) < 6 and armed.get("sig") == clip_signature()


def just_finished():
    try:
        return time.time() - FINISHED.stat().st_mtime < 2
    except FileNotFoundError:
        return False


def context_source(cfg):
    """What Super+R should read: a list of (kind, value), [] when there is nothing to do (the user was told why),
    or None to pause/resume. Order: fresh highlight > copy in a browser/file manager > the browser tab's page >
    the clipboard, which needs a second press."""
    RUN.mkdir(parents=True, exist_ok=True)
    lock = open(RUN / "context.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return []                                      # a press a moment ago is still working
    win = active_window()
    copied = fresh_copy(cfg, win)
    try:
        highlighted_at = json.loads(SELFILE.read_text()).get("time", 0)
    except (FileNotFoundError, json.JSONDecodeError):
        highlighted_at = 0
    sel = "" if copied and copied[1] > highlighted_at else fresh_selection(cfg, win)   # the newer one wins
    if sel:
        CONSUMED.write_text(str(time.time()))
        return [text_or_url(sel)]
    if copied:
        CONSUMED.write_text(str(time.time()))
        return copied[0]
    if is_playing():
        return None
    if just_finished():
        notify("Finished reading."); return []
    if armed_for_clipboard():
        return consumed(clipboard_sources()[0])
    wait_for_release()
    try:
        if keys_allowed(win):
            if is_file_manager(win):
                files = uri_files(grab_via_clipboard(win, [("CTRL", "C", 0.15)], mime="text/uri-list"))
                if files:
                    return consumed([("file", f) for f in files])
            # copy what is highlighted in the page (works where the primary selection doesn't, e.g. iframes)
            copied = grab_via_clipboard(win, [("CTRL", "C", 0.15)])
            if copied:
                return consumed([text_or_url(copied)])
            if is_browser(win):
                url = grab_via_clipboard(win, [("CTRL", "L", 0.12), ("CTRL", "C", 0.12), ("", "Escape", 0.05)],
                                         expect=lambda t: bool(URL.match(t)), own=ADDRESS.fullmatch)
                if URL.match(url):
                    return consumed([("url", url)])
    except FocusChanged:
        notify("The window changed while Read to Me was looking at it. Press Super+R again."); return []
    except KeysUnsupported:                            # this Hyprland can't send keys: highlights still work
        no_keys = " (This Hyprland can't send keys, so pages and files need a highlight or a copy first.)"
    except ClipboardUnsafe as why:
        if str(why) == "private":
            raise Fail("Your clipboard holds a password, so Read to Me won't copy over it or read it. "
                       "Highlight the text, then press Super+R.")
        no_keys = (" (Your clipboard holds something Read to Me couldn't put back exactly, so it didn't copy "
                   "from this window. Highlight the text instead.)")
    else:
        no_keys = ""
    try:
        _, what = clipboard_sources()
    except Fail as e:
        raise Fail(f"{e}{no_keys}")
    write_json(ARMED, {"time": time.time(), "sig": clip_signature()})
    notify(f"Nothing highlighted here. Press Super+R again within 5 seconds to read {what}.{no_keys}")
    return []


# ---------------------------------------------------------------- chunking

def tidy(t):
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"\[(\d+|[a-z]|citation needed|note \d+|edit)\]", "", t, flags=re.I)
    t = re.sub(r"[\U0001F000-\U0001FAFF☀-➿️]", "", t)          # emoji
    t = re.sub(r"[\u2500-\u259F\u25A0-\u25FF]+", " ", t)           # box-drawing lines, blocks, shapes (text diagrams)
    t = re.sub(r"[-=_~*#|+]{3,}", " ", t)                           # ASCII rules and table borders
    return re.sub(r"\s+", " ", t).strip()


def build_chunks(title, blocks, limit=350):
    """[(text, pause_after_seconds)] — title first and alone so speech starts quickly."""
    out = []
    if title and tidy(title):
        out.append((tidy(title).rstrip(".") + ".", PAUSE["title"]))
    for kind, text in blocks:
        text = tidy(text)
        if not re.search(r"\w", text):
            continue
        if kind in ("heading", "item") and not re.search(r"[.!?:;]$", text):
            text += "."
        pieces, buf = [], ""
        for s in re.split(r"(?<=[.!?;:])\s+", text):
            while len(s) > limit:
                cut = max(s.rfind(", ", 0, limit), s.rfind(" ", 0, limit))
                cut = cut if cut > 50 else limit
                pieces.append(s[:cut + 1].strip()); s = s[cut + 1:].strip()
            if buf and len(buf) + len(s) + 1 > limit:
                pieces.append(buf); buf = s
            else:
                buf = f"{buf} {s}".strip()
        if buf:
            pieces.append(buf)
        for i, p in enumerate(pieces):
            out.append((p, PAUSE[kind] if i == len(pieces) - 1 else PAUSE["chunk"]))
    return out


# ---------------------------------------------------------------- playback control (mpv IPC)

def mpv_ok(*command):
    """Send a command to mpv; True only if mpv answered "success"."""
    try:
        s = socket.socket(socket.AF_UNIX); s.settimeout(2); s.connect(str(SOCK))
        s.sendall((json.dumps({"command": list(command)}) + "\n").encode())
        data = s.recv(65536); s.close()
        return any(json.loads(l).get("error") == "success" for l in data.decode().splitlines() if l.strip())
    except (OSError, ValueError):
        return False


def mpv_cmd(*command):
    try:
        s = socket.socket(socket.AF_UNIX); s.settimeout(2); s.connect(str(SOCK))
        s.sendall((json.dumps({"command": list(command)}) + "\n").encode())
        data = b""
        while not data.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk:
                break
            data += chunk
        s.close()
        for line in data.decode().splitlines():
            msg = json.loads(line)
            if "error" in msg:
                return msg.get("data")
    except (OSError, ValueError):
        return None


def is_ours(pg):
    """The process group still belongs to a Read to Me reader (a stale pid may have been reused by anything)."""
    try:
        return b"read_to_me.py" in Path(f"/proc/{pg}/cmdline").read_bytes()
    except OSError:
        return False


def is_playing():
    try:
        pg = int(PIDFILE.read_text())
        os.killpg(pg, 0)
        return is_ours(pg) and SOCK.exists()
    except (FileNotFoundError, ValueError, ProcessLookupError, PermissionError):
        return False


def session():
    try:
        return json.loads(SESSION.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def current_index(sess, pos=None):
    pos = mpv_cmd("get_property", "time-pos") if pos is None else pos
    starts = sess.get("starts", [])
    if pos is None or not starts:
        return sess.get("first", 0), pos
    i = max((j for j, s in enumerate(starts) if s <= pos + 0.05), default=0)
    return sess.get("first", 0) + i, pos


def save_position(sess=None):
    sess = sess or session()
    if not sess.get("key"):
        return
    idx, at = current_index(sess)
    if at is None:
        return                                           # mpv already gone: keep the last good save
    pos = load_positions()
    if idx + 1 >= sess.get("total", 0):
        pos.pop(pkey(sess["key"]), None)
    else:
        pos[pkey(sess["key"])] = {"chunk": idx, "total": sess.get("total"), "time": time.time()}
    save_positions(pos)


def pkey(key):
    """Saved positions are keyed by a hash, so the file doesn't list every path and link ever read."""
    return hashlib.sha256(key.encode()).hexdigest()[:32]


def load_positions():
    try:
        pos = json.loads(POSITIONS.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return {(k if re.fullmatch(r"[0-9a-f]{32}", k) else pkey(k)): {x: y for x, y in v.items() if x != "title"}
            for k, v in pos.items() if isinstance(v, dict)}            # older files: plain keys and titles


def save_positions(pos):
    cutoff = time.time() - KEEP_POSITIONS_DAYS * 86400
    keep = sorted(((k, v) for k, v in pos.items() if v.get("time", 0) > cutoff), key=lambda kv: -kv[1]["time"])
    write_json(POSITIONS, dict(keep[:KEEP_POSITIONS_MAX]), indent=1)


def group_alive(pg):
    try:
        os.killpg(pg, 0); return True
    except (ProcessLookupError, PermissionError):
        return False


def cleanup_own():
    """Unregister this reader; remove the shared runtime files only if they're still ours."""
    me = os.getpgrp()
    (READERS / str(me)).unlink(missing_ok=True)
    try:
        if int(PIDFILE.read_text()) != me:
            return
    except (FileNotFoundError, ValueError):
        return                                           # not ours to clean (a newer reader may be starting)
    for f in (PIDFILE, SOCK, SESSION):
        f.unlink(missing_ok=True)


def stop_existing(save=True):
    """Stop every other reader that is still alive: the current one and any that were just starting."""
    me = os.getpgrp()
    groups = set()
    try:
        groups.add(int(PIDFILE.read_text()))
    except (FileNotFoundError, ValueError):
        pass
    if READERS.is_dir():
        groups |= {int(f.name) for f in READERS.iterdir() if f.name.isdigit()}
    groups.discard(me)
    alive = [g for g in groups if group_alive(g) and is_ours(g)]
    if alive and save and is_playing():
        save_position()
    for g in alive:
        try:
            os.killpg(g, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
    deadline = time.time() + 2
    while time.time() < deadline and any(group_alive(g) for g in alive):
        time.sleep(0.05)
    for g in alive:                                      # didn't exit in time: force it
        if group_alive(g):
            try:
                os.killpg(g, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
    for g in groups:
        (READERS / str(g)).unlink(missing_ok=True)
    for f in (PIDFILE, SOCK, SESSION):
        f.unlink(missing_ok=True)
    return bool(alive)


def set_speed(delta):
    cur = mpv_cmd("get_property", "speed") or 1.0
    new = round(min(2.5, max(0.5, cur + delta)), 2)
    mpv_cmd("set_property", "speed", new)
    STATE.mkdir(parents=True, exist_ok=True)
    (STATE / "speed").write_text(str(new))
    notify(f"Speed {new:.1f}×")


def skip(direction):
    sess = session()
    idx, pos = current_index(sess)
    starts = sess.get("starts", [])
    i = idx - sess.get("first", 0)
    # "back" restarts the current sentence unless we're within 1.5 s of its start
    if direction < 0 and pos is not None and i < len(starts) and pos - starts[i] > 1.5:
        target = i
    else:
        target = i + direction
    if 0 <= target < len(starts):
        mpv_cmd("set_property", "time-pos", starts[target])


class start_lock:
    """Serialises starting/stopping readers so a Stop can't slip between a jump's check and its start."""
    def __enter__(self):
        RUN.mkdir(parents=True, exist_ok=True)
        self.f = open(RUN / "start.lock", "w"); fcntl.flock(self.f, fcntl.LOCK_EX); return self
    def __exit__(self, *_):
        fcntl.flock(self.f, fcntl.LOCK_UN); self.f.close()


def read_gen():
    try:
        return int(GEN.read_text())
    except (FileNotFoundError, ValueError):
        return 0


def bump_gen():
    RUN.mkdir(parents=True, exist_ok=True)
    with open(RUN / "gen.lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        g = read_gen() + 1
        GEN.write_text(str(g))
    return g


def pending():
    try:
        p = json.loads(PENDING.read_text())
        return p if p.get("gen") == read_gen() and time.time() - p.get("time", 0) < 60 else None
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def clear_pending(gen=None):
    p = pending()
    if p is None or gen is None or p.get("gen") == gen:
        PENDING.unlink(missing_ok=True)


def stop_all():
    """Stop: cancel any jump still loading, then stop the reader."""
    bump_gen(); PENDING.unlink(missing_ok=True)
    with start_lock():
        stop_existing()


def toggle_pause():
    p = pending()
    if p and not p.get("started"):                       # still loading: remember it for when audio starts
        p["paused"] = not p.get("paused"); write_json(PENDING, p); return
    if not is_playing():
        notify("Not reading anything."); return
    mpv_cmd("cycle", "pause")
    if p:                                                # loading, mpv already up: keep the player's view in step
        p["paused"] = bool(mpv_cmd("get_property", "pause")); write_json(PENDING, p)


def seek(n, cfg):
    """Go to sentence n: instant if that audio is already made, otherwise restart speech from there.
    The newest jump always wins: older ones still loading are dropped."""
    try:
        rp = json.loads(REPLAY.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        notify("Nothing to go back to."); return
    chunks = [tuple(c) for c in rp["chunks"]]
    n = max(0, min(len(chunks) - 1, n))
    prev = pending()
    gen = bump_gen()
    sess = session()
    if is_playing() and sess.get("key") == rp["key"]:
        i, starts = n - sess.get("first", 0), sess.get("starts", [])
        if 0 <= i < len(starts) and not prev:
            PENDING.unlink(missing_ok=True)
            mpv_cmd("set_property", "time-pos", starts[i]); return
        paused = prev["paused"] if prev and not prev.get("started") else bool(mpv_cmd("get_property", "pause"))
    else:
        paused = prev["paused"] if prev else False
    write_json(PENDING, {"gen": gen, "idx": n, "paused": paused, "time": time.time()})
    speak(rp["title"], chunks, rp["key"], cfg, start=n, gen=gen, sources=rp.get("sources"))


def resume(cfg):
    try:
        key = json.loads(REPLAY.read_text())["key"]
    except (FileNotFoundError, json.JSONDecodeError, KeyError):
        notify("Nothing to resume."); return
    seek(load_positions().get(pkey(key), {}).get("chunk", 0), cfg)


def status():
    sess = session()
    if not is_playing():
        notify("Not reading anything."); return
    idx, pos = current_index(sess)
    total = sess.get("total") or 1
    paused = mpv_cmd("get_property", "pause")
    speed = mpv_cmd("get_property", "speed") or 1.0
    notify(f"{'Paused' if paused else 'Reading'}: {sess.get('title') or 'text'} — {100 * idx // total}% "
           f"({idx}/{total}), {speed:.1f}×")


# ---------------------------------------------------------------- speech

def tts(cfg):
    import onnxruntime as ort
    from kokoro_onnx import Kokoro
    so = ort.SessionOptions()
    so.intra_op_num_threads = int(cfg["threads"]); so.inter_op_num_threads = 1
    s = ort.InferenceSession(str(MODEL), so, providers=["CPUExecutionProvider"])
    return Kokoro.from_session(s, str(VOICES))


def open_player(auto=False):
    """Open the floating player (single instance: a second call just raises the existing window)."""
    subprocess.Popen([str(BIN / "read-to-me-gui")] + (["--auto"] if auto else []),
                     start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def lang_for(voice):
    return "en-gb" if voice[:1] == "b" else "en-us"


def register_reader():
    """Join our own process group and list it, so Stop reaches this reader while it is still loading."""
    try:
        os.setpgrp()
    except PermissionError:                              # already a group/session leader (launched by the player)
        pass
    READERS.mkdir(parents=True, exist_ok=True); (READERS / str(os.getpgrp())).touch()


def speak(title, chunks, key, cfg, restart=False, start=None, gen=None, sources=None):
    import numpy as np
    first = start or 0
    if start is None and cfg["resume"] and not restart and key:
        saved = load_positions().get(pkey(key))
        if saved and 0 < saved.get("chunk", 0) < len(chunks) - 1:
            first = saved["chunk"]
            notify(f"Resuming at {100 * first // len(chunks)}%  (Super+Alt+R → Restart to start over)")
    if gen is None:                                      # a fresh reading cancels any jump still loading
        bump_gen(); PENDING.unlink(missing_ok=True)
    with start_lock():                                   # one reader at a time
        if gen is not None and read_gen() != gen:
            return                                       # a newer jump or a Stop came in while we waited
        stop_existing()
        register_reader()
        os.nice(5)
        PIDFILE.write_text(str(os.getpgrp()))
    paused = bool((pending() or {}).get("paused")) if gen is not None else False
    try:
        speed = float((STATE / "speed").read_text())
    except (FileNotFoundError, ValueError):
        speed = float(cfg["speed"])
    mins = sum(len(c) for c, _ in chunks[first:]) / 15 / 60 / speed     # ~15 chars/s spoken
    if start is None and not sys.stderr.isatty():
        notify(f"{title or 'Text'} — about {max(1, round(mins))} min. Super+R pause, Super+Shift+R stop.",
               title="Reading aloud")
    try:
        volume = max(0, min(100, int(float((STATE / "volume").read_text()))))
    except (FileNotFoundError, ValueError):
        volume = 100
    mpv = subprocess.Popen(["mpv", "--no-video", "--really-quiet", "--idle=no", f"--speed={speed}", f"--volume={volume}", f"--pause={'yes' if paused else 'no'}",
                            f"--input-ipc-server={SOCK}", "--force-media-title=Read to Me",
                            "--demuxer=rawaudio", "--demuxer-rawaudio-format=floatle",
                            f"--demuxer-rawaudio-rate={RATE}", "--demuxer-rawaudio-channels=1",
                            "--cache=yes", "--demuxer-seekable-cache=yes", "--demuxer-max-back-bytes=512MiB",
                            *os.environ.get("READ_TO_ME_MPV_ARGS", "").split(), "-"], stdin=subprocess.PIPE)
    if gen is not None and (p := pending()) and p.get("gen") == gen:
        if bool(p.get("paused")) != paused:              # pause pressed in the last instant: follow it
            time.sleep(0.2); mpv_cmd("set_property", "pause", bool(p.get("paused")))
        p["started"] = True; write_json(PENDING, p)
    def media_title():                                   # set over IPC, so the title isn't visible in `ps`
        for _ in range(50):
            if mpv_ok("set_property", "force-media-title", title or "Read to Me"):
                return
            time.sleep(0.1)
    threading.Thread(target=media_title, daemon=True).start()
    sess = {"title": title, "key": key, "first": first, "total": len(chunks), "starts": [], "loading": True,
            "sources": sources}
    write_json(RUN / "chunks.json", [c for c, _ in chunks])
    write_json(REPLAY, {"title": title, "key": key, "pkey": pkey(key), "chunks": chunks, "sources": sources})
    write_json(SESSION, sess)
    ARMED.unlink(missing_ok=True)
    if cfg["show_player"]:
        open_player(auto=True)
    model = tts(cfg)
    voice, lang = cfg["voice"], lang_for(cfg["voice"])
    q = queue.Queue(maxsize=3)

    def produce():
        try:
            for text, pause in chunks[first:]:
                samples, _ = model.create(text, voice=voice, speed=1.0, lang=lang)
                q.put(np.concatenate([samples, np.zeros(int(RATE * pause), dtype=np.float32)]).astype("<f4"))
        except Exception as e:
            notify(f"Speech error: {e}")
        q.put(None)

    def on_term(*_):                                     # --stop saved the position before signalling
        mpv.kill()
        cleanup_own()
        os._exit(0)
    signal.signal(signal.SIGTERM, on_term)

    threading.Thread(target=produce, daemon=True).start()
    t = 0.0
    try:
        while (buf := q.get()) is not None:
            sess["starts"].append(round(t, 3)); sess["loading"] = False
            write_json(SESSION, sess)
            if len(sess["starts"]) == 1 and gen is not None:
                clear_pending(gen)
            t += len(buf) / RATE
            mpv.stdin.write(buf.tobytes()); mpv.stdin.flush()
        mpv.stdin.close(); mpv.wait()
        p = load_positions(); p.pop(pkey(key), None); save_positions(p)
        FINISHED.touch()
    except (BrokenPipeError, KeyboardInterrupt):
        save_position(sess)
    finally:
        mpv.kill()
        cleanup_own()


# ---------------------------------------------------------------- menu (Super+Alt+R) and voice

MENU = [("󰐊", "Read highlight / page / file", "--context"), ("󰅌", "Read clipboard", "--clipboard"),
        ("󰏤", "Pause / resume", "--pause"), ("󰓛", "Stop", "--stop"), ("󰒮", "Back a sentence", "--back"),
        ("󰒭", "Forward a sentence", "--forward"), ("󰓅", "Faster", "--faster"), ("󰾆", "Slower", "--slower"),
        ("󰑐", "Restart from the beginning", "--restart"), ("󰋼", "What's playing", "--status"),
        ("󰕾", "Show player", "--player"), ("󰗊", "Voice", None)]
VOICE_MENU = [("af_heart", "Heart (US, female)"), ("af_bella", "Bella (US, female)"),
              ("am_michael", "Michael (US, male)"), ("am_fenrir", "Fenrir (US, male)"),
              ("bf_emma", "Emma (British, female)"), ("bm_george", "George (British, male)")]


MENU_WIDTH = 440                                         # wide enough for every label without "…"


def pick(prompt, options, selected=None):
    """Omarchy's own menu (omarchy-menu-select); returns the chosen label, or "" if dismissed."""
    extra = ["--", "--width", str(MENU_WIDTH)] + (["--selected", selected] if selected else [])
    try:
        r = subprocess.run(["omarchy-menu-select", prompt, *options, *extra], capture_output=True, text=True)
    except FileNotFoundError:
        raise Fail("The Read to Me menu needs Omarchy's menu (omarchy-menu-select). "
                   "Use the player window or read-to-me --help instead.")
    return r.stdout.strip() if r.returncode == 0 else ""


def menu(cfg):
    choice = pick("Read to Me", [f"{icon}\t{label}" for icon, label, _ in MENU])
    flag = next((f for _, label, f in MENU if label == choice), "")
    if choice == "Voice":
        labels = {label: v for v, label in VOICE_MENU}
        current = next((label for v, label in VOICE_MENU if v == cfg["voice"]), None)
        voice = labels.get(pick("Voice", list(labels), current))
        if voice:
            set_voice(voice)
    elif flag:
        subprocess.Popen([str(BIN / "read-to-me"), flag], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def set_voice(voice):
    """Change the voice in config.toml, keeping everything else in the file as it is."""
    if not re.fullmatch(r"[a-z]{2}_[a-z]+", voice):
        raise Fail(f"Not a voice name: {voice}")
    text = CONFIG.read_text() if CONFIG.exists() else ""
    line = f'voice = "{voice}"'
    text, n = re.subn(r"(?m)^voice\s*=.*$", line, text)
    if not n:
        text = line + "\n" + text
    target = CONFIG.resolve()                            # a symlinked config (dotfiles) stays a symlink
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.tmp"); tmp.write_text(text)
    if target.exists():
        import shutil
        shutil.copymode(target, tmp)
    os.replace(tmp, target)
    label = dict(VOICE_MENU).get(voice, voice)
    notify(f"Voice: {label}")


# ---------------------------------------------------------------- --doctor and --version

def version():
    try:
        return json.loads((BIN.parent / "manifest.json").read_text())["version"]
    except (OSError, ValueError, KeyError):
        return "unknown"


MODEL_SHA = {"kokoro-v1.0.onnx": "beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a",
             "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"}


def is_our_bind(b):
    """Lua binds show up with a number as their command, so Read to Me's keys are known by their descriptions."""
    return bool(re.search(r"\bread(ing)? to me\b|read-to-me", f"{b.get('description', '')} {b.get('arg', '')}", re.I))


def doctor(cfg):
    """A pass/fail report that is safe to paste into a bug report: no text, titles, or your user name."""
    import platform, shutil
    home = str(Path.home())
    clean = lambda t: str(t).replace(home, "~")
    results = []
    def check(name, ok, detail=""):
        results.append(ok)
        print(f"  {'PASS' if ok else 'FAIL'}  {name}{'  (' + clean(detail) + ')' if detail else ''}")

    hypr = json.loads(sh("hyprctl", "version", "-j") or "{}") if shutil.which("hyprctl") else {}
    print(f"Read to Me {version()} · Python {platform.python_version()} · Hyprland {hypr.get('tag', '?')} · "
          f"{clean(BIN.parent)}")
    missing = [c for c in ("mpv", "wl-paste", "wl-copy", "pdftotext", "pdfinfo", "notify-send", "hyprctl",
                           "omarchy-menu-select") if not shutil.which(c)]
    check("system commands", not missing, "missing: " + ", ".join(missing) if missing else "")
    m = re.search(r"(\d+)\.(\d+)", sh("wl-copy", "--version"))
    wl_ok = bool(m) and (int(m[1]), int(m[2])) >= (2, 3)
    check("wl-clipboard 2.3 or newer", wl_ok, "" if wl_ok else "older versions add restored clipboards to history")
    for name, digest in MODEL_SHA.items():
        f = HOME / "models" / name
        ok = f.exists() and hashlib.sha256(f.read_bytes()).hexdigest() == digest
        check(f"voice file {name}", ok, "" if ok else "missing or damaged: run read-to-me-setup")
    watching = "read-to-me-mark" in sh("pgrep", "-af", "wl-paste --primary --watch") or \
               "--mark-selection" in sh("pgrep", "-af", "wl-paste --primary --watch")
    check("highlight watcher running", watching, "" if watching else "enable the plugin: omarchy plugin enable "
          "io.github.emostomper.read-to-me")
    copying = "read-to-me-mark copy" in sh("pgrep", "-af", "wl-paste --watch")
    check("copy watcher running", copying, "" if copying else "restart the shell (omarchy-restart-shell) or "
          "re-enable the plugin")
    try:
        binds = json.loads(sh("hyprctl", "binds", "-j") or "[]")
    except json.JSONDecodeError:
        binds = []
    for mask, label, flag in ((64, "Super+R", "--context"), (65, "Super+Shift+R", "--stop"),
                              (72, "Super+Alt+R", "--menu")):
        on_key = [b for b in binds if b.get("key", "").upper() == "R" and b.get("modmask") == mask]
        ours = [b for b in on_key if is_our_bind(b)]
        check(f"{label} bound to Read to Me", bool(ours) and len(on_key) == len(ours),
              "not bound: run read-to-me-setup --keys" if not ours else
              "also bound to something else" if len(on_key) > len(ours) else "")
    keys = not sh("hyprctl", "eval", "if not hl.dsp.send_key_state then error('missing') end").startswith("error")
    check("Hyprland can send keys (page and file grab)", keys, "" if keys else "highlights still work")
    private = all(d.exists() and d.stat().st_mode & 0o077 == 0 for d in (RUN, STATE))
    check("private runtime and state folders", private)
    try:
        start = time.time()
        samples, _ = tts(cfg).create("Test.", voice=cfg["voice"], speed=1.0, lang=lang_for(cfg["voice"]))
        check("speech engine", len(samples) > 0, f"voice {cfg['voice']}, {time.time() - start:.1f} s")
    except Exception as e:
        check("speech engine", False, type(e).__name__)
    print("All checks passed." if all(results) else "Some checks failed; the hints above say what to do.")
    return all(results)


# ---------------------------------------------------------------- main

def tidy_runtime():
    """Leftover text from a reading more than 2 hours ago (the player's resume window) is removed."""
    try:
        if time.time() - REPLAY.stat().st_mtime > 2 * 3600 and not is_playing():
            for f in (REPLAY, RUN / "chunks.json"):
                f.unlink(missing_ok=True)
    except FileNotFoundError:
        pass
    for d in (RUN, STATE):
        for f in d.iterdir():
            if f.is_file() and f.stat().st_mode & 0o077:
                os.chmod(f, 0o600)


def main():
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("input", nargs="*")
    for flag in ("doctor", "version", "player", "selection", "clipboard", "print", "stop", "context", "toggle", "auto", "pause", "faster",
                 "slower", "back", "forward", "status", "restart", "voices", "mark-selection", "help", "resume"):
        ap.add_argument(f"--{flag}", action="store_true")
    ap.add_argument("-h", action="store_true", dest="help")
    ap.add_argument("--out")
    ap.add_argument("--text", help="read this text (a single link is read as that page; never opened as a file)")
    ap.add_argument("--seek", type=int)
    ap.add_argument("--voice")
    ap.add_argument("--set-voice")
    ap.add_argument("--menu", action="store_true")
    ap.add_argument("--speed", type=float)
    a = ap.parse_args()
    os.umask(0o077)
    private_dirs()
    tidy_runtime()
    from urllib.parse import unquote, urlparse
    a.input = [unquote(urlparse(x).path) if x.startswith("file://") else x for x in a.input]
    cfg = load_config()
    if a.voice:
        cfg["voice"] = a.voice
    if a.speed:
        cfg["speed"] = a.speed
        STATE.mkdir(parents=True, exist_ok=True); (STATE / "speed").write_text(str(a.speed))

    if a.help:
        print(__doc__); return
    if a.version:
        print(f"Read to Me {version()}"); return
    if a.doctor:
        sys.exit(0 if doctor(cfg) else 1)
    if a.menu:
        try:
            menu(cfg)
        except Fail as e:
            notify(str(e)); sys.exit(1)
        return
    if a.set_voice:
        try:
            set_voice(a.set_voice)
        except Fail as e:
            notify(str(e)); sys.exit(1)
        return
    if a.mark_selection:
        mark_selection(); return
    if a.player:
        open_player(); return
    if a.stop:
        stop_all(); write_json(STOPPED, {"time": time.time()}); return
    if a.pause:
        toggle_pause(); return
    if a.faster or a.slower:
        set_speed(0.1 if a.faster else -0.1) if is_playing() else notify("Not reading anything."); return
    if a.back or a.forward:
        skip(-1 if a.back else 1) if is_playing() else notify("Not reading anything."); return
    if a.status:
        status(); return
    if a.seek is not None:
        seek(a.seek, cfg); return
    if a.resume:
        resume(cfg); return
    if a.voices:
        print("\n".join(sorted(tts(cfg).get_voices()))); return
    if a.restart and not a.input and not (a.context or a.toggle or a.auto):
        sess = session()
        if not sess.get("key"):
            notify("Nothing to restart."); return
        p = load_positions(); p.pop(pkey(sess["key"]), None); save_positions(p)
        restart_sources = [tuple(x) for x in sess.get("sources") or []]
        if not restart_sources or any(k == "text" for k, _ in restart_sources):
            notify("Can't restart pasted text; read it again."); return
        stop_existing(save=False)

    try:
        if a.restart and not a.input and not (a.context or a.toggle or a.auto):
            sources = restart_sources
        elif a.context or a.toggle or a.auto:
            sources = context_source(cfg)
            if sources is None:
                toggle_pause(); return
            if not sources:
                return                                   # nothing to do; the user was told why
        elif a.clipboard:
            sources = clipboard_sources()[0]
        elif a.selection:
            if PRIVATE_HINT in clip_types(primary=True):
                raise Fail("The highlighted text is marked private (a password manager), so it won't be read.")
            try:
                sel = sh("wl-paste", "--primary", "--no-newline")
            except TooBig:
                raise Fail("The highlighted text is too large to read aloud.") from None
            if PRIVATE_HINT in clip_types(primary=True) or is_private_copy(sel):
                raise Fail("The highlighted text is marked private (a password manager), so it won't be read.")
            sources = [text_or_url(sel)]
        elif a.text is not None:
            sources = [text_or_url(a.text)]
        elif a.input:
            # several files/links: read each in turn; otherwise all the words are one text
            typed = [classify_arg(s) for s in a.input]
            sources = typed if all(k != "text" for k, _ in typed) else [("text", " ".join(a.input))]
        elif not sys.stdin.isatty():
            sources = [("text", sys.stdin.read())]
        else:
            print(__doc__); return
        sources = [(k, v.strip()) for k, v in sources if v and v.strip()]
        if not sources:
            raise Fail("Nothing to read. Highlight text, or copy a link or file, then press Super+R.")

        if not (a.print or a.out):
            register_reader()                            # Stop works from here on, even while loading
        def too_slow(*_):
            raise TooSlow
        signal.signal(signal.SIGALRM, too_slow); signal.alarm(LOAD_TIMEOUT)
        title, chunks, keys = None, [], []
        for kind, value in sources:
            t, blocks, key = load_source(kind, value, cfg)
            t = t[:200] if t else t                      # a hostile page can't break notifications with its title
            title = title or t
            chunks += build_chunks(t if len(sources) > 1 or t else None, blocks)
            keys.append(key)
        signal.alarm(0)
        if not chunks:
            raise Fail("No readable text found.")
        key = "|".join(keys)
    except Fail as e:
        notify(str(e)); sys.exit(1)
    except TooSlow:
        notify("This took too long to open, so Read to Me gave up."); sys.exit(1)

    if a.print:
        print("\n".join(f"{c}{'  ⏸' if p >= 0.5 else ''}" for c, p in chunks)); return
    if a.out:
        import numpy as np, soundfile as sf
        model = tts(cfg)
        audio = [np.concatenate([model.create(c, voice=cfg["voice"], lang=lang_for(cfg["voice"]))[0],
                                 np.zeros(int(RATE * p), dtype=np.float32)]) for c, p in chunks]
        sf.write(a.out, np.concatenate(audio), RATE)
        print(f"Saved {a.out}"); return
    speak(title, chunks, key, cfg, restart=a.restart, sources=[list(x) for x in sources])


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:                                # never fail silently from a hotkey
        import traceback; traceback.print_exc()
        notify(f"Something went wrong: {e}. Details: {RUN / 'last.log'}")
        sys.exit(1)
