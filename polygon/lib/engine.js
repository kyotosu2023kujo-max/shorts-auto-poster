// polygon/lib/engine.js — assembles a single-scene render page from a scene plan.
//
// A plan describes ONE scene (one clip):
//   {
//     "width": 1080, "height": 1920, "fps": 24,
//     "duration": 13.74,                       // seconds (= narration length)
//     "templates": ["people_row"],             // template modules, in setup/render order
//     "params": {"beat": "point_wrong", ...},  // passed to every template as api.params
//     "telop": {"text": "7人のうち本物は1人", "cls": ""},
//     "brand": "好奇心の集まるところ"
//   }
//
// The generated page is a pure function of time: window.__setTime(t) draws the
// frame for time t, window.__READY becomes true once the first frame is drawn.
// Subtitles are NOT drawn here (MoviePy draws them); only telops / number pills
// / the closing question are DOM overlays.

const fs = require('fs');
const path = require('path');

const DEFAULT_WIDTH = 1080;
const DEFAULT_HEIGHT = 1920;

const CSS = `
  html,body{margin:0;padding:0;width:1080px;height:1920px;overflow:hidden;background:#101830;
    font-family:"Noto Sans CJK JP","Noto Serif CJK JP",sans-serif;}
  #c{position:absolute;left:0;top:0;width:1080px;height:1920px;}
  #brand{position:absolute;left:44px;top:36px;color:#fff;font-size:30px;font-weight:700;
    opacity:.85;letter-spacing:2px;z-index:5;text-shadow:0 2px 8px rgba(0,0,0,.85);}
  #telop{position:absolute;left:0;top:150px;width:1080px;text-align:center;z-index:5;
    font-size:104px;font-weight:900;line-height:1.15;color:#FFD200;
    text-shadow:0 4px 0 #000,4px 0 0 #000,-4px 0 0 #000,0 -4px 0 #000,
      4px 4px 0 #000,-4px -4px 0 #000,4px -4px 0 #000,-4px 4px 0 #000,0 10px 24px rgba(0,0,0,.7);}
  #telop.white{color:#fff;}
  #telop.red{color:#ff5a5a;}
  #question{position:absolute;left:0;top:150px;width:1080px;text-align:center;z-index:6;
    font-size:80px;font-weight:900;color:#FFD200;display:none;
    text-shadow:0 4px 0 #000,4px 0 0 #000,-4px 0 0 #000,0 -4px 0 #000,
      4px 4px 0 #000,-4px -4px 0 #000,4px -4px 0 #000,-4px 4px 0 #000,0 10px 24px rgba(0,0,0,.7);}
  #bignum{position:absolute;left:0;top:600px;width:1080px;text-align:center;z-index:6;display:none;
    font-size:190px;font-weight:900;line-height:1;color:#101830;}
  #bignum span{display:inline-block;background:#fff;border-radius:40px;padding:26px 70px;
    box-shadow:0 8px 30px rgba(0,0,0,.5);}
  #bignum.yellow span{background:#FFD200;}
`;

