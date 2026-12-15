#!/usr/bin/env node
/**
 * Akashic Wrist v0.10.0 可视化值班巡检员 E2E 联调脚本：
 * - 将真实 watch/{trail.md,notes.md,events} 隔离复制到 /tmp/wrist_v0100_watch（绝不污染真实 wrist-reviews.jsonl）
 * - 启动隔离的真实 wrist_uds_bridge.py（直连真实只读 mi_health.sqlite3 + 真实 edge-tts MP3 + mock wrist.sock）
 * - 启动 Vela_Miwear5 模拟器运行 v0.10.0，端到端实测：
 *   1. 第 1 屏：陪伴主屏
 *   2. 左滑第 2 屏：值班哨兵心跳雷达（2x2 巡检与体征网格 + 实时告警便签）
 *   3. 点击「语音播报巡检战报」（真实 GET /sentinel/audio 200 audio/mpeg + Vela 5.0 扬声器 PCM 播放）
 *   4. 左滑第 3 屏：腕上值班判例训练器（展示真实候选事件卡 1 / 6）
 *   5. 依次点击「留待看」(keep)、「太水」(noise)、「深挖」(dig)，验证卡片顺滑推进与 wrist-reviews.jsonl 原子落盘
 */
const fs = require('fs');
const http = require('http');
const path = require('path');
const { spawn, execSync } = require('child_process');

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const WATCH_APP_DIR = path.join(REPO_ROOT, 'watch-app');
const EMU_ROOT = path.join(WATCH_APP_DIR, '.emu-tools', 'node_modules');
const emu = require(path.join(EMU_ROOT, '@aiot-toolkit', 'emulator'));

const OUT_DIR = process.argv[2] ? path.resolve(process.argv[2]) : '/tmp/wrist_v0100_shots';
const BRIDGE_PORT = 18239;
const QEMU_HOST = '10.0.2.2';
const E2E_TOKEN = 'e2e-v0100-sentinel-token-2026';

