-- Read Aloud: keys and the player's window rule. Loaded by one line in ~/.config/hypr/bindings.lua that
-- read-aloud-setup adds with your permission (read-aloud-setup --uninstall removes it). If the plugin is removed,
-- that line fails quietly and nothing else changes.
-- Quoted for the shell, so a space in the home folder is fine.
local read_aloud = "'" .. os.getenv("HOME") .. "/.local/bin/read-aloud'"

-- Super+R: highlighted text > the browser tab's article > files selected in Nautilus > the clipboard (press twice).
-- While reading, Super+R pauses and resumes.
o.bind("SUPER + R", "Read aloud (highlight / page / file)", read_aloud .. " --context")
o.bind("SUPER + SHIFT + R", "Stop reading aloud", read_aloud .. " --stop")
o.bind("SUPER + ALT + R", "Read Aloud menu", read_aloud .. " --menu")

-- The player: small, floating and pinned in the top-right corner, never taking focus when it opens.
-- Move it with Super + drag.
o.window("^io\\.github\\.emostomper\\.ReadAloud$", {
  float = true,
  pin = true,
  size = { 440, 176 },
  no_initial_focus = true,
  move = { "(monitor_w-window_w-40)", "(monitor_h*0.06)" },
})
