// Shoot home, project, client (phone) and home (computer) per direction; compose one sheet each.
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');
const { chromium } = require('playwright');

const out = process.argv[2];
const names = { a: 'A. The Khata', b: 'B. Job Board', c: 'C. Letterhead' };
const RECOMMENDED = 'b'; // this one also gets a dark home

(async () => {
  const browser = await chromium.launch();
  async function shot(file, width, height, mobile, scheme = 'light') {
    const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 2, isMobile: mobile, hasTouch: mobile, colorScheme: scheme });
    const page = await context.newPage();
    await page.goto(pathToFileURL(file).href);
    await page.evaluate(() => document.fonts.ready.then(() => true));
    const sideways = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    if (sideways > 1) console.log(`SIDEWAYS SCROLL ${sideways}px: ${file} at ${width}`);
    const png = await page.screenshot({ fullPage: true });
    await context.close();
    return 'data:image/png;base64,' + png.toString('base64');
  }

  for (const [d, name] of Object.entries(names)) {
    const at = (s) => path.join(out, d, s + '.html');
    const phones = [];
    for (const s of ['home', 'project', 'client']) phones.push([s, await shot(at(s), 360, 780, true)]);
    if (d === RECOMMENDED) phones.push(['home, dark', await shot(at('home'), 360, 780, true, 'dark')]);
    const desk = await shot(at('home'), 1280, 900, false);
    const width = phones.length * 384 + 24;
    const context = await browser.newContext({ viewport: { width, height: 800 }, deviceScaleFactor: 2 });
    const page = await context.newPage();
    await page.setContent(`<style>body{margin:0;padding:24px;background:#8d8d8d;font-family:sans-serif;color:#000}
      h1{margin:0 0 20px;font-size:40px}h2{font-size:18px;margin:0 0 8px}
      .p{display:flex;gap:24px;align-items:flex-start;margin-bottom:24px}figure{margin:0}img{display:block}</style>
      <h1>${name}</h1><div class="p">${phones.map(([s, src]) => `<figure><h2>Phone: ${s}</h2><img width="360" src="${src}"></figure>`).join('')}</div>
      <h2>Computer: home</h2><img width="${width - 48}" src="${desk}">`);
    await page.screenshot({ path: path.join(out, `sheet-${d}.png`), fullPage: true });
    await context.close();
  }
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
