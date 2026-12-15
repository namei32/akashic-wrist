#!/usr/bin/env node
/**
 * Akashic Wrist v0.12.0 (Project Symbiote Phase 2) 4 屏端到端回放脚本（7 帧实拍）：
 * 1. 第 1 屏：Apple Music 耳机同频 + 飘音符 + 3 枚星砂球
 * 2. 第 2 屏「值班视界」：今日真实过滤漏斗（134 捕获 / 128 挡噪 / 4 待看 / 2 轻推 / 96%）+ 思考气泡 1/5
 * 3. 第 2 屏轻点翻页：思考气泡 2/5（arXiv AI · 留待看 · 开心啾啾头像 + 真实中文理由）
 * 4. 第 2 屏翻至轻推：思考气泡 5/5（外卖动态 · 已轻推 · 敬礼啾啾头像 + 送达实时信号理由）
 * 5. 第 3 屏「成长记忆馆」：相识 22 天 + 32 条默契 / 11 个判例 + 记得你 + 进化里程碑 1/5 + 微徽章
 * 6. 第 3 屏轻点翻页：进化里程碑 2/5（12/14 快递补报）
 * 7. 第 4 屏「共学小课堂」：轻点「记住它」→ 验证 wrist-reviews.jsonl 写入 + 星砂 +5★ 联动落盘
 */
const fs = require('fs');
const http = require('http');
const path = require('path');
const { spawn, execSync } = require('child_process');

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const WATCH_APP_DIR = path.join(REPO_ROOT, 'watch-app');
const EMU_ROOT = path.join(WATCH_APP_DIR, '.emu-tools', 'node_modules');
const emu = require(path.join(EMU_ROOT, '@aiot-toolkit', 'emulator'));

const OUT_DIR = process.argv[2] ? path.resolve(process.argv[2]) : '/tmp/wrist_v0120_shots';
const BRIDGE_PORT = 18241;
const QEMU_HOST = '10.0.2.2';
const E2E_TOKEN = 'e2e-v0120-mind-growth-token-2026';

