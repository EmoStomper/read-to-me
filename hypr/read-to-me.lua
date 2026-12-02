-- Read to Me: keys and the player's window rule. Loaded by one line in ~/.config/hypr/bindings.lua that
-- read-to-me-setup adds with your permission (read-to-me-setup --uninstall removes it). If the plugin is removed,
-- that line fails quietly and nothing else changes.
-- Quoted for the shell, so a space in the home folder is fine.
local read_to_me = "'" .. os.getenv("HOME") .. "/.local/bin/read-to-me'"

-- Super+R: highlighted text > the browser tab's article > files selected in Nautilus > the clipboard (press twice).
-- While reading, Super+R pauses and resumes.
o.bind("SUPER + R", "Read to me (highlight / page / file)", read_to_me .. " --context")
o.bind("SUPER + SHIFT + R", "Stop reading to me", read_to_me .. " --stop")
o.bind("SUPER + ALT + R", "Read to Me menu", read_to_me .. " --menu")

-- The player: small, floating and pinned in the top-right corner, never taking focus when it opens.
-- Move it with Super + drag.
o.window("^io\\.github\\.emostomper\\.ReadToMe$", {
  float = true,
  pin = true,
  size = { 440, 176 },
  no_initial_focus = true,
  move = { "(monitor_w-window_w-40)", "(monitor_h*0.06)" },
})
