-- vexio (P1-1): the reference traces the Phase 1 host harness is checked against.
-- Writes into VEXIO_DIR:
--   io.txt     one line per access to the custom-chip interfaces, the latches and the DIP switches:
--                <frame> <cpu> <R|W> <addr hex> <data hex> <us since the frame began>
--              cpu is m (main), s (sub) or 2 (sub2). Ranges: 06xx_0 $7000-$7100, 06xx_1 $9000-$9100,
--              misclatch $6820-$6827, DIP $6800-$6807 (reads), video latch $9870-$9877 (writes).
--   ports.txt  per frame: <frame> then every input port's value (names listed in the header line)
--   ram.bin    per frame: $7800-$8FFF (6,144 bytes) as the main CPU sees it, after the frame
-- Everything here is ROM-derived: keep it under prototype/out/.
local exports = {
  name = "vexio", version = "0.1",
  description = "Vexonian phase 1: reference traces",
  license = "BSD-3-Clause", author = { name = "John Emmer" }
}
local vexio = exports

function vexio.startplugin()
  local dir = os.getenv("VEXIO_DIR")
  if dir == nil or dir == "" then print("vexio: VEXIO_DIR not set"); return end
  local io_f = assert(io.open(dir .. "/io.txt", "w"))
  local ports_f = assert(io.open(dir .. "/ports.txt", "w"))
  local ram_f = assert(io.open(dir .. "/ram.bin", "wb"))
  local taps, port_names = {}, nil
  local frame, frame_t0 = 0, 0.0

  local function now_us()
    return (manager.machine.time:as_double() - frame_t0) * 1e6
  end
  local function logger(cpu, kind)
    return function(offset, data)
      io_f:write(string.format("%d %s %s %04x %02x %.1f\n", frame, cpu, kind, offset, data, now_us()))
    end
  end

  vexio.reset_sub = emu.add_machine_reset_notifier(function()
    for tag, c in pairs({ [":maincpu"] = "m", [":sub"] = "s", [":sub2"] = "2" }) do
      local sp = manager.machine.devices[tag].spaces["program"]
      local w, r = logger(c, "W"), logger(c, "R")
      for _, rg in ipairs({ { 0x7000, 0x7100 }, { 0x9000, 0x9100 }, { 0x6820, 0x6827 }, { 0x9870, 0x9877 } }) do
        taps[#taps + 1] = sp:install_write_tap(rg[1], rg[2], "vexio_w" .. c .. rg[1], w)
      end
      for _, rg in ipairs({ { 0x7000, 0x7100 }, { 0x9000, 0x9100 }, { 0x6800, 0x6807 } }) do
        taps[#taps + 1] = sp:install_read_tap(rg[1], rg[2], "vexio_r" .. c .. rg[1], r)
      end
    end
    port_names = {}
    for name, _ in pairs(manager.machine.ioport.ports) do port_names[#port_names + 1] = name end
    table.sort(port_names)
    ports_f:write("# frame " .. table.concat(port_names, " ") .. "\n")
    frame_t0 = manager.machine.time:as_double()
  end)

  vexio.frame_sub = emu.add_machine_frame_notifier(function()
    if port_names == nil then return end
    local vals = {}
    for i, name in ipairs(port_names) do
      vals[i] = string.format("%02x", manager.machine.ioport.ports[name]:read() & 0xff)
    end
    ports_f:write(frame, " ", table.concat(vals, " "), "\n")
    ram_f:write(manager.machine.devices[":maincpu"].spaces["program"]:read_range(0x7800, 0x8FFF, 8))
    frame = manager.machine.screens[":screen"]:frame_number() + 1
    frame_t0 = manager.machine.time:as_double()
  end)

  vexio.stop_sub = emu.add_machine_stop_notifier(function()
    io_f:close(); ports_f:close(); ram_f:close()
  end)
end

return exports
