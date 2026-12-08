-- Akashic Layer 1 Official Lua Watchface for REDMI Watch 6 (432x514)
-- 1:1 Starry-Porcelain Yuuka-style layout + live dataman + cross-layer sprite_state.json + activity launcher
local lvgl = require("lvgl")
local dataman = require("dataman")
local fsRoot = SCRIPT_PATH or ""

local FONTS = { "MiSans-Demibold", "MiSans-Medium", "misansw_demibold", "misansw_Medium" }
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

local WEEK_NAMES = { [0]="周日", [1]="周一", [2]="周二", [3]="周三", [4]="周四", [5]="周五", [6]="周六" }

local MOOD_MAP = {
    daily_accompany = { hero = "hero_watchface.png", mini = "mini_happy.png" },
    happy           = { hero = "hero_happy.png",     mini = "mini_happy.png" },
    stretch         = { hero = "hero_stretch.png",   mini = "mini_stretch.png" },
    hungry          = { hero = "hero_hungry.png",    mini = "mini_hungry.png" },
    care            = { hero = "hero_care.png",      mini = "mini_care.png" },
    poke_shy        = { hero = "hero_poke_shy.png",  mini = "mini_poke_shy.png" },
    poke_pout       = { hero = "hero_poke_pout.png", mini = "mini_poke_pout.png" },
}

local BRIDGE_PATHS = {
    "//data/quickapp/files/com.akashic.wrist/sprite_state.json",
    "/data/quickapp/files/com.akashic.wrist/sprite_state.json",
    "/data/quickapp/com.akashic.wrist/files/sprite_state.json",
    "//data/app/com.akashic.wrist/files/sprite_state.json",
    "/data/data/com.akashic.wrist/files/sprite_state.json",
}

