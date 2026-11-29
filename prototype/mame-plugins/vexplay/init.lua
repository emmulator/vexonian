-- vexplay: plays Bosconian from a script of timed inputs, so gameplay dumps (stations,
-- door animations, formations) can be made again and again, identically, without a person
-- at the keyboard.
-- Setting: VEXPLAY_SCRIPT (path of a script file; unset = nothing played). Script format:
--   {"steps": [{"from": F, "to": T, "press": [names], "pulse": N (optional)}, ...]}
-- with names coin, start, fire, up, down, left, right. On every frame an input is pressed
-- while any step with from <= frame <= to lists it and, if that step has "pulse", while
-- frame % pulse < pulse / 2; every other input is released.
local json = require("json")

local exports = {
  name = "vexplay",
  version = "0.1",
  description = "Vexonian phase 0: plays Bosconian from a script of timed inputs",
  license = "BSD-3-Clause",
  author = { name = "John Emmer" }
}
local vexplay = exports

-- Script input name -> MAME ioport field (port tag, field name).
local INPUTS = {
  coin  = { tag = ":IN1", field = "Coin 1" },
  start = { tag = ":IN1", field = "1 Player Start" },
  fire  = { tag = ":IN1", field = "P1 Button 1" },
  up    = { tag = ":IN0", field = "P1 Up" },
  down  = { tag = ":IN0", field = "P1 Down" },
  left  = { tag = ":IN0", field = "P1 Left" },
  right = { tag = ":IN0", field = "P1 Right" },
}

local function read_script(path)
  local f = io.open(path, "r")
  if f == nil then
    return nil, "cannot open " .. path
  end
  local text = f:read("*a")
  f:close()
  local ok, data = pcall(json.parse, text)
  if not ok then
    return nil, "cannot parse " .. path .. ": " .. tostring(data)
  end
  if type(data) ~= "table" or type(data.steps) ~= "table" then
    return nil, "cannot parse " .. path .. ": no steps array"
  end
  return data
end

function vexplay.startplugin()
  local path = os.getenv("VEXPLAY_SCRIPT")
  if path == nil or path == "" then
    print("vexplay: VEXPLAY_SCRIPT is not set; nothing will be played")
    return
  end

  local script, err = read_script(path)
  if script == nil then
    print("vexplay: " .. err .. "; nothing will be played")
    return
  end

  local steps = {}
  for i, step in ipairs(script.steps) do
    local names = {}
    for _, name in ipairs(step.press or {}) do
      if INPUTS[name] ~= nil then
        names[#names + 1] = name
      else
        print("vexplay: warning: unknown input '" .. tostring(name) .. "' in step " .. i .. "; ignored")
      end
    end
    steps[#steps + 1] = {
      from = tonumber(step.from) or 0,
      to = tonumber(step.to) or -1,
      press = names,
      pulse = tonumber(step.pulse),
    }
  end

  local function pressed(frame, name)
    for _, step in ipairs(steps) do
      if step.from <= frame and frame <= step.to then
        for _, listed in ipairs(step.press) do
          if listed == name then
            if step.pulse == nil or step.pulse <= 0 then
              return true
            end
            if frame % step.pulse < step.pulse / 2 then
              return true
            end
          end
        end
      end
    end
    return false
  end

  -- Look the fields up on the notifier's first call: the frame notifier can run before a
  -- reset notifier, and indexing a not-yet-available field is a LUA ERROR that silently
  -- drops the callback.
  local fields = nil

  vexplay.frame_sub = emu.add_machine_frame_notifier(function()
    local frame = manager.machine.screens[":screen"]:frame_number()
    if fields == nil then
      fields = {}
      for name, spec in pairs(INPUTS) do
        local port = manager.machine.ioport.ports[spec.tag]
        local field = port and port.fields[spec.field]
        if field ~= nil then
          fields[name] = field
        else
          print("vexplay: warning: input '" .. name .. "' not found on " .. spec.tag)
        end
      end
    end
    for name, field in pairs(fields) do
      field:set_value(pressed(frame, name) and 1 or 0)
    end
  end)
end

return exports
