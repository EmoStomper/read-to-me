import importlib, json, sys
from pathlib import Path
import pytest

SRC = Path(__file__).resolve().parent.parent / "src"


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    for var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR", "READ_TO_ME_HOME"):
        monkeypatch.delenv(var, raising=False)                # a fake HOME alone isolates nothing (review N1)
    monkeypatch.syspath_prepend(str(SRC))
    sys.modules.pop("read_to_me_setup", None)
    mod = importlib.import_module("read_to_me_setup")
    assert str(mod.CONFIG_DIR).startswith(str(tmp_path)) and str(mod.APP).startswith(str(tmp_path))
    assert all(str(x).startswith(str(tmp_path)) for x in (mod.OLD_APP, mod.OLD_CFG, mod.OLD_STATE))
    (tmp_path / ".config/hypr").mkdir(parents=True)
    (tmp_path / ".config/omarchy/extensions").mkdir(parents=True)
    return mod


OLD_BINDINGS = """o.bind("SUPER + RETURN", "Terminal", "foot")


-- my own notes, with two blank lines above that must survive

-- Read Aloud (~/.local/bin/read-aloud): offline text-to-speech, CPU only.
-- Super+R: highlighted text > Brave article > selected file in Nautilus > clipboard; press again to pause/resume.
local read_aloud = os.getenv("HOME") .. "/.local/bin/read-aloud"
o.bind("SUPER + R", "Read aloud (selection / page / file)", read_aloud .. " --context")
o.bind("SUPER + SHIFT + R", "Stop reading aloud", read_aloud .. " --stop")
o.bind("SUPER + ALT + R", "Read Aloud menu", { menu = "readaloud" })

dofile("/x/drover.lua")
"""

OLD_MENU = """{
  // "about": {"label": "About"},
  "mine": {"label": "Mine"},

  // Read Aloud (read-aloud): Super+Alt+R
  "readaloud": {"icon": "x", "label": "Read Aloud"},
  "readaloud.stop": {"icon": "x", "label": "Stop", "action": "read-aloud --stop"}
}
"""


def test_migration_removes_only_our_lines(setup):
    b = setup.HYPR / "bindings.lua"; b.write_text(OLD_BINDINGS)
    m = setup.MENU_EXT; m.write_text(OLD_MENU)
    setup.YES = True
    setup.run = lambda *a, **k: type("R", (), {"stdout": ""})()
    setup.time.sleep = lambda s: None
    setup.migrate()
    assert b.read_text() == ('o.bind("SUPER + RETURN", "Terminal", "foot")\n\n\n'
                             "-- my own notes, with two blank lines above that must survive\n\n"
                             'dofile("/x/drover.lua")\n')
    text = m.read_text()
    assert "readaloud" not in text and '// "about": {"label": "About"},' in text
    assert setup.jsonc_ok(text) and '"mine": {"label": "Mine"}\n' in text
    assert list(setup.HYPR.glob("bindings.lua.bak.read-to-me-*"))


OUR_BINDS = json.dumps([{"modmask": m, "key": "R", "arg": "1", "description": d} for m, d in
                        ((64, "Read to me (highlight / page / file)"), (65, "Stop reading to me"), (72, "Read to Me menu"))])


def fake_hypr(setup, monkeypatch, errors=("", ""), binds_after=OUR_BINDS):
    """hyprctl stub: binds are empty until the keys line is in bindings.lua, then show binds_after."""
    errs = iter(errors)
    def run(*a, **k):
        if "binds" in a:
            out = binds_after if setup.MARK in setup.BINDINGS.read_text() else "[]"
        elif "configerrors" in a:
            out = next(errs, "")
        else:
            out = ""
        return type("R", (), {"stdout": out, "returncode": 0})()
    monkeypatch.setattr(setup, "run", run)
    monkeypatch.setattr(setup.time, "sleep", lambda s: None)


