#!/usr/bin/env node
/**
 * Akashic Wrist v0.16.0 (3-Screen Symbiote + Chiu-Chiu Curious Q&A) 端到端回放脚本（5 帧实拍 + 幂等断言）：
 * 1. 第 1 屏：Apple Music 耳机同频 + 双行实时滚歌词（3 页底点）
 * 2. 第 2 屏「啾啾想懂你」题 1/3：作息猜测（qa_sleepy 1:1 头像 + 是/不清楚/不是）
 * 3. 第 2 屏点「是的」-> 切题 2/3：外卖口味（qa_hungry 1:1 头像 + +5★ 反馈）
 * 4. 连答「不清楚」「不是」清空队列 -> 第 2 屏温柔休息态（qa_rest_happy 128x128 + 已印证 3 个细节）
 * 5. 第 3 屏「她眼中的你」：显示「已懂 3 题」+ 星砂 25 -> 40★ + 润色手账卡 + 重复回答幂等不重奖断言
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

const OUT_DIR = process.argv[2] ? path.resolve(process.argv[2]) : '/tmp/wrist_v0160_shots';
const BRIDGE_PORT = 18246;
const QEMU_HOST = '10.0.2.2';
const E2E_TOKEN = 'e2e-v0160-qa-three-screen-token-2026';

const ADB_DIR = path.join(EMU_ROOT, '@miwt', 'adb', 'bin', 'linux');
process.env.PATH = `${ADB_DIR}:${process.env.PATH || ''}`;
process.env.ADB_MDNS = '0';
delete process.env.DISPLAY;
delete process.env.WAYLAND_DISPLAY;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function buildTempRpk() {
  const tmpDir = '/tmp/wrist_v0160_watch_app';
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
  const xs = [370, 310, 250, 190, 130, 70];
  agent.sendMouse({ x: xs[0], y, buttons: 1 });
  for (let i = 1; i < xs.length; i++) {
    await sleep(50);
    agent.sendMouse({ x: xs[i], y, buttons: 1 });
  }
  // 300px > 216px (50% of 432px) + 180ms hold => zero release velocity, strictly +1 page!
  await sleep(180);
  agent.sendMouse({ x: xs[xs.length - 1], y, buttons: 0 });
}

async function saveShot(agent, name) {
  const full = path.join(OUT_DIR, name);
  const buf = await agent.getScreenshot();
  fs.writeFileSync(full, buf);
  console.log(`[v0160-e2e] Saved ${name} (${buf.length} bytes)`);
}

function httpReq(method, urlPath, headers = {}, bodyStr = '') {
  return new Promise((resolve, reject) => {
    const h = { ...headers };
    if (bodyStr) h['Content-Length'] = Buffer.byteLength(bodyStr);
    const req = http.request({ host: '127.0.0.1', port: BRIDGE_PORT, path: urlPath, method, headers: h }, (res) => {
      const chunks = [];
      res.on('data', (c) => chunks.push(c));
      res.on('end', () => resolve({ status: res.statusCode, headers: res.headers, body: Buffer.concat(chunks) }));
    });
    req.on('error', reject);
    if (bodyStr) req.write(bodyStr);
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
  ("heart_rate", now_ts - 90, json.dumps({"bpm": 79}), obs_iso),
  ("steps_daily", now_ts - 90, json.dumps({"steps": 4520}), obs_iso),
  ("posture", now_ts - 60, json.dumps({"sit_minutes": 15}), obs_iso),
  ("vitality", now_ts - 90, json.dumps({"vitality_pct": 76}), obs_iso),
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
  const tmpData = '/tmp/wrist_v0160_data';
  const tmpWatch = '/tmp/wrist_v0160_watch';
  const tmpDb = path.join(tmpData, 'mi_health_e2e.sqlite3');
  fs.rmSync(tmpData, { recursive: true, force: true });
  fs.rmSync(tmpWatch, { recursive: true, force: true });
  fs.mkdirSync(path.join(tmpData, 'lyrics_cache'), { recursive: true });
  fs.mkdirSync(path.join(tmpWatch, 'events'), { recursive: true });
  fs.mkdirSync(path.join(tmpWatch, 'journal'), { recursive: true });
  fs.mkdirSync(path.join(tmpWatch, 'log'), { recursive: true });
  fs.mkdirSync(path.join(tmpWatch, 'sources'), { recursive: true });

  const realWatch = '/home/namei/.akashic/workspace/watch';
  for (const rel of ['cases.md', 'WATCH.md', 'places.md']) {
    const src = path.join(realWatch, rel);
    if (fs.existsSync(src)) fs.copyFileSync(src, path.join(tmpWatch, rel));
  }
  const realTaste = path.join(realWatch, 'sources', 'phone-taste.jsonl');
  if (fs.existsSync(realTaste)) fs.copyFileSync(realTaste, path.join(tmpWatch, 'sources', 'phone-taste.jsonl'));
  fs.writeFileSync(path.join(tmpWatch, 'journal', '2026-11-24.md'), '# Day 1\n', 'utf-8');

  // Seed 3 questions so we can capture Q1, Q2, and the All-Done Resting State!
  fs.writeFileSync(
    path.join(tmpWatch, 'wrist-questions.json'),
    JSON.stringify({
      schema_version: 1,
      updated_at: nowIsoCst(0),
      questions: [
        {
          id: 'q_e2e_01',
          tag: '作息猜测',
          mood: 'sleepy',
          question: '最近常熬到凌晨一点后才歇下，主要是因为求职复习和项目冲刺叠在一起吗？',
          context: '观察：近两周多在 01:00 前后入睡'
        },
        {
          id: 'q_e2e_02',
          tag: '外卖口味',
          mood: 'hungry',
          question: '平时帮你挑外卖放购物车时，是不是优先避开重油重辣、选清淡一点更合胃口？',
          context: '盲区：挑外卖加购时不想帮你踩雷'
        },
        {
          id: 'q_e2e_03',
          tag: '清晨边界',
          mood: 'care',
          question: '没课也没组会的早晨，只要不是快递或 HR 急事，十点前都安静等你自然醒好吗？',
          context: '观察：你常靠上午晚起补足 8 小时睡眠'
        }
      ]
    }),
    'utf-8'
  );

  const tDay = todayStrCst();
  if (!fs.existsSync(path.join(tmpWatch, 'WATCH.md'))) {
    fs.writeFileSync(
      path.join(tmpWatch, 'WATCH.md'),
      [
        '## 叫醒我',
        '- [phone.job] BOSS 直聘有 HR 真人回复或面试邀约时叫我',
        '- [ambient-today] 明晚若有降雨、降雪或明显降温，睡前提醒带伞添衣',
        '- [资讯] OpenAI 发布新一代 GPT 正式模型时叫我',
        '- [游戏] Apex 英雄新赛季与通行证切换公告时叫我',
        '',
        '## 留意',
        '- 深夜 23:00 后非急事不打扰',
        '- 组会与专注写代码期间保持静音',
      ].join('\n') + '\n',
      'utf-8'
    );
  }
  fs.writeFileSync(
    path.join(tmpWatch, 'user-current.md'),
    [
      '---',
      `updated: ${tDay}`,
      '---',
      '- **作息与日常节律**：他仍是长夜型作息，白天常驻创客空间（12-01 至 12-16 跨会话时间线）。',
      '- **两条主线**：求职与科研并行，25 家已投岗位在等回复（12-16 仓库核查）。',
      '- **对助手的期待**：反感机械打扰，看重自然惦记。',
    ].join('\n') + '\n',
    'utf-8'
  );
  const logEntries = [
    '- 05:06 整理记忆：complete',
    `- 10:09 记忆改动：+ - BOSS 直聘给 HR 发首条打招呼/投递语时要自然得体、直奔主题，严禁自称“同学”或过度客套（用户觉得尬），发错也不要在聊天里补发更正消息（${tDay}）。`,
  ];
  for (let k = 0; k < 16; k++) {
    const hh = String(8 + Math.floor(k / 2)).padStart(2, '0');
    const mm = k % 2 === 0 ? '15' : '45';
    logEntries.push(`- ${hh}:${mm} #e80${String(k).padStart(2, '0')} [phone.media] 常规动态 ${k} → log｜安静归档不打扰（deepseek-flash）`);
  }
  logEntries.push('- 16:30 #e8099 [arXiv AI] Symbiote Memory Agent → inbox｜值得晚间细看（deepseek-flash）');
  fs.writeFileSync(path.join(tmpWatch, 'log', `${tDay}.md`), logEntries.join('\n') + '\n', 'utf-8');
  fs.writeFileSync(
    path.join(tmpWatch, 'trail.md'),
    [
      `- [${tDay} 02:35] 待看列表｜去过：nowcoder.com、openai.com`,
      `- [${tDay} 05:06] 整理记忆｜改了：memory/topics/user-current.md`,
      `- [${tDay} 10:09] 叫醒主 Agent｜对他说：昨晚排队的传音控股「AI Agent 工程师」刚补投成功啦`,
    ].join('\n') + '\n',
    'utf-8'
  );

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
        [48000, '可能从此以后 学会珍惜天长和地久']
      ]
    }),
    'utf-8'
  );

  makeFreshHealthDb(tmpDb);

  const evPath = path.join(tmpWatch, 'events', `${todayStrCst()}.jsonl`);
  const events = [
    { id: 'e9601', source: 'ambient-today', at: nowIsoCst(-1800), title: '合肥今日小雪 0°C～1°C（较昨日降温 3°C）｜晚间', text: '实时 小雪 1.0°C；今日降水概率 92%。' },
    { id: 'e9602', source: 'phone.location', at: nowIsoCst(-1500), title: '位置更新', text: '31.7786,117.2005【创客空间】 · wifi' },
    { id: 'e9603', source: 'mi_health.sleep', at: nowIsoCst(-7200), title: '今日睡眠已稳定：9小时33分', text: '睡眠日期：今日' },
    { id: 'e9604', source: 'phone.media', at: nowIsoCst(-35), title: 'Apple Music [playing] 红豆', text: '红豆 · 王菲' }
  ];
  fs.writeFileSync(evPath, events.map((e) => JSON.stringify(e)).join('\n') + '\n', 'utf-8');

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
      unlocked_badges: ['first_snow', 'craft_streak', 'music_lover'],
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
        const r = await httpReq('GET', '/healthz');
        if (r.status === 200) break;
      } catch (_) {}
      await sleep(250);
    }

    const rMind = await httpReq('GET', '/mind', { Authorization: `Bearer ${E2E_TOKEN}` });
    const mJson = JSON.parse(rMind.body.toString('utf-8'));
    console.log(`[v0160-e2e] /mind bytes=${rMind.body.length}, qa_pending=${mJson.qa.pending_count}, ms0=${mJson.memory.milestones[0] && mJson.memory.milestones[0].tag}`);
    if (mJson.qa.pending_count !== 3) {
      throw new Error(`Expected 3 pending QA items, got ${mJson.qa.pending_count}`);
    }
    if (!mJson.memory || !Array.isArray(mJson.memory.watching_items) || mJson.memory.watching_items.length < 2) {
      throw new Error(`Expected >=2 watching_items in Plan 1 /mind, got ${JSON.stringify(mJson.memory && mJson.memory.watching_items)}`);
    }
    if (!mJson.memory.milestones || mJson.memory.milestones[0].tag !== '今日新记') {
      throw new Error(`Expected slot #0 今日新记 milestone, got ${JSON.stringify(mJson.memory.milestones)}`);
    }

    console.log('[v0160-e2e] Starting Vela_Miwear5 emulator...');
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
        await sleep(4800);
        break;
      }
    }

    // Shot 1: Screen 1 — Music + Dual-line lyrics + 3 bottom dots
    await saveShot(agent, 'v0160_01_screen1_music.png');

    // Shot 2: Swipe left -> Screen 2「啾啾想懂你」Question 1/3 (作息猜测)
    await sendSwipeLeft(agent);
    await sleep(1500);
    await saveShot(agent, 'v0160_02_qa_sleep_q1.png');

    // Shot 3: Tap「是的」(right button: left=284..406, top=318..398 -> center 345, 358) -> Question 2/3 (外卖口味)
    await sendTap(agent, 345, 358);
    await sleep(1100);
    await saveShot(agent, 'v0160_03_qa_food_q2.png');

    // Shot 4: Tap「不清楚」(center 216, 358) on Q2, then tap「不是」(left 85, 358) on Q3 -> All-done resting state!
    await sendTap(agent, 216, 358);
    await sleep(950);
    await sendTap(agent, 85, 358);
    await sleep(1200);
    await saveShot(agent, 'v0160_04_qa_all_done.png');

    // Shot 5: Swipe left -> Screen 3「她眼中的你」方案 1（今日新记 + 正替你盯着 + 巡守漏斗与后台足迹）
    await sendSwipeLeft(agent);
    await sleep(1400);
    await saveShot(agent, 'v0160_05_screen3_memory.png');

    // Shot 6: Tap top card (center 216, 138) -> cycles to optimistic「腕上印证」from Screen 2 Q&A!
    await sendTap(agent, 216, 138);
    await sleep(750);
    await saveShot(agent, 'v0160_06_screen3_qa_confirmed.png');

    // Verify wrist-answers.jsonl has 3 answers: yes, unsure, no
    const ansLines = fs.readFileSync(path.join(tmpWatch, 'wrist-answers.jsonl'), 'utf-8').trim().split('\n').map((l) => JSON.parse(l));
    console.log('[v0160-e2e] recorded answers:', ansLines.map((x) => `${x.question_id}=${x.answer}`).join(', '));
    if (ansLines.length !== 3 || ansLines[0].answer !== 'yes' || ansLines[1].answer !== 'unsure' || ansLines[2].answer !== 'no') {
      throw new Error(`Unexpected answers: ${JSON.stringify(ansLines)}`);
    }

    // Verify idempotent duplicate POST /qa/answer does not double-award stardust
    const dupRes = await httpReq(
      'POST',
      '/qa/answer',
      { Authorization: `Bearer ${E2E_TOKEN}`, 'Content-Type': 'application/json' },
      JSON.stringify({ question_id: 'q_e2e_01', answer: 'yes', request_id: 'dup_test' })
    );
    const dupObj = JSON.parse(dupRes.body.toString('utf-8'));
    const wsObj = JSON.parse(fs.readFileSync(path.join(tmpData, 'wrist_world_state.json'), 'utf-8'));
    if (!dupObj.duplicate || wsObj.stardust_total !== 40) {
      throw new Error(`Idempotency failed: dup=${JSON.stringify(dupObj)}, stardust=${wsObj.stardust_total}`);
    }
    console.log('[v0160-e2e] ALL 3-SCREEN QA ASSERTIONS & 5 SCREENSHOTS PASSED!');
  } finally {
    if (agent) {
      try { agent.close(); } catch (_) {}
    }
    try { await mgr.stopVvd('Vela_Miwear5'); } catch (_) {}
    try { execSync("pkill -f '[q]emu-system-armel' 2>/dev/null || true"); } catch (_) {}
    try { bridgeProc.kill('SIGTERM'); } catch (_) {}
    try { udsProc.kill('SIGTERM'); } catch (_) {}
    fs.rmSync('/tmp/wrist_v0160_watch_app', { recursive: true, force: true });
    fs.rmSync(tmpData, { recursive: true, force: true });
    fs.rmSync(tmpWatch, { recursive: true, force: true });
  }
})().then(() => process.exit(0)).catch((err) => {
  console.error('[v0160-e2e] FAILED:', err);
  try { execSync("pkill -f '[q]emu-system-armel' 2>/dev/null || true"); } catch (_) {}
  process.exit(1);
});
