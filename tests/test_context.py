import pytest

BROWSER = {"address": "0x1", "class": "chromium", "tags": ["chromium-based-browser*"], "title": "News"}
FIREFOX = {"address": "0x2", "class": "firefox", "tags": ["firefox-based-browser*"], "title": "News"}
NO_KEYS = [
    {"address": "0x3", "class": "foot", "tags": ["terminal*"], "title": "zsh"},
    {"address": "0x4", "class": "code", "tags": [], "title": "VS Code"},
    {"address": "0x5", "class": "virt-manager", "tags": [], "title": "VM"},
    {"address": "0x6", "class": "brave-discord.com__channels_@me-Default", "tags": [], "title": "Discord"},
    {"address": "0x7", "class": "chromium", "tags": ["chromium-based-browser*"], "title": "ttyd - Terminal"},
    {"address": "0x8", "class": "mystery-terminal", "tags": [], "title": "htop"},
]


@pytest.mark.parametrize("win", NO_KEYS, ids=lambda w: w["class"] + ":" + w["title"])
def test_no_keys_outside_browsers_and_file_managers(ra, desk, win):
    d = desk(window=win)
    d.clip = {"text/plain;charset=utf-8": b"some copied text"}
    assert ra.context_source(ra.load_config()) == []
    assert d.keys == []
    assert "Press Super+R again" in d.notes[-1]


@pytest.mark.parametrize("win", [BROWSER, FIREFOX], ids=["chromium", "firefox"])
def test_browser_tab_page_is_read(ra, desk, win):
    d = desk(window=win)
    assert ra.context_source(ra.load_config()) == [("url", "https://example.com/story")]


def test_browser_selection_wins_over_page(ra, desk):
    d = desk(window=BROWSER, selected=b"just this paragraph")
    assert ra.context_source(ra.load_config()) == [("text", "just this paragraph")]


def test_focus_change_aborts(ra, desk):
    d = desk(window=BROWSER)
    d.focus_after_first_key = NO_KEYS[0]
    assert ra.context_source(ra.load_config()) == []
    assert len(d.keys) == 1 and "window changed" in d.notes[-1]


def test_clipboard_needs_second_press(ra, desk):
    d = desk(window=NO_KEYS[1])
    d.clip = {"text/plain;charset=utf-8": b"secret plans for the weekend"}
    cfg = ra.load_config()
    assert ra.context_source(cfg) == []
    assert "secret" not in d.notes[-1] and "5 words" in d.notes[-1]
    assert ra.context_source(cfg) == [("text", "secret plans for the weekend")]


def test_changed_clipboard_disarms(ra, desk):
    d = desk(window=NO_KEYS[1])
    d.clip = {"text/plain;charset=utf-8": b"first"}
    cfg = ra.load_config()
    ra.context_source(cfg)
    d.clip = {"text/plain;charset=utf-8": b"second"}
    assert ra.context_source(cfg) == []                    # armed again, not read


def test_expired_arm(ra, desk, monkeypatch):
    d = desk(window=NO_KEYS[1])
    d.clip = {"text/plain;charset=utf-8": b"text"}
    cfg = ra.load_config()
    ra.context_source(cfg)
    real = ra.time.time
    monkeypatch.setattr(ra.time, "time", lambda: real() + 10)
    assert ra.context_source(cfg) == []


def test_private_clipboard_refused(ra, desk):
    d = desk(window=NO_KEYS[1])
    d.clip = {"text/plain;charset=utf-8": b"hunter2", "x-kde-passwordManagerHint": b"secret"}
    with pytest.raises(ra.Fail, match="private"):
        ra.context_source(ra.load_config())


def test_already_playing_toggles_pause(ra, desk, monkeypatch):
    d = desk(window=BROWSER)
    monkeypatch.setattr(ra, "is_playing", lambda: True)
    assert ra.context_source(ra.load_config()) is None
    assert d.keys == []


def test_fresh_highlight_read_once(ra, desk):
    d = desk(window=NO_KEYS[0])
    d.primary = b"highlighted in the terminal"
    ra.write_json(ra.SELFILE, {"time": ra.time.time(), "address": "0x3"})
    cfg = ra.load_config()
    assert ra.context_source(cfg) == [("text", "highlighted in the terminal")]
    assert d.primary == b"highlighted in the terminal"     # middle-click paste still works
    with pytest.raises(ra.Fail, match="Nothing to read"):   # not read a second time
        ra.context_source(cfg)


def test_nautilus_selected_files(ra, desk, tmp_path):
    f = tmp_path / "notes.txt"; f.write_text("hello")
    d = desk(window={"address": "0x9", "class": "org.gnome.Nautilus", "tags": [], "title": "Files"})
    real = d.sh
    def sh(*cmd, **kw):
        out = real(*cmd, **kw)
        if d.keys and d.keys[-1] == ("CTRL", "C") and not d.clip:
            d.clip = {"text/uri-list": f"file://{f}".encode()}
        return out
    d.sh = sh
    import read_to_me
    read_to_me.sh = sh
    assert ra.context_source(ra.load_config()) == [("file", str(f))]


def test_one_stray_letter_is_not_a_highlight(ra, desk):
    """A click that highlights one letter reads the page, not the letter."""
    d = desk(window=BROWSER); d.primary = b"e"
    ra.write_json(ra.SELFILE, {"time": ra.time.time(), "address": "0x1"})
    assert ra.context_source(ra.load_config()) == [("url", "https://example.com/story")]
    d.primary = b"it"
    ra.write_json(ra.SELFILE, {"time": ra.time.time() + 1, "address": "0x1"})
    assert ra.context_source(ra.load_config()) == [("text", "it")]