def test_keys_line_added_once_and_removed_cleanly(setup, monkeypatch):
    b = setup.BINDINGS; b.write_text('o.bind("SUPER + RETURN", "Terminal", "foot")\n')
    setup.YES = True
    fake_hypr(setup, monkeypatch)
    setup.add_keys(); setup.add_keys()
    assert b.read_text().count(setup.MARK) == 1
    assert "hypr/read-to-me.lua" in b.read_text()
    setup.remove_keys()
    assert b.read_text() == 'o.bind("SUPER + RETURN", "Terminal", "foot")\n'


def test_keys_rolled_back_on_hyprland_error(setup, monkeypatch):
    b = setup.BINDINGS; original = 'o.bind("SUPER + RETURN", "Terminal", "foot")\n'; b.write_text(original)
    setup.YES = True
    fake_hypr(setup, monkeypatch, errors=("", "bindings.lua:3: attempt to call nil"))
    setup.add_keys()
    assert b.read_text() == original


def test_keys_rolled_back_when_they_dont_appear(setup, monkeypatch):
    """Review F7: pcall hides errors inside the keys file, so check the binds really exist."""
    b = setup.BINDINGS; original = 'o.bind("SUPER + RETURN", "Terminal", "foot")\n'; b.write_text(original)
    setup.YES = True
    fake_hypr(setup, monkeypatch, binds_after="[]")
    setup.add_keys()
    assert b.read_text() == original


def test_keys_not_added_when_binds_unreadable(setup, monkeypatch):
    b = setup.BINDINGS; b.write_text("")
    monkeypatch.setattr(setup, "run", lambda *a, **k: type("R", (), {"stdout": "not json"})())
    setup.YES = True
    setup.add_keys()
    assert setup.MARK not in b.read_text()


def test_keys_refused_when_super_r_is_taken(setup, monkeypatch):
    b = setup.BINDINGS; b.write_text("")
    binds = json.dumps([{"modmask": 64, "key": "R", "arg": "17", "description": "Run launcher"}])
    monkeypatch.setattr(setup, "run", lambda *a, **k: type("R", (), {"stdout": binds if "binds" in a else ""})())
    setup.YES = True
    setup.add_keys()
    assert setup.MARK not in b.read_text()


def test_yes_never_answers_a_default_no(setup):
    setup.YES = True
    assert setup.ask("Delete your settings?", default=False) is False


def test_old_read_aloud_keys_are_not_conflicts(setup, monkeypatch):
    binds = json.dumps([{"modmask": 64, "key": "R", "arg": "248", "description": "Read aloud (selection / page / file)"},
                        {"modmask": 65, "key": "R", "arg": "252", "description": "Stop reading aloud"}])
    monkeypatch.setattr(setup, "run", lambda *a, **k: type("R", (), {"stdout": binds})())
    assert setup.key_conflicts() == []


def test_backups_never_overwrite_each_other(setup):
    """Review F3: migrate + add-keys in one run used to overwrite the first backup."""
    f = setup.BINDINGS; f.write_text("original\n")
    first = setup.backup(f); f.write_text("changed\n"); second = setup.backup(f)
    assert first != second and first.read_text() == "original\n"


def test_symlinked_config_stays_a_symlink(setup, tmp_path):
    """Review F5: dotfiles managers keep config files as symlinks."""
    real = tmp_path / "dotfiles/bindings.lua"; real.parent.mkdir(); real.write_text("x\n"); real.chmod(0o600)
    setup.BINDINGS.symlink_to(real)
    setup.write(setup.BINDINGS, "y\n")
    assert setup.BINDINGS.is_symlink() and real.read_text() == "y\n" and oct(real.stat().st_mode & 0o777) == "0o600"


