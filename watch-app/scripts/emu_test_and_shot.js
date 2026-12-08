#!/usr/bin/env node
/**
 * Automated Vela 5.0 (432x514) emulator test & screenshot runner.
 * Launches Vela_Miwear5, pushes & installs com.akashic.wrist .rpk, starts the app,
 * captures home screen + optional tap interaction screenshots via gRPC, and cleans up.
 */
const fs = require('fs');
const path = require('path');
const { spawn, execSync } = require('child_process');
const EMU_ROOT = path.resolve(__dirname, '..', '.emu-tools', 'node_modules');
const emu = require(path.join(EMU_ROOT, '@aiot-toolkit', 'emulator'));

const APP_DIR = path.resolve(__dirname, '..');
const MANIFEST = JSON.parse(fs.readFileSync(path.join(APP_DIR, 'src', 'manifest.json'), 'utf-8'));
const PKG = MANIFEST.package;
const VER = MANIFEST.versionName;
const RPK_PATH = process.argv[2]
  ? path.resolve(process.argv[2])
  : path.join(APP_DIR, 'dist', `${PKG}.release.${VER}.rpk`);
const OUT_DIR = process.argv[3]
  ? path.resolve(process.argv[3])
  : '/home/namei/.akashic/workspace/.shots';

const ADB_DIR = path.join(EMU_ROOT, '@miwt', 'adb', 'bin', 'linux');
process.env.PATH = `${ADB_DIR}:${process.env.PATH || ''}`;
if (!process.env.DISPLAY) process.env.DISPLAY = ':0';
if (!process.env.XDG_RUNTIME_DIR) process.env.XDG_RUNTIME_DIR = `/run/user/${process.getuid()}`;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function sendTap(agent, sn, x, y) {
  if (agent && typeof agent.sendMouse === 'function') {
    agent.sendMouse({ x, y, buttons: 1 });
    await sleep(110);
    agent.sendMouse({ x, y, buttons: 0 });
    return true;
  }
  return false;
}

async function sendSwipeLeft(agent, y) {
  if (agent && typeof agent.sendMouse === 'function') {
    for (let x = 360; x >= 60; x -= 50) {
      agent.sendMouse({ x, y, buttons: 1 });
      await sleep(30);
    }
    agent.sendMouse({ x: 60, y, buttons: 0 });
    return true;
  }
  return false;
}

(async () => {
  if (!fs.existsSync(RPK_PATH)) {
    throw new Error(`RPK not found: ${RPK_PATH}`);
  }
  fs.mkdirSync(OUT_DIR, { recursive: true });

  const mgr = new emu.VvdManager({ sdkHome: emu.defaultSDKHome, vvdHome: emu.defaultVvdHome });
  let agent = null;
  let rendered = false;
  const kernelLines = [];

  try {
    console.log(`[emu] Starting Vela_Miwear5 for ${PKG} (${path.basename(RPK_PATH)})...`);
    const startRes = await mgr.startVvd({
      vvdName: 'Vela_Miwear5',
      origin: emu.IStartOrigin.IDE,
      stdoutCallback: (line) => {
        if (/render_\.sem OK/i.test(line)) rendered = true;
        if (/error|exception|failed|render_/i.test(line)) {
          kernelLines.push(String(line).trim());
        }
      },
      stderrCallback: () => {}
    });

    const inst = startRes.emulatorInstance;
    await sleep(3000);
    agent = startRes.getAgent();
    await agent.waitForReady();

    console.log(`[emu] Pushing & installing ${RPK_PATH}...`);
    const targetRpk = await inst.pushRpk(RPK_PATH, PKG);
    await inst.install(targetRpk, { packageName: PKG });

    console.log(`[emu] Launching ${PKG}...`);
    const starter = spawn('adb', ['-s', inst.sn, 'shell', 'am', 'start', PKG], {
      stdio: 'ignore',
      detached: true
    });
    starter.unref();

    for (let i = 0; i < 30; i++) {
      await sleep(1000);
      if (rendered) {
        await sleep(2500);
        break;
      }
    }

    const homeShot = path.join(OUT_DIR, 'sg3_home.png');
    const img1 = await agent.getScreenshot();
    fs.writeFileSync(homeShot, img1);
    console.log(`[emu] Saved home screenshot: ${homeShot} (${img1.length} bytes, rendered=${rendered})`);

    // Tap "饿了" button (center x=271, y=450) to verify in-screen modal
    await sendTap(agent, inst.sn, 271, 408);
    await sleep(1200);
    const eatShot = path.join(OUT_DIR, 'sg3_eat_modal.png');
    const img2 = await agent.getScreenshot();
    fs.writeFileSync(eatShot, img2);
    console.log(`[emu] Saved modal screenshot: ${eatShot} (${img2.length} bytes)`);

    // Close modal (tap mask top-left) and swipe left to verify Page 2 quick status cards
    await sendTap(agent, inst.sn, 20, 20);
    await sleep(600);
    await sendSwipeLeft(agent, 250);
    await sleep(1200);
    const p2Shot = path.join(OUT_DIR, 'sg3_page2.png');
    const img3 = await agent.getScreenshot();
    fs.writeFileSync(p2Shot, img3);
    console.log(`[emu] Saved page2 screenshot: ${p2Shot} (${img3.length} bytes)`);

    if (kernelLines.length) {
      console.log('[emu] Relevant log tail:\n' + kernelLines.slice(-8).join('\n'));
    }
  } finally {
    if (agent) {
      try { agent.close(); } catch (_) {}
    }
    try { await mgr.stopVvd('Vela_Miwear5'); } catch (_) {}
    try { execSync("pkill -f '[q]emu-system-armel' 2>/dev/null || true"); } catch (_) {}
  }
})().then(() => process.exit(0)).catch((err) => {
  console.error('[emu] FAILED:', err);
  try { execSync("pkill -f '[q]emu-system-armel' 2>/dev/null || true"); } catch (_) {}
  process.exit(1);
});
