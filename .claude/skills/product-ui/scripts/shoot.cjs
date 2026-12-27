#!/usr/bin/env node
/* Photograph pages on phone, tablet and computer, light and dark, and measure what can be measured.

   node shoot.cjs --out DIR [options] URL_OR_FILE [more...]

   --widths 360,768,1280    screen widths in CSS pixels
   --schemes light,dark
   --login FILE.json        {"url": "/login", "fill": {"input[name=email]": "a@b.c"}, "click": "button[type=submit]"}
                            Made-up accounts only. The url is relative to the first page.
   --no-js                  with scripts off
   --reduced                with reduced motion

   Writes DIR/<page>-<width>-<scheme>.png, DIR/<page>-sheet.png to compare them, and DIR/report.json.
   Only opens localhost and local files. Exit code 1 if a page scrolls sideways, has errors or did not load. */
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');

function options(argv) {
  const o = { out: null, widths: [360, 768, 1280], schemes: ['light', 'dark'], pages: [], js: true, reduced: false, login: null };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--out') o.out = argv[++i];
    else if (a === '--widths') o.widths = argv[++i].split(',').map(Number);
    else if (a === '--schemes') o.schemes = argv[++i].split(',');
    else if (a === '--login') o.login = JSON.parse(fs.readFileSync(argv[++i], 'utf8'));
    else if (a === '--no-js') o.js = false;
    else if (a === '--reduced') o.reduced = true;
    else if (a.startsWith('--')) usage();
    else o.pages.push(address(a));
  }
  if (!o.out || !o.pages.length || o.widths.some((w) => !(w > 0))) usage();
  return o;
}

