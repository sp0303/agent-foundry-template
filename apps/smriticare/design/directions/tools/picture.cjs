#!/usr/bin/env node
/* One picture per look: Home on a computer, then Home, Medicines and the brief on a phone.
   node picture.cjs <a|b|c> <out.png> [light|dark]     (run from the directions folder; needs playwright on NODE_PATH)
   Phone pages are photographed with a window as tall as the page, so the bottom bar sits at the real end.
   The long brief is cut at "Taking now" and shown in two columns. */
const { chromium } = require('playwright');
const path = require('path');
const { pathToFileURL } = require('url');
const names = { a: 'A. Day chart', b: 'B. Threads', c: 'C. Station board' };

(async () => {
  const [look, out, scheme = 'light'] = process.argv.slice(2);
  const browser = await chromium.launch();
  const url = (p) => pathToFileURL(path.resolve(look, `${p}.html`)).href;
  const shot = async (page, width, scale) => {
    const c = await browser.newContext({ viewport: { width, height: width < 700 ? 780 : 900 }, colorScheme: scheme, deviceScaleFactor: scale });
    const p = await c.newPage();
    await p.goto(url(page));
    await p.evaluate(() => document.fonts.ready);
    const height = await p.evaluate(() => document.documentElement.scrollHeight);
    await p.setViewportSize({ width, height });
    const cut = await p.evaluate(() => {
      const h = [...document.querySelectorAll('h2')].find((e) => /^Taking now/.test(e.textContent.trim()));
      return h ? Math.round(h.getBoundingClientRect().top - 24) : 0;
    });
    const png = (await p.screenshot()).toString('base64');
    await c.close();
    return { src: `data:image/png;base64,${png}`, height, cut };
  };
  const wide = await shot('home', 1280, 2);
  const [home, meds, brief] = [await shot('home', 360, 2), await shot('medicines', 360, 2), await shot('brief', 360, 2)];
  const phone = (label, s, from, to) => `<figure><figcaption>${label}</figcaption><div class="p" style="height:${to - from}px"><img src="${s.src}" style="margin-top:-${from}px"></div></figure>`;
  const page = await (await browser.newContext({ viewport: { width: 1640, height: 1000 }, deviceScaleFactor: 1.5 })).newPage();
  await page.setContent(`<style>
    body{margin:0;padding:40px;width:1560px;background:#D5D6D9;font:600 20px/1.3 "Segoe UI",system-ui,sans-serif;color:#222}
    h1{font-size:34px;margin:0 0 6px} p{margin:0 0 24px;font-weight:400} figure{margin:0} figcaption{margin:0 0 10px}
    .w{width:1560px;display:block} .r{display:flex;gap:40px;align-items:flex-start;margin-top:36px} .p{width:360px;overflow:hidden} .p img{width:360px;display:block}
  </style><h1>${names[look]}</h1><p>SmritiCare. Made-up people and records.</p>
  <figure><figcaption>Home on a computer</figcaption><img class="w" src="${wide.src}"></figure>
  <div class="r">${phone('Home on a phone', home, 0, home.height)}${phone('Medicines', meds, 0, meds.height)}${phone('The brief for the doctor', brief, 0, brief.cut)}${phone('The brief, continued', brief, brief.cut, brief.height)}</div>`);
  await page.screenshot({ path: out, fullPage: true });
  await browser.close();
})();
