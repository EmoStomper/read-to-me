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


def mark_copy(ra, win, age=1.0):
    """What the clipboard watcher (bin/read-to-me-mark copy) writes when something is copied."""
    ra.write_json(ra.COPYFILE, {"time": ra.time.time() - age, "address": win["address"]})


@pytest.mark.parametrize("win", NO_KEYS[:2], ids=["terminal", "editor"])
def test_fresh_copy_in_this_window_reads_on_first_press(ra, desk, win):
    # Terminal apps that own the mouse (Claude Code, Herdr, tmux) copy a highlight to the clipboard,
    # never to the primary selection: that copy counts as the highlight.
    d = desk(window=win)
    d.clip = {"text/plain;charset=utf-8": b"text the app copied"}
    mark_copy(ra, win)
    cfg = ra.load_config()
    assert ra.context_source(cfg) == [("text", "text the app copied")]
    assert d.keys == []
    # once read, the same copy needs the usual second press again
    assert ra.context_source(cfg) == []
    assert "Press Super+R again" in d.notes[-1]


def test_copy_in_another_window_still_needs_second_press(ra, desk):
    d = desk(window=NO_KEYS[0])
    d.clip = {"text/plain;charset=utf-8": b"copied elsewhere"}
    mark_copy(ra, NO_KEYS[1])
    assert ra.context_source(ra.load_config()) == []
    assert "Press Super+R again" in d.notes[-1]


def test_old_copy_still_needs_second_press(ra, desk):
    d = desk(window=NO_KEYS[0])
    d.clip = {"text/plain;charset=utf-8": b"copied long ago"}
    mark_copy(ra, NO_KEYS[0], age=3600)
    assert ra.context_source(ra.load_config()) == []


def test_fresh_copy_of_image_falls_through(ra, desk):
    d = desk(window=NO_KEYS[0])
    d.clip = {"image/png": b"\x89PNG..."}
    mark_copy(ra, NO_KEYS[0])
    with pytest.raises(ra.Fail, match="nothing that can be read"):   # a screenshot is never "read"
        ra.context_source(ra.load_config())
    assert d.keys == []


def test_private_copy_is_never_fresh(ra, desk):
    d = desk(window=NO_KEYS[0])
    d.clip = {"text/plain;charset=utf-8": b"hunter2", "x-kde-passwordManagerHint": b"secret"}
    mark_copy(ra, NO_KEYS[0])
    with pytest.raises(ra.Fail):
        ra.context_source(ra.load_config())


def test_newer_highlight_beats_older_copy(ra, desk):
    d = desk(window=NO_KEYS[0])
    d.clip = {"text/plain;charset=utf-8": b"older copy"}
    mark_copy(ra, NO_KEYS[0], age=30)
    d.primary = b"newer highlight"
    ra.write_json(ra.SELFILE, {"time": ra.time.time() - 1, "address": NO_KEYS[0]["address"]})
    assert ra.context_source(ra.load_config()) == [("text", "newer highlight")]


def test_newer_copy_beats_older_highlight(ra, desk):
    d = desk(window=NO_KEYS[0])
    d.primary = b"older highlight"
    ra.write_json(ra.SELFILE, {"time": ra.time.time() - 30, "address": NO_KEYS[0]["address"]})
    d.clip = {"text/plain;charset=utf-8": b"newer copy"}
    mark_copy(ra, NO_KEYS[0], age=1)
    assert ra.context_source(ra.load_config()) == [("text", "newer copy")]


def test_own_browser_copy_is_not_read_twice(ra, desk):
    # Read to Me's Ctrl+C in a browser lands on the clipboard; the watcher notes it like any copy.
    d = desk(window=BROWSER, selected=b"just this paragraph")
    cfg = ra.load_config()
    assert ra.context_source(cfg) == [("text", "just this paragraph")]
    mark_copy(ra, BROWSER, age=0)
    d.selected = b""
    assert ra.context_source(cfg) != [("text", "just this paragraph")]
