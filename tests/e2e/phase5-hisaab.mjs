import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import { once } from 'node:events';
import net from 'node:net';
import { setTimeout as delay } from 'node:timers/promises';

const root = path.resolve(import.meta.dirname, '../..');
const scratch = await mkdtemp(path.join(os.tmpdir(), 'boldukaan-e2e-'));
const dbPath = path.join(scratch, 'shop.db');
let port = Number(process.env.BOLDUKAAN_E2E_PORT || 0);
let baseUrl;
const python = process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
const chromePath = process.env.CHROME_PATH || (process.platform === 'win32'
  ? 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe' : 'google-chrome');
let server;
let browser;
let socket;
let nextId = 0;
const pending = new Map();
const runtimeErrors = [];
const demoMathOnly = process.argv.includes('--demo-math-only');

function launch(command, args, options = {}) {
  const child = spawn(command, args, { detached: process.platform !== 'win32', stdio: ['ignore', 'pipe', 'pipe'], ...options });
  let output = '';
  child.stdout?.on('data', (data) => { output += data; });
  child.stderr?.on('data', (data) => { output += data; });
  child.output = () => output;
  return child;
}

async function stop(child) {
  if (!child || child.exitCode != null || child.signalCode != null) return;
  try {
    if (process.platform === 'win32') {
      spawnSync('taskkill', ['/PID', String(child.pid), '/T', '/F'], { windowsHide: true, stdio: 'ignore' });
    } else process.kill(-child.pid, 'SIGTERM');
  } catch { return; }
  await Promise.race([once(child, 'exit'), delay(1500)]);
  if (child.exitCode == null && child.signalCode == null) {
    try {
      if (process.platform === 'win32') {
        spawnSync('taskkill', ['/PID', String(child.pid), '/T', '/F'], { windowsHide: true, stdio: 'ignore' });
      }
      else process.kill(-child.pid, 'SIGKILL');
    } catch { /* process already exited */ }
    await Promise.race([once(child, 'exit'), delay(1500)]);
  }
}

async function waitFor(check, description, timeout = 20000) {
  const until = Date.now() + timeout;
  let last;
  while (Date.now() < until) {
    try {
      last = await check();
      if (last) return last;
    } catch (error) { last = error; }
    await delay(150);
  }
  throw new Error(`Timed out waiting for ${description}${last ? `: ${last}` : ''}`);
}

function cdp(method, params = {}) {
  const id = ++nextId;
  socket.send(JSON.stringify({ id, method, params }));
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => { pending.delete(id); reject(new Error(`CDP timeout: ${method}`)); }, 10000);
    pending.set(id, { resolve, reject, timer });
  });
}

async function evaluate(expression) {
  const result = await cdp('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
  if (result.exceptionDetails) throw new Error(result.exceptionDetails.text || 'Browser evaluation failed');
  return result.result?.value;
}

async function click(selector) {
  const found = await evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); if (!el) return false; el.click(); return true; })()`);
  assert.equal(found, true, `Missing clickable control: ${selector}`);
}

async function clickText(selector, pattern) {
  const found = await evaluate(`(() => { const el = [...document.querySelectorAll(${JSON.stringify(selector)})].find((item) => ${pattern}.test(item.textContent)); if (!el) return false; el.click(); return true; })()`);
  assert.equal(found, true, `Missing matching button: ${selector}`);
}

async function type(selector, text) {
  const filled = await evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); if (!el) return false; el.focus(); const setter = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), 'value').set; setter.call(el, ${JSON.stringify(text)}); el.dispatchEvent(new Event('input', { bubbles: true })); return true; })()`);
  assert.equal(filled, true, `Missing input: ${selector}`);
}

async function command(text) {
  const expanded = await evaluate(`(() => { const b = document.querySelector('#capsule-keyboard'); if (b && b.getAttribute('aria-expanded') !== 'true') b.click(); return true; })()`);
  assert.equal(expanded, true);
  await waitFor(() => evaluate("document.querySelector('#send-btn') && !document.querySelector('#send-btn').disabled"), 'enabled Send button');
  await type('#cmd-input', text);
  await click('#send-btn');
}

async function bodyText() { return evaluate('document.body.innerText'); }

