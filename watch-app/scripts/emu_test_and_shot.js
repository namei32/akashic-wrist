#!/usr/bin/env node
/**
 * Automated Vela 5.0 (432x514) emulator test & screenshot runner for Decision Pad v0.5.0.
 * Captures pad_home.png (plus pad_poke.png, or pad_decided.png when --tap-approve is passed).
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
const TAP_APPROVE = process.argv.includes('--tap-approve');
const SHOT_PREFIX = process.argv.find((a) => a.startsWith('--prefix='))?.split('=')[1] || 'pad';

const ADB_DIR = path.join(EMU_ROOT, '@miwt', 'adb', 'bin', 'linux');
process.env.PATH = `${ADB_DIR}:${process.env.PATH || ''}`;
process.env.ADB_MDNS = '0';
// Force true -no-window headless mode so WSLg/X11 restarts never crash Qt
delete process.env.DISPLAY;
delete process.env.WAYLAND_DISPLAY;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function sendTap(agent, x, y) {
  if (agent && typeof agent.sendMouse === 'function') {
    agent.sendMouse({ x, y, buttons: 1 });
    await sleep(110);
    agent.sendMouse({ x, y, buttons: 0 });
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
      qtHideWindow: true,
      stdoutCallback: (line) => {
        if (/render_\.sem OK/i.test(line)) rendered = true;
        if (/error|exception|failed|render_/i.test(line)) {
          kernelLines.push(String(line).trim());
        }
      },
      stderrCallback: (line) => {
        const s = String(line || '').trim();
        if (s && /error|fatal|abort|segfault|fail|cannot|assert/i.test(s)) {
          console.error('[emu-stderr]', s);
        }
      }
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
        await sleep(3000);
        break;
      }
    }

    const mainShot = path.join(OUT_DIR, `${SHOT_PREFIX}_main.png`);
    const img1 = await agent.getScreenshot();
    fs.writeFileSync(mainShot, img1);
    console.log(`[emu] Saved screenshot: ${mainShot} (${img1.length} bytes, rendered=${rendered})`);

    if (TAP_APPROVE) {
      // Tap right reply-yes button (left=198..400, top=422..476 -> center 299, 449)
      await sendTap(agent, 299, 449);
      await sleep(1500);
      const decidedShot = path.join(OUT_DIR, `${SHOT_PREFIX}_decided.png`);
      const img2 = await agent.getScreenshot();
      fs.writeFileSync(decidedShot, img2);
      console.log(`[emu] Saved decided screenshot: ${decidedShot} (${img2.length} bytes)`);
    } else {
      // Tap 1: Poke giant centered hero character (216, 280); first QEMU touch takes ~600ms to wake + render
      await sendTap(agent, 216, 280);
      await sleep(850);
      const pokeShot = path.join(OUT_DIR, `${SHOT_PREFIX}_poke.png`);
      const img2 = await agent.getScreenshot();
      fs.writeFileSync(pokeShot, img2);
      console.log(`[emu] Saved poke screenshot: ${pokeShot} (${img2.length} bytes)`);

      // Tap 2: Tap again (cycles to care -> happy starlight wave) and capture mid-bloom full-screen starlight FX
      await sleep(1400);
      await sendTap(agent, 216, 280);
      await sleep(450);
      await sendTap(agent, 216, 280);
      await sleep(480);
      const starShot = path.join(OUT_DIR, `${SHOT_PREFIX}_star.png`);
      const img3 = await agent.getScreenshot();
      fs.writeFileSync(starShot, img3);
      console.log(`[emu] Saved star-wave screenshot: ${starShot} (${img3.length} bytes)`);

      // Tap 3: Tap top center mood pill (216, 31) to verify direct persistent mood cycling
      await sleep(1400);
      await sendTap(agent, 216, 31);
      await sleep(480);
      const moodShot = path.join(OUT_DIR, `${SHOT_PREFIX}_mood.png`);
      const img4 = await agent.getScreenshot();
      fs.writeFileSync(moodShot, img4);
      console.log(`[emu] Saved mood screenshot: ${moodShot} (${img4.length} bytes)`);
    }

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