local actMod = nil
local actKeysStr = "none"
pcall(function()
    local ok, m = pcall(require, "activity")
    if ok and m ~= nil then
        actMod = m
        if type(m) == "table" then
            local ks = {}
            for k, v in pairs(m) do
                ks[#ks + 1] = tostring(k) .. ":" .. type(v):sub(1, 1)
            end
            table.sort(ks)
            actKeysStr = (#ks > 0) and table.concat(ks, ",") or "empty_tbl"
        else
            actKeysStr = type(m)
        end
    end
end)

local function tryLaunchQuickApp()
    if not actMod then return false, "no_act" end
    local pkg = "com.akashic.wrist"
    local uri = "hap://app/" .. pkg
    local candidates = {
        { "startQuickApp", pkg },
        { "launchQuickApp", pkg },
        { "openQuickApp", pkg },
        { "startApp", pkg },
        { "launchApp", pkg },
        { "openApp", pkg },
        { "startActivity", pkg },
        { "startActivity", uri },
        { "start", pkg },
        { "start", uri },
        { "open", pkg },
        { "launch", pkg },
    }
    if type(actMod) == "table" then
        for _, item in ipairs(candidates) do
            local fn = actMod[item[1]]
            if type(fn) == "function" then
                local ok, r = pcall(fn, item[2])
                if ok then return true, item[1] .. "(" .. tostring(r) .. ")" end
            end
        end
    elseif type(actMod) == "function" then
        local ok, r = pcall(actMod, pkg)
        if ok then return true, "call(" .. tostring(r) .. ")" end
    end
    return false, actKeysStr
end

local function readSpriteJson()
    for _, path in ipairs(BRIDGE_PATHS) do
        local ok, f = pcall(io.open, path, "r")
        if ok and f then
            local rok, content = pcall(function()
                local data = f:read(2048)
                f:close()
                return data
            end)
            if rok and type(content) == "string" and #content > 10 then
                local mood = content:match('"mood"%s*:%s*"([^"]+)"')
                local greet = content:match('"greet"%s*:%s*"([^"]+)"')
                local moodLabel = content:match('"mood_label"%s*:%s*"([^"]+)"')
                local face = content:match('"face"%s*:%s*"([^"]+)"')
                local unread = tonumber(content:match('"unread_count"%s*:%s*(%d+)')) or 0
                local sitMin = tonumber(content:match('"sit_minutes"%s*:%s*(%d+)'))
                local vitPct = tonumber(content:match('"vitality_pct"%s*:%s*(%d+)'))
                return {
                    mood = mood or "daily_accompany",
                    greet = greet or "在陪着你呀,记得喝水",
                    mood_label = moodLabel or "陪伴中",
                    face = face or "(*^_^*)",
                    unread_count = unread,
                    sit_minutes = sitMin,
                    vitality_pct = vitPct,
                }
            end
        end
    end
    return nil
end

local function buildWatchface()
    local root = lvgl.Object(nil, {
        w = lvgl.HOR_RES(), h = lvgl.VER_RES(),
        bg_color = 0xddd2fa, bg_opa = lvgl.OPA(100),
        border_width = 0, pad_all = 0,
    })
    root:clear_flag(lvgl.FLAG.SCROLLABLE)

    local face = lvgl.Object(root, {
        w = 432, h = 514, align = lvgl.ALIGN.CENTER,
        bg_opa = 0, border_width = 0, pad_all = 0, outline_width = 0,
    })
    face:clear_flag(lvgl.FLAG.SCROLLABLE)

    -- 1. Background skeleton (432x514 starry-porcelain 4 cards)
    lvgl.Image(face, { x = 0, y = 0, src = fsRoot .. "bg_v6.png" })

    -- 2. Main hero (246x246 sticker white-outline, breaks out top edge)
    local imgHero = lvgl.Image(face, { x = 144, y = 62, src = fsRoot .. "hero_watchface.png" })

    -- 3. Foreground porcelain time plaque + live HH:MM
    lvgl.Image(face, { x = 10, y = 238, src = fsRoot .. "time_frost.png" })
    local lblTime = face:Label {
        x = 18, y = 246, w = 188, h = 64,
        text = "12:00", text_color = 0x180e36,
        text_font = getFont(58),
    }

    -- 4. Top-left battery & dynamic greet card
    local lblBatt = face:Label {
        x = 60, y = 20, w = 152, h = 24,
        text = "电量: --%", text_color = 0x46328a,
        text_font = getFont(18),
    }
    local lblGreet = face:Label {
        x = 60, y = 46, w = 156, h = 24,
        text = "在陪着你呀,记得喝水", text_color = 0x180e36,
        text_font = getFont(16),
    }

    -- 5. Top-right circular badge + avatar
    lvgl.Image(face, { x = 300, y = 2, src = fsRoot .. "badge_ring.png" })
    local imgBadge = lvgl.Image(face, { x = 315, y = 17, src = fsRoot .. "mini_happy.png" })

    -- 6. Bottom-left mood + mini avatar + date & seconds
    face:Label {
        x = 42, y = 338, w = 90, h = 20,
        text = "当前心情", text_color = 0x5d4c9c,
        text_font = getFont(15),
    }
    local lblMood = face:Label {
        x = 42, y = 360, w = 96, h = 26,
        text = "陪伴中", text_color = 0x180e36,
        text_font = getFont(22),
    }
    local lblFace = face:Label {
        x = 42, y = 392, w = 96, h = 22,
        text = "(*^_^*)", text_color = 0x46328a,
        text_font = getFont(17),
    }
    local imgMini = lvgl.Image(face, { x = 136, y = 342, src = fsRoot .. "mini_happy.png" })

    local lblWeek = face:Label {
        x = 42, y = 434, w = 104, h = 22,
        text = "今天 周二", text_color = 0x2a1d54,
        text_font = getFont(17),
    }
    local lblDate = face:Label {
        x = 42, y = 460, w = 104, h = 22,
        text = "12月08日", text_color = 0x46328a,
        text_font = getFont(16),
    }
    local lblSec = face:Label {
        x = 148, y = 448, w = 52, h = 30,
        text = "00S", text_color = 0x46328a,
        text_font = getFont(22),
    }

    -- 7. Right-middle 2x2 health card (4 standalone 18x18 PNG icons + live values)
    lvgl.Image(face, { x = 236, y = 342, src = fsRoot .. "ic_heart.png" })
    local lblHr = face:Label {
        x = 258, y = 340, w = 52, h = 22,
        text = "--", text_color = 0x180e36,
        text_font = getFont(17),
    }
    lvgl.Image(face, { x = 314, y = 342, src = fsRoot .. "ic_step.png" })
    local lblStep = face:Label {
        x = 336, y = 340, w = 64, h = 22,
        text = "--", text_color = 0x180e36,
        text_font = getFont(17),
    }
    lvgl.Image(face, { x = 236, y = 371, src = fsRoot .. "ic_clock.png" })
    local lblSit = face:Label {
        x = 258, y = 369, w = 52, h = 22,
        text = "--", text_color = 0x180e36,
        text_font = getFont(17),
    }
    lvgl.Image(face, { x = 314, y = 371, src = fsRoot .. "ic_water.png" })
    local lblVit = face:Label {
        x = 336, y = 369, w = 60, h = 22,
        text = "--", text_color = 0x180e36,
        text_font = getFont(17),
    }

    -- 8. Bottom-right dual shortcut labels + unread badge
    face:Label {
        x = 254, y = 463, w = 44, h = 20,
        text = "饿了", text_color = 0xffffff,
        text_font = getFont(14),
    }
    face:Label {
        x = 338, y = 463, w = 44, h = 20,
        text = "提醒", text_color = 0xffffff,
        text_font = getFont(14),
    }
    local badgeObj = lvgl.Object(face, {
        x = 374, y = 411, w = 24, h = 24,
        radius = 12, bg_color = 0xff4468, bg_opa = lvgl.OPA(100),
        border_width = 2, border_color = 0xffffff, pad_all = 0,
    })
    local lblUnread = badgeObj:Label {
        align = lvgl.ALIGN.CENTER,
        text = "1", text_color = 0xffffff,
        text_font = getFont(13),
    }
    badgeObj:add_flag(lvgl.FLAG.HIDDEN)

    -- Hidden toast pill (only appears briefly when inspecting activity API)
    local toastObj = lvgl.Object(face, {
        x = 24, y = 486, w = 384, h = 24,
        radius = 12, bg_color = 0x180e36, bg_opa = lvgl.OPA(85),
        border_width = 0, pad_all = 0,
    })
    local lblToast = toastObj:Label {
        align = lvgl.ALIGN.CENTER,
        text = "", text_color = 0xffffff,
        text_font = getFont(13),
    }
    toastObj:add_flag(lvgl.FLAG.HIDDEN)

    -- State tracking
    local curSprite = nil
    local pokeCount = 0
    local pokeRestoreAt = 0
    local toastHideAt = 0
    local curHeroSrc = "hero_watchface.png"
    local curMiniSrc = "mini_happy.png"

    local function showToast(msg)
        lblToast:set({ text = tostring(msg):sub(1, 44) })
        toastObj:clear_flag(lvgl.FLAG.HIDDEN)
        toastHideAt = os.time() + 4
    end

    local function setHero(heroFile, miniFile)
        if heroFile ~= curHeroSrc then
            curHeroSrc = heroFile
            imgHero:set({ src = fsRoot .. heroFile })
        end
        if miniFile ~= curMiniSrc then
            curMiniSrc = miniFile
            imgMini:set({ src = fsRoot .. miniFile })
            imgBadge:set({ src = fsRoot .. miniFile })
        end
    end

    local function applySprite(sp)
        if not sp then return end
        local assets = MOOD_MAP[sp.mood] or MOOD_MAP.daily_accompany
        setHero(assets.hero, assets.mini)
        lblGreet:set({ text = sp.greet })
        lblMood:set({ text = sp.mood_label })
        lblFace:set({ text = sp.face })
        if sp.sit_minutes ~= nil then
            lblSit:set({ text = tostring(sp.sit_minutes) .. "m" })
        end
        if sp.vitality_pct ~= nil then
            lblVit:set({ text = tostring(sp.vitality_pct) .. "%" })
        end
        if sp.unread_count and sp.unread_count > 0 then
            lblUnread:set({ text = tostring(sp.unread_count) })
            badgeObj:clear_flag(lvgl.FLAG.HIDDEN)
        else
            badgeObj:add_flag(lvgl.FLAG.HIDDEN)
        end
    end

    local function syncBridge()
        local sp = readSpriteJson()
        if sp then
            curSprite = sp
            if pokeRestoreAt == 0 then
                applySprite(sp)
            end
        end
    end

    -- Invisible hit areas for clean touch UX
    local function makeHit(x, y, w, h, cb)
        local hit = lvgl.Object(face, {
            x = x, y = y, w = w, h = h,
            bg_opa = 0, border_width = 0, pad_all = 0, outline_width = 0,
        })
        hit:clear_flag(lvgl.FLAG.SCROLLABLE)
        hit:add_flag(lvgl.FLAG.CLICKABLE)
        hit:onevent(lvgl.EVENT.CLICKED, function() pcall(cb) end)
        return hit
    end

    -- Top-left card: manual refresh JSON
    makeHit(46, 14, 180, 64, function()
        syncBridge()
        showToast("已刷新状态 · ACT:" .. actKeysStr)
    end)

    -- Hero area: cute poke interaction (restores after 3s)
    makeHit(160, 74, 240, 236, function()
        pokeCount = pokeCount + 1
        if pokeCount % 2 == 1 then
            setHero("hero_poke_shy.png", "mini_poke_shy.png")
            lblMood:set({ text = "害羞啦" })
            lblFace:set({ text = "(*////*)" })
            lblGreet:set({ text = "别戳啦,我在呢~" })
        else
            setHero("hero_poke_pout.png", "mini_poke_pout.png")
            lblMood:set({ text = "鼓脸气气" })
            lblFace:set({ text = "(>_<)" })
            lblGreet:set({ text = "再戳就不提醒你啦" })
        end
        pokeRestoreAt = os.time() + 3
    end)

    -- Bottom-right shortcuts: try activity launch -> com.akashic.wrist
    makeHit(222, 408, 180, 86, function()
        local ok, info = tryLaunchQuickApp()
        if not ok then
            showToast("ACT:" .. tostring(info))
        end
    end)

    -- Dataman subscriptions (strictly top-level, non-nested)
    local hourVal, minVal, monVal, dayVal = 12, 0, 12, 8
    local function updateClock()
        lblTime:set({ text = string.format("%02d:%02d", hourVal, minVal) })
    end
    local function updateDate()
        lblDate:set({ text = string.format("%02d月%02d日", monVal, dayVal) })
    end

    pcall(function()
        dataman.subscribe("timeHour", lblTime, function(_, v)
            if type(v) == "number" and v >= 0 then
                local h = v // 256
                if h >= 0 and h <= 23 then hourVal = h; updateClock() end
            end
        end)
        dataman.subscribe("timeMinute", lblTime, function(_, v)
            if type(v) == "number" and v >= 0 then
                local m = v // 256
                if m >= 0 and m <= 59 then minVal = m; updateClock() end
            end
        end)
        dataman.subscribe("timeSecond", lblSec, function(_, v)
            if type(v) == "number" and v >= 0 then
                local s = v // 256
                if s >= 0 and s <= 59 then lblSec:set({ text = string.format("%02dS", s) }) end
            end
        end)
        dataman.subscribe("dateMonth", lblDate, function(_, v)
            if type(v) == "number" and v >= 256 then
                local mo = v // 256
                if mo >= 1 and mo <= 12 then monVal = mo; updateDate() end
            end
        end)
        dataman.subscribe("dateDay", lblDate, function(_, v)
            if type(v) == "number" and v >= 256 then
                local da = v // 256
                if da >= 1 and da <= 31 then dayVal = da; updateDate() end
            end
        end)
        dataman.subscribe("dateWeek", lblWeek, function(_, v)
            if type(v) == "number" and v >= 0 then
                local wk = v // 256
                if WEEK_NAMES[wk] then lblWeek:set({ text = "今天 " .. WEEK_NAMES[wk] }) end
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
                if hr > 0 and hr <= 240 then lblHr:set({ text = tostring(hr) }) end
            end
        end)
        dataman.subscribe("healthStepCount", lblStep, function(_, v)
            if type(v) == "number" and v >= 0 then
                local st = v // 256
                if st >= 0 and st <= 200000 then lblStep:set({ text = tostring(st) }) end
            end
        end)
    end)

    -- 1s lightweight timer for poke restore / toast dismiss / 30s bridge refresh
    local tickCount = 0
    local timer = lvgl.Timer {
        period = 1000, repeat_count = -1,
        cb = function()
            local now = os.time()
            tickCount = tickCount + 1
            if pokeRestoreAt > 0 and now >= pokeRestoreAt then
                pokeRestoreAt = 0
                if curSprite then
                    applySprite(curSprite)
                else
                    setHero("hero_watchface.png", "mini_happy.png")
                    lblMood:set({ text = "陪伴中" })
                    lblFace:set({ text = "(*^_^*)" })
                    lblGreet:set({ text = "在陪着你呀,记得喝水" })
                end
            end
            if toastHideAt > 0 and now >= toastHideAt then
                toastHideAt = 0
                toastObj:add_flag(lvgl.FLAG.HIDDEN)
            end
            if tickCount % 30 == 0 then
                pcall(syncBridge)
            end
        end,
    }

    syncBridge()

    function ScreenStateChangedCB(previous, current, reason)
        if current == "ON" and previous ~= "ON" then
            pcall(function() timer:resume() end)
            pcall(syncBridge)
        elseif current ~= "ON" then
            pcall(function() timer:pause() end)
        end
    end
end

pcall(buildWatchface)
