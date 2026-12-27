// Pictures and automatic checks of design/screens. Needs Playwright (set NODE_PATH).
// node design/tools/pictures.cjs <out folder> [page ...]
const { chromium } = require('playwright');
const fs = require('fs'), path = require('path'), { pathToFileURL } = require('url');
const [out, ...only] = process.argv.slice(2);
const dir = path.join(__dirname, '..', 'screens');
fs.mkdirSync(out, { recursive: true });
const names = only.length ? only : fs.readdirSync(dir).filter(f => f.endsWith('.html')).map(f => f.slice(0, -5));
(async () => {
  const browser = await chromium.launch();
  for (const name of names) {
    const url = pathToFileURL(name === 'components' ? path.join(dir, '..', 'components.html') : path.join(dir, name + '.html')).href;
    for (const [tag, width, scheme, zoom] of [['360', 360, 'light'], ['1280', 1280, 'light'], ['360-dark', 360, 'dark'], ['320', 320, 'light'], ['big', 360, 'light', 2]]) {
      const page = await browser.newPage({ viewport: { width, height: width > 1000 ? 900 : 800 }, colorScheme: scheme });
      await page.goto(url);
      if (zoom) await page.addStyleTag({ content: `html{font-size:${zoom * 100}%}` });
      await page.evaluate(() => document.fonts.ready);
      const faults = await page.evaluate(() => {
        const list = [], W = document.documentElement.clientWidth;
        if (document.documentElement.scrollWidth > W) list.push('scrolls sideways ' + document.documentElement.scrollWidth);
        for (const e of document.querySelectorAll('main *, .bar *')) {
          const r = e.getBoundingClientRect(), s = getComputedStyle(e);
          if (!r.width || r.width < 2 || e.closest('.visually-hidden, svg')) continue;
          if (r.right > W + 1) list.push('out of page: ' + e.className + ' ' + e.textContent.trim().slice(0, 30));
          if (s.overflowX === 'hidden' && r.width > 4 && e.scrollWidth > e.clientWidth + 1) list.push('cut: ' + e.className + ' ' + e.textContent.trim().slice(0, 30));
          if (/^(A|BUTTON|SUMMARY)$/.test(e.tagName) && r.height < 44 && !e.closest('p, .sheet')) list.push('small target ' + Math.round(r.height) + ': ' + e.textContent.trim().slice(0, 30));
        }
        if (document.querySelectorAll('h1').length !== 1) list.push('h1 count');
        return [...new Set(list)].slice(0, 6);
      });
      if (faults.length) console.log(name, tag, faults);
      // The bar is fixed: put it at the end of a full-page picture.
      if (width < 1000) await page.addStyleTag({ content: '.bar{position:static!important} body.has-nav{padding-bottom:0!important}' });
      await page.screenshot({ path: path.join(out, `${name}-${tag}.png`), fullPage: true });
      await page.close();
    }
  }
  await browser.close();
})();