const ADB_DIR = path.join(EMU_ROOT, '@miwt', 'adb', 'bin', 'linux');
process.env.PATH = `${ADB_DIR}:${process.env.PATH || ''}`;
process.env.ADB_MDNS = '0';
delete process.env.DISPLAY;
delete process.env.WAYLAND_DISPLAY;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function buildTempRpk() {
  const tmpDir = '/tmp/wrist_v0100_watch_app';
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
  console.log(`[v0100-e2e] Saved ${name} (${buf.length} bytes)`);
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
  const tmpData = '/tmp/wrist_v0100_data';
  const tmpWatch = '/tmp/wrist_v0100_watch';
  fs.rmSync(tmpData, { recursive: true, force: true });
  fs.rmSync(tmpWatch, { recursive: true, force: true });
  fs.mkdirSync(tmpData, { recursive: true });
  fs.mkdirSync(path.join(tmpWatch, 'events'), { recursive: true });

  // Copy real watch state into isolated tmpWatch so live wrist-reviews.jsonl stays untouched
  const realWatch = '/home/namei/.akashic/workspace/watch';
  for (const fname of ['trail.md', 'notes.md']) {
    const src = path.join(realWatch, fname);
    if (fs.existsSync(src)) fs.copyFileSync(src, path.join(tmpWatch, fname));
  }
  const realEventsDir = path.join(realWatch, 'events');
  if (fs.existsSync(realEventsDir)) {
    const files = fs.readdirSync(realEventsDir).filter((f) => f.endsWith('.jsonl')).sort().slice(-2);
    for (const f of files) {
      fs.copyFileSync(path.join(realEventsDir, f), path.join(tmpWatch, 'events', f));
    }
  }

  fs.writeFileSync(path.join(tmpData, 'wrist_token'), E2E_TOKEN + '\n', { mode: 0o600 });
  const nowSec = Math.floor(Date.now() / 1000);
  fs.writeFileSync(
    path.join(tmpData, 'wrist_pad_state.json'),
    JSON.stringify({
      schema_version: 2,
      companion_line: '左滑巡检值班哨兵呀',
      expression: { text: '左滑巡检值班哨兵呀', mood: 'salute', created_ts: nowSec, expires_ts: nowSec + 3600 },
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

  const bridgeEnv = {
    ...process.env,
    HTTPS_PROXY: process.env.HTTPS_PROXY || 'http://127.0.0.1:7897',
    HTTP_PROXY: process.env.HTTP_PROXY || 'http://127.0.0.1:7897',
  };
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
      '--mi-health-db', '/home/namei/.akashic/workspace/plugin-data/mi_health-local/mi_health.sqlite3',
    ],
    { stdio: ['ignore', 'pipe', 'pipe'], env: bridgeEnv }
  );
  bridgeProc.stdout.on('data', (d) => process.stdout.write(d));
  bridgeProc.stderr.on('data', (d) => process.stderr.write(d));

  const rpkPath = buildTempRpk();
  const manifest = JSON.parse(fs.readFileSync(path.join(WATCH_APP_DIR, 'src', 'manifest.json'), 'utf-8'));
  const PKG = manifest.package;
  const mgr = new emu.VvdManager({ sdkHome: emu.defaultSDKHome, vvdHome: emu.defaultVvdHome });
  let agent = null;
  let rendered = false;
  let sawAudioPcm = false;

  try {
    for (let i = 0; i < 30; i++) {
      try {
        const r = await httpGet('/healthz');
        if (r.status === 200) break;
      } catch (_) {}
      await sleep(250);
    }

    const rUnauth = await httpGet('/sentinel');
    if (rUnauth.status !== 401) throw new Error(`Expected 401 on /sentinel unauth, got ${rUnauth.status}`);

    const rSent = await httpGet('/sentinel', { Authorization: `Bearer ${E2E_TOKEN}` });
    if (rSent.status !== 200) throw new Error(`/sentinel failed: ${rSent.status}`);
    const sentJson = JSON.parse(rSent.body.toString('utf-8'));
    console.log(`[v0100-e2e] /sentinel compact UTF-8 bytes: ${rSent.body.length}, queue=${sentJson.review_queue.length}`);
    console.log(`[v0100-e2e] speech_text: ${sentJson.speech_text}`);

    const rAudio = await httpGet('/sentinel/audio', { Authorization: `Bearer ${E2E_TOKEN}` });
    console.log(`[v0100-e2e] /sentinel/audio -> ${rAudio.status} ${rAudio.headers['content-type']} (${rAudio.body.length} bytes)`);
    if (rAudio.status !== 200 || rAudio.body.length < 2000) {
      throw new Error(`/sentinel/audio failed: status=${rAudio.status} len=${rAudio.body.length}`);
    }

    console.log('[v0100-e2e] Starting Vela_Miwear5 emulator...');
    const startRes = await mgr.startVvd({
      vvdName: 'Vela_Miwear5',
      origin: emu.IStartOrigin.IDE,
      qtHideWindow: true,
      stdoutCallback: (line) => {
        const s = String(line);
        if (/render_\.sem OK/i.test(s)) rendered = true;
        if (/pcm0p|audio_state_playing|wrist-sentinel-audio/i.test(s)) {
          if (/pcm0p|audio_state_playing/i.test(s)) sawAudioPcm = true;
          console.log('[vela-stdout]', s.trim());
        }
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

    // 1. Screen 1: Companion home
    await saveShot(agent, 'v0100_01_home.png');

    // 2. Swipe left -> Screen 2: Watch Sentinel Heartbeat Radar
    await sendSwipeLeft(agent);
    await sleep(1400);
    await saveShot(agent, 'v0100_02_sentinel_radar.png');

    // 3. Tap "语音播报巡检战报" (216, 371) -> real /sentinel/audio MP3 playback
    await sendTap(agent, 216, 371);
    for (let w = 0; w < 24; w++) {
      await sleep(300);
      if (sawAudioPcm) {
        await sleep(600);
        break;
      }
    }
    await saveShot(agent, 'v0100_03_sentinel_voice.png');

    // Stop playback cleanly
    await sendTap(agent, 216, 371);
    await sleep(600);

    // 4. Swipe left -> Screen 3: Watch Case Review Trainer (card 1 / 6)
    await sendSwipeLeft(agent);
    await sleep(1400);
    await saveShot(agent, 'v0100_04_trainer_card1.png');

    // 5. Tap "留待看" (keep, center x=212, y=355) -> card advances to 1 / 5
    await sendTap(agent, 212, 355);
    await sleep(1400);
    await saveShot(agent, 'v0100_05_trainer_keep.png');

    // 6. Tap "太水" (noise, left x=86, y=355) -> card advances to 1 / 4
    await sendTap(agent, 86, 355);
    await sleep(1400);
    await saveShot(agent, 'v0100_06_trainer_noise.png');

    // 7. Tap "深挖" (dig, right x=342, y=355) -> card advances to 1 / 3
    await sendTap(agent, 342, 355);
    await sleep(1400);
    await saveShot(agent, 'v0100_07_trainer_dig.png');

    // Verify wrist-reviews.jsonl in isolated tmpWatch
    const reviewsFile = path.join(tmpWatch, 'wrist-reviews.jsonl');
    const lines = fs.existsSync(reviewsFile)
      ? fs.readFileSync(reviewsFile, 'utf-8').trim().split('\n').filter(Boolean)
      : [];
    console.log(`[v0100-e2e] wrist-reviews.jsonl count=${lines.length} sawAudioPcm=${sawAudioPcm}`);
    for (const ln of lines) console.log('  REVIEW:', ln);
    if (lines.length !== 3) {
      throw new Error(`Expected 3 persisted reviews (keep/noise/dig), got ${lines.length}`);
    }
    const verdicts = lines.map((l) => JSON.parse(l).verdict);
    if (verdicts.join(',') !== 'keep,noise,dig') {
      throw new Error(`Unexpected verdict order: ${verdicts.join(',')}`);
    }
  } finally {
    if (agent) {
      try { agent.close(); } catch (_) {}
    }
    try { await mgr.stopVvd('Vela_Miwear5'); } catch (_) {}
    try { execSync("pkill -f '[q]emu-system-armel' 2>/dev/null || true"); } catch (_) {}
    try { bridgeProc.kill('SIGTERM'); } catch (_) {}
    try { udsProc.kill('SIGTERM'); } catch (_) {}
    fs.rmSync('/tmp/wrist_v0100_watch_app', { recursive: true, force: true });
    fs.rmSync(tmpData, { recursive: true, force: true });
    fs.rmSync(tmpWatch, { recursive: true, force: true });
  }
})().then(() => process.exit(0)).catch((err) => {
  console.error('[v0100-e2e] FAILED:', err);
  try { execSync("pkill -f '[q]emu-system-armel' 2>/dev/null || true"); } catch (_) {}
  process.exit(1);
});
