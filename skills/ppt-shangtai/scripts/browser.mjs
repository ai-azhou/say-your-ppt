import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { createWriteStream } from 'node:fs';
import { mkdtemp, readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { setTimeout as pause } from 'node:timers/promises';

const request = JSON.parse(await readFile(process.argv[2], 'utf8'));
const now = () => performance.now();
const elapsed = start => Math.round(now() - start);
const child = async (flags, label) => {
  const profile = await mkdtemp(join(request.temp, 'profile-'));
  const log = join(request.temp, `${label}.stderr`);
  const args = [
    '--headless=new', '--disable-gpu', '--use-mock-keychain', '--password-store=basic',
    `--user-data-dir=${profile}`, '--no-first-run', '--disable-background-networking',
    '--allow-file-access-from-files', '--force-device-scale-factor=1',
    '--force-color-profile=srgb', '--hide-scrollbars', '--window-size=1920,1080', ...flags,
  ];
  const proc = spawn(request.browser, args, { stdio: ['ignore', 'pipe', 'pipe'] });
  const logStream = createWriteStream(log);
  proc.stderr.pipe(logStream);
  const exit = once(proc, 'close');
  exit.catch(() => {});
  if (request.driver === 'cli') {
    const timer = setTimeout(() => proc.kill('SIGKILL'), 35_000);
    timer.unref();
    proc.once('close', () => clearTimeout(timer));
  }
  const record = { pid: proc.pid, profile, log, args };
  console.error(JSON.stringify(record));
  return { proc, record, exit, logStream };
};

async function stop(browser) {
  if (browser.proc.exitCode === null && browser.proc.signalCode === null) {
    browser.proc.kill('SIGTERM');
  }
  const deadline = setTimeout(() => browser.proc.kill('SIGKILL'), 2000);
  try { await browser.exit; } finally { clearTimeout(deadline); }
}

async function retry(operation, timeoutMs, label) {
  const end = now() + timeoutMs;
  let last;
  while (now() < end) {
    try {
      const value = await operation();
      if (value) return value;
    } catch (error) { last = error; }
    await pause(35);
  }
  throw Error(`${label}: ${last ?? '超时'}`);
}

async function connect(url) {
  const ws = new WebSocket(url);
  await Promise.race([once(ws, 'open'), pause(3500, null, { ref: false }).then(() => {
    throw Error('WebSocket 开启超时');
  })]);
  const pending = new Map();
  let counter = 0;
  ws.addEventListener('message', ({ data }) => {
    const reply = JSON.parse(data);
    const entry = pending.get(reply.id);
    if (!entry) return;
    pending.delete(reply.id);
    clearTimeout(entry.timer);
    if (reply.error) entry.reject(Error(JSON.stringify(reply.error)));
    else entry.resolve(reply.result);
  });
  ws.addEventListener('close', () => {
    for (const entry of pending.values()) {
      clearTimeout(entry.timer);
      entry.reject(Error('浏览器调试连接关闭'));
    }
    pending.clear();
  });
  function send(method, params = {}) {
    const id = ++counter;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        pending.delete(id);
        reject(Error(`${method} 超时`));
      }, 12_000);
      pending.set(id, { resolve, reject, timer });
      ws.send(JSON.stringify({ id, method, params }));
    });
  }
  return { send, close: () => ws.close() };
}

function addFontProbes() {
  const root = document.querySelector('main.slide');
  const groups = new Map();
  const nodes = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let node; (node = nodes.nextNode());) {
    const han = node.data.match(/\p{Script=Han}/gu);
    const el = node.parentElement;
    if (!han || !el.getClientRects().length) continue;
    const css = getComputedStyle(el);
    if (css.visibility !== 'visible') continue;
    const lang = el.closest('[lang]')?.lang || '';
    const key = JSON.stringify([css.fontFamily, css.fontWeight, css.fontStyle, css.fontSize, lang]);
    if (!groups.has(key)) groups.set(key, new Set());
    for (const char of han) groups.get(key).add(char);
  }
  const container = document.createElement('div');
  container.id = '__h2p_font_probes';
  container.style.cssText = 'position:fixed;left:0;top:0;opacity:0;pointer-events:none;';
  for (const [key, chars] of groups) {
    const span = document.createElement('span');
    const [family, weight, style, size, lang] = JSON.parse(key);
    Object.assign(span.style, {
      fontFamily: family, fontWeight: weight, fontStyle: style, fontSize: size, whiteSpace: 'nowrap',
    });
    if (lang) span.lang = lang;
    span.textContent = [...chars].join('');
    container.append(span);
  }
  document.body.append(container);
  return groups.size;
}

