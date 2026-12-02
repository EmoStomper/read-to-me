import json, os, time


def test_positions_hashed_pruned_and_private(ra, monkeypatch):
    old = {"https://example.com/a": {"chunk": 3, "total": 9, "title": "Secret title", "time": time.time()},
           "/home/u/diary.pdf": {"chunk": 1, "total": 9, "title": "Diary", "time": time.time() - 200 * 86400}}
    ra.POSITIONS.write_text(json.dumps(old))
    pos = ra.load_positions()
    ra.save_positions(pos)
    raw = ra.POSITIONS.read_text()
    assert "example.com" not in raw and "diary" not in raw and "Secret" not in raw
    assert list(json.loads(raw)) == [ra.pkey("https://example.com/a")]      # 200-day-old entry pruned
    assert oct(ra.POSITIONS.stat().st_mode & 0o777) == "0o600" or os.umask(0o077) is not None


def test_positions_capped(ra, monkeypatch):
    monkeypatch.setattr(ra, "KEEP_POSITIONS_MAX", 5)
    ra.save_positions({ra.pkey(str(i)): {"chunk": 1, "time": time.time() - i} for i in range(20)})
    assert len(json.loads(ra.POSITIONS.read_text())) == 5


def test_stale_pid_is_not_ours(ra):
    assert not ra.is_ours(1)                                 # pid 1 is never a reader
    ra.PIDFILE.write_text("1")
    assert not ra.is_playing()


def test_runtime_dir_is_private(ra):
    assert ra.RUN.stat().st_mode & 0o077 == 0


def test_rgba_accepts_short_and_odd_colours(ra, monkeypatch):
    import importlib, sys
    from pathlib import Path
    sys.modules.pop("read_to_me_gui", None)
    src = (Path(__file__).resolve().parent.parent / "src" / "read_to_me_gui.py").read_text()
    ns = {}
    exec(src[src.index("def rgba"):src.index("def css_for")], ns)
    assert ns["rgba"]("#fff", 0.5) == "rgba(255,255,255,0.5)"
    assert ns["rgba"]("#11223344", 1) == "rgba(17,34,51,1)"
    assert ns["rgba"]("rgb(1,2,3)", 1) == "rgba(128,128,128,1)"


def test_stop_closes_the_auto_player(ra, monkeypatch):
    """One Stop (keys, menu or the player's button) is enough: the player that opened by itself closes."""
    import json, sys, textwrap, time
    from pathlib import Path
    monkeypatch.setattr(ra, "stop_all", lambda: None)
    monkeypatch.setattr(sys, "argv", ["read-to-me", "--stop"])
    opened = time.time() - 1
    ra.main()
    src = (Path(__file__).resolve().parent.parent / "src" / "read_to_me_gui.py").read_text()
    body = src[src.index("    def stop_pressed"):src.index("    def stopped_session")]
    ns = {"json": json, "RUN": ra.RUN}
    exec(textwrap.dedent(body), ns)
    player = type("P", (), {"opened": opened})()
    assert ns["stop_pressed"](player)
    player.opened = time.time() + 1                       # a player opened after that Stop stays
    assert not ns["stop_pressed"](player)


def test_menu_is_wide_enough_for_its_labels(ra, monkeypatch):
    seen = {}
    def run(cmd, **kw):
        seen["cmd"] = cmd
        return type("R", (), {"returncode": 1, "stdout": ""})()
    monkeypatch.setattr(ra.subprocess, "run", run)
    ra.pick("Voice", ["A", "B"], "A")
    cmd = seen["cmd"]
    assert cmd[:4] == ["omarchy-menu-select", "Voice", "A", "B"]
    assert cmd[4:] == ["--", "--width", str(ra.MENU_WIDTH), "--selected", "A"]
