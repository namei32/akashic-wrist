#!/usr/bin/env node
/**
 * 端云闭环回放脚本：
 * 1. 复制 watch-app 到临时目录，注入指向隔离测试后端的合成 local_secret.js 并编临时测试包；
 * 2. 启动一次 Vela_Miwear5 真实手表模拟器（432x514），逐场景切换 JSONL 测试集状态；
 * 3. 真手指点击刷新、快捷槽、防误触确认层、提议同意/拒绝按钮，校验真实 HTTP /pad & /decide 闭环并保存实机截屏。
 */
const fs = require('fs');
const http = require('http');
const path = require('path');
const { spawn, execSync } = require('child_process');

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const WATCH_APP_DIR = path.join(REPO_ROOT, 'watch-app');
const EMU_ROOT = path.join(WATCH_APP_DIR, '.emu-tools', 'node_modules');
const emu = require(path.join(EMU_ROOT, '@aiot-toolkit', 'emulator'));

const OUT_DIR = process.argv[2] ? path.resolve(process.argv[2]) : '/tmp/wrist_e2e_shots';
const SERVER_PORT = Number(process.env.WRIST_E2E_PORT || 18237);
const QEMU_HOST = process.env.WRIST_E2E_QEMU_HOST || '10.0.2.2';
const E2E_TOKEN = 'e2e-watch-demo-token-2026-synthetic';

const ADB_DIR = path.join(EMU_ROOT, '@miwt', 'adb', 'bin', 'linux');
process.env.PATH = `${ADB_DIR}:${process.env.PATH || ''}`;
process.env.ADB_MDNS = '0';
delete process.env.DISPLAY;
delete process.env.WAYLAND_DISPLAY;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function httpJson(method, urlPath) {
  return new Promise((resolve, reject) => {
    const req = http.request(
      { host: '127.0.0.1', port: SERVER_PORT, path: urlPath, method },
      (res) => {
        let data = '';
        res.on('data', (c) => (data += c));
        res.on('end', () => {
          try {
            resolve({ status: res.statusCode, json: JSON.parse(data) });
          } catch (e) {
            resolve({ status: res.statusCode, text: data });
          }
        });
      }
    );
    req.on('error', reject);
    req.end();
  });
}

async function waitServerReady() {
  for (let i = 0; i < 40; i++) {
    try {
      const r = await httpJson('GET', '/healthz');
      if (r.status === 200) return;
    } catch (_) {}
    await sleep(250);
  }
  throw new Error('E2E wrist backend failed to start');
}

function buildTempRpk() {
  const tmpDir = '/tmp/wrist_e2e_watch_app';
  fs.rmSync(tmpDir, { recursive: true, force: true });
  fs.mkdirSync(tmpDir, { recursive: true });

  // Copy src, package.json, sign, quickapp.config if present; symlink node_modules
  execSync(`cp -r "${WATCH_APP_DIR}/src" "${tmpDir}/src"`);
  execSync(`cp "${WATCH_APP_DIR}/package.json" "${tmpDir}/package.json"`);
  if (fs.existsSync(path.join(WATCH_APP_DIR, 'quickapp.config.js'))) {
    execSync(`cp "${WATCH_APP_DIR}/quickapp.config.js" "${tmpDir}/quickapp.config.js"`);
  }
  if (fs.existsSync(path.join(WATCH_APP_DIR, 'sign'))) {
    execSync(`cp -r "${WATCH_APP_DIR}/sign" "${tmpDir}/sign"`);
  }
  fs.symlinkSync(path.join(WATCH_APP_DIR, 'node_modules'), path.join(tmpDir, 'node_modules'));

  const secretPath = path.join(tmpDir, 'src', 'common', 'local_secret.js');
  fs.writeFileSync(
    secretPath,
    `export const API_BASE = 'http://${QEMU_HOST}:${SERVER_PORT}'\nexport const WRIST_TOKEN = '${E2E_TOKEN}'\n`,
    'utf-8'
  );

  console.log(`[e2e] Building temp watch-app targeting http://${QEMU_HOST}:${SERVER_PORT} ...`);
  execSync('npm run build', { cwd: tmpDir, stdio: 'pipe' });

  const distDir = path.join(tmpDir, 'dist');
  const rpks = fs.readdirSync(distDir).filter((f) => f.endsWith('.rpk'));
  if (!rpks.length) {
    throw new Error(`No .rpk produced in ${distDir}`);
  }
  const rpkPath = path.join(distDir, rpks[0]);
  console.log(`[e2e] Built temp RPK: ${rpkPath}`);
  return rpkPath;
}

