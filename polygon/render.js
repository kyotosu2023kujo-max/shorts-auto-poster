// polygon/render.js — render one scene plan to JPEG frames with headless Chromium.
//
//   node render.js --plan <plan.json> --out-dir <dir> [--mode test|full]
//                  [--chunk i --chunks n] [--fps 24] [--quality 82]
//
// Modes:
//   test — 7 preview frames spread across the clip (for visual checks).
//   full — every frame at --fps (default 24), fNNNNN.jpg, chunkable:
//          --chunk 0 --chunks 4 renders frames [0, n/4), etc.
//
// Browser selection:
//   - If POLYGON_CHROME_PATH (or PUPPETEER_EXECUTABLE_PATH) is set, use
//     puppeteer-core with that Chrome (this VM: /opt/meta-chromium/chrome,
//     which needs the Hatch WebGL domain policy flags).
//   - Otherwise use full puppeteer (Chrome for Testing, CI path).
// The page is a pure function of time: window.__setTime(t), window.__READY.

const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { buildSceneHtml } = require('./lib/engine');

function parseArgs(argv) {
  const out = { mode: 'test', fps: 24, quality: 82, chunk: 0, chunks: 1 };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--plan') out.plan = argv[++i];
    else if (a === '--out-dir') out.outDir = argv[++i];
    else if (a === '--mode') out.mode = argv[++i];
    else if (a === '--fps') out.fps = parseInt(argv[++i], 10);
    else if (a === '--quality') out.quality = parseInt(argv[++i], 10);
    else if (a === '--chunk') out.chunk = parseInt(argv[++i], 10);
    else if (a === '--chunks') out.chunks = parseInt(argv[++i], 10);
    else if (a === '--html-out') out.htmlOut = argv[++i];
  }
  if (!out.plan || !out.outDir) {
    console.error('usage: node render.js --plan <plan.json> --out-dir <dir> [--mode test|full] [--chunk i --chunks n] [--fps 24] [--quality 82]');
    process.exit(2);
  }
  return out;
}

// Resolve the Hatch WebGL policy file on this VM (restored from the image's
// browser rootfs; /tmp copies may be wiped by restarts).
function findPolicyFile() {
  const candidates = [
    '/var/lib/hatch-browser/rootfs-base/usr/share/hatch/chromium/webgl-allowed-domains.txt',
    '/run/hatch/runtime-cell/browser-webgl-allowed-domains.txt',
    '/tmp/webgl-domains.txt',
  ];
  for (const c of candidates) {
    if (fs.existsSync(c)) return c;
  }
  return null;
}

async function launchBrowser() {
  const chromePath = process.env.POLYGON_CHROME_PATH || process.env.PUPPETEER_EXECUTABLE_PATH || '';
  const width = 1080, height = 1920;
  if (chromePath) {
    // This VM: puppeteer-core + Hatch Chromium + WebGL policy flags.
    const puppeteer = require('puppeteer-core');
    const args = ['--no-sandbox', '--disable-dev-shm-usage', '--enable-unsafe-swiftshader',
      '--use-angle=swiftshader', '--hide-scrollbars', '--force-device-scale-factor=1',
      '--no-proxy-server', '--disable-features=LocalNetworkAccessChecks'];
    const policyFile = findPolicyFile();
    if (policyFile) {
      const sha = crypto.createHash('sha256').update(fs.readFileSync(policyFile)).digest('hex');
      args.push(`--hatch-webgl-allowed-domains-file=${policyFile}`);
      args.push(`--hatch-webgl-allowed-domains-sha256=${sha}`);
    }
    return puppeteer.launch({ executablePath: chromePath, headless: true, args });
  }
  // CI: full puppeteer downloads Chrome for Testing itself.
  // Headless CI runners have no GPU, so WebGL needs the SwiftShader
  // software renderer. Chrome 128+ gates software WebGL behind
  // --enable-unsafe-swiftshader; without it the GL context is Disabled
  // and THREE.js fails ("A WebGL context could not be created").
  const puppeteer = require('puppeteer');
  return puppeteer.launch({
    headless: true,
    args: ['--no-sandbox', '--disable-dev-shm-usage',
      '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader',
      '--hide-scrollbars', '--force-device-scale-factor=1'],
  });
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  const plan = JSON.parse(fs.readFileSync(opts.plan, 'utf-8'));
  const fps = opts.fps || plan.fps || 24;
  const duration = plan.duration;
  const width = plan.width || 1080;
  const height = plan.height || 1920;
  fs.mkdirSync(opts.outDir, { recursive: true });

  const html = buildSceneHtml(plan);
  const htmlPath = opts.htmlOut || path.join(opts.outDir, 'scene.html');
  fs.writeFileSync(htmlPath, html);

  const browser = await launchBrowser();
  try {
    const page = await browser.newPage();
    await page.setViewport({ width, height, deviceScaleFactor: 1 });
    page.on('console', (m) => console.log('[page]', m.type(), m.text()));
    page.on('pageerror', (e) => console.log('[pageerror]', e.message));
    await page.goto('file://' + path.resolve(htmlPath), { waitUntil: 'load' });
    await page.waitForFunction('window.__READY === true', { timeout: 30000 });
    console.log('page ready:', htmlPath);

    if (opts.mode === 'test') {
      const fracs = [0.02, 0.15, 0.35, 0.5, 0.65, 0.85, 0.97];
      for (const f of fracs) {
        const t = +(duration * f).toFixed(2);
        await page.evaluate((tt) => window.__setTime(tt), t);
        await new Promise((r) => setTimeout(r, 150));
        const name = `t${String(t).replace('.', '_')}.jpg`;
        await page.screenshot({ path: path.join(opts.outDir, name), type: 'jpeg', quality: 85 });
        console.log('shot t=' + t);
      }
    } else {
      const n = Math.round(duration * fps);
      const chunkSize = Math.ceil(n / opts.chunks);
      const start = opts.chunk * chunkSize;
      const end = Math.min(n, start + chunkSize);
      const t0 = Date.now();
      for (let i = start; i < end; i++) {
        const t = i / fps;
        await page.evaluate((tt) => window.__setTime(tt), t);
        await page.screenshot({
          path: path.join(opts.outDir, `f${String(i).padStart(5, '0')}.jpg`),
          type: 'jpeg', quality: opts.quality,
        });
        if ((i - start) % 200 === 0) {
          console.log(`frame ${i}/${end} (${((Date.now() - t0) / 1000).toFixed(0)}s)`);
        }
      }
      console.log(`done frames ${start}-${end} in ${((Date.now() - t0) / 1000).toFixed(0)}s`);
    }
  } finally {
    await browser.close();
  }
}

main().catch((e) => { console.error(e); process.exit(1); });
