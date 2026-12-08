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
    real, failed = d.sh_bytes, []
    def boom(*cmd, **kw):
        if d.copies and "text" in cmd and d.text() == b"words" and not failed:
            failed.append(1)                             # dies once; the copy can still be tied to us after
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


# ---- GHSA-3r5r-r6rq-5v97: a clipboard change is read or replaced only when it can be tied to our copy

PASSWORD = {"text/plain;charset=utf-8": b"hunter2", "x-kde-passwordManagerHint": b"secret"}


def copy_instead(d, clip):
    """At the moment our Ctrl+C lands, another app puts `clip` on the clipboard instead."""
    real = d.sh
    def sh(*cmd, **kw):
        out = real(*cmd, **kw)
        if cmd[0] == "hyprctl" and cmd[1] == "eval" and ('key = "C"' in cmd[2]):
            d.clip = dict(clip)
        return out
    d.sh = sh
    return sh


def test_password_manager_copy_at_the_same_moment_is_neither_read_nor_replaced(ra, desk, monkeypatch):
    d = desk(window=BROWSER, selected=b"words")
    d.clip = {"text/plain;charset=utf-8": b"old"}
    monkeypatch.setattr(ra, "sh", copy_instead(d, PASSWORD))
    assert ra.grab_via_clipboard(d.window, [("CTRL", "C", 0)]) == ""
    assert d.clip == PASSWORD


def test_copy_after_focus_moved_is_left_alone(ra, desk):
    d = desk(window=BROWSER, selected=b"words")
    d.clip = {"text/plain;charset=utf-8": b"old"}
    d.focus_after_first_key = EDITOR
    assert ra.grab_via_clipboard(BROWSER, [("CTRL", "C", 0)]) == ""
    assert d.text() == b"words"                             # can't tell whose copy it is: not overwritten


def test_clipboard_that_changes_again_while_reading_is_left_alone(ra, desk, monkeypatch):
    d = desk(window=BROWSER, selected=b"words")
    d.clip = {"text/plain;charset=utf-8": b"old"}
    real, reads = d.sh_bytes, []
    def sh_bytes(*cmd, **kw):
        out = real(*cmd)
        if out == b"words":
            reads.append(1)
            if len(reads) == 3:                             # landed, held still, then read: now someone copies
                d.clip = {"text/plain;charset=utf-8": b"newer copy"}
        return out
    monkeypatch.setattr(ra, "sh_bytes", sh_bytes)
    assert ra.grab_via_clipboard(d.window, [("CTRL", "C", 0)]) == ""
    assert d.text() == b"newer copy"


def test_clipboard_replaced_before_restore_is_not_overwritten(ra, desk, monkeypatch):
    d = desk(window=BROWSER, selected=b"words")
    d.clip = {"text/plain;charset=utf-8": b"old"}
    real = ra.read_copy
    def read_copy(*a):
        out = real(*a)
        d.clip = {"text/plain;charset=utf-8": b"copied just now"}
        return out
    monkeypatch.setattr(ra, "read_copy", read_copy)
    ra.grab_via_clipboard(d.window, [("CTRL", "C", 0)])
    assert d.text() == b"copied just now"


# ---- GHSA-grvj-rg7w-r4fv: clipboard reads have a hard byte limit

def test_run_capped_stops_at_the_cap(ra):
    import pytest
    assert ra.run_capped(["head", "-c", "1000", "/dev/zero"], cap=1000)[1] == b"\0" * 1000
    with pytest.raises(ra.TooBig):
        ra.run_capped(["head", "-c", "1001", "/dev/zero"], cap=1000)
    with pytest.raises(ra.TooBig):
        ra.run_capped(["cat", "/dev/zero"], cap=1 << 20)       # endless output is stopped, not buffered
    assert ra.run_capped(["sleep", "5"], timeout=0.3) is None


def test_huge_clipboard_is_never_copied_over_or_read(ra, desk, monkeypatch):
    import pytest
    d = desk(window=BROWSER, selected=b"words")
    d.clip = {"text/plain;charset=utf-8": b"x"}
    def too_big(*cmd, **kw):
        raise ra.TooBig
    monkeypatch.setattr(ra, "sh_bytes", too_big)
    with pytest.raises(ra.ClipboardUnsafe):
        ra.grab_via_clipboard(d.window, [("CTRL", "C", 0)])
    assert d.keys == [] and d.text() == b"x"
    monkeypatch.setattr(ra, "sh", too_big)
    with pytest.raises(ra.Fail, match="too large"):
        ra.clipboard_sources()


