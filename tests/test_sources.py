import pytest


def test_text_naming_a_file_stays_text(ra, tmp_path):
    secret = tmp_path / "config"; secret.write_text("Host secret-server")
    assert ra.text_or_url(str(secret)) == ("text", str(secret))
    title, blocks, _ = ra.load_source("text", str(secret), ra.load_config())
    assert "secret-server" not in " ".join(t for _, t in blocks)


def test_single_link_is_a_page(ra):
    assert ra.text_or_url("  https://example.com/a  ") == ("url", "https://example.com/a")
    assert ra.text_or_url("see https://example.com/a") [0] == "text"
    assert ra.text_or_url("file:///etc/passwd")[0] == "text"


def test_command_line_paths_are_files(ra, tmp_path):
    f = tmp_path / "a.md"; f.write_text("# Hi\n\nThere.")
    assert ra.classify_arg(str(f)) == ("file", str(f))
    title, blocks, key = ra.load_source("file", str(f), ra.load_config())
    assert ("heading", "Hi") in blocks and key == str(f.resolve())


def test_huge_text_file_refused(ra, tmp_path, monkeypatch):
    f = tmp_path / "big.txt"; f.write_text("x")
    monkeypatch.setattr(ra, "MAX_TEXT_FILE", 0)
    with pytest.raises(ra.Fail, match="too large"):
        ra.load_source("file", str(f), ra.load_config())


def test_zip_bomb_refused(ra, tmp_path, monkeypatch):
    import zipfile
    f = tmp_path / "bomb.docx"
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "0" * 2_000_000)
    monkeypatch.setattr(ra, "MAX_ZIP_UNPACKED", 1_000_000)
    with pytest.raises(ra.Fail, match="too large"):
        ra.check_zip(f)


def test_not_a_zip(ra, tmp_path):
    f = tmp_path / "fake.epub"; f.write_text("nope")
    with pytest.raises(ra.Fail, match="damaged"):
        ra.check_zip(f)


def test_set_voice_keeps_the_rest_of_the_config(ra):
    ra.CONFIG.parent.mkdir(parents=True, exist_ok=True)
    ra.CONFIG.write_text('# mine\nvoice = "af_heart"   \nspeed = 1.2\n')
    ra.set_voice("bf_emma")
    assert ra.CONFIG.read_text() == '# mine\nvoice = "bf_emma"\nspeed = 1.2\n'
    with pytest.raises(ra.Fail):
        ra.set_voice('x"; rm -rf ~')


def test_in_text_related_links_are_skipped(ra):
    for t in ("RELATED: Michael Caine Talks ‘My Generation’", "Read More: Another story", "ALSO READ | Something"):
        assert ra.PROMO.match(t)
    for t in ("Related to this, the studio said no.", "Watch the trailer below.", "He said: watch out."):
        assert not ra.PROMO.match(t)


def test_promo_ambiguous_labels_only_in_capitals(ra):
    assert ra.PROMO.match("WATCH: The trailer") and ra.PROMO.match("Related Stories: More")
    for t in ("Listen: this is the part that matters.", "Watch: he said nothing.", "Recommended: two cups of flour."):
        assert not ra.PROMO.match(t)


def test_doctor_knows_our_keys(ra):
    for d in ("Read to me (highlight / page / file)", "Stop reading to me", "Read to Me menu"):
        assert ra.is_our_bind({"description": d, "arg": "1"})
    for d in ("Read aloud (selection / page / file)", "Stop reading aloud", "Read Aloud menu", "Reader mode"):
        assert not ra.is_our_bind({"description": d, "arg": "1"})


# ---------------------------------------------------------------- final security review S2-S6

def _zip(path, files):
    import zipfile
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return path


def test_docx_with_a_huge_body_is_refused_before_parsing(ra, tmp_path, monkeypatch):
    monkeypatch.setattr(ra, "DOC_PART_MAX", 1000)
    p = _zip(tmp_path / "big.docx", {"[Content_Types].xml": "<x/>", "word/document.xml": "<w>" + "a" * 5000 + "</w>"})
    import pytest
    with pytest.raises(ra.Fail, match="too large"):
        ra.from_docx(p, ra.load_config())


def test_epub_chapter_listed_many_times_is_read_once(ra, tmp_path):
    import pytest
    pytest.importorskip("bs4")                            # run with: --with beautifulsoup4
    spine = "".join('<itemref idref="c"/>' for _ in range(50))
    opf = ('<package xmlns="http://www.idpf.org/2007/opf"><metadata><title xmlns="http://purl.org/dc/elements/1.1/">B</title>'
           '</metadata><manifest><item id="c" href="c.xhtml" media-type="application/xhtml+xml"/></manifest>'
           f'<spine>{spine}</spine></package>')
    p = _zip(tmp_path / "b.epub", {
        "META-INF/container.xml": '<container><rootfiles><rootfile full-path="o.opf"/></rootfiles></container>',
        "o.opf": opf, "c.xhtml": "<html><body><p>Only once.</p></body></html>"})
    title, blocks = ra.from_epub(p, ra.load_config())
    assert blocks == [("para", "Only once.")]


def test_big_html_file_refused(ra, tmp_path, monkeypatch):
    monkeypatch.setattr(ra, "MAX_FETCH", 100)
    p = tmp_path / "x.html"; p.write_text("<p>" + "a" * 500 + "</p>")
    import pytest
    with pytest.raises(ra.Fail, match="too large"):
        ra.from_html_file(p, ra.load_config())


def test_only_text_companion_openoffice_formats_count_as_rich_text(ra):
    assert ra.RICH_TEXT.match('application/x-openoffice-embed-source-xml;windows_formatname="Star Embed Source (XML)"')
    assert not ra.RICH_TEXT.match('application/x-openoffice-drawing;windows_formatname="Drawing Format"')
    assert not ra.RICH_TEXT.match("application/x-openoffice-gdimetafile;windows_formatname=\"GDIMetaFile\"")


def test_web_terminals_get_no_keys(ra):
    for t in ("AWS CloudShell - Chromium", "GitHub Codespaces", "Untitled.ipynb - Colab", "Portainer"):
        assert ra.WEB_CONSOLES.search(t)
    assert not ra.WEB_CONSOLES.search("Windows Terminal - Wikipedia")


def test_image_file_refused_not_read_as_text(ra, tmp_path):
    png = tmp_path / "screenshot-2026-12-02_19-22-26-foot.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + bytes(range(256)) * 40)
    with pytest.raises(ra.Fail, match="isn't text"):
        ra.load_source("file", str(png), ra.load_config())


def test_binary_file_without_extension_refused(ra, tmp_path):
    blob = tmp_path / "data"
    blob.write_bytes(b"ELF\x00\x01\x02" * 100)
    with pytest.raises(ra.Fail, match="isn't text"):
        ra.load_source("file", str(blob), ra.load_config())


def test_unknown_extension_text_file_still_read(ra, tmp_path):
    f = tmp_path / "notes.log"
    f.write_text("Plain words in a log file.")
    title, blocks, _ = ra.load_source("file", str(f), ra.load_config())
    assert "Plain words" in str(blocks)
