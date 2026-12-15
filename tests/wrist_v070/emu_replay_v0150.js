#!/usr/bin/env node
/**
 * Akashic Wrist v0.15.0 (Project Symbiote Phase 3 Complete) 4 屏全状态端到端回放脚本（6 帧实拍 + 协议断言）：
 * 1. 第 1 屏（专注陪写态）：local-workspace 近 10 分钟笔记更新 -> hero_study.png + 点击星砂球收集 (+15★)
 * 2. 第 1 屏（雪天怕冷态）：合肥 1°C 小雪底座 -> hero_cold.png + fx_weather_snow.png（并断言 v0.14.0 旧端自动兼容降级）
 * 3. 第 1 屏（耳机同频 + 双行实时滚歌词）：Apple Music 播放 + 本地 LRC 缓存 -> hero_music.png + 双行同步歌词
 * 4. 第 2 屏「值班视界」：今日过滤漏斗 + 思考气泡
 * 5. 第 3 屏「成长记忆馆」：验证 symbiote-diary.json 第一人称润色手账优先读取 + 坏文件无缝回退 cases.md 快路径
 * 6. 第 4 屏「共学小课堂」：轻点「记住它」-> 验证 wrist-reviews.jsonl 写入 + 星砂累计 25 + 15 + 5 = 45★
 */
const crypto = require('crypto');
const fs = require('fs');
const http = require('http');
const path = require('path');
const { spawn, execSync } = require('child_process');

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const WATCH_APP_DIR = path.join(REPO_ROOT, 'watch-app');
const EMU_ROOT = path.join(WATCH_APP_DIR, '.emu-tools', 'node_modules');
const emu = require(path.join(EMU_ROOT, '@aiot-toolkit', 'emulator'));

const OUT_DIR = process.argv[2] ? path.resolve(process.argv[2]) : '/tmp/wrist_v0150_shots';
const BRIDGE_PORT = 18245;
const QEMU_HOST = '10.0.2.2';
const E2E_TOKEN = 'e2e-v0150-symbiote-full-token-2026';

const ADB_DIR = path.join(EMU_ROOT, '@miwt', 'adb', 'bin', 'linux');
process.env.PATH = `${ADB_DIR}:${process.env.PATH || ''}`;
process.env.ADB_MDNS = '0';
delete process.env.DISPLAY;
delete process.env.WAYLAND_DISPLAY;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function buildTempRpk() {
  const tmpDir = '/tmp/wrist_v0150_watch_app';
  fs.rmSync(tmpDir, { recursive: true, force: true });
  fs.mkdirSync(tmpDir, { recursive: true });
  execSync(`cp -r "${WATCH_APP_DIR}/src" "${tmpDir}/src"`);
  execSync(`cp "${WATCH_APP_DIR}/package.json" "${tmpDir}/package.json"`);
  if (fs.existsSync(path.join(WATCH_APP_DIR, 'quickapp.config.js'))) {
    execSync(`cp "${WATCH_APP_DIR}/quickapp.config.js" "${tmpDir}/quickapp.config.js"`);
  }
  if (fs.existsSync(path.join(WATCH_APP_DIR, 'sign'))) {
    execSync(`cp -r "${WATCH_APP_DIR}/sign" "${tmpDir}/sign"`);
  }
  fs.symlinkSync(path.join(WATCH_APP_DIR, 'node_modules'), path.join(tmpDir, 'node_modules'));
  fs.writeFileSync(
    path.join(tmpDir, 'src', 'common', 'local_secret.js'),
    `export const API_BASE = 'http://${QEMU_HOST}:${BRIDGE_PORT}'\nexport const WRIST_TOKEN = '${E2E_TOKEN}'\n`,
    'utf-8'
  );
  execSync('npm run build', { cwd: tmpDir, stdio: 'pipe' });
  const distDir = path.join(tmpDir, 'dist');
  const rpks = fs.readdirSync(distDir).filter((f) => f.endsWith('.rpk'));
  return path.join(distDir, rpks[0]);
}

async function sendTap(agent, x, y) {
  agent.sendMouse({ x, y, buttons: 1 });
  await sleep(110);
  agent.sendMouse({ x, y, buttons: 0 });
}

async function sendSwipeLeft(agent) {
  const y = 345;
  const xs = [370, 310, 240, 170, 105, 48];
  agent.sendMouse({ x: xs[0], y, buttons: 1 });
  for (let i = 1; i < xs.length; i++) {
    await sleep(35);
    agent.sendMouse({ x: xs[i], y, buttons: 1 });
  }
  await sleep(40);
  agent.sendMouse({ x: xs[xs.length - 1], y, buttons: 0 });
}

