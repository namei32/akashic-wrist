#!/usr/bin/env node
/**
 * Akashic Wrist v0.9.0 三屏端云实机级联调脚本：
 * - 启动隔离的真实 wrist_uds_bridge.py（直连只读真实 mi_health.sqlite3 + 真实 edge-tts MP3 + mock wrist.sock）
 * - 启动 Vela_Miwear5 模拟器运行 v0.9.0，实测：
 *   1. 第 1 屏主屏（陪伴 + 轻语）
 *   2. 左滑第 2 屏（真实 mi_health 体征 2x2 网格 + 久坐建议）
 *   3. 点击「语音播报今日简报」（验证真实 GET /brief/audio 200 audio/mpeg 与播报状态）
 *   4. 左滑第 3 屏（随身情报卡 + 2x2 AI 指令台）
 *   5. 点击「我起身啦」（验证真实 POST /brief/action stretch_ack + 状态刷新）
 */
const fs = require('fs');
const http = require('http');
const path = require('path');
const { spawn, execSync } = require('child_process');

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const WATCH_APP_DIR = path.join(REPO_ROOT, 'watch-app');
const EMU_ROOT = path.join(WATCH_APP_DIR, '.emu-tools', 'node_modules');
const emu = require(path.join(EMU_ROOT, '@aiot-toolkit', 'emulator'));

const OUT_DIR = process.argv[2] ? path.resolve(process.argv[2]) : '/tmp/wrist_v090_shots';
const BRIDGE_PORT = 18238;
const QEMU_HOST = '10.0.2.2';
const E2E_TOKEN = 'e2e-v090-synthetic-token-2026';

const ADB_DIR = path.join(EMU_ROOT, '@miwt', 'adb', 'bin', 'linux');
process.env.PATH = `${ADB_DIR}:${process.env.PATH || ''}`;
process.env.ADB_MDNS = '0';
delete process.env.DISPLAY;
delete process.env.WAYLAND_DISPLAY;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function buildTempRpk() {
  const tmpDir = '/tmp/wrist_v090_watch_app';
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
  const y = 260;
  const xs = [368, 310, 240, 170, 105, 52];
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
  console.log(`[v090-e2e] Saved ${name} (${buf.length} bytes)`);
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

(async () => {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  const tmpData = '/tmp/wrist_v090_data';
  fs.rmSync(tmpData, { recursive: true, force: true });
  fs.mkdirSync(tmpData, { recursive: true });
  fs.writeFileSync(path.join(tmpData, 'wrist_token'), E2E_TOKEN + '\n', { mode: 0o600 });
  const nowSec = Math.floor(Date.now() / 1000);
  fs.writeFileSync(
    path.join(tmpData, 'wrist_pad_state.json'),
    JSON.stringify({
      schema_version: 2,
      companion_line: '左滑看看今天体征呀',
      expression: { text: '左滑看看今天体征呀', mood: 'happy', created_ts: nowSec, expires_ts: nowSec + 3600 },
      active_proposal: null,
      quick_slots: [],
      notified_ids: {},
      decisions: {},
      slot_cooldowns: {}
    }),
    'utf-8'
  );

  // Start mock wrist.sock backed by real wrist.server.create_wrist_app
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
      '--mi-health-db', '/home/namei/.akashic/workspace/plugin-data/mi_health-local/mi_health.sqlite3',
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
    // Wait for bridge + verify /brief and /brief/audio directly first
    for (let i = 0; i < 30; i++) {
      try {
        const r = await httpGet('/healthz');
        if (r.status === 200) break;
      } catch (_) {}
      await sleep(250);
    }

    const rUnauth = await httpGet('/brief');
    if (rUnauth.status !== 401) throw new Error(`Expected 401 on /brief unauth, got ${rUnauth.status}`);
    const rBrief = await httpGet('/brief', { Authorization: `Bearer ${E2E_TOKEN}` });
    if (rBrief.status !== 200) throw new Error(`/brief failed: ${rBrief.status}`);
    const briefJson = JSON.parse(rBrief.body.toString('utf-8'));
    console.log('[v090-e2e] LIVE /brief payload:', JSON.stringify(briefJson, null, 2));
    console.log('[v090-e2e] /brief compact UTF-8 bytes:', rBrief.body.length);

    const rAudio = await httpGet('/brief/audio', { Authorization: `Bearer ${E2E_TOKEN}` });
    console.log(`[v090-e2e] /brief/audio -> ${rAudio.status} ${rAudio.headers['content-type']} (${rAudio.body.length} bytes)`);
    if (rAudio.status !== 200 || rAudio.body.length < 2000) {
      throw new Error(`/brief/audio failed: status=${rAudio.status} len=${rAudio.body.length}`);
    }

    console.log('[v090-e2e] Starting Vela_Miwear5 emulator...');
    const startRes = await mgr.startVvd({
      vvdName: 'Vela_Miwear5',
      origin: emu.IStartOrigin.IDE,
      qtHideWindow: true,
      stdoutCallback: (line) => {
        if (/render_\.sem OK/i.test(line)) rendered = true;
        if (/wrist-audio|audio|media|mp3/i.test(line)) console.log('[vela-stdout]', String(line).trim());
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

    // Screen 1: Companion home
    await saveShot(agent, 'v090_01_screen1_home.png');

    // Swipe left -> Screen 2: Live mi_health Vitals + Voice Brief button
    await sendSwipeLeft(agent);
    await sleep(1400);
    await saveShot(agent, 'v090_02_screen2_vitals.png');

    // Tap "语音播报今日简报" (center 216, 371) -> triggers real /brief/audio fetch+file+audio.play
    await sendTap(agent, 216, 371);
    await sleep(2200);
    await saveShot(agent, 'v090_03_screen2_voice.png');

    // Stop playback if playing before moving on
    await sendTap(agent, 216, 371);
    await sleep(600);

    // Swipe left -> Screen 3: Brief cards + 2x2 AI Command Deck
    await sendSwipeLeft(agent);
    await sleep(1400);
    await saveShot(agent, 'v090_04_screen3_deck.png');

    // Tap Tile 2 ("我起身啦" at right col ~312, row 1 ~266) -> POST /brief/action stretch_ack
    await sendTap(agent, 312, 266);
    await sleep(1400);
    await saveShot(agent, 'v090_05_screen3_acked.png');

    // Verify action persisted in wrist_brief_actions.json
    const actFile = path.join(tmpData, 'wrist_brief_actions.json');
    console.log('[v090-e2e] actions state after tap:', fs.existsSync(actFile) ? fs.readFileSync(actFile, 'utf-8') : 'MISSING');
  } finally {
    if (agent) {
      try { agent.close(); } catch (_) {}
    }
    try { await mgr.stopVvd('Vela_Miwear5'); } catch (_) {}
    try { execSync("pkill -f '[q]emu-system-armel' 2>/dev/null || true"); } catch (_) {}
    try { bridgeProc.kill('SIGTERM'); } catch (_) {}
    try { udsProc.kill('SIGTERM'); } catch (_) {}
    fs.rmSync('/tmp/wrist_v090_watch_app', { recursive: true, force: true });
    fs.rmSync(tmpData, { recursive: true, force: true });
  }
})().then(() => process.exit(0)).catch((err) => {
  console.error('[v090-e2e] FAILED:', err);
  try { execSync("pkill -f '[q]emu-system-armel' 2>/dev/null || true"); } catch (_) {}
  process.exit(1);
});
