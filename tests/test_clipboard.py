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
    def boom(*cmd):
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
