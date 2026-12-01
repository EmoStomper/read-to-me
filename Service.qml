import QtQuick
import Quickshell
import Quickshell.Io

// Read Aloud's background half. While the plugin is enabled it runs one `wl-paste --primary --watch`, which
// notes when and in which window text was last highlighted (bin/read-aloud-mark), so Super+R reads a fresh
// highlight and ignores a stale one. Speech itself runs outside the shell, started by Super+R.
Item {
  id: root

  // Set by the shell when it loads the plugin; unused here.
  property var shell: null
  property var manifest: null

  readonly property string pluginDir: decodeURIComponent(Qt.resolvedUrl(".").toString().replace(/^file:\/\//, ""))
  readonly property string home: String(Quickshell.env("HOME") || "")
  readonly property string appDir: String(Quickshell.env("READ_ALOUD_HOME") || (root.home + "/.local/share/read-aloud"))

  Process {
    id: watcher
    command: ["wl-paste", "--primary", "--watch", root.pluginDir + "bin/read-aloud-mark"]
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
      var setup = root.pluginDir + "bin/read-aloud-setup"
      Quickshell.execDetached(["notify-send", "-a", "Read Aloud", "-i", "audio-speakers", "--", "Read Aloud",
        code === 1
          ? "One more step: run " + setup + " in a terminal to download the voice and add the Super+R keys."
          : "Read Aloud was updated. Run read-aloud-setup in a terminal to finish the update."])
    }
  }
}