async function fallbackFonts(send, evaluate) {
  try {
    if (!await evaluate(`(${addFontProbes.toString()})()`)) return [];
    await send('DOM.enable');
    await send('CSS.enable');
    const { root } = await send('DOM.getDocument', { depth: 0 });
    const { nodeIds } = await send('DOM.querySelectorAll', { nodeId: root.nodeId, selector: '#__h2p_font_probes > span' });
    const replies = await Promise.all(nodeIds.map(nodeId => send('CSS.getPlatformFontsForNode', { nodeId })));
    const faces = replies.map(({ fonts }) => fonts.filter(f => f.familyName && f.glyphCount));
    if (faces.some(fonts => !fonts.length)) return [];
    return [...new Map(faces.flat().map(f => [
      JSON.stringify([f.familyName, f.postScriptName]),
      { family: f.familyName, postscript: f.postScriptName },
    ])).values()];
  } catch {
    return []; // Some browser versions and the command-line driver cannot report faces.
  } finally {
    await evaluate("document.getElementById('__h2p_font_probes')?.remove()").catch(() => {});
  }
}

async function cdp() {
  const start = now();
  const owned = await child(['--remote-debugging-port=0', '--remote-debugging-address=127.0.0.1', 'about:blank'], 'cdp');
  owned.proc.stdout.resume();
  let client;
  try {
    const port = await retry(async () => (await readFile(join(owned.record.profile, 'DevToolsActivePort'), 'utf8')).split('\n')[0], 5000, '调试端口');
    const targets = await retry(async () => {
      const response = await fetch(`http://127.0.0.1:${port}/json/list`, { signal: AbortSignal.timeout(500) });
      return (await response.json()).find(tab => tab.type === 'page');
    }, 5000, '调试页面');
    client = await connect(targets.webSocketDebuggerUrl);
    const { send } = client;
    await send('Page.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 1920, height: 1080, deviceScaleFactor: 1, mobile: false });
    const startupMs = elapsed(start);
    const results = [];
    const evaluate = async expression => {
      const reply = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
      if (reply.exceptionDetails) throw Error(JSON.stringify(reply.exceptionDetails));
      return reply.result.value;
    };
    const screenshot = async destination => {
      const { data } = await send('Page.captureScreenshot', {
        format: 'png', captureBeyondViewport: true, clip: { x: 0, y: 0, width: 1920, height: 1080, scale: 1 },
      });
      await writeFile(destination, Buffer.from(data, 'base64'));
    };
    for (const page of request.pages) {
      const pageStart = now();
      const navigation = await send('Page.navigate', { url: page.url });
      if (navigation.errorText) throw Error(`${page.id} ${navigation.errorText}`);
      const manifest = await retry(() => evaluate(`location.href === ${JSON.stringify(page.url)} && window.__pageLayout`), 6500, page.id);
      await screenshot(page.shot);
      const measureAndShotMs = elapsed(pageStart);
      if (manifest.yahei_fallback) manifest.yahei_fallback_fonts = await fallbackFonts(send, evaluate);
      if (page.underlay && !manifest.fatal) {
        await evaluate('window.__hideLayoutInk()');
        await screenshot(page.underlay);
      }
      results.push({ id: page.id, ms: elapsed(pageStart), measureAndShotMs, manifest });
    }
    return { driver: 'cdp', startupMs, ...owned.record, results };
  } finally {
    client?.close();
    await stop(owned);
  }
}

async function cli() {
  const results = [];
  for (const [index, page] of request.pages.entries()) {
    const start = now();
    const owned = await child(['--dump-dom', `--virtual-time-budget=${request.virtualMs ?? 3000}`,
      `--screenshot=${page.shot}`, page.url], `cli-${index}-${page.id}`);
    const chunks = [];
    owned.proc.stdout.on('data', chunk => chunks.push(chunk));
    const [status, signal] = await owned.exit;
    const stdout = Buffer.concat(chunks).toString();
    const encoded = stdout.match(/<script id="__layout_json"[^>]*>([\w+/=]+)<\/script>/)?.[1];
    const manifest = encoded ? JSON.parse(Buffer.from(encoded, 'base64').toString('utf8')) : null;
    if (!manifest || status !== 0) await writeFile(join(request.temp, `cli-${index}-${page.id}.stdout`), stdout);
    results.push({ id: page.id, ms: elapsed(start), status, signal, ...owned.record, manifest });
  }
  return { driver: 'cli', results };
}

try {
  const result = await (request.driver === 'cli' ? cli : cdp)();
  await writeFile(request.response, JSON.stringify(result));
} catch (error) {
  console.error(error.stack);
  process.exitCode = 1;
}
