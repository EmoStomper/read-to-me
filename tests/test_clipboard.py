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


def test_f2_file_manager_files_are_never_copied_over(ra, desk):
    """GTK file copies offer several types wl-copy can't put back together (recheck N5): no keys at all."""
    d = desk(window=BROWSER, selected=b"a paragraph")
    cut = {"x-special/gnome-copied-files": b"cut\nfile:///home/u/a.txt", "text/uri-list": b"file:///home/u/a.txt"}
    d.clip = dict(cut)
    ra.context_source(ra.load_config())
    assert d.keys == [] and d.clip == cut


def test_f2_qt_cut_files_are_not_copied_over(ra, desk):
    d = desk(window=BROWSER, selected=b"a paragraph")
    cut = {"text/uri-list": b"file:///a", "application/x-kde-cutselection": b"1"}
    d.clip = dict(cut)
    ra.context_source(ra.load_config())
    assert d.keys == [] and d.clip == cut



def test_n1_password_on_primary_selection_is_never_read(ra, desk):
    """Recheck N1: KeePassXC puts the password on the primary selection too."""
    import pytest
    d = desk(window=EDITOR)
    d.primary = b"hunter2-secret"
    real = d.sh
    def sh(*cmd, **kw):
        if cmd[:2] == ("wl-paste", "--list-types") and "--primary" in cmd:
            return "text/plain\nx-kde-passwordManagerHint"
        return real(*cmd, **kw)
    d.sh = sh
    ra.sh = sh
    ra.write_json(ra.SELFILE, {"time": ra.time.time(), "address": EDITOR["address"]})
    d.clip = {}
    with pytest.raises(ra.Fail):
        ra.context_source(ra.load_config())
    import sys
    sys.argv = ["read-to-me", "--selection", "--print"]
    with pytest.raises(SystemExit):
        ra.main()
    assert "private" in d.notes[-1]


def test_n2_restore_runs_wl_copy_once_without_capturing(ra, desk, monkeypatch):
    d = desk(window=BROWSER, selected=b"words")
    d.clip = {"text/plain;charset=utf-8": b"old"}
    calls = []
    real = ra.subprocess.run
    def run(cmd, *a, **kw):
        if cmd[0] == "wl-copy":
            calls.append((cmd, kw.get("stdout"), kw.get("stderr"), kw.get("capture_output")))
        return real(cmd, *a, **kw)
    monkeypatch.setattr(ra.subprocess, "run", run)
    ra.grab_via_clipboard(d.window, [("CTRL", "C", 0)])
    assert len(calls) == 1 and "--sensitive" in calls[0][0]
    assert calls[0][1] == ra.subprocess.DEVNULL and calls[0][2] == ra.subprocess.DEVNULL and not calls[0][3]


def test_n3_password_copied_right_after_a_restore_stays_private(ra, desk):
    d = desk(window=BROWSER, selected=b"words")
    d.clip = {"text/plain;charset=utf-8": b"old"}
    ra.grab_via_clipboard(d.window, [("CTRL", "C", 0)])
    d.clip = {"text/plain;charset=utf-8": b"hunter2", "x-kde-passwordManagerHint": b"secret"}
    assert ra.is_private(ra.clip_types())


def test_n4_clipboard_that_does_not_answer_is_never_copied_over(ra, desk):
    import pytest
    d = desk(window=BROWSER, selected=b"words")
    d.clip = {"application/x-app": b"data"}
    d.clipboard_answers = False
    with pytest.raises(ra.ClipboardUnsafe):
        ra.grab_via_clipboard(d.window, [("CTRL", "C", 0)])
    assert d.keys == []
    d.clipboard_answers = True
    d.clip = {"text/plain;charset=utf-8": b""}               # the owning app handed over nothing in time
    with pytest.raises(ra.ClipboardUnsafe):
        ra.grab_via_clipboard(d.window, [("CTRL", "C", 0)])
    assert d.keys == []


def test_n5_image_with_text_is_never_copied_over(ra, desk):
    d = desk(window=BROWSER, selected=b"words")
    mixed = {"image/png": b"PNG", "text/plain;charset=utf-8": b"caption"}
    d.clip = dict(mixed)
    import pytest
    with pytest.raises(ra.ClipboardUnsafe):
        ra.grab_via_clipboard(d.window, [("CTRL", "C", 0)])
    assert d.keys == [] and d.clip == mixed


def test_browser_copied_text_still_allows_the_page_grab(ra, desk):
    """Text copied from a web page carries html and browser source info; it comes back as plain text."""
    d = desk(window=BROWSER)
    d.clip = {"text/html": b"<b>hi</b>", "text/plain;charset=utf-8": b"hi", "chromium/x-source-url": b"https://x"}
    assert ra.context_source(ra.load_config()) == [("url", "https://example.com/story")]
    assert d.text() == b"hi"


def test_rich_text_copies_allow_the_page_grab_and_come_back_as_text(ra, desk):
    """Copies from office apps and editors carry their own formats next to the text: the words come back."""
    for extra in ({"application/vnd.oasis.opendocument.text": b"ODT"}, {"vscode-editor-data": b"{}"},
                  {"application/x-openoffice-embed-source-xml;windows_formatname=\"Star Embed Source (XML)\"": b"x"}):
        d = desk(window=BROWSER)
        d.clip = {"text/html": b"<p>banana</p>", "text/plain;charset=utf-8": b"banana test 123", **extra}
        assert ra.context_source(ra.load_config()) == [("url", "https://example.com/story")]
        assert d.text() == b"banana test 123"


def test_app_data_without_text_is_still_refused(ra, desk):
    import pytest
    d = desk(window=BROWSER, selected=b"words")
    d.clip = {"vscode-editor-data": b"{}"}
    with pytest.raises(ra.ClipboardUnsafe):
        ra.grab_via_clipboard(d.window, [("CTRL", "C", 0)])
    assert d.keys == []


def test_restored_clipboard_survives_stop(ra, monkeypatch):
    """Security review S1: Stop signals the reader's process group; wl-copy must not be in it."""
    seen = {}
    def run(cmd, **kw):
        seen.update(kw); return type("R", (), {"returncode": 0})()
    monkeypatch.setattr(ra.subprocess, "run", run)
    ra.clip_restore(("text", b"banana test 123"))
    assert seen.get("start_new_session") is True
