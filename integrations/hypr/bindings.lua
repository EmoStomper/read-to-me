-- Read Aloud keys: add to ~/.config/hypr/bindings.lua
-- Super+R: highlighted text > browser article > selected file in Nautilus > clipboard; press again to pause/resume.
local read_aloud = os.getenv("HOME") .. "/.local/bin/read-aloud"
o.bind("SUPER + R", "Read aloud (selection / page / file)", read_aloud .. " --context")
o.bind("SUPER + SHIFT + R", "Stop reading aloud", read_aloud .. " --stop")
o.bind("SUPER + ALT + R", "Read Aloud menu", { menu = "readaloud" })
