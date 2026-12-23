// polygon/lib/common.js — shared helpers for polygon templates (browser globals).
// Loaded into every generated scene page before the template modules.
// All randomness here is deterministic (seeded); never use Date.now() or Math.random().

const NAVY = 0x101830;      // brand background (dark navy)
const YELLOW = 0xFFD200;    // brand accent
const RED = 0xff5a5a;       // wrong / alert
const WHITE = 0xffffff;

// Safe region: 3D content must stay within |x| <= 3.9 so nothing is cut at the
// frame edges (vertical 1080x1920, 55-degree FOV; half-width at distance d is ~0.293*d).
const SAFE_X = 3.9;

// Smoothstep helper (prototype: ss).
function ss(a, b, x) {
  x = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return x * x * (3 - 2 * x);
}

function lerp(a, b, k) { return a + (b - a) * k; }

// Deterministic pseudo-random in [0, 1) from an integer seed (prototype: rnd).
function rnd(seed) {
  const s = seed * 9301 + 49297;
  return ((s % 233280) / 233280);
}

// Text label sprite: rounded-rect background + bold centered text.
// Same helper as the prototypes (canvas texture -> THREE.Sprite).
function makeLabel(text, bg, fg, scale, cw, ch) {
  const W = cw || 512, H = ch || 224;
  const cv = document.createElement('canvas');
  cv.width = W; cv.height = H;
  const g = cv.getContext('2d');
  g.fillStyle = bg;
  g.beginPath();
  if (typeof g.roundRect === 'function') {
    g.roundRect(6, H * 0.12, W - 12, H * 0.76, H * 0.2);
  } else {
    g.rect(6, H * 0.12, W - 12, H * 0.76);
  }
  g.fill();
  g.fillStyle = fg;
  g.font = '900 ' + Math.round(H * 0.53) + 'px "Noto Sans CJK JP", sans-serif';
  g.textAlign = 'center'; g.textBaseline = 'middle';
  g.fillText(text, W / 2, H * 0.53);
  const tex = new THREE.CanvasTexture(cv);
  tex.encoding = THREE.sRGBEncoding;
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false }));
  const s = scale || 2.3;
  sp.scale.set(s, s * H / W, 1);
  return sp;
}

// Highlight rectangle (thin frame) used to mark a line / door on the board.
function makeFrameRect(w, h, color) {
  const grp = new THREE.Group();
  const m = new THREE.MeshBasicMaterial({ color });
  const t = new THREE.Mesh(new THREE.BoxGeometry(w, 0.09, 0.05), m); t.position.y = h / 2; grp.add(t);
  const b = new THREE.Mesh(new THREE.BoxGeometry(w, 0.09, 0.05), m); b.position.y = -h / 2; grp.add(b);
  const l = new THREE.Mesh(new THREE.BoxGeometry(0.09, h, 0.05), m); l.position.x = -w / 2; grp.add(l);
  const r = new THREE.Mesh(new THREE.BoxGeometry(0.09, h, 0.05), m); r.position.x = w / 2; grp.add(r);
  return grp;
}

// Shared stage pieces (floor / back wall / platform), as in both prototypes.
function makeStageBase() {
  const grp = new THREE.Group();
  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(70, 70),
    new THREE.MeshLambertMaterial({ color: 0x131c36 }));
  floor.rotation.x = -Math.PI / 2;
  grp.add(floor);
  const wall = new THREE.Mesh(
    new THREE.PlaneGeometry(40, 16),
    new THREE.MeshLambertMaterial({ color: 0x0e1526 }));
  wall.position.set(0, 8, -4);
  grp.add(wall);
  const platform = new THREE.Mesh(
    new THREE.BoxGeometry(13, 0.4, 7),
    new THREE.MeshLambertMaterial({ color: 0x232f52 }));
  platform.position.set(0, 0.2, 0);
  grp.add(platform);
  return grp;
}

// Template registry. Each template module registers:
//   window.PolygonTemplates.<name> = { setup(api), render(api, state, t, lt, dur) }
// Optional: extra helpers (e.g. line_board.buildBoard) on the same object.
window.PolygonTemplates = window.PolygonTemplates || {};
