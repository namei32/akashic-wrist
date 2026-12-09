-- Akashic Layer 1 Minimal Big-Hero Starry Watchface v2 for REDMI Watch 6 (432x514)
-- Pure visual companion: enlarged 296x296 hero, airy starry night frame,
-- streamlined 3 porcelain cards (battery+greet, mood+date, heart+steps), zero fake buttons.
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
    daily_accompany = { hero = "wf_hero_watchface.png", mini = "mini_happy.png" },
    happy           = { hero = "wf_hero_happy.png",     mini = "mini_happy.png" },
    stretch         = { hero = "wf_hero_stretch.png",   mini = "mini_stretch.png" },
    hungry          = { hero = "wf_hero_hungry.png",    mini = "mini_hungry.png" },
    care            = { hero = "wf_hero_care.png",      mini = "mini_care.png" },
    poke_shy        = { hero = "wf_hero_poke_shy.png",  mini = "mini_poke_shy.png" },
    poke_pout       = { hero = "wf_hero_poke_pout.png", mini = "mini_poke_pout.png" },
}

local BRIDGE_PATHS = {
    "//data/quickapp/files/com.akashic.wrist/sprite_state.json",
    "/data/quickapp/files/com.akashic.wrist/sprite_state.json",
    "/data/quickapp/com.akashic.wrist/files/sprite_state.json",
    "//data/app/com.akashic.wrist/files/sprite_state.json",
    "/data/data/com.akashic.wrist/files/sprite_state.json",
}

local vibMod = nil
pcall(function()
    local ok, m = pcall(require, "vibrator")
    if ok and m ~= nil then
        vibMod = m
    end
end)

