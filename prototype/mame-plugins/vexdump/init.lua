-- vexdump: saves Bosconian's video state (both tile layers, sprites, bullets/radar dots,
-- scroll/tile registers) plus MAME's own 288x224 snapshot for chosen frames.
-- Settings: VEXDUMP_DIR (output folder; unset = nothing dumped), VEXDUMP_START (default 0),
-- VEXDUMP_END (default no limit), VEXDUMP_EVERY (default 60). Dumps are ROM-derived: keep
-- them under prototype/out/, which is git-ignored.
local json = require("json")

local exports = {
  name = "vexdump",
  version = "0.1",
  description = "Vexonian phase 0: dumps Bosconian video RAM, registers and a snapshot per chosen frame",
  license = "BSD-3-Clause",
  author = { name = "John Emmer" }
}
local vexdump = exports

local function env_int(name, default)
  local v = os.getenv(name)
  if v == nil or v == "" then return default end
  local n = tonumber(v)
  if n == nil then return default end
  return math.floor(n)
end

local function read_bytes(mem, base, n)
  local t = {}
  for i = 1, n do
    t[i] = mem:read_u8(base + i - 1)
  end
  return t
end

local function to_hex(t)
  local out = {}
  for i = 1, #t do
    out[i] = string.format("%02x", t[i])
  end
  return table.concat(out)
end

local function write_file(path, text)
  local f = assert(io.open(path, "w"))
  f:write(text)
  f:close()
end

function vexdump.startplugin()
  local dir = os.getenv("VEXDUMP_DIR")
  if dir == nil or dir == "" then
    print("vexdump: VEXDUMP_DIR is not set; nothing will be dumped")
    return
  end

  local start_frame = env_int("VEXDUMP_START", 0)
  local end_frame = env_int("VEXDUMP_END", math.huge)
  local every = env_int("VEXDUMP_EVERY", 60)
  if every < 1 then every = 1 end

  -- Latest values written to the write-only $9800-$987F registers (all start at 0/false).
  local scrollx, scrolly = 0, 0
  local starcontrol, starclr = 0, false
  local radarattr, videolatch = {}, {}
  for i = 1, 16 do radarattr[i] = 0 end
  for i = 1, 8 do videolatch[i] = 0 end

  local taps = {}
  local entries = {}
  local snapn = 0

  local function on_write(offset, data)
    if offset == 0x9810 then
      scrollx = data
    elseif offset == 0x9820 then
      scrolly = data
    elseif offset == 0x9830 then
      starcontrol = data
    elseif offset == 0x9840 then
      starclr = true
    elseif offset >= 0x9870 and offset <= 0x9877 then
      videolatch[offset - 0x9870 + 1] = data % 2
    elseif offset >= 0x9800 and offset <= 0x980F then
      radarattr[offset - 0x9800 + 1] = data
    end
  end

  -- Keep the subscriptions and tap handles alive; otherwise they are garbage-collected.
  vexdump.reset_sub = emu.add_machine_reset_notifier(function()
    for _, tag in ipairs({ ":maincpu", ":sub", ":sub2" }) do
      local dev = manager.machine.devices[tag]
      local space = dev and dev.spaces["program"]
      if space then
        taps[#taps + 1] = space:install_write_tap(0x9800, 0x987f, "vexdump_" .. tag, on_write)
      end
    end
  end)

  vexdump.frame_sub = emu.add_machine_frame_notifier(function()
    local frame = manager.machine.screens[":screen"]:frame_number()
    if frame < start_frame or frame > end_frame then return end
    if (frame - start_frame) % every ~= 0 then return end

    local mem = manager.machine.devices[":maincpu"].spaces["program"]
    local v = read_bytes(mem, 0x8000, 0x1000)   -- tile layer / object RAM
    local shared = read_bytes(mem, 0x7800, 0x800) -- shared RAM (second tile layer source)

    manager.machine.video:snapshot()
    local png = string.format("snap/%04d.png", snapn)
    snapn = snapn + 1

    local sprites = {}
    for i = 0, 5 do
      local b0 = v[0x3D4 + 2 * i + 1]
      local b1 = v[0x3D5 + 2 * i + 1]
      local c0 = v[0xBD4 + 2 * i + 1]
      local c1 = v[0xBD5 + 2 * i + 1]
      sprites[i + 1] = {
        code = math.floor(b0 / 4),
        flipx = b0 % 2,
        flipy = math.floor(b0 / 2) % 2,
        x = b1 - 2,
        y = 240 - c0,
        color = c1 % 64,
      }
    end

    local bullets = {}
    for n = 4, 15 do
      local a = radarattr[n + 1]
      bullets[#bullets + 1] = {
        n = n,
        x = v[0x3F0 + n + 1] + (1 - (a % 2)) * 256 - 2,
        y = 251 - v[0xBF0 + n + 1],
        shape = 7 - (math.floor(a / 2) % 8),
      }
    end

    local obj = {
      frame = frame,
      vram = to_hex(v),
      shared = to_hex(shared),
      regs = {
        scrollx = scrollx,
        scrolly = scrolly,
        radarattr = radarattr,
        starcontrol = starcontrol,
        starclr = starclr,
        videolatch = videolatch,
      },
      sprites = sprites,
      bullets = bullets,
    }
    write_file(dir .. "/f" .. frame .. ".json", json.stringify(obj))

    entries[#entries + 1] = { frame = frame, json = "f" .. frame .. ".json", png = png }
    write_file(dir .. "/index.json", json.stringify({ game = "bosco1", frames = entries }))
  end)
end

return exports