def test_uninstall_deletes_only_what_setup_made(setup, monkeypatch):
    """Review F4: READ_TO_ME_HOME may hold other things."""
    (setup.APP / "venv/bin").mkdir(parents=True); (setup.APP / "models").mkdir()
    (setup.APP / "my-notes.txt").write_text("keep me")
    monkeypatch.setattr(setup, "run", lambda *a, **k: type("R", (), {"stdout": ""})())
    monkeypatch.setattr(setup, "ask", lambda q, default=True: True)
    setup.uninstall()
    assert (setup.APP / "my-notes.txt").read_text() == "keep me" and not (setup.APP / "venv").exists()


def test_uninstall_with_yes_keeps_the_engine(setup, monkeypatch):
    (setup.APP / "venv").mkdir(parents=True)
    monkeypatch.setattr(setup, "run", lambda *a, **k: type("R", (), {"stdout": ""})())
    setup.YES = True
    setup.uninstall()
    assert (setup.APP / "venv").exists()


def test_hand_edited_window_rule_is_left_alone(setup):
    """Review F6: a one-line or reformatted rule must never eat the user's following lines."""
    h = setup.HYPR / "hyprland.lua"
    h.write_text('o.window("^io\\\\.github\\\\.emostomper\\\\.ReadAloud$", { float = true, pin = true })\n'
                 'o.config({ general = { gaps_in = 5 } })\n'
                 'o.window("^foo$", {\n  float = true,\n})\n')
    edits = {f.name: (d, p) for f, d, p in setup.old_install_edits()}
    assert edits["hyprland.lua"] == ([0], "")             # only the one-line rule
    h.write_text('o.window("^io\\\\.github\\\\.emostomper\\\\.ReadAloud$", {\n  float = true,\n'
                 '  -- my note\n  pin = true,\n})\no.config({})\n')
    d, problem = {f.name: (d, p) for f, d, p in setup.old_install_edits()}["hyprland.lua"]
    assert problem                                         # not a clean block: reported, not edited


def test_split_bind_is_left_alone(setup):
    b = setup.HYPR / "bindings.lua"
    b.write_text('local read_aloud = os.getenv("HOME") .. "/.local/bin/read-aloud"\n'
                 'o.bind("SUPER + R", "Read aloud (selection / page / file)",\n  read_aloud .. " --context")\n')
    d, problem = {f.name: (d, p) for f, d, p in setup.old_install_edits()}["bindings.lua"]
    assert problem


def test_migration_rolled_back_on_hyprland_error(setup, monkeypatch):
    b = setup.HYPR / "bindings.lua"; b.write_text(OLD_BINDINGS)
    errs = iter(["", "bindings.lua:9: something broke"])
    monkeypatch.setattr(setup, "run", lambda *a, **k: type("R", (), {"stdout": next(errs, "") if "configerrors" in a else ""})())
    monkeypatch.setattr(setup.time, "sleep", lambda s: None)
    setup.YES = True
    setup.migrate()
    assert b.read_text() == OLD_BINDINGS


def test_config_outside_home_needs_a_yes(setup, monkeypatch, tmp_path):
    monkeypatch.setattr(setup, "CONFIG_DIR", Path("/home/someone-else/.config"))
    assert setup.config_outside_home()
    setup.YES = True
    assert setup.ask("Change files there?", default=False) is False


def test_n6_no_new_keys_on_top_of_old_ones(setup, monkeypatch):
    b = setup.BINDINGS; b.write_text("")
    old = json.dumps([{"modmask": 64, "key": "R", "arg": "248", "description": "Read aloud (selection / page / file)"}])
    monkeypatch.setattr(setup, "run", lambda *a, **k: type("R", (), {"stdout": old if "binds" in a else ""})())
    monkeypatch.setattr(setup.time, "sleep", lambda s: None)
    setup.YES = True
    setup.add_keys()
    assert setup.MARK not in b.read_text()