local function vibrateTap()
    if not vibMod then return end
    pcall(function()
        if type(vibMod.start) == "function" then
            local ok = pcall(vibMod.start, { mode = "short" })
            if not ok then
                pcall(vibMod.start, 1)
            end
        end
    end)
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
                return {
                    mood = mood or "daily_accompany",
                    greet = greet or "在陪着你呀,记得喝水",
                    mood_label = moodLabel or "陪伴中",
                    face = face or "(*^_^*)",
                    unread_count = unread,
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

    -- 1. Airy Starry-Porcelain Minimal Background (432x514, 3 crisp cards, zero fake shortcuts)
    lvgl.Image(face, { x = 0, y = 0, src = fsRoot .. "wf_bg_v2.png" })

    -- 2. Enlarged 296x296 Hero Sprite (breaks top edge of starry frame cleanly)
    local imgHero = lvgl.Image(face, { x = 132, y = 70, src = fsRoot .. "wf_hero_watchface.png" })

    -- 3. Porcelain Time Plaque docked at bottom-left of starry frame + crisp HH:MM
    lvgl.Image(face, { x = 10, y = 300, src = fsRoot .. "wf_time_frost_v2.png" })
    local lblTime = face:Label {
        x = 18, y = 308, w = 188, h = 64,
        text = "12:00", text_color = 0x180e36,
        text_font = getFont(58),
    }

    -- 4. Top-left card: Battery + Greeting (x=44, y=14, w=214, h=60)
    local lblBatt = face:Label {
        x = 58, y = 19, w = 186, h = 22,
        text = "电量: --%", text_color = 0x46328a,
        text_font = getFont(17),
    }
    local lblGreet = face:Label {
        x = 58, y = 44, w = 188, h = 24,
        text = "在陪着你呀,记得喝水", text_color = 0x180e36,
        text_font = getFont(16),
    }

    -- 5. Top-right circular badge + subtle unread dot
    lvgl.Image(face, { x = 312, y = 2, src = fsRoot .. "badge_ring.png" })
    local imgBadge = lvgl.Image(face, { x = 327, y = 17, src = fsRoot .. "mini_happy.png" })
    local dotUnread = lvgl.Object(face, {
        x = 382, y = 16, w = 14, h = 14,
        radius = 7, bg_color = 0xff4468, bg_opa = lvgl.OPA(100),
        border_width = 2, border_color = 0xffffff, pad_all = 0,
    })
    dotUnread:add_flag(lvgl.FLAG.HIDDEN)

    -- 6. Bottom-left card: Mood + Date (x=28, y=390, w=198, h=104)
    local lblMood = face:Label {
        x = 44, y = 404, w = 96, h = 28,
        text = "陪伴中", text_color = 0x180e36,
        text_font = getFont(22),
    }
    local lblFace = face:Label {
        x = 136, y = 410, w = 80, h = 22,
        text = "(*^_^*)", text_color = 0x5d4c9c,
        text_font = getFont(15),
    }
    local lblDate = face:Label {
        x = 44, y = 456, w = 114, h = 24,
        text = "12月09日", text_color = 0x2a1d54,
        text_font = getFont(17),
    }
    local lblWeek = face:Label {
        x = 160, y = 457, w = 54, h = 22,
        text = "周三", text_color = 0x5d4c9c,
        text_font = getFont(16),
    }

    -- 7. Bottom-right card: Live Heart Rate + Steps (x=236, y=390, w=168, h=104)
    lvgl.Image(face, { x = 254, y = 405, src = fsRoot .. "wf_ic_heart.png" })
    local lblHr = face:Label {
        x = 284, y = 401, w = 68, h = 28,
        text = "--", text_color = 0x180e36,
        text_font = getFont(24),
    }
    face:Label {
        x = 348, y = 410, w = 44, h = 18,
        text = "bpm", text_color = 0x6b5a9e,
        text_font = getFont(13),
    }

    lvgl.Image(face, { x = 254, y = 456, src = fsRoot .. "wf_ic_step.png" })
    local lblStep = face:Label {
        x = 284, y = 452, w = 82, h = 28,
        text = "--", text_color = 0x180e36,
        text_font = getFont(22),
    }
    face:Label {
        x = 368, y = 460, w = 24, h = 18,
        text = "步", text_color = 0x6b5a9e,
        text_font = getFont(13),
    }

    -- State tracking
    local curSprite = nil
    local pokeCount = 0
    local pokeRestoreAt = 0
    local curHeroSrc = "wf_hero_watchface.png"
    local curMiniSrc = "mini_happy.png"

    local function setHero(heroFile, miniFile)
        if heroFile ~= curHeroSrc then
            curHeroSrc = heroFile
            imgHero:set({ src = fsRoot .. heroFile })
        end
        if miniFile ~= curMiniSrc then
            curMiniSrc = miniFile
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
        if sp.unread_count and sp.unread_count > 0 then
            dotUnread:clear_flag(lvgl.FLAG.HIDDEN)
        else
            dotUnread:add_flag(lvgl.FLAG.HIDDEN)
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

    -- Top-left card tap: silent haptic refresh from sprite_state.json
    makeHit(44, 14, 214, 60, function()
        vibrateTap()
        syncBridge()
    end)

    -- Enlarged hero poke interaction: cute shy/pout/happy cycle with haptic tap
    makeHit(140, 82, 276, 286, function()
        vibrateTap()
        pokeCount = pokeCount + 1
        local m = pokeCount % 3
        if m == 1 then
            setHero("wf_hero_poke_shy.png", "mini_poke_shy.png")
            lblMood:set({ text = "害羞啦" })
            lblFace:set({ text = "(*////*)" })
            lblGreet:set({ text = "别戳啦,我在呢~" })
        elseif m == 2 then
            setHero("wf_hero_poke_pout.png", "mini_poke_pout.png")
            lblMood:set({ text = "鼓脸气气" })
            lblFace:set({ text = "(>_<)" })
            lblGreet:set({ text = "再戳就不理你啦" })
        else
            setHero("wf_hero_happy.png", "mini_happy.png")
            lblMood:set({ text = "开心贴贴" })
            lblFace:set({ text = "(^o^)/" })
            lblGreet:set({ text = "嘿嘿,今天也要顺利" })
        end
        pokeRestoreAt = os.time() + 3
    end)

    -- Live dataman subscriptions (top-level only)
    local hourVal, minVal, monVal, dayVal = 12, 0, 12, 9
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
                if WEEK_NAMES[wk] then lblWeek:set({ text = WEEK_NAMES[wk] }) end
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
                    setHero("wf_hero_watchface.png", "mini_happy.png")
                    lblMood:set({ text = "陪伴中" })
                    lblFace:set({ text = "(*^_^*)" })
                    lblGreet:set({ text = "在陪着你呀,记得喝水" })
                end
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
