SHOT = {"image/png": b"\x89PNG fake screenshot"}


def test_nothing_selected_leaves_screenshot_untouched(ra, desk):
    d = desk(window={"address": "0x1", "class": "chromium", "tags": ["chromium-based-browser*"], "title": "x"},
             url=b"")
    d.clip = dict(SHOT)
    assert ra.grab_via_clipboard(d.window, [("CTRL", "C", 0)]) == ""
    assert d.clip == SHOT                                   # never cleared, never rewritten


def test_copy_reads_selection_and_restores_previous_text_as_sensitive(ra, desk):
    d = desk(selected=b"the highlighted words")
    d.clip = {"text/plain;charset=utf-8": b"what I copied earlier"}
    assert ra.grab_via_clipboard(d.window, [("CTRL", "C", 0)]) == "the highlighted words"
    assert d.text() == b"what I copied earlier"
    assert "x-kde-passwordManagerHint" in d.clip           # history managers skip our restore


def test_copy_restores_a_screenshot(ra, desk):
    d = desk(selected=b"words")
    d.clip = dict(SHOT)
    assert ra.grab_via_clipboard(d.window, [("CTRL", "C", 0)]) == "words"
    assert d.clip["image/png"] == SHOT["image/png"]


def test_restore_happens_even_when_reading_fails(ra, desk, monkeypatch):
    d = desk(selected=b"words")
    d.clip = {"text/plain;charset=utf-8": b"old"}
    real = d.sh_bytes
    def boom(*cmd, timeout=None):
        if d.copies and "text" in cmd and d.text() == b"words":
            raise RuntimeError("reader died")
        return real(*cmd)
    monkeypatch.setattr(ra, "sh_bytes", boom)
    try:
        ra.grab_via_clipboard(d.window, [("CTRL", "C", 0)])
    except RuntimeError:
        pass
    monkeypatch.setattr(ra, "sh_bytes", real)
    assert d.text() == b"old"


def test_our_own_restore_is_not_treated_as_a_password(ra, desk):
    d = desk(selected=b"words")
    d.clip = {"text/plain;charset=utf-8": b"old"}
    ra.grab_via_clipboard(d.window, [("CTRL", "C", 0)])
    assert not ra.is_private(ra.clip_types())


def test_password_manager_clipboard_is_private(ra, desk):
    d = desk()
    d.clip = {"text/plain;charset=utf-8": b"hunter2", "x-kde-passwordManagerHint": b"secret"}
    assert ra.is_private(ra.clip_types())


BROWSER = {"address": "0x1", "class": "chromium", "tags": ["chromium-based-browser*"], "title": "News"}
EDITOR = {"address": "0x4", "class": "code", "tags": [], "title": "VS Code"}


def test_f1_password_never_copied_over_or_read(ra, desk):
    """Review F1: a browser press used to restore the password unmarked, and a later double press spoke it."""
    import pytest
    d = desk(window=BROWSER)
    pw = {"text/plain;charset=utf-8": b"hunter2-secret", "x-kde-passwordManagerHint": b"secret"}
    d.clip = dict(pw)
    cfg = ra.load_config()
    with pytest.raises(ra.Fail, match="password"):
        ra.context_source(cfg)
    assert d.keys == [] and d.clip == pw                  # no keys, clipboard untouched
    d.window = EDITOR
    for _ in range(2):
        with pytest.raises(ra.Fail, match="private|password"):
            ra.context_source(cfg)
    assert not any("hunter2" in f.read_text(errors="ignore") for f in ra.RUN.iterdir() if f.is_file())


def test_f2_app_data_on_clipboard_is_never_copied_over(ra, desk):
    """Review F2: a Krita layer / Godot nodes on the clipboard was replaced by the page address."""
    d = desk(window=BROWSER)
    layer = {"application/x-krita-layer": b"\x00layer"}
    d.clip = dict(layer)
    import pytest
    with pytest.raises(ra.Fail, match="couldn't put back exactly"):
        ra.context_source(ra.load_config())
    assert d.keys == [] and d.clip == layer


def test_f2_cut_files_keep_their_cut(ra, desk):
    d = desk(window=BROWSER, selected=b"a paragraph")
    cut = {"x-special/gnome-copied-files": b"cut\nfile:///home/u/a.txt", "text/uri-list": b"file:///home/u/a.txt"}
    d.clip = dict(cut)
    assert ra.context_source(ra.load_config()) == [("text", "a paragraph")]
    assert d.clip.get("x-special/gnome-copied-files") == b"cut\nfile:///home/u/a.txt"


def test_f2_qt_cut_files_are_not_copied_over(ra, desk):
    d = desk(window=BROWSER, selected=b"a paragraph")
    cut = {"text/uri-list": b"file:///a", "application/x-kde-cutselection": b"1"}
    d.clip = dict(cut)
    ra.context_source(ra.load_config())
    assert d.keys == [] and d.clip == cut