const ADB_DIR = path.join(EMU_ROOT, '@miwt', 'adb', 'bin', 'linux');
process.env.PATH = `${ADB_DIR}:${process.env.PATH || ''}`;
process.env.ADB_MDNS = '0';
delete process.env.DISPLAY;
delete process.env.WAYLAND_DISPLAY;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function buildTempRpk() {
  const tmpDir = '/tmp/wrist_v0120_watch_app';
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
  await sleep(105);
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
  console.log(`[v0120-e2e] Saved ${name} (${buf.length} bytes)`);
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
  ("heart_rate", now_ts - 90, json.dumps({"bpm": 82}), obs_iso),
  ("steps_daily", now_ts - 90, json.dumps({"steps": 4120}), obs_iso),
  ("posture", now_ts - 60, json.dumps({"sit_minutes": 12}), obs_iso),
  ("vitality", now_ts - 90, json.dumps({"vitality_pct": 69}), obs_iso),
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
  const tmpData = '/tmp/wrist_v0120_data';
  const tmpWatch = '/tmp/wrist_v0120_watch';
  const tmpDb = path.join(tmpData, 'mi_health_e2e.sqlite3');
  fs.rmSync(tmpData, { recursive: true, force: true });
  fs.rmSync(tmpWatch, { recursive: true, force: true });
  fs.mkdirSync(tmpData, { recursive: true });
  fs.mkdirSync(path.join(tmpWatch, 'events'), { recursive: true });
  fs.mkdirSync(path.join(tmpWatch, 'journal'), { recursive: true });
  fs.mkdirSync(path.join(tmpWatch, 'log'), { recursive: true });
  fs.mkdirSync(path.join(tmpWatch, 'sources'), { recursive: true });

  // Copy real watch cognitive data (read-only snapshot into isolated /tmp)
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
  fs.writeFileSync(path.join(tmpWatch, 'trail.md'), `- [${todayStrCst()} 17:37] 例行巡检｜正常\n`, 'utf-8');

  makeFreshHealthDb(tmpDb);

  const evPath = path.join(tmpWatch, 'events', `${todayStrCst()}.jsonl`);
  const baseEvents = [
    { id: 'e9101', source: 'ambient-today', at: nowIsoCst(-1800), title: '合肥今日小雪 0°C～2°C（较昨日降温 2°C）｜午间', text: '实时 小雪 1.0°C；今日降水概率 92%。' },
    { id: 'e9102', source: 'phone.location', at: nowIsoCst(-1500), title: '位置更新', text: '31.7786,117.2005【创客空间】 · wifi' },
    { id: 'e9103', source: 'mi_health.sleep', at: nowIsoCst(-7200), title: '今日睡眠已稳定：9小时33分', text: '睡眠日期：今日' },
    { id: 'e9104', source: 'phone.delivery', at: nowIsoCst(-900), title: '美团外卖 · 已送达', text: '您的订单骑手已将商品放在指定位置' },
    { id: 'e9105', source: 'local-workspace', at: nowIsoCst(-2000), title: 'Obsidian Akashic 笔记更新', text: '更新: 00-Akashic系统总览.md' },
    { id: 'e9106', source: 'Hugging Face 博客', at: nowIsoCst(-3600), title: '', text: 'Programmatic Inference: Compiling Requests into Self-Verifying Programs' },
    { id: 'e9107', source: 'phone.media', at: nowIsoCst(-45), title: 'Apple Music [playing] Ref:rain', text: 'Ref:rain · Aimer' },
  ];
  fs.writeFileSync(evPath, baseEvents.map((e) => JSON.stringify(e)).join('\n') + '\n', 'utf-8');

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
  // Seed 25 stardust & badges in isolated state so Growth Memory Hall looks rich
  fs.writeFileSync(
    path.join(tmpData, 'wrist_world_state.json'),
    JSON.stringify({
      schema_version: 1,
      stardust_total: 25,
      collected_event_ids: {},
      last_motion_wake_ts: 0,
      last_wake_reward_ts: 0,
      rest_collect_count: 0,
      unlocked_badges: ['first_snow', 'music_lover'],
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

    const rMindUnauth = await httpGet('/mind');
    if (rMindUnauth.status !== 401) throw new Error(`Expected 401 on /mind unauth, got ${rMindUnauth.status}`);
    const rMind = await httpGet('/mind', { Authorization: `Bearer ${E2E_TOKEN}` });
    if (rMind.status !== 200) throw new Error(`/mind failed: ${rMind.status}`);
    const mJson = JSON.parse(rMind.body.toString('utf-8'));
    console.log(`[v0120-e2e] /mind bytes=${rMind.body.length}, captured=${mJson.funnel.captured}, quiet=${mJson.funnel.quiet_pct}%, decisions=${mJson.decisions.length}, rules=${mJson.memory.rules_count}, milestones=${mJson.memory.milestones.length}`);
    if (mJson.decisions.length < 3 || mJson.memory.milestones.length < 3) {
      throw new Error(`Unexpected /mind payload: ${JSON.stringify(mJson)}`);
    }

    console.log('[v0120-e2e] Starting Vela_Miwear5 emulator...');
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

    // Scene 1: Screen 1 — Live Music Sync
    await saveShot(agent, 'v0120_01_live_world.png');

    // Scene 2: Swipe left -> Screen 2「值班视界」(Funnel + Thought Bubble 1/5)
    await sendSwipeLeft(agent);
    await sleep(1500);
    await saveShot(agent, 'v0120_02_mind_funnel_1.png');

    // Scene 3: Tap thought card (216, 290) -> Thought Bubble 2/5 (arXiv AI inbox gem!)
    await sendTap(agent, 216, 290);
    await sleep(750);
    await saveShot(agent, 'v0120_03_mind_thought_inbox.png');

    // Scene 4: Tap 3 more times -> Thought Bubble 5/5 (Meituan delivery wake!)
    await sendTap(agent, 216, 290);
    await sleep(320);
    await sendTap(agent, 216, 290);
    await sleep(320);
    await sendTap(agent, 216, 290);
    await sleep(750);
    await saveShot(agent, 'v0120_04_mind_thought_wake.png');

    // Scene 5: Swipe left -> Screen 3「成长记忆馆」(Days 22 + Cognitive Mastery + Milestone 1/5)
    await sendSwipeLeft(agent);
    await sleep(1400);
    await saveShot(agent, 'v0120_05_growth_memory_1.png');

    // Scene 6: Tap milestone card (216, 255) -> Milestone 2/5 (12/14 快递补报)
    await sendTap(agent, 216, 255);
    await sleep(750);
    await saveShot(agent, 'v0120_06_growth_milestone_2.png');

    // Scene 7: Swipe left -> Screen 4「共学小课堂」+ tap「记住它」(216, 355) -> +5★ stardust!
    await sendSwipeLeft(agent);
    await sleep(1400);
    await sendTap(agent, 216, 355);
    await sleep(1200);
    await saveShot(agent, 'v0120_07_colearn_reward.png');

    // Verify stardust incremented from 25 -> 30 in isolated wrist_world_state.json
    const wsObj = JSON.parse(fs.readFileSync(path.join(tmpData, 'wrist_world_state.json'), 'utf-8'));
    console.log('[v0120-e2e] persisted wrist_world_state.json:', JSON.stringify(wsObj));
    if (wsObj.stardust_total !== 30) {
      throw new Error(`Expected stardust_total == 30 after +5 review reward, got ${wsObj.stardust_total}`);
    }
  } finally {
    if (agent) {
      try { agent.close(); } catch (_) {}
    }
    try { await mgr.stopVvd('Vela_Miwear5'); } catch (_) {}
    try { execSync("pkill -f '[q]emu-system-armel' 2>/dev/null || true"); } catch (_) {}
    try { bridgeProc.kill('SIGTERM'); } catch (_) {}
    try { udsProc.kill('SIGTERM'); } catch (_) {}
    fs.rmSync('/tmp/wrist_v0120_watch_app', { recursive: true, force: true });
    fs.rmSync(tmpData, { recursive: true, force: true });
    fs.rmSync(tmpWatch, { recursive: true, force: true });
  }
})().then(() => process.exit(0)).catch((err) => {
  console.error('[v0120-e2e] FAILED:', err);
  try { execSync("pkill -f '[q]emu-system-armel' 2>/dev/null || true"); } catch (_) {}
  process.exit(1);
});