def test_huge_copy_is_not_read_and_clipboard_left_alone(ra, desk, monkeypatch):
    d = desk(window=BROWSER, selected=b"words")
    d.clip = {"text/plain;charset=utf-8": b"old"}
    real = d.sh_bytes
    def sh_bytes(*cmd, **kw):
        if d.copies and d.text() == b"words":
            raise ra.TooBig
        return real(*cmd)
    monkeypatch.setattr(ra, "sh_bytes", sh_bytes)
    assert ra.grab_via_clipboard(d.window, [("CTRL", "C", 0)]) == ""
    assert d.text() == b"words"


# ---- review of 1.0.2

def test_address_bar_grab_ignores_a_copy_that_is_not_a_link(ra, desk, monkeypatch):
    d = desk(window=BROWSER, selected=b"")
    d.clip = {"text/plain;charset=utf-8": b"old"}
    monkeypatch.setattr(ra, "sh", copy_instead(d, {"text/plain;charset=utf-8": b"s3cret token"}))
    got = ra.grab_via_clipboard(BROWSER, [("CTRL", "L", 0), ("CTRL", "C", 0)], expect=lambda t: bool(ra.URL.match(t)),
                                own=ra.ADDRESS.fullmatch)
    assert got == "" and d.text() == b"s3cret token"


def test_file_manager_copy_of_plain_text_is_not_read_but_clipboard_comes_back(ra, desk, monkeypatch):
    """Ctrl+C in a rename field copies text, not files: nothing to read, and the earlier clipboard goes back."""
    fm = {"address": "0x7", "class": "org.gnome.Nautilus", "tags": [], "title": "Files"}
    d = desk(window=fm, selected=b"not files")
    d.clip = {"text/plain;charset=utf-8": b"old"}
    assert ra.grab_via_clipboard(fm, [("CTRL", "C", 0)], mime="text/uri-list") == ""
    assert d.text() == b"old"


def test_no_restore_when_no_key_was_sent(ra, desk, monkeypatch):
    d = desk(window=BROWSER, selected=b"words")
    d.clip = {"text/plain;charset=utf-8": b"old"}
    def unsupported(mods, key, win):
        d.clip = {"text/plain;charset=utf-8": b"another app"}
        raise ra.KeysUnsupported
    monkeypatch.setattr(ra, "send_shortcut", unsupported)
    import pytest
    with pytest.raises(ra.KeysUnsupported):
        ra.grab_via_clipboard(d.window, [("CTRL", "C", 0)])
    assert d.text() == b"another app"


def test_copy_whose_owner_does_not_answer_is_left_alone(ra, desk, monkeypatch):
    d = desk(window=BROWSER, selected=b"words")
    d.clip = {"text/plain;charset=utf-8": b"old"}
    real = d.sh_bytes
    def hung(*cmd, strict=False, **kw):
        if d.copies:
            if strict:
                raise ra.NoAnswer
            return b""
        return real(*cmd)
    monkeypatch.setattr(ra, "sh_bytes", hung)
    assert ra.grab_via_clipboard(d.window, [("CTRL", "C", 0)]) == ""
    assert d.text() == b"words"


def test_a_press_that_copied_marks_the_copy_as_seen(ra, desk):
    d = desk(window=BROWSER, selected=b"words")
    d.clip = {"text/plain;charset=utf-8": b"old"}
    d.focus_after_first_key = EDITOR
    ra.grab_via_clipboard(BROWSER, [("CTRL", "C", 0)])
    assert ra.consumed_time() > ra.time.time()


# ---- re-review of 1.0.2

def test_own_copy_of_a_non_web_address_still_puts_the_clipboard_back(ra, desk):
    for addr in (b"file:///home/u/book.html", b"about:blank", b"chrome://settings"):
        d = desk(window=BROWSER, selected=b"", url=addr)
        d.clip = {"text/plain;charset=utf-8": b"what I copied earlier"}
        ra.ARMED.unlink(missing_ok=True); ra.CONSUMED.write_text(str(ra.time.time()))
        assert ra.context_source(ra.load_config()) == []          # nothing to read; offers the clipboard
        assert d.text() == b"what I copied earlier", addr
        assert "4 words" in d.notes[-1]


