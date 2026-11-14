-- Read Aloud player: add to ~/.config/hypr/hyprland.lua
-- Small floating, pinned window top-right that doesn't take focus when it opens. Move it with Super + drag.
o.window("^io\\.github\\.emostomper\\.ReadAloud$", {
  float = true,
  pin = true,
  size = { 440, 176 },
  no_initial_focus = true,
  move = { "(monitor_w-window_w-40)", "(monitor_h*0.06)" },
})
