// bar_graph.js — bar chart for economics / statistics (growth rates, comparisons).
// Phase 2 template. Bars grow over time (staggered), the largest bar is
// highlighted in brand yellow; the others use params.colors (teal/blue/purple
// defaults). Value labels sit above each bar, category labels at the base.
// Plain browser JavaScript: no imports/exports, no Date.now(), no
// Math.random(). Deterministic randomness via api.rnd(seed).
//
// Params (all optional; empty params still draws):
//   values        array of numbers            default [30, 55, 80]
//   labels        array of strings            default ['A', 'B', 'C']
//                 (short labels; 1-2 chars or a short word each)
//   colors        array of hex numbers        default [teal, blue, purple, ...]
//                 (the max bar is forced yellow unless highlight_max is false)
//   highlight_max bool                        default true
//   max_value     number (scale ceiling)      default max(values)
//   unit          string appended to values   default ''  (e.g. '%', '倍', '円')
//   show_values   bool (value labels on top)  default true
//   camera_motion 'zoom_in' | 'zoom_out' | 'static'   default 'zoom_in'
//   beat          unused (kept for symmetry with other templates)

window.PolygonTemplates = window.PolygonTemplates || {};

window.PolygonTemplates.bar_graph = (function () {
  var DEFAULT_COLORS = [0x2a9d8f, 0x4a7fb5, 0x7b5ea7, 0x5aa469, 0x9a7b4f, 0xe76f51];
  var MAX_BAR_H = 4.0;   // tallest bar height (world units)
  var BASE_Y = 0.4;      // platform top; bars grow upward from here
  var BAR_DEPTH = 0.9;

  function setup(api) {
    var THREE = api.THREE;
    var P = api.params || {};

    var values = (Array.isArray(P.values) && P.values.length > 0)
      ? P.values.slice() : [30, 55, 80];
    var labels = (Array.isArray(P.labels) && P.labels.length > 0)
      ? P.labels.slice() : ['A', 'B', 'C'];
    var colors = (Array.isArray(P.colors) && P.colors.length > 0)
      ? P.colors.slice() : DEFAULT_COLORS.slice();
    var highlightMax = (P.highlight_max !== undefined) ? !!P.highlight_max : true;
    var maxValue = (P.max_value != null && P.max_value > 0)
      ? P.max_value : Math.max.apply(null, values);
    var unit = (P.unit != null) ? String(P.unit) : '';
    var showValues = (P.show_values !== undefined) ? !!P.show_values : true;

    var n = values.length;
    var maxIdx = 0;
    for (var i = 0; i < n; i++) {
      if (values[i] > values[maxIdx]) maxIdx = i;
    }

    var stage = api.makeStageBase();
    api.scene.add(stage);

    // bar width: fit n bars inside |x| <= 3.9 with a small gap
    var gap = 0.45;
    var barW = Math.min(1.15, (7.4 - (n - 1) * gap) / n);
    if (barW < 0.4) barW = 0.4;
    var totalW = n * barW + (n - 1) * gap;
    var x0 = -totalW / 2 + barW / 2;

    // axis baseline
    var axis = new THREE.Mesh(
      new THREE.BoxGeometry(totalW + 0.8, 0.12, 0.2),
      new THREE.MeshLambertMaterial({ color: 0x8fa3d9 })
    );
    axis.position.set(0, BASE_Y + 0.02, 0.55);
    stage.add(axis);

    // faint grid lines (25% / 50% / 75% / 100% of max)
    [0.25, 0.5, 0.75, 1.0].forEach(function (f) {
      var g = new THREE.Mesh(
        new THREE.BoxGeometry(totalW + 0.8, 0.03, 0.03),
        new THREE.MeshBasicMaterial({ color: 0x3a4a75, transparent: true, opacity: 0.6 })
      );
      g.position.set(0, BASE_Y + 0.12 + MAX_BAR_H * f, -0.35);
      stage.add(g);
    });

    var bars = [];
    for (var j = 0; j < n; j++) {
      var x = x0 + j * (barW + gap);
      var v = values[j];
      var frac = (maxValue > 0) ? Math.max(0, v / maxValue) : 0;
      var fullH = 0.25 + MAX_BAR_H * frac;
      var isMax = (j === maxIdx);
      var col = (isMax && highlightMax) ? api.YELLOW : colors[j % colors.length];
      // BoxGeometry translated so its origin is at the bottom: scaling y
      // grows the bar upward from the platform.
      var geo = new THREE.BoxGeometry(barW, 1, BAR_DEPTH);
      geo.translate(0, 0.5, 0);
      var mat = new THREE.MeshStandardMaterial({
        color: col, roughness: 0.75, flatShading: true,
        emissive: isMax && highlightMax ? api.YELLOW : 0x000000,
        emissiveIntensity: isMax && highlightMax ? 0.25 : 0
      });
      var bar = new THREE.Mesh(geo, mat);
      bar.position.set(x, BASE_Y + 0.08, 0);
      bar.scale.y = 0.001;
      stage.add(bar);
      // value label above the bar top (appears once the bar is grown)
      var vLab = null;
      if (showValues) {
        vLab = api.makeLabel(String(v) + unit, isMax && highlightMax ? '#FFD200' : '#ffffff', '#101830', 1.15, 360, 150);
        vLab.position.set(x, BASE_Y + 0.08 + fullH + 0.55, 0.5);
        vLab.visible = false;
        stage.add(vLab);
      }
      // category label at the base, in front of the bar
      var cLab = api.makeLabel(String(labels[j] !== undefined ? labels[j] : (j + 1)), '#ffffff', '#101830', 1.0, 360, 150);
      cLab.position.set(x, BASE_Y + 0.55, 0.85);
      stage.add(cLab);
      bars.push({ mesh: bar, fullH: fullH, vLab: vLab, index: j });
    }

    return {
      stage: stage,
      bars: bars,
      count: n,
      cameraMotion: P.camera_motion || 'zoom_in'
    };
  }

  function render(api, state, t, lt, dur) {
    var frac = dur > 0 ? lt / dur : 0;
    // bars grow staggered: bar i starts at 8% + i*10% of the clip
    state.bars.forEach(function (b) {
      var start = 0.08 + b.index * 0.10;
      var g = api.ss(start, Math.min(0.95, start + 0.30), frac);
      b.mesh.scale.y = Math.max(0.001, b.fullH * g);
      if (b.vLab) b.vLab.visible = g > 0.9;
    });

    // ---- camera presets (trial 2 style: one clear move per scene) ----
    var cx = 0, cy = 3.3, cz = 15.0, lx = 0, ly = 2.5, lz = 0;
    if (state.cameraMotion === 'zoom_out') {
      cz = api.lerp(13.2, 16.2, frac);
    } else if (state.cameraMotion === 'static') {
      cz = 14.6;
    } else { // zoom_in (default)
      cz = api.lerp(16.0, 13.6, frac);
    }
    api.camera.position.set(cx, cy, cz);
    api.camera.lookAt(lx, ly, lz);
  }

  return { setup: setup, render: render };
})();