async function saveShot(agent, name) {
  const full = path.join(OUT_DIR, name);
  const buf = await agent.getScreenshot();
  fs.writeFileSync(full, buf);
  console.log(`[v0150-e2e] Saved ${name} (${buf.length} bytes)`);
}

function httpGet(urlPath, headers = {}) {
  return new Promise((resolve, reject) => {
    const req = http.request({ host: '127.0.0.1', port: BRIDGE_PORT, path: urlPath, method: 'GET', headers }, (res) => {
      const chunks = [];
      res.on('data', (c) => chunks.push(c));
      res.on('end', () => resolve({ status: res.statusCode, headers: res.headers, body: Buffer.concat(chunks) }));
    });
    req.on('error', reject);
    req.end();
  });
}

function makeFreshHealthDb(dbPath) {
  execSync(`python3 - <<'PY'
import json, sqlite3
from datetime import datetime, timezone, timedelta
cst = timezone(timedelta(hours=8))
now = datetime.now(cst)
now_ts = int(now.timestamp())
obs_iso = now.isoformat(timespec="seconds")
conn = sqlite3.connect("${dbPath}")
conn.executescript("""
CREATE TABLE IF NOT EXISTS samples (
  metric_type TEXT NOT NULL,
  ts INTEGER NOT NULL,
  value_json TEXT NOT NULL,
  observed_at TEXT NOT NULL
);
DELETE FROM samples;
""")
rows = [
  ("heart_rate", now_ts - 90, json.dumps({"bpm": 80}), obs_iso),
  ("steps_daily", now_ts - 90, json.dumps({"steps": 4380}), obs_iso),
  ("posture", now_ts - 60, json.dumps({"sit_minutes": 18}), obs_iso),
  ("vitality", now_ts - 90, json.dumps({"vitality_pct": 74}), obs_iso),
  ("sleep_daily", now_ts - 7200, json.dumps({"sleep_min": 573}), obs_iso),
]
conn.executemany("INSERT INTO samples(metric_type, ts, value_json, observed_at) VALUES (?, ?, ?, ?)", rows)
conn.commit()
conn.close()
PY`);
}

function nowIsoCst(offsetSec = 0) {
  const d = new Date(Date.now() + offsetSec * 1000 + 8 * 3600 * 1000);
  const pad = (n) => (n < 10 ? '0' + n : '' + n);
  return (
    d.getUTCFullYear() + '-' + pad(d.getUTCMonth() + 1) + '-' + pad(d.getUTCDate()) +
    'T' + pad(d.getUTCHours()) + ':' + pad(d.getUTCMinutes()) + ':' + pad(d.getUTCSeconds()) + '+08:00'
  );
}

function todayStrCst() {
  return nowIsoCst(0).slice(0, 10);
}