async function main() {
  if (!port) {
    const probe = net.createServer();
    await new Promise((resolve, reject) => probe.listen(0, '127.0.0.1', resolve).once('error', reject));
    port = probe.address().port;
    await new Promise((resolve, reject) => probe.close((error) => error ? reject(error) : resolve()));
  }
  baseUrl = `http://127.0.0.1:${port}`;
  server = launch(python, ['-m', 'uvicorn', 'app.main:app', '--app-dir', root + '/backend', '--host', '127.0.0.1', '--port', String(port)], {
    cwd: root,
    env: { ...process.env, BOLDUKAAN_DB: dbPath },
  });
  await waitFor(async () => {
    if (server.exitCode != null) throw new Error(server.output());
    try { return (await fetch(`${baseUrl}/api/health`)).ok; } catch { return false; }
  }, 'local app server');

  const profile = path.join(scratch, 'chrome');
  browser = launch(chromePath, [
    '--headless=new', '--no-sandbox', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--remote-debugging-port=0', `--user-data-dir=${profile}`, '--window-size=390,844',
    '--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', 'about:blank',
  ]);
  // Chrome chooses an available debugging port and records it inside the fresh profile.
  const devtoolsPort = await waitFor(async () => {
    try { return Number((await readFile(path.join(profile, 'DevToolsActivePort'), 'utf8')).split('\n')[0]); }
    catch { return false; }
  }, 'Chrome DevTools port');
  const targets = await waitFor(async () => {
    if (browser.exitCode != null) throw new Error(browser.output());
    try { return await (await fetch(`http://127.0.0.1:${devtoolsPort}/json/list`)).json(); } catch { return false; }
  }, 'Chrome DevTools target');
  const page = targets.find((target) => target.type === 'page');
  assert.ok(page?.webSocketDebuggerUrl, 'Chrome did not expose a page target');
  socket = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    socket.addEventListener('open', resolve, { once: true });
    socket.addEventListener('error', reject, { once: true });
  });
  socket.addEventListener('message', (event) => {
    const message = JSON.parse(event.data);
    if (message.method === 'Runtime.exceptionThrown') runtimeErrors.push(message.params.exceptionDetails?.text || 'uncaught exception');
    if (message.method === 'Runtime.consoleAPICalled' && message.params.type === 'error') {
      runtimeErrors.push(message.params.args?.map((arg) => arg.value ?? arg.description).join(' ') || 'console.error');
    }
    if (message.id && pending.has(message.id)) {
      const item = pending.get(message.id);
      clearTimeout(item.timer);
      pending.delete(message.id);
      message.error ? item.reject(new Error(message.error.message)) : item.resolve(message.result);
    }
  });
  try {
    await cdp('Runtime.enable');
    await cdp('Page.enable');
    await cdp('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
    await cdp('Page.navigate', { url: baseUrl });
    await waitFor(() => evaluate("document.querySelector('#first-run-assistant')?.open"), 'first-run assistant');
    const initialViewport = await evaluate("({ width: innerWidth, height: innerHeight, scrollWidth: document.documentElement.scrollWidth })");
    assert.equal(initialViewport.width, 390, `Expected a 390px phone viewport, got ${JSON.stringify(initialViewport)}`);
    assert.equal(initialViewport.scrollWidth, 390, `Initial screen overflows horizontally: ${JSON.stringify(initialViewport)}`);
    await click('[data-setup="next"]');
    if (demoMathOnly) {
      await click('[data-setup="demo"]');
      await waitFor(() => evaluate("!document.querySelector('#first-run-assistant')?.open && !document.querySelector('#judge-tour')?.hidden"), 'demo tour intro');
      await clickText('#judge-tour button', '/start fresh demo/i');
      await waitFor(() => evaluate("document.querySelector('#judge-tour .tour-caption')?.innerText"), 'first tour step');
      for (let step = 0; step < 18; step += 1) {
        const caption = await evaluate("document.querySelector('#judge-tour .tour-caption')?.innerText || ''");
        if (/Close saved for/i.test(caption)) break;
        await click('#judge-tour .tour-actions button:first-child');
        await waitFor(() => evaluate("!document.querySelector('#judge-tour')?.hidden && !document.querySelector('#judge-tour .tour-card')?.getAttribute('aria-busy')?.includes('true')"),
          `tour step ${step + 1}`);
        await delay(250);
      }
      const closeCaption = await waitFor(async () => {
        const value = await evaluate("document.querySelector('#judge-tour .tour-caption')?.innerText || ''");
        return /Close saved for/i.test(value) ? value : false;
      }, 'tour saved close');
      assert.match(closeCaption, /4,160|4160/, `Expected clean ₹4,160 demo close, got: ${closeCaption}`);
      assert.match(closeCaption, /150.*classify/i, `Expected separate ₹150 unclassified UPI receipt, got: ${closeCaption}`);
      await clickText('#view-nav button', '/khata/i');
      await waitFor(async () => /Ramesh Kumar/i.test(await bodyText()), 'Khata view');
      const khataText = await bodyText();
      assert.match(khataText, /Ramesh Kumar[\s\S]{0,120}300|300[\s\S]{0,120}Ramesh Kumar/i,
        `Expected demo Khata balance Rs 300 after the close, got: ${khataText.slice(-1200)}`);
      assert.deepEqual(runtimeErrors, [], `Browser runtime errors: ${runtimeErrors.join('; ')}`);
      console.log(`PASS: 390x844 fresh demo tour close ${closeCaption}; Khata shows Ramesh Rs 300`);
      return;
    }
    await type('[data-setup="form"] input[name="name"]', 'Phase Five Shop');
    await type('[data-setup="form"] input[name="owner"]', 'Test Owner');
    await click('[data-setup="form"] button[type="submit"]');
    await waitFor(() => evaluate("!document.querySelector('#first-run-assistant')?.open"), 'new shop setup');

    await command('Subah 500 the, doodh wale ko 260 diye, Ramesh ne 150 purana udhaar cash diya, aur ab galle mein 4200 hain');
    await waitFor(() => evaluate("document.querySelector('#reply-actions')?.children.length > 0"), 'close review follow-up question');
    const firstReply = await evaluate("document.querySelector('#reply-text')?.innerText || ''");
    assert.match(firstReply, /₹150 dene se pehle Ramesh ka kitna baaki tha/i,
      `Expected Galla's old-udhaar balance question, got: ${firstReply}`);

    // Galla's empty-shop balance clarification contract: “450 baaki tha” must produce
    // a Rs 300 read-back before the single confirmation action is enabled.
    await command('450 baaki tha');
    try {
      await waitFor(async () => /300/.test(await bodyText()), 'Rs 300 repayment read-back');
    } catch (error) {
      throw new Error(`${error.message}. Current screen: ${(await bodyText()).slice(-1800)}`);
    }
    const readback = await bodyText();
    assert.match(readback, /300/);
    const readbackCaption = await evaluate("document.querySelector('#reply-text')?.innerText || ''");
    assert.match(readbackCaption, /150.*jama.*300.*abhi baaki/i,
      `Expected Rs 150 jama and Rs 300 abhi baaki read-back, got: ${readbackCaption}`);
    await waitFor(() => evaluate("[...document.querySelectorAll('#reply-actions button')].some((b) => /haan/i.test(b.textContent))"), 'Haan action');
    await clickText('#reply-actions button', '/haan/i');
    await waitFor(() => evaluate("document.querySelector('.close-record .close-record-evidence, .close-record .close-record-lines')"), 'saved close card with evidence');
    const savedAmount = await evaluate("document.querySelector('.close-record .close-estimate-amount, .close-record .close-record-evidence')?.innerText");
    assert.match(savedAmount ?? '', /₹|Rs|[0-9]/, 'Saved close omits its paid-sales figure');

    await waitFor(() => evaluate("[...document.querySelectorAll('#view-nav button')].some((b) => /Khata/i.test(b.textContent))"), 'Khata navigation');
    const khataButton = await evaluate("[...document.querySelectorAll('#view-nav button')].find((b) => /Khata/i.test(b.textContent))?.id");
    if (khataButton) await click(`#${khataButton}`);
    else await click('[data-view="khata"]');
    await waitFor(async () => /Ramesh/i.test(await bodyText()), 'Ramesh Khata row');
    const khataText = await bodyText();
    assert.match(khataText, /Ramesh[\s\S]{0,100}300|300[\s\S]{0,100}Ramesh/i, `Khata does not show Rs 300: ${khataText}`);

    // On a second empty shop, defer the unknown opening balance and verify that it
    // is carried into the next-morning follow-up UI. Move only this isolated test
    // shop's business-date markers back one day to simulate the next morning.
    await click('#create-shop-btn');
    await waitFor(() => evaluate("document.querySelector('#new-shop-name') && !document.querySelector('#new-shop-name').closest('[hidden]')"), 'create-shop form');
    await type('#new-shop-name', 'Phase Five Unknown');
    await type('#new-shop-owner', 'Test Owner');
    const submitted = await evaluate("(() => { const form = document.querySelector('#new-shop-name')?.form; if (!form || !form.checkValidity()) return false; form.requestSubmit(); return true; })()");
    assert.equal(submitted, true, 'Second shop form was not valid');
    try {
      await waitFor(() => evaluate("document.querySelector('#shop-picker')?.selectedOptions[0]?.textContent.includes('Phase Five Unknown')"), 'second empty shop');
    } catch (error) {
      throw new Error(`${error.message}. Picker: ${await evaluate("document.querySelector('#shop-picker')?.outerHTML || 'missing'")}; screen: ${(await bodyText()).slice(-900)}`);
    }
    await command('Subah 500 the, doodh wale ko 260 diye, Ramesh ne 150 purana udhaar cash diya, aur ab galle mein 4200 hain');
    await waitFor(() => evaluate("[...document.querySelectorAll('#reply-actions button')].some((b) => /abhi pata nahi/i.test(b.textContent))"), 'unknown-balance action');
    await clickText('#reply-actions button', '/abhi pata nahi/i');
    await waitFor(() => evaluate("[...document.querySelectorAll('#reply-actions button')].some((b) => /haan/i.test(b.textContent))"), 'unknown-balance close review');
    await clickText('#reply-actions button', '/haan/i');
    await waitFor(() => evaluate("document.querySelector('.close-record')"), 'saved unknown-balance close');
    const shopId = await evaluate("Number(document.querySelector('#shop-picker')?.value)");
    const script = [
      'from datetime import timedelta',
      'from app.db import Database, now',
      'import os',
      'db = Database(os.environ["BOLDUKAAN_DB"])',
      `shop_id = ${shopId}`,
      'yesterday = (now().date() - timedelta(days=1)).isoformat()',
      'db.run("UPDATE galla_close_records SET business_date = ? WHERE shop_id = ?", (yesterday, shop_id))',
      'db.run("UPDATE galla_pending_balances SET business_date = ? WHERE shop_id = ?", (yesterday, shop_id))',
      'db.conn.close()',
    ].join('\n');
    const shifted = spawnSync(python, ['-c', script], { cwd: root, env: { ...process.env, BOLDUKAAN_DB: dbPath,
      PYTHONPATH: path.join(root, 'backend') }, encoding: 'utf8' });
    assert.equal(shifted.status, 0, `Could not simulate next morning: ${shifted.stderr}`);
    await command('kal ka baaki kaam');
    await waitFor(async () => /Kal ke faisle baaki/.test(await bodyText()), 'next-morning card');
    const morningText = await bodyText();
    assert.match(morningText, /Ramesh ne .*150.*jama.*purana baaki batayein/i,
      `Unknown balance is missing from next-morning card: ${morningText.slice(-1400)}`);
    assert.match(morningText, /Rakam dekhein/i, 'Next-morning card is missing the balance entry control');
    assert.deepEqual(runtimeErrors, [], `Browser runtime errors: ${runtimeErrors.join('; ')}`);
    console.log(`PASS: 390x844 first run; read-back “${readbackCaption}”; saved close paid sales ${savedAmount}; Khata Rs 300; unknown balance appears in next-morning card`);
  } finally {
    socket.close();
    socket = null;
  }
}

try {
  await main();
} catch (error) {
  console.error(error);
  if (server?.output()) console.error(`Server log:\n${server.output()}`);
  if (browser?.output()) console.error(`Chrome log:\n${browser.output()}`);
  process.exitCode = 1;
} finally {
  socket?.close();
  await stop(browser);
  await stop(server);
  await rm(scratch, { recursive: true, force: true });
}
