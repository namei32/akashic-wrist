-- Akashic SG-3B Minimal Safe Lua Watchface Probe for REDMI Watch 6 (432x514)
-- Strictly read-only filesystem probe + safe module discovery, 100% pcall guarded.
local lvgl = require("lvgl")
local dataman = require("dataman")
local fsRoot = SCRIPT_PATH or ""

local FONTS = { "MiSans-Medium", "misansw_Medium", "MiSans-Demibold", "misansw_demibold" }
local fontCache = {}
local function getFont(size)
    if fontCache[size] then return fontCache[size] end
    for _, name in ipairs(FONTS) do
        local ok, f = pcall(lvgl.Font, name, size)
        if ok and f then
            fontCache[size] = f
            return f
        end
    end
    fontCache[size] = lvgl.BUILTIN_FONT.MONTSERRAT_14
    return fontCache[size]
end

local CANDIDATE_PATHS = {
    "//data/quickapp/files/com.akashic.wrist/sprite_state.json",
    "/data/quickapp/files/com.akashic.wrist/sprite_state.json",
    "/data/quickapp/com.akashic.wrist/files/sprite_state.json",
    "//data/app/com.akashic.wrist/files/sprite_state.json",
    "/data/data/com.akashic.wrist/files/sprite_state.json",
}

local function probeBridgeFile()
    local lastErr = "none"
    for idx, path in ipairs(CANDIDATE_PATHS) do
        local ok, f, err = pcall(io.open, path, "r")
        if ok and f then
            local rok, content = pcall(function()
                local data = f:read(1024)
                f:close()
                return data
            end)
            if rok and type(content) == "string" and #content > 0 then
                local greet = content:match('"greet"%s*:%s*"([^"]+)"')
                local mood = content:match('"mood_label"%s*:%s*"([^"]+)"')
                return true, idx, #content, greet or "JSON OK", mood or "SYNC"
            end
            lastErr = "#" .. idx .. ":empty"
        else
            lastErr = "#" .. idx .. ":" .. tostring(err or f):sub(1, 18)
        end
    end
    return false, 0, 0, nil, lastErr
end

local function probeSafeModules()
    local found = {}
    for _, modName in ipairs({ "app", "router", "system", "quickapp", "activity", "ipc" }) do
        local ok, m = pcall(require, modName)
        if ok and m ~= nil then
            found[#found + 1] = modName
        end
    end
    if #found == 0 then
        return "MOD:none"
    end
    return "MOD:" .. table.concat(found, ",")
end

local function startProbe()
    local root = lvgl.Object(nil, {
        w = lvgl.HOR_RES(), h = lvgl.VER_RES(),
        bg_color = 0x1e1840, bg_opa = lvgl.OPA(100),
        border_width = 0, pad_all = 0,
    })
    root:clear_flag(lvgl.FLAG.SCROLLABLE)
    root:add_flag(lvgl.FLAG.CLICKABLE)

    local face = lvgl.Object(root, {
        w = 432, h = 514, align = lvgl.ALIGN.CENTER,
        bg_opa = 0, border_width = 0, pad_all = 0, outline_width = 0,
    })
    face:clear_flag(lvgl.FLAG.SCROLLABLE)
    face:add_flag(lvgl.FLAG.EVENT_BUBBLE)

    pcall(function()
        lvgl.Image(face, { x = 0, y = 0, src = fsRoot .. "bg.png" })
    end)

    -- Top-left battery & dynamic greet (or probe status)
    local lblBatt = face:Label {
        x = 60, y = 20, w = 152, h = 24,
        text = "电量: --%", text_color = 0x46328a,
        text_font = getFont(18),
    }
    local lblGreet = face:Label {
        x = 60, y = 46, w = 156, h = 26,
        text = "SG-3B 探针就绪", text_color = 0x180e36,
        text_font = getFont(16),
    }

    -- Time text on bottom-left of hero frame
    local hourVal, minVal = 12, 0
    local lblTime = face:Label {
        x = 28, y = 248, w = 180, h = 64,
        text = "12:00", text_color = 0x180e36,
        text_font = getFont(54),
    }

    -- Bottom-left probe readout card
    local lblFs = face:Label {
        x = 42, y = 342, w = 158, h = 72,
        text = "FS: checking...", text_color = 0x2e1f68,
        text_font = getFont(15),
    }
    local lblApi = face:Label {
        x = 42, y = 430, w = 158, h = 52,
        text = "API: checking...", text_color = 0x46328a,
        text_font = getFont(14),
    }

    -- Right-middle live local metrics (HR / Steps)
    local lblHr = face:Label {
        x = 240, y = 342, w = 150, h = 24,
        text = "HR: --", text_color = 0x180e36,
        text_font = getFont(16),
    }
    local lblStep = face:Label {
        x = 240, y = 368, w = 150, h = 24,
        text = "STEP: --", text_color = 0x180e36,
        text_font = getFont(16),
    }

    -- Bottom-right tap-to-reprobe label
    local lblHint = face:Label {
        x = 236, y = 438, w = 152, h = 36,
        text = "点屏刷新探针", text_color = 0xffffff,
        text_font = getFont(15),
    }

    local modSummary = probeSafeModules()
    lblApi:set({ text = modSummary })

    local probeHits = 0
    local function runProbe()
        probeHits = probeHits + 1
        local ok, idx, sz, greet, info = probeBridgeFile()
        if ok then
            lblGreet:set({ text = greet })
            lblFs:set({ text = "FS: OK #" .. idx .. "\nlen=" .. sz .. " (" .. tostring(info) .. ")" })
        else
            lblFs:set({ text = "FS: MISS (" .. probeHits .. ")\n" .. tostring(info) })
        end
    end

    local function updateTime()
        lblTime:set({ text = string.format("%02d:%02d", hourVal, minVal) })
    end

    pcall(function()
        dataman.subscribe("timeHour", lblTime, function(_, v)
            if type(v) == "number" and v >= 0 then
                local h = v // 256
                if h >= 0 and h <= 23 then hourVal = h; updateTime() end
            end
        end)
        dataman.subscribe("timeMinute", lblTime, function(_, v)
            if type(v) == "number" and v >= 0 then
                local m = v // 256
                if m >= 0 and m <= 59 then minVal = m; updateTime() end
            end
        end)
        dataman.subscribe("systemStatusBattery", lblBatt, function(_, v)
            if type(v) == "number" and v >= 0 then
                local b = v // 256
                if b >= 0 and b <= 100 then lblBatt:set({ text = "电量: " .. b .. "%" }) end
            end
        end)
        dataman.subscribe("healthHeartRate", lblHr, function(_, v)
            if type(v) == "number" and v >= 256 then
                local hr = v // 256
                if hr > 0 and hr <= 240 then lblHr:set({ text = "HR: " .. hr }) end
            end
        end)
        dataman.subscribe("healthStepCount", lblStep, function(_, v)
            if type(v) == "number" and v >= 0 then
                local st = v // 256
                if st >= 0 and st <= 200000 then lblStep:set({ text = "STEP: " .. st }) end
            end
        end)
    end)

    pcall(function()
        root:onevent(lvgl.EVENT.CLICKED, function()
            runProbe()
        end)
    end)

    runProbe()

    function ScreenStateChangedCB(previous, current, reason)
        if current == "ON" and previous ~= "ON" then
            pcall(runProbe)
        end
    end
end

pcall(startProbe)