def test_n7_uninstall_keeps_users_own_mime_lines(setup, monkeypatch):
    setup.MIME_RECORD.parent.mkdir(parents=True, exist_ok=True)
    setup.MIME_RECORD.write_text(json.dumps({"text/markdown": "typora.desktop"}))
    m = setup.CONFIG_DIR / "mimeapps.list"
    m.write_text("[Added Associations]\ntext/markdown=typora.desktop;\n\n[Default Applications]\n"
                 "text/markdown=typora.desktop\n")
    setup.undo_open_with_defaults()
    assert m.read_text() == "[Added Associations]\ntext/markdown=typora.desktop;\n\n[Default Applications]\n"


def test_n8_failed_write_undoes_the_whole_migration(setup, monkeypatch):
    b = setup.HYPR / "bindings.lua"; b.write_text(OLD_BINDINGS)
    a = setup.HYPR / "autostart.lua"
    a_text = "x\n-- Read Aloud: watcher\no.launch_on_start(\"wl-paste --primary --watch read-aloud --mark-selection\")\n"
    a.write_text(a_text)
    real_write = setup.write
    def write(path, text):
        if path.name == "autostart.lua":
            raise PermissionError(13, "Permission denied")
        real_write(path, text)
    monkeypatch.setattr(setup, "write", write)
    monkeypatch.setattr(setup, "run", lambda *a, **k: type("R", (), {"stdout": ""})())
    setup.YES = True
    setup.migrate()
    assert b.read_text() == OLD_BINDINGS and a.read_text() == a_text


# ---------------------------------------------------------------- release review R3-R6

def test_settings_and_positions_carry_over(setup):
    (setup.OLD_CFG).mkdir(parents=True); (setup.OLD_CFG / "config.toml").write_text(
        '# Read Aloud settings (read-aloud --help).\nvoice = "bm_george"\n')
    setup.OLD_STATE.mkdir(parents=True); (setup.OLD_STATE / "positions.json").write_text('{"abc": {"i": 4}}')
    setup.STATE.mkdir(parents=True)                       # a CLI run already made the new state folder
    setup.settings()
    cfg = (setup.CFG / "config.toml").read_text()
    assert 'voice = "bm_george"' in cfg and "Read to Me settings (read-to-me --help)" in cfg
    pos = setup.STATE / "positions.json"
    assert json.loads(pos.read_text()) == {"abc": {"i": 4}} and pos.stat().st_mode & 0o777 == 0o600
    setup.settings()                                      # a second run changes nothing
    assert json.loads(pos.read_text()) == {"abc": {"i": 4}}


def test_broken_old_positions_dont_stop_setup(setup, capsys):
    setup.OLD_STATE.mkdir(parents=True); (setup.OLD_STATE / "positions.json").write_text("{not json")
    setup.settings()
    assert (setup.CFG / "config.toml").exists() and not (setup.STATE / "positions.json").exists()
    assert "start from the top" in capsys.readouterr().out


def test_pre_rename_keys_line_counts_as_old(setup):
    setup.BINDINGS.write_text('x\npcall(dofile, "/p/hypr/read-aloud.lua") -- Read Aloud keys (managed by read-aloud-setup)\n')
    edits = setup.old_install_edits()
    assert edits and edits[0][1] == [1] and not edits[0][2]


def test_keys_line_from_another_folder_is_refreshed(setup, monkeypatch):
    b = setup.BINDINGS
    b.write_text(f'o.bind("SUPER + RETURN", "Terminal", "foot")\npcall(dofile, "/old/worktree/hypr/read-to-me.lua") {setup.MARK}\n')
    setup.YES = True
    fake_hypr(setup, monkeypatch)
    setup.add_keys()
    lines = b.read_text().splitlines()
    assert lines[1] == setup.managed_line() and b.read_text().count(setup.MARK) == 1