function escapeHtml(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

// Build the boot script that runs in the page. PLAN_JSON is injected as a
// JSON literal; the template modules are inlined before it.
function bootScript(plan) {
  const planJson = JSON.stringify(plan);
  return `
(function(){
  const PLAN = ${planJson};
  const W = PLAN.width || ${DEFAULT_WIDTH};
  const H = PLAN.height || ${DEFAULT_HEIGHT};
  const renderer = new THREE.WebGLRenderer({canvas: document.getElementById('c'), antialias: true});
  renderer.setSize(W, H, false);
  renderer.setPixelRatio(1);
  renderer.outputEncoding = THREE.sRGBEncoding;
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(NAVY);
  scene.fog = new THREE.Fog(NAVY, 20, 48);
  const camera = new THREE.PerspectiveCamera(55, W / H, 0.1, 100);
  scene.add(new THREE.HemisphereLight(0x8fa3d9, 0x1a2340, 0.75));
  const dirLight = new THREE.DirectionalLight(0xffffff, 1.0);
  dirLight.position.set(5, 10, 8);
  scene.add(dirLight);

  const telopEl = document.getElementById('telop');
  let lastTelopText = null; // cached telop text for the auto-fit shrink loop
  const qEl = document.getElementById('question');
  const bignumEl = document.getElementById('bignum');
  const bignumSpan = bignumEl.querySelector('span');

  const api = {
    THREE: THREE, scene: scene, camera: camera, renderer: renderer,
    W: W, H: H, params: PLAN.params || {},
    ss: ss, lerp: lerp, rnd: rnd,
    makeLabel: makeLabel, makeFrameRect: makeFrameRect, makeStageBase: makeStageBase,
    NAVY: NAVY, YELLOW: YELLOW, RED: RED, SAFE_X: SAFE_X,
    shared: {},
    setBignum: function(text, yellow) {
      if (text == null || text === '') { bignumEl.style.display = 'none'; return; }
      bignumSpan.textContent = text;
      bignumEl.className = yellow ? 'yellow' : '';
      bignumEl.style.display = 'block';
    },
    showQuestion: function(show) {
      qEl.style.display = show ? 'block' : 'none';
      if (show) { telopEl.style.visibility = 'hidden'; }
    }
  };

  const setups = (PLAN.templates || []).map(function(name) {
    const tpl = window.PolygonTemplates[name];
    if (!tpl) { throw new Error('unknown polygon template: ' + name); }
    return { tpl: tpl, state: tpl.setup(api) };
  });

  window.__setTime = function(t) {
    const dur = PLAN.duration;
    const lt = Math.min(Math.max(t, 0), dur);
    // Telop is fixed per scene; the question hides it when shown.
    // Auto-fit (cached per text): shrink the font until the text fits the
    // 1080px width — 11 full-width chars at 104px = 1144px would be cut.
    const telopText = (PLAN.telop && PLAN.telop.text) || '';
    if (telopText !== lastTelopText) {
      lastTelopText = telopText;
      telopEl.textContent = telopText;
      telopEl.className = (PLAN.telop && PLAN.telop.cls) || '';
      let fs = 104;
      telopEl.style.fontSize = fs + 'px';
      while (telopEl.scrollWidth > 1060 && fs > 56) {
        fs -= 4;
        telopEl.style.fontSize = fs + 'px';
      }
    }
    telopEl.style.visibility = 'visible';
    // Templates re-show these each frame as needed; default to hidden.
    qEl.style.display = 'none';
    bignumEl.style.display = 'none';
    for (const s of setups) {
      s.tpl.render(api, s.state, t, lt, dur);
    }
    renderer.render(scene, camera);
  };
  window.__READY = true;
  window.__setTime(0);
})();
`;
}

// Assemble the full HTML for one scene plan.
//   plan: scene plan object (see header)
//   opts: { threeJsPath, commonJsPath, typesDir } — paths to the JS sources.
// Returns the HTML string. All JS is inlined (no file:// subresource loads).
function buildSceneHtml(plan, opts) {
  opts = opts || {};
  const libDir = path.join(__dirname);
  const threeJsPath = opts.threeJsPath || path.join(libDir, '..', 'vendor', 'three.min.js');
  const commonJsPath = opts.commonJsPath || path.join(libDir, 'common.js');
  const typesDir = opts.typesDir || path.join(libDir, 'types');

  const threeJs = fs.readFileSync(threeJsPath, 'utf-8');
  const commonJs = fs.readFileSync(commonJsPath, 'utf-8');
  // Inline ALL template modules (sorted), not just the plan's own: templates
  // may call each other's helpers (e.g. people_row uses line_board.buildBoard).
  const typeFiles = fs.readdirSync(typesDir)
    .filter((f) => f.endsWith('.js'))
    .sort()
    .map((f) => path.join(typesDir, f));
  const typeScripts = typeFiles.map((p) => fs.readFileSync(p, 'utf-8'));

  const brand = escapeHtml(plan.brand || '好奇心の集まるところ');
  const question = escapeHtml((plan.params && plan.params.question_text) || 'あなたなら、言えますか？');

  return '<!DOCTYPE html>\n<html lang="ja">\n<head>\n<meta charset="utf-8">\n'
    + '<title>polygon scene</title>\n<style>' + CSS + '</style>\n</head>\n<body>\n'
    + '<canvas id="c"></canvas>\n'
    + '<div id="brand">' + brand + '</div>\n'
    + '<div id="telop"></div>\n'
    + '<div id="question">' + question + '</div>\n'
    + '<div id="bignum"><span></span></div>\n'
    + '<script>' + threeJs + '</script>\n'
    + '<script>' + commonJs + '</script>\n'
    + typeScripts.map((s) => '<script>' + s + '</script>').join('\n')
    + '\n<script>' + bootScript(plan) + '</script>\n'
    + '</body>\n</html>\n';
}

module.exports = { buildSceneHtml };
