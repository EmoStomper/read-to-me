import QtQuick
import Quickshell
import Quickshell.Io

// Read to Me's background half. While the plugin is enabled it runs two watchers, `wl-paste --primary --watch`
// and `wl-paste --watch`, which note when and in which window text was last highlighted or copied
// (bin/read-to-me-mark), so Super+R reads a fresh highlight or copy and ignores a stale one. The copy watcher is
// for terminal apps that own the mouse (Claude Code, Herdr, tmux): their highlights go to the clipboard. Speech itself runs outside the shell, started by Super+R.
Item {
  id: root

  // Set by the shell when it loads the plugin; unused here.
  property var shell: null
  property var manifest: null

  readonly property string pluginDir: decodeURIComponent(Qt.resolvedUrl(".").toString().replace(/^file:\/\//, ""))
  readonly property string home: String(Quickshell.env("HOME") || "")
  readonly property string appDir: String(Quickshell.env("READ_TO_ME_HOME") || (root.home + "/.local/share/read-to-me"))

  Process {
    id: watcher
    command: ["wl-paste", "--primary", "--watch", root.pluginDir + "bin/read-to-me-mark"]
    running: true
    // wl-paste exits if the compositor restarts its data device; start it again a little later, backing off,
    // and give up after 10 quick failures in a row (wl-paste missing) rather than retrying forever.
    onStarted: root.startedAt = Date.now()
    onExited: {
      root.failures = (Date.now() - root.startedAt < 10000) ? root.failures + 1 : 0
      if (root.failures < 10) {
        restart.interval = Math.min(60000, 3000 * Math.pow(2, root.failures))
        restart.start()
      }
    }
  }

  property real startedAt: 0
  property int failures: 0

  Timer {
    id: restart
    interval: 3000
    onTriggered: watcher.running = true
  }

  Process {
    id: copyWatcher
    command: ["wl-paste", "--watch", root.pluginDir + "bin/read-to-me-mark", "copy"]
    running: true
    // Same restart rule as the highlight watcher above.
    onStarted: root.copyStartedAt = Date.now()
    onExited: {
      root.copyFailures = (Date.now() - root.copyStartedAt < 10000) ? root.copyFailures + 1 : 0
      if (root.copyFailures < 10) {
        copyRestart.interval = Math.min(60000, 3000 * Math.pow(2, root.copyFailures))
        copyRestart.start()
      }
    }
  }

  property real copyStartedAt: 0
  property int copyFailures: 0

  Timer {
    id: copyRestart
    interval: 3000
    onTriggered: copyWatcher.running = true
  }

  // Once per shell start: if setup hasn't run yet (1), or an update changed the packages it installs (2),
  // say how to finish. Nothing is installed from here; setup always runs in a terminal the user opens.
  Process {
    id: check
    command: ["sh", "-c",
      "test -x \"$1/venv/bin/python\" && test -f \"$1/models/kokoro-v1.0.onnx\" || exit 1; "
      + "[ \"$(sha256sum < \"$2requirements.lock\" | cut -d' ' -f1)\" = \"$(cat \"$1/installed-lock.sha256\" 2>/dev/null)\" ] || exit 2",
      "sh", root.appDir, root.pluginDir]
    running: true
    onExited: (code) => {
      if (code === 0) return
      var setup = root.pluginDir + "bin/read-to-me-setup"
      Quickshell.execDetached(["notify-send", "-a", "Read to Me", "-i", "audio-speakers", "--", "Read to Me",
        code === 1
          ? "One more step: run " + setup + " in a terminal to download the voice and add the Super+R keys."
          : "Read to Me was updated. Run read-to-me-setup in a terminal to finish the update."])
    }
  }
}
