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
