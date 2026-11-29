-- vexprobe: proves a plugin can read Bosconian video state (sprite RAM at $83D4/$8BD4)
-- and the write-only scroll registers ($9810/$9820, via write taps). Output: $VEXPROBE_OUT.
local exports = { name = "vexprobe", version = "0.1", description = "Vexonian phase 0: prints Bosconian scroll + sprite RAM once a second", license = "BSD-3-Clause", author = { name = "John Emmer" } }
local vexprobe = exports
function vexprobe.startplugin()
  local sx, sy, n, taps = 0, 0, 0, {}
  local out
  vexprobe.sub1 = emu.add_machine_reset_notifier(function()
    local cpu = manager.machine.devices[":maincpu"]
    local mem = cpu.spaces["program"]
    taps[1] = mem:install_write_tap(0x9810, 0x9810, "sx", function(o, d) sx = d end)
    taps[2] = mem:install_write_tap(0x9820, 0x9820, "sy", function(o, d) sy = d end)
    out = io.open(os.getenv("VEXPROBE_OUT"), "w")
  end)
  vexprobe.sub2 = emu.add_machine_frame_notifier(function()
    n = n + 1
    if n % 60 ~= 0 or not out then return end
    local mem = manager.machine.devices[":maincpu"].spaces["program"]
    local spr = {}
    for i = 0, 5 do spr[#spr+1] = string.format("%02x/%02x/%02x/%02x", mem:read_u8(0x83d4+2*i), mem:read_u8(0x83d5+2*i), mem:read_u8(0x8bd4+2*i), mem:read_u8(0x8bd5+2*i)) end
    local nz = 0
    for a = 0x8400, 0x87ff do if mem:read_u8(a) ~= 0 then nz = nz + 1 end end
    out:write(string.format("f=%d scroll=%d,%d bgNonZero=%d spr=%s\n", n, sx, sy, nz, table.concat(spr, " ")))
    out:flush()
  end)
end
return exports