def test_reader_error_after_landing_never_restores_unchecked(ra, desk, monkeypatch):
    import pytest
    d = desk(window=BROWSER, selected=b"words")
    d.clip = {"text/plain;charset=utf-8": b"old"}
    def broken(*a, **k):
        raise OSError("reader died")
    monkeypatch.setattr(ra, "read_copy", broken)
    with pytest.raises(OSError):
        ra.grab_via_clipboard(d.window, [("CTRL", "C", 0)])
    assert d.text() == b"words"                                  # unchecked: left alone, not overwritten


def test_crlf_secret_on_primary_still_counts_as_private(ra, desk):
    d = desk(window=EDITOR)
    d.clip = {"text/plain;charset=utf-8": b"line1\r\nline2", "x-kde-passwordManagerHint": b"secret"}
    assert ra.is_private_copy("line1\nline2")


def test_clipboard_that_changes_while_read_is_not_read(ra, desk, monkeypatch):
    import pytest
    d = desk()
    d.clip = {"text/plain;charset=utf-8": b"first words"}
    real = d.sh
    def sh(*cmd, **kw):
        out = real(*cmd, **kw)
        if cmd[0] == "wl-paste" and "--list-types" not in cmd:
            d.clip = dict(PASSWORD)                              # a password manager copies mid-read
        return out
    monkeypatch.setattr(ra, "sh", sh)
    with pytest.raises(ra.Fail, match="changed"):
        ra.clipboard_sources()



# ---- /code-review of 1.0.2

def test_address_bar_own_copy_is_only_a_real_browser_address(ra):
    for mine in ("file:///x", "about:blank", "chrome://settings", "view-source:https://a", "moz-extension://id/p"):
        assert ra.ADDRESS.fullmatch(mine), mine
    for theirs in ("api_key:XYZ", "localhost:3000", "Re:foo", "user:pass", "token:abc123"):
        assert not ra.ADDRESS.fullmatch(theirs), theirs


def test_address_bar_grab_leaves_a_token_another_app_copied(ra, desk, monkeypatch):
    d = desk(window=BROWSER, selected=b"")
    d.clip = {"text/plain;charset=utf-8": b"old"}
    monkeypatch.setattr(ra, "sh", copy_instead(d, {"text/plain;charset=utf-8": b"api_key:XYZ"}))
    ra.grab_via_clipboard(BROWSER, [("CTRL", "L", 0), ("CTRL", "C", 0)],
                          expect=lambda t: bool(ra.URL.match(t)), own=ra.ADDRESS.fullmatch)
    assert d.text() == b"api_key:XYZ"


def test_clipboard_swapped_for_same_type_text_while_read_is_not_read(ra, desk, monkeypatch):
    import pytest
    d = desk()
    d.clip = {"text/plain;charset=utf-8": b"first words"}
    real = d.sh
    def sh(*cmd, **kw):
        out = real(*cmd, **kw)
        if cmd[0] == "wl-paste" and "--list-types" not in cmd:
            d.clip = {"text/plain;charset=utf-8": b"another app's words"}
        return out
    monkeypatch.setattr(ra, "sh", sh)
    with pytest.raises(ra.Fail, match="changed"):
        ra.clipboard_sources()


def test_unanswered_private_clipboard_keeps_the_highlight_private(ra, desk, monkeypatch):
    d = desk(window=EDITOR)
    d.clip = dict(PASSWORD)
    def hung(*cmd, strict=False, **kw):
        if strict:
            raise ra.NoAnswer
        return b""
    monkeypatch.setattr(ra, "sh_bytes", hung)
    assert ra.is_private_copy("hunter2")


def test_image_replaced_by_our_image_copy_comes_back(ra, desk, monkeypatch):
    d = desk(window=BROWSER)
    d.clip = dict(SHOT)
    real = d.sh
    def sh(*cmd, **kw):
        out = real(*cmd, **kw)
        if cmd[0] == "hyprctl" and cmd[1] == "eval" and 'key = "C"' in cmd[2]:
            d.clip = {"image/png": b"\x89PNG another picture"}      # the page's selected image
        return out
    monkeypatch.setattr(ra, "sh", sh)
    assert ra.grab_via_clipboard(BROWSER, [("CTRL", "C", 0)]) == ""
    assert d.clip["image/png"] == SHOT["image/png"]