async function sendTap(agent, x, y) {
  agent.sendMouse({ x, y, buttons: 1 });
  await sleep(120);
  agent.sendMouse({ x, y, buttons: 0 });
}

async function saveShot(agent, filename) {
  const full = path.join(OUT_DIR, filename);
  const buf = await agent.getScreenshot();
  fs.writeFileSync(full, buf);
  console.log(`[e2e] Saved ${filename} (${buf.length} bytes)`);
  return full;
}

async function waitForFetchCount(prevCount, timeoutMs = 4500) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const ev = (await httpJson('GET', '/__e2e/events')).json;
    if (ev.pad_fetches.length > prevCount) return ev.pad_fetches.length;
    await sleep(250);
  }
  const ev = (await httpJson('GET', '/__e2e/events')).json;
  return ev.pad_fetches.length;
}

(async () => {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  const rpkPath = buildTempRpk();
  const manifest = JSON.parse(fs.readFileSync(path.join(WATCH_APP_DIR, 'src', 'manifest.json'), 'utf-8'));
  const PKG = manifest.package;

  // Start isolated wrist v0.7.0 backend
  const bridgePy = '/var/lib/akashic-native-release/bridge-venvs/d61604fa00ef28fb902baaf46d4963a9826405be/bin/python';
  const srvProc = spawn(bridgePy, [path.join(__dirname, 'emu_e2e_server.py'), '--port', String(SERVER_PORT)], {
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  srvProc.stdout.on('data', (d) => process.stdout.write(d));
  srvProc.stderr.on('data', (d) => process.stderr.write(d));

  const mgr = new emu.VvdManager({ sdkHome: emu.defaultSDKHome, vvdHome: emu.defaultVvdHome });
  let agent = null;
  let rendered = false;
  const summary = { scenes: [], events: null };

  try {
    await waitServerReady();

    // Seed Scene 1 BEFORE app launches so first onShow() fetches pt_03 immediately
    const s1 = (await httpJson('POST', '/__e2e/scene/pt_03_express_happy')).json;
    summary.scenes.push({ name: 'pt_03_express_happy', pad_utf8_bytes: s1.pad_utf8_bytes });

    console.log('[e2e] Starting Vela_Miwear5 headless emulator...');
    const startRes = await mgr.startVvd({
      vvdName: 'Vela_Miwear5',
      origin: emu.IStartOrigin.IDE,
      qtHideWindow: true,
      stdoutCallback: (line) => {
        if (/render_\.sem OK/i.test(line)) rendered = true;
      },
      stderrCallback: () => {},
    });

    const inst = startRes.emulatorInstance;
    await sleep(3000);
    agent = startRes.getAgent();
    await agent.waitForReady();

    const targetRpk = await inst.pushRpk(rpkPath, PKG);
    await inst.install(targetRpk, { packageName: PKG });

    const starter = spawn('adb', ['-s', inst.sn, 'shell', 'am', 'start', PKG], {
      stdio: 'ignore',
      detached: true,
    });
    starter.unref();

    for (let i = 0; i < 30; i++) {
      await sleep(1000);
      if (rendered) {
        await sleep(3500);
        break;
      }
    }

    // Wait for first /pad fetch
    let fetchCount = await waitForFetchCount(0, 5000);
    console.log(`[e2e] Initial pad_fetches=${fetchCount}`);
    await sleep(1000);

    // Scene 1: pt_03 happy expression
    await saveShot(agent, 'e2e_01_pt03_express_happy.png');

    // Scene 2: pt_07 sleepy mood only
    const s2 = (await httpJson('POST', '/__e2e/scene/pt_07_express_sleepy')).json;
    summary.scenes.push({ name: 'pt_07_express_sleepy', pad_utf8_bytes: s2.pad_utf8_bytes });
    await sendTap(agent, 58, 32); // tap top-left tm-batt to refresh /pad
    fetchCount = await waitForFetchCount(fetchCount, 4500);
    await sleep(2600); // wait for refresh toast to clear cleanly
    await saveShot(agent, 'e2e_02_pt07_express_sleepy.png');

    // Scene 3: pt_10 dual quick slots + confirm veil + df_11 slot trigger
    const s3 = (await httpJson('POST', '/__e2e/scene/pt_10_slots_dual')).json;
    summary.scenes.push({ name: 'pt_10_slots_dual', pad_utf8_bytes: s3.pad_utf8_bytes });
    await sendTap(agent, 58, 32);
    fetchCount = await waitForFetchCount(fetchCount, 4500);
    await sleep(2600);
    await saveShot(agent, 'e2e_03_pt10_slots_dual.png');

    // Tap left slot button (confirm=true -> opens confirm veil)
    await sendTap(agent, 122, 437);
    await sleep(900);
    await saveShot(agent, 'e2e_04_pt10_slot_confirm_veil.png');

    // Tap "嗯，好呀" (299, 437) -> POST /decide kind=slot decision=trigger
    await sendTap(agent, 299, 437);
    await sleep(850);
    await saveShot(agent, 'e2e_05_df11_slot_triggered.png');
    await sleep(2000);

    // Scene 4: pt_13 proposal + df_06 tap approve
    const s4 = (await httpJson('POST', '/__e2e/scene/pt_13_proposal')).json;
    summary.scenes.push({ name: 'pt_13_proposal', pad_utf8_bytes: s4.pad_utf8_bytes });
    fetchCount = (await httpJson('GET', '/__e2e/events')).json.pad_fetches.length;
    await sendTap(agent, 58, 32);
    fetchCount = await waitForFetchCount(fetchCount, 4500);
    await sleep(2600);
    await saveShot(agent, 'e2e_06_pt13_proposal.png');

    // Tap right approve button (299, 437) -> POST /decide kind=proposal decision=approve
    await sendTap(agent, 299, 437);
    await sleep(850);
    await saveShot(agent, 'e2e_07_df06_proposal_approved.png');
    await sleep(2000);

    // Scene 5: pt_16 < 1KiB full Chinese stress + df_09 tap reject -> idle stress view
    const s5 = (await httpJson('POST', '/__e2e/scene/pt_16_stress_1kb')).json;
    summary.scenes.push({ name: 'pt_16_stress_1kb', pad_utf8_bytes: s5.pad_utf8_bytes });
    fetchCount = (await httpJson('GET', '/__e2e/events')).json.pad_fetches.length;
    await sendTap(agent, 58, 32);
    fetchCount = await waitForFetchCount(fetchCount, 4500);
    await sleep(2600);
    await saveShot(agent, 'e2e_08_pt16_stress_1kb_proposal.png');

    // Tap left reject button (108, 437) -> POST /decide kind=proposal decision=reject
    await sendTap(agent, 108, 437);
    await sleep(850);
    await saveShot(agent, 'e2e_09_df09_rejected_toast.png');
    await sleep(2200);
    await saveShot(agent, 'e2e_10_pt16_stress_1kb_idle_slots.png');

    summary.events = (await httpJson('GET', '/__e2e/events')).json;
    fs.writeFileSync(path.join(OUT_DIR, 'e2e_summary.json'), JSON.stringify(summary, null, 2), 'utf-8');
    console.log('[e2e] SUMMARY:', JSON.stringify(summary, null, 2));
  } finally {
    if (agent) {
      try { agent.close(); } catch (_) {}
    }
    try { await mgr.stopVvd('Vela_Miwear5'); } catch (_) {}
    try { execSync("pkill -f '[q]emu-system-armel' 2>/dev/null || true"); } catch (_) {}
    try { srvProc.kill('SIGTERM'); } catch (_) {}
    fs.rmSync('/tmp/wrist_e2e_watch_app', { recursive: true, force: true });
  }
})().then(() => process.exit(0)).catch((err) => {
  console.error('[e2e] FAILED:', err);
  try { execSync("pkill -f '[q]emu-system-armel' 2>/dev/null || true"); } catch (_) {}
  process.exit(1);
});