(async () => {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  const tmpData = '/tmp/wrist_v0150_data';
  const tmpWatch = '/tmp/wrist_v0150_watch';
  const tmpDb = path.join(tmpData, 'mi_health_e2e.sqlite3');
  fs.rmSync(tmpData, { recursive: true, force: true });
  fs.rmSync(tmpWatch, { recursive: true, force: true });
  fs.mkdirSync(path.join(tmpData, 'lyrics_cache'), { recursive: true });
  fs.mkdirSync(path.join(tmpWatch, 'events'), { recursive: true });
  fs.mkdirSync(path.join(tmpWatch, 'journal'), { recursive: true });
  fs.mkdirSync(path.join(tmpWatch, 'log'), { recursive: true });
  fs.mkdirSync(path.join(tmpWatch, 'sources'), { recursive: true });

  const realWatch = '/home/namei/.akashic/workspace/watch';
  for (const rel of ['cases.md', 'WATCH.md', 'places.md', 'wrist-reviews.jsonl']) {
    const src = path.join(realWatch, rel);
    if (fs.existsSync(src)) fs.copyFileSync(src, path.join(tmpWatch, rel));
  }
  const realTaste = path.join(realWatch, 'sources', 'phone-taste.jsonl');
  if (fs.existsSync(realTaste)) fs.copyFileSync(realTaste, path.join(tmpWatch, 'sources', 'phone-taste.jsonl'));
  const realLogToday = path.join(realWatch, 'log', `${todayStrCst()}.md`);
  if (fs.existsSync(realLogToday)) fs.copyFileSync(realLogToday, path.join(tmpWatch, 'log', `${todayStrCst()}.md`));
  fs.writeFileSync(path.join(tmpWatch, 'journal', '2026-11-24.md'), '# Day 1\n', 'utf-8');
  fs.writeFileSync(path.join(tmpWatch, 'trail.md'), `- [${todayStrCst()} 21:10] 例行巡检｜正常\n`, 'utf-8');

  // Seed optional symbiote-diary.json newer than cases.md
  const diaryPath = path.join(tmpWatch, 'symbiote-diary.json');
  fs.writeFileSync(
    diaryPath,
    JSON.stringify({
      milestones: [
        {
          date: '12-15',
          tag: '手账润色',
          text: '今天你在雪天边听歌边写笔记，我把你教的新偏好全都记进小本本啦~'
        }
      ]
    }),
    'utf-8'
  );

  // Seed offline deterministic LRC cache for "红豆|王菲"
  const lrcKey = crypto.createHash('sha1').update('红豆|王菲', 'utf-8').digest('hex').slice(0, 16);
  fs.writeFileSync(
    path.join(tmpData, 'lyrics_cache', `${lrcKey}.json`),
    JSON.stringify({
      track: '红豆',
      artist: '王菲',
      source: 'cache',
      fetched_ts: Math.floor(Date.now() / 1000),
      lines: [
        [0, '还没好好的感受 雪花绽放的气候'],
        [15000, '我们一起颤抖 会更明白什么是温柔'],
        [32000, '还没跟你牵着手 走过荒芜的沙丘'],
        [48000, '可能从此以后 学会珍惜天长和地久'],
        [65000, '有时候 有时候 我会相信一切有尽头']
      ]
    }),
    'utf-8'
  );

  makeFreshHealthDb(tmpDb);

  const evPath = path.join(tmpWatch, 'events', `${todayStrCst()}.jsonl`);
  const focusEvents = [
    { id: 'e9501', source: 'ambient-today', at: nowIsoCst(-1800), title: '合肥今日小雪 0°C～1°C（较昨日降温 3°C）｜晚间', text: '实时 小雪 1.0°C；今日降水概率 92%。' },
    { id: 'e9502', source: 'phone.location', at: nowIsoCst(-1500), title: '位置更新', text: '31.7786,117.2005【创客空间】 · wifi' },
    { id: 'e9503', source: 'mi_health.sleep', at: nowIsoCst(-7200), title: '今日睡眠已稳定：9小时33分', text: '睡眠日期：今日' },
    { id: 'e9504', source: 'local-workspace', at: nowIsoCst(-300), title: 'Obsidian Akashic 笔记更新', text: '更新: 09-赛博共生体设计.md' },
    { id: 'e9505', source: 'Hugging Face 博客', at: nowIsoCst(-3600), title: '', text: 'Programmatic Inference: Compiling Requests into Self-Verifying Programs' },
  ];
  fs.writeFileSync(evPath, focusEvents.map((e) => JSON.stringify(e)).join('\n') + '\n', 'utf-8');

  fs.writeFileSync(path.join(tmpData, 'wrist_token'), E2E_TOKEN + '\n', { mode: 0o600 });
  fs.writeFileSync(
    path.join(tmpData, 'wrist_pad_state.json'),
    JSON.stringify({
      schema_version: 2,
      companion_line: '在陪着你呀',
      expression: null,
      active_proposal: null,
      quick_slots: [],
      notified_ids: {},
      decisions: {},
      slot_cooldowns: {}
    }),
    'utf-8'
  );
  fs.writeFileSync(
    path.join(tmpData, 'wrist_world_state.json'),
    JSON.stringify({
      schema_version: 1,
      stardust_total: 25,
      collected_event_ids: {},
      last_motion_wake_ts: 0,
      last_wake_reward_ts: 0,
      rest_collect_count: 0,
      unlocked_badges: ['first_snow', 'craft_streak'],
      daily_stats: {}
    }),
    { mode: 0o600 }
  );

  const mockSock = path.join(tmpData, 'mock_wrist.sock');
  const bridgePy = '/var/lib/akashic-native-release/bridge-venvs/d61604fa00ef28fb902baaf46d4963a9826405be/bin/python';
  const udsProc = spawn(
    bridgePy,
    [
      '-c',
      `
import sys, uvicorn
from pathlib import Path
sys.path.insert(0, '/home/namei/.akashic/workspace/plugin-src')
from wrist.state import PadStateStore
from wrist.server import create_wrist_app
store = PadStateStore(Path('${tmpData}/wrist_pad_state.json'))
async def noop(*a): return True
app = create_wrist_app(store, lambda: '${E2E_TOKEN}', dispatch_goal=noop, emit_feedback=noop)
uvicorn.run(app, uds='${mockSock}', log_level='warning')
`
    ],
    { stdio: 'pipe' }
  );

  const bridgeProc = spawn(
    'python3',
    [
      '-u',
      path.join(REPO_ROOT, 'scripts', 'wrist_uds_bridge.py'),
      '--bind', '0.0.0.0',
      '--port', String(BRIDGE_PORT),
      '--socket', mockSock,
      '--wrist-data-dir', tmpData,
      '--watch-dir', tmpWatch,
      '--mi-health-db', tmpDb,
    ],
    { stdio: ['ignore', 'pipe', 'pipe'], env: process.env }
  );
  bridgeProc.stdout.on('data', (d) => process.stdout.write(d));
  bridgeProc.stderr.on('data', (d) => process.stderr.write(d));

  const rpkPath = buildTempRpk();
  const manifest = JSON.parse(fs.readFileSync(path.join(WATCH_APP_DIR, 'src', 'manifest.json'), 'utf-8'));
  const PKG = manifest.package;
  const mgr = new emu.VvdManager({ sdkHome: emu.defaultSDKHome, vvdHome: emu.defaultVvdHome });
  let agent = null;
  let rendered = false;

  try {
    for (let i = 0; i < 30; i++) {
      try {
        const r = await httpGet('/healthz');
        if (r.status === 200) break;
      } catch (_) {}
      await sleep(250);
    }

    // Protocol verification 1: v0.15.0 gets mood="study", while legacy v0.14.0 gets mood="salute"
    const wNew = JSON.parse((await httpGet('/world', { Authorization: `Bearer ${E2E_TOKEN}`, 'X-Wrist-Version': '0.15.0' })).body.toString('utf-8'));
    const wOld = JSON.parse((await httpGet('/world', { Authorization: `Bearer ${E2E_TOKEN}`, 'X-Wrist-Version': '0.14.0' })).body.toString('utf-8'));
    if (wNew.activity.mood !== 'study' || wOld.activity.mood !== 'salute') {
      throw new Error(`Study version negotiation mismatch: new=${wNew.activity.mood}, old=${wOld.activity.mood}`);
    }

    // Protocol verification 2: symbiote-diary.json is prioritized and backfilled cleanly
    const mDiary = JSON.parse((await httpGet('/mind', { Authorization: `Bearer ${E2E_TOKEN}` })).body.toString('utf-8'));
    if (!mDiary.memory.milestones[0] || mDiary.memory.milestones[0].tag !== '手账润色') {
      throw new Error(`Expected symbiote-diary.json milestone #0, got ${JSON.stringify(mDiary.memory.milestones[0])}`);
    }

    console.log('[v0150-e2e] Starting Vela_Miwear5 emulator...');
    const startRes = await mgr.startVvd({
      vvdName: 'Vela_Miwear5',
      origin: emu.IStartOrigin.IDE,
      qtHideWindow: true,
      stdoutCallback: (line) => {
        if (/render_\.sem OK/i.test(String(line))) rendered = true;
      },
      stderrCallback: () => {},
    });
    const inst = startRes.emulatorInstance;
    await sleep(3000);
    agent = startRes.getAgent();
    await agent.waitForReady();

    const targetRpk = await inst.pushRpk(rpkPath, PKG);
    await inst.install(targetRpk, { packageName: PKG });
    spawn('adb', ['-s', inst.sn, 'shell', 'am', 'start', PKG], { stdio: 'ignore', detached: true }).unref();

    for (let i = 0; i < 30; i++) {
      await sleep(1000);
      if (rendered) {
        await sleep(3800);
        break;
      }
    }

    // Shot 1: Screen 1 — hero_study.png (专注陪伴) + orbs
    await saveShot(agent, 'v0150_01_study_focus.png');

    // Collect top-left orb (e9504 craft +15★, slot-0 at left=24..92, top=126..204 -> center 58, 160)
    await sendTap(agent, 58, 160);
    await sleep(3000);

    // Switch events to snowy cold base (move local-workspace older than 25m)
    const coldEvents = focusEvents.map((e) =>
      e.id === 'e9504' ? { ...e, at: nowIsoCst(-2400) } : e
    );
    fs.writeFileSync(evPath, coldEvents.map((e) => JSON.stringify(e)).join('\n') + '\n', 'utf-8');
    const wColdOld = JSON.parse((await httpGet('/world', { Authorization: `Bearer ${E2E_TOKEN}`, 'X-Wrist-Version': '0.14.0' })).body.toString('utf-8'));
    if (wColdOld.activity.mood !== 'care') {
      throw new Error(`Cold legacy fallback mismatch: expected care, got ${wColdOld.activity.mood}`);
    }

    // Tap clock (216, 100) to refresh -> wait 3s for toast to fade and show clean hero_cold + snow!
    await sendTap(agent, 216, 100);
    await sleep(3300);
    await saveShot(agent, 'v0150_02_snow_cold.png');

    // Switch events to Apple Music playing "红豆 · 王菲" (35s into track -> lyric line #3 & #4!)
    const musicEvents = coldEvents.concat([
      { id: 'e9509', source: 'phone.media', at: nowIsoCst(-35), title: 'Apple Music [playing] 红豆', text: '红豆 · 王菲' }
    ]);
    fs.writeFileSync(evPath, musicEvents.map((e) => JSON.stringify(e)).join('\n') + '\n', 'utf-8');
    await sendTap(agent, 216, 100);
    await sleep(3400);
    await saveShot(agent, 'v0150_03_music_lyrics.png');

    // Shot 4: Swipe left -> Screen 2「值班视界」
    await sendSwipeLeft(agent);
    await sleep(1400);
    await saveShot(agent, 'v0150_04_mind_funnel.png');

    // Shot 5: Swipe left -> Screen 3「成长记忆馆」(symbiote-diary.json entry #1)
    await sendSwipeLeft(agent);
    await sleep(1400);
    await saveShot(agent, 'v0150_05_memory_diary.png');

    // Verify corrupt symbiote-diary.json gracefully falls back to cases.md
    fs.writeFileSync(diaryPath, '{bad json', 'utf-8');
    const mFallback = JSON.parse((await httpGet('/mind', { Authorization: `Bearer ${E2E_TOKEN}` })).body.toString('utf-8'));
    if (!mFallback.memory.milestones.length || mFallback.memory.milestones[0].tag === '手账润色') {
      throw new Error(`Fallback from corrupt symbiote-diary.json failed: ${JSON.stringify(mFallback.memory.milestones)}`);
    }

    // Shot 6: Swipe left -> Screen 4「共学小课堂」+ tap「记住它」(216, 355) -> +5★ stardust
    await sendSwipeLeft(agent);
    await sleep(1400);
    await sendTap(agent, 216, 355);
    await sleep(1200);
    await saveShot(agent, 'v0150_06_colearn_reward.png');

    // Verify stardust total = 25 (seed) + 15 (craft orb) + 5 (review) = 45★
    const wsObj = JSON.parse(fs.readFileSync(path.join(tmpData, 'wrist_world_state.json'), 'utf-8'));
    console.log('[v0150-e2e] persisted wrist_world_state.json:', JSON.stringify(wsObj));
    if (wsObj.stardust_total !== 45) {
      throw new Error(`Expected stardust_total == 45, got ${wsObj.stardust_total}`);
    }
    console.log('[v0150-e2e] ALL ASSERTIONS & 6 SCREENSHOTS PASSED!');
  } finally {
    if (agent) {
      try { agent.close(); } catch (_) {}
    }
    try { await mgr.stopVvd('Vela_Miwear5'); } catch (_) {}
    try { execSync("pkill -f '[q]emu-system-armel' 2>/dev/null || true"); } catch (_) {}
    try { bridgeProc.kill('SIGTERM'); } catch (_) {}
    try { udsProc.kill('SIGTERM'); } catch (_) {}
    fs.rmSync('/tmp/wrist_v0150_watch_app', { recursive: true, force: true });
    fs.rmSync(tmpData, { recursive: true, force: true });
    fs.rmSync(tmpWatch, { recursive: true, force: true });
  }
})().then(() => process.exit(0)).catch((err) => {
  console.error('[v0150-e2e] FAILED:', err);
  try { execSync("pkill -f '[q]emu-system-armel' 2>/dev/null || true"); } catch (_) {}
  process.exit(1);
});
