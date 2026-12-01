import importlib, json, sys
from pathlib import Path
import pytest

SRC = Path(__file__).resolve().parent.parent / "src"


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.syspath_prepend(str(SRC))
    sys.modules.pop("read_aloud_setup", None)
    mod = importlib.import_module("read_aloud_setup")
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
    setup.run = lambda *a, **k: None
    setup.migrate()
    assert b.read_text() == ('o.bind("SUPER + RETURN", "Terminal", "foot")\n\n\n'
                             "-- my own notes, with two blank lines above that must survive\n\n"
                             'dofile("/x/drover.lua")\n')
    text = m.read_text()
    assert "readaloud" not in text and '// "about": {"label": "About"},' in text
    assert setup.jsonc_ok(text) and '"mine": {"label": "Mine"}\n' in text
    assert list(setup.HYPR.glob("bindings.lua.bak.read-aloud-*"))


def test_keys_line_added_once_and_removed_cleanly(setup, monkeypatch):
    b = setup.BINDINGS; b.write_text('o.bind("SUPER + RETURN", "Terminal", "foot")\n')
    setup.YES = True
    calls = []
    monkeypatch.setattr(setup, "run", lambda *a, **k: calls.append(a) or type("R", (), {"stdout": "[]" if "binds" in a else ""})())
    setup.add_keys(); setup.add_keys()
    assert b.read_text().count(setup.MARK) == 1
    assert "hypr/read-aloud.lua" in b.read_text()
    setup.remove_keys()
    assert b.read_text() == 'o.bind("SUPER + RETURN", "Terminal", "foot")\n'


def test_keys_rolled_back_on_hyprland_error(setup, monkeypatch):
    b = setup.BINDINGS; original = 'o.bind("SUPER + RETURN", "Terminal", "foot")\n'; b.write_text(original)
    setup.YES = True
    errors = iter(["", "bindings.lua:3: attempt to call nil"])
    def run(*a, **k):
        out = next(errors, "x") if "configerrors" in a else ("[]" if "binds" in a else "")
        return type("R", (), {"stdout": out})()
    monkeypatch.setattr(setup, "run", run)
    setup.add_keys()
    assert b.read_text() == original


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
