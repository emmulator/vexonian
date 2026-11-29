-- vexsound (P0-8): logs what Bosconian asks its sound hardware to do, per frame, so the
-- same sounds can be re-voiced for the Vectrex's AY-3-8912.
--   W <frame> <32 hex nibbles>   WSG registers $6800-$681F at the end of a frame (only when changed)
--   N <frame> <byte>             a command byte written to the 54xx noise chip (06xx_0 device 3)
--   S <frame> <byte>             a command byte written to the 52xx speech chip (06xx_1 device 1)
-- 06xx protocol (MAME namco06.cpp): ctrl at $7100/$9100, data at $7000/$9000; a data write
-- goes to every device whose bit is set in ctrl bits 0-3, unless bit 4 (read mode) is set.
-- Settings: VEXSOUND_OUT (log file). VEXSOUND_SOLO = "speech" | "noise" | "wsg" silences the other
-- sources by rewriting their writes (WSG volumes -> 0, 54xx bytes -> 0x00 nop, 52xx bytes -> 0x00 none),
-- so -wavwrite records one source alone. These chips are write-only, so the game itself is unchanged.
local exports = {
  name = "vexsound", version = "0.1",
  description = "Vexonian phase 0: Bosconian sound register log",
  license = "BSD-3-Clause", author = { name = "John Emmer" }
}
local vexsound = exports

function vexsound.startplugin()
  local path = os.getenv("VEXSOUND_OUT")
  if path == nil or path == "" then print("vexsound: VEXSOUND_OUT not set"); return end
  local out = assert(io.open(path, "w"))
  local regs, last = {}, ""
  for i = 0, 31 do regs[i] = 0 end
  local ctrl0, ctrl1 = 0, 0
  local frame = 0
  local taps = {}
  local solo = os.getenv("VEXSOUND_SOLO") or ""
  local mute_wsg = (solo == "speech" or solo == "noise")
  local mute_noise = (solo == "speech" or solo == "wsg")
  local mute_speech = (solo == "noise" or solo == "wsg")

  local function on_write(offset, data)
    if offset >= 0x6800 and offset <= 0x681F then
      local r = offset - 0x6800
      regs[r] = data % 16
      if mute_wsg and (r == 0x15 or r == 0x1A or r == 0x1F) then return 0 end
    elseif offset == 0x7100 then ctrl0 = data
    elseif offset == 0x9100 then ctrl1 = data
    elseif offset >= 0x7000 and offset <= 0x70FF then
      if (ctrl0 & 0x10) == 0 and (ctrl0 & 0x08) ~= 0 then
        out:write(string.format("N %d %02x\n", frame, data))
        if mute_noise and (ctrl0 & 0x0F) == 0x08 then return 0 end
      end
    elseif offset >= 0x9000 and offset <= 0x90FF then
      if (ctrl1 & 0x10) == 0 and (ctrl1 & 0x02) ~= 0 then
        out:write(string.format("S %d %02x\n", frame, data))
        if mute_speech and (ctrl1 & 0x0F) == 0x02 then return 0 end
      end
    end
  end

  vexsound.reset_sub = emu.add_machine_reset_notifier(function()
    for _, tag in ipairs({ ":maincpu", ":sub", ":sub2" }) do
      local space = manager.machine.devices[tag].spaces["program"]
      taps[#taps + 1] = space:install_write_tap(0x6800, 0x681F, "vexsound_w" .. tag, on_write)
      taps[#taps + 1] = space:install_write_tap(0x7000, 0x7100, "vexsound_a" .. tag, on_write)
      taps[#taps + 1] = space:install_write_tap(0x9000, 0x9100, "vexsound_b" .. tag, on_write)
    end
  end)

  vexsound.frame_sub = emu.add_machine_frame_notifier(function()
    frame = manager.machine.screens[":screen"]:frame_number()
    local t = {}
    for i = 0, 31 do t[#t + 1] = string.format("%x", regs[i]) end
    local s = table.concat(t)
    if s ~= last then out:write("W ", frame, " ", s, "\n"); last = s end
    out:flush()
  end)
end

return exports
