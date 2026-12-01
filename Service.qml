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
    // wl-paste exits if the compositor restarts its data device; start it again a little later.
    onExited: restart.start()
  }

  Timer {
    id: restart
    interval: 3000
    onTriggered: watcher.running = true
  }

  // First run: the speech engine isn't installed yet, so say how to finish setting up (once per shell start).
  Process {
    id: check
    command: ["sh", "-c", "test -x \"$1/venv/bin/python\" && test -f \"$1/models/kokoro-v1.0.onnx\"", "sh", root.appDir]
    running: true
    onExited: (code) => {
      if (code !== 0)
        Quickshell.execDetached(["notify-send", "-a", "Read Aloud", "-i", "audio-speakers", "--", "Read Aloud",
          "One more step: run read-aloud-setup in a terminal (" + root.pluginDir + "bin/read-aloud-setup) to "
          + "download the voice and add the Super+R keys."])
    }
  }
}