def test_old_leftovers_removed_only_when_unused(setup, monkeypatch):
    monkeypatch.setattr(setup, "run", lambda *a, **k: type("R", (), {"stdout": "", "returncode": 0})())
    setup.BIN.mkdir(parents=True); setup.APPS.mkdir(parents=True)
    (setup.BIN / "read-aloud").symlink_to("/somewhere/read-aloud/bin/read-aloud")
    (setup.BIN / "mine").symlink_to("/somewhere/else")
    (setup.APPS / "read-aloud.desktop").write_text("[Desktop Entry]\nExec=/x/.local/bin/read-aloud %U\n")
    (setup.OLD_APP / "models").mkdir(parents=True)
    setup.YES = True
    setup.BINDINGS.write_text('local read_aloud = "x"\no.bind("SUPER + R", "Read aloud (x)", read_aloud .. " --context")\n')
    setup.old_leftovers()                                 # old keys still in use: nothing touched
    assert (setup.BIN / "read-aloud").is_symlink() and (setup.APPS / "read-aloud.desktop").exists()
    setup.BINDINGS.write_text("x\n")
    setup.old_leftovers()
    assert not (setup.BIN / "read-aloud").is_symlink() and not (setup.APPS / "read-aloud.desktop").exists()
    assert (setup.BIN / "mine").is_symlink() and (setup.OLD_APP / "models").is_dir()   # --yes keeps the engine


# ---- GHSA-grvj-rg7w-r4fv: model downloads have per-file byte limits and a deadline

def fake_curl(tmp_path, monkeypatch, body):
    bindir = tmp_path / "fakebin"; bindir.mkdir()
    curl = bindir / "curl"
    curl.write_text("#!/bin/sh\nwhile [ \"$1\" != -o ]; do shift; done\n" + body)
    curl.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bindir}:/usr/bin:/bin")


def test_oversized_download_is_stopped_and_deleted(setup, tmp_path, monkeypatch):
    fake_curl(tmp_path, monkeypatch, 'head -c 5000 /dev/zero > "$2"; sleep 5\n')
    part = tmp_path / "m.part"
    with pytest.raises(SystemExit, match="larger than expected"):
        setup.download("https://example.invalid/m", part, 100, setup.time.monotonic() + 30)
    assert not part.exists()


def test_slow_download_is_stopped_at_the_deadline(setup, tmp_path, monkeypatch):
    fake_curl(tmp_path, monkeypatch, 'printf x > "$2"; sleep 30\n')
    part = tmp_path / "m.part"
    with pytest.raises(SystemExit, match="took too long"):
        setup.download("https://example.invalid/m", part, 100, setup.time.monotonic() + 1.5)
    assert not part.exists()


def test_download_within_limits_is_kept(setup, tmp_path, monkeypatch):
    fake_curl(tmp_path, monkeypatch, 'printf hello > "$2"\n')
    part = tmp_path / "m.part"
    setup.download("https://example.invalid/m", part, 100, setup.time.monotonic() + 30)
    assert part.read_bytes() == b"hello"


def test_failed_download_leaves_no_partial_file(setup, tmp_path, monkeypatch):
    import subprocess
    fake_curl(tmp_path, monkeypatch, 'printf half > "$2"; exit 22\n')
    part = tmp_path / "m.part"
    with pytest.raises(subprocess.CalledProcessError):
        setup.download("https://example.invalid/m", part, 100, setup.time.monotonic() + 30)
    assert not part.exists()


def test_curl_size_limit_gets_a_plain_message(setup, tmp_path, monkeypatch):
    fake_curl(tmp_path, monkeypatch, 'exit 63\n')
    with pytest.raises(SystemExit, match="larger than expected"):
        setup.download("https://example.invalid/m", tmp_path / "m.part", 100, setup.time.monotonic() + 30)


def test_curl_time_limit_gets_a_plain_message(setup, tmp_path, monkeypatch):
    fake_curl(tmp_path, monkeypatch, 'exit 28\n')
    with pytest.raises(SystemExit, match="took too long"):
        setup.download("https://example.invalid/m", tmp_path / "m.part", 100, setup.time.monotonic() + 30)
