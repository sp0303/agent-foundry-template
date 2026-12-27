// node sheets.cjs  -> sheet-{a,b,c}.png, raw shots in ./shots, and layout warnings.
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');
const { chromium } = require('playwright');

const D = '/home/user/agent-foundry-template/.worktrees/smriticare-look/apps/smriticare/design/directions';
const OUT = path.join(__dirname, 'shots');
const NAMES = { a: 'A. Day chart', b: 'B. Since last visit', c: 'C. Clinic pass' };

async function shot(browser, file, width, height, name, { dark = false, textScale = 1 } = {}) {
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 2, isMobile: width < 700, hasTouch: width < 700 });
  const page = await ctx.newPage();
  await page.goto(pathToFileURL(file).href);
  await page.evaluate(([d, t]) => {
    if (d) document.documentElement.dataset.theme = 'dark';
    if (t !== 1) document.documentElement.style.fontSize = `${t * 100}%`;
    return document.fonts.ready.then(() => true);
  }, [dark, textScale]);
  const m = await page.evaluate(() => ({ h: document.documentElement.scrollHeight, side: document.documentElement.scrollWidth - innerWidth }));
  if (m.side > 0) console.log(`SIDEWAYS ${name}: ${m.side}px`);
  // grow the window so a fixed bar sits at the end of the page instead of over the content
  await page.setViewportSize({ width, height: Math.max(height, m.h) });
  const out = path.join(OUT, name + '.png');
  await page.screenshot({ path: out });
  await ctx.close();
  return out;
}
const img = (f, w) => `<img width="${w}" src="data:image/png;base64,${fs.readFileSync(f).toString('base64')}">`;

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch();
  for (const d of ['a', 'b', 'c']) {
    const phones = [];
    for (const s of ['home', 'medicines', 'brief']) {
      const f = `${D}/${d}/${s}.html`;
      phones.push([s, await shot(browser, f, 360, 780, `${d}-${s}`)]);
      await shot(browser, f, 320, 700, `${d}-${s}-320-200pct`, { textScale: 2 });
    }
    const desk = await shot(browser, `${D}/${d}/home.html`, 1280, 900, `${d}-home-desktop`);
    if (d === 'a') phones.push(['home, dark', await shot(browser, `${D}/a/home.html`, 360, 780, 'a-home-dark', { dark: true })]);
    const width = phones.length * 384 + 24;
    const page = await browser.newPage({ viewport: { width, height: 600 }, deviceScaleFactor: 2 });
    await page.setContent(`<style>body{margin:0;padding:24px 0 24px 24px;width:${width - 24}px;background:#c9cad0;font:600 18px system-ui;color:#111}h1{font-size:40px;margin:0 0 20px}
      .r{display:flex;gap:24px;align-items:flex-start}figure{margin:0}figcaption{margin:0 0 8px}img{display:block}</style>
      <h1>${NAMES[d]}</h1><div class="r">${phones.map(([s, f]) => `<figure><figcaption>Phone: ${s}</figcaption>${img(f, 360)}</figure>`).join('')}</div>
      <p>Computer: home (made-up family)</p>${img(desk, width - 48)}`);
    await page.screenshot({ path: `${D}/sheet-${d}.png`, fullPage: true });
    await page.close();
    console.log(`sheet-${d}.png ${fs.statSync(`${D}/sheet-${d}.png`).size} bytes (limit 1500000)`);
  }
  await browser.close();
})();
