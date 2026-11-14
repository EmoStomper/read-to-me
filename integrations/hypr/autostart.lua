-- Read Aloud: add to ~/.config/hypr/autostart.lua
-- Remembers when/where text was highlighted, so Super+R ignores stale highlights.
o.launch_on_start("wl-paste --primary --watch " .. os.getenv("HOME") .. "/.local/bin/read-aloud --mark-selection")