function usage() {
  console.log(fs.readFileSync(__filename, 'utf8').split('*/')[0].replace(/^#!.*\n\/\* /, ''));
  process.exit(2);
}

function address(given) {
  if (!/^https?:/.test(given)) return pathToFileURL(path.resolve(given)).href;
  const { hostname } = new URL(given);
  if (!['localhost', '127.0.0.1', '[::1]'].includes(hostname)) {
    console.error(`Only localhost and local files: ${given}`);
    process.exit(2);
  }
  return given;
}

function label(url, taken) {
  const u = new URL(url);
  const parts = u.pathname.split('/').filter(Boolean);
  const base = (u.protocol === 'file:' ? parts.slice(-2) : parts).join('-').replace(/\.html?$/, '') + (u.search ? '-' + u.search.slice(1) : '');
  let name = decodeURIComponent(base).replace(/[^\w-]+/g, '_').slice(0, 60) || 'home';
  for (let n = 2; taken.has(name); n++) name = name.replace(/~\d+$/, '') + '~' + n;
  taken.add(name);
  return name;
}

/* Runs in the page. */
function measure() {
  const seen = (e) => {
    const b = e.getBoundingClientRect(), s = getComputedStyle(e);
    return b.width > 1 && b.height > 1 && s.visibility !== 'hidden' && s.opacity !== '0';
  };
  const say = (e) => (e.innerText || e.getAttribute('aria-label') || e.name || e.tagName).trim().replace(/\s+/g, ' ').slice(0, 40);
  const all = [...document.body.querySelectorAll('*')].filter(seen);
  const texts = all.filter((e) => [...e.childNodes].some((n) => n.nodeType === 3 && n.nodeValue.trim()));
  const count = (list, get) => {
    const found = {};
    for (const e of list) { const v = get(getComputedStyle(e)); if (v) found[v] = (found[v] || 0) + 1; }
    return found;
  };
  const small = [...document.querySelectorAll('a[href],button,select,textarea,summary,input:not([type=hidden]),[role=button]')].filter(seen).map((e) => {
    const lab = e.labels && [...e.labels].find((l) => l.contains(e));
    const inText = e.tagName === 'A' && getComputedStyle(e).display === 'inline' && e.parentElement.innerText.trim().length > e.innerText.trim().length + 8;
    const b = (lab || e).getBoundingClientRect();
    return !inText && (b.width < 43.5 || b.height < 43.5) ? `${say(e)} (${Math.round(b.width)}x${Math.round(b.height)})` : null;
  }).filter(Boolean);
  const root = document.documentElement;
  return {
    sideways: Math.max(0, root.scrollWidth - root.clientWidth),
    height: root.scrollHeight,
    smallTargets: small,
    tinyText: texts.filter((e) => parseFloat(getComputedStyle(e).fontSize) < 13).map(say).slice(0, 10),
    underlinedLinks: all.filter((e) => e.tagName === 'A' && getComputedStyle(e).textDecorationLine.includes('underline')).length,
    typeSizes: count(texts, (s) => s.fontSize),
    families: count(texts, (s) => s.fontFamily.split(',')[0]),
    radii: count(all, (s) => (s.borderTopLeftRadius === '0px' ? '' : s.borderTopLeftRadius)),
    textColours: count(texts, (s) => s.color),
    pictures: all.filter((e) => ['IMG', 'svg'].includes(e.tagName)).length,
  };
}

async function main() {
  const { chromium } = require('playwright');
  const o = options(process.argv.slice(2));
  fs.mkdirSync(o.out, { recursive: true });
  const browser = await chromium.launch();
  const taken = new Set();
  const names = o.pages.map((p) => label(p, taken));
  const report = {};
  let bad = false;

  const sets = o.schemes.flatMap((scheme) => o.widths.map((width) => ({ scheme, width })));
  await Promise.all(sets.map(async ({ scheme, width }) => {
    const context = await browser.newContext({
      viewport: { width, height: width < 700 ? 780 : 900 }, colorScheme: scheme, javaScriptEnabled: o.js,
      hasTouch: width < 1000, isMobile: width < 700, reducedMotion: o.reduced ? 'reduce' : 'no-preference',
    });
    const page = await context.newPage();
    let errors = [];
    page.on('pageerror', (e) => errors.push(String(e).slice(0, 200)));
    page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text().slice(0, 200)); });
    if (o.login) {
      await page.goto(new URL(o.login.url, o.pages[0]).href);
      for (const [where, what] of Object.entries(o.login.fill)) await page.fill(where, what);
      await Promise.all([page.waitForNavigation(), page.click(o.login.click)]);
    }
    for (let i = 0; i < o.pages.length; i++) {
      errors = [];
      const key = `${names[i]}-${width}-${scheme}`;
      try {
        const answer = await page.goto(o.pages[i], { waitUntil: 'load', timeout: 15000 });
        if (o.js) await page.evaluate(() => document.fonts.ready.then(() => true));
        await page.waitForTimeout(350);
        const found = await page.evaluate(measure);
        await page.screenshot({ path: path.join(o.out, key + '.png'), fullPage: true });
        report[key] = { status: answer ? answer.status() : null, landed: page.url(), ...found, errors };
        if (found.sideways > 1 || errors.length || (answer && answer.status() >= 500)) bad = true;
      } catch (e) {
        report[key] = { failed: String(e).split('\n')[0], errors };
        bad = true;
      }
    }
    await context.close();
  }));

  const sheetPage = await browser.newPage();
  for (const name of names) {
    const cells = sets.filter((s) => report[`${name}-${s.width}-${s.scheme}`].height).map((s) => {
      const key = `${name}-${s.width}-${s.scheme}`;
      const shown = Math.min(s.width, 620);
      return `<figure><figcaption>${s.width} ${s.scheme}</figcaption><div style="width:${shown}px"><img width="${shown}" src="data:image/png;base64,${fs.readFileSync(path.join(o.out, key + '.png')).toString('base64')}"></div></figure>`;
    }).join('');
    if (!cells) continue;
    await sheetPage.setViewportSize({ width: sets.reduce((w, s) => w + Math.min(s.width, 620) + 16, 16), height: 600 });
    await sheetPage.setContent(`<style>body{margin:16px 0 0 16px;background:#8a8a8a;display:flex;align-items:flex-start}figure{margin:0 16px 16px 0}figcaption{font:14px sans-serif;color:#fff;margin-bottom:6px}div{max-height:1500px;overflow:hidden}</style>${cells}`);
    await sheetPage.screenshot({ path: path.join(o.out, name + '-sheet.png'), fullPage: true });
  }
  await browser.close();

  const sorted = Object.fromEntries(Object.keys(report).sort().map((k) => [k, report[k]]));
  fs.writeFileSync(path.join(o.out, 'report.json'), JSON.stringify(sorted, null, 1));
  for (const [key, r] of Object.entries(sorted)) {
    if (r.failed) { console.log(`${key}: FAILED ${r.failed}`); continue; }
    const n = (x) => Object.keys(x).length;
    console.log(`${key}: ${r.status || 'file'}, ${r.height}px tall, sideways ${r.sideways}, small targets ${r.smallTargets.length}, tiny text ${r.tinyText.length}, ` +
      `type sizes ${n(r.typeSizes)}, families ${n(r.families)}, radii ${n(r.radii)}, text colours ${n(r.textColours)}, underlined links ${r.underlinedLinks}, pictures ${r.pictures}, errors ${r.errors.length}`);
  }
  console.log(`\nNow open ${path.join(o.out, names[0] + '-sheet.png')} and look at it.`);
  process.exit(bad ? 1 : 0);
}

main().catch((e) => { console.error(e); process.exit(1); });
