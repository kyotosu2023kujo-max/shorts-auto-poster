// coins.js — coins / money: compound interest, bubbles, piles of money.
// Phase 2 template. Gold coins stack up in piles; coins drop in one by one
// (staggered, with a small settle bounce) so the pile visibly grows over the
// clip. A label above the tallest pile shows the growth (e.g. '10年後 ×2倍').
// Plain browser JavaScript: no imports/exports, no Date.now(), no
// Math.random(). Deterministic randomness via api.rnd(seed).
//
// Params (all optional; empty params draws 3 piles of 8 coins):
//   count         total coins                 default 24
//   stacks        number of piles, or an array of per-pile coin counts
//                                         default 3
//                 (e.g. stacks: [4, 8, 16] shows growth across piles)
//   label         text label above the tallest pile
//                                         default null (no label)
//   label_color   label background color    default '#FFD200'
//   coin_color    hex color of the coins    default 0xFFC93C (gold)
//   camera_motion 'zoom_in' | 'zoom_out' | 'static'   default 'zoom_in'

window.PolygonTemplates = window.PolygonTemplates || {};

window.PolygonTemplates.coins = (function () {
  var COIN_R = 0.58;
  var COIN_H = 0.16;

  function setup(api) {
    var THREE = api.THREE;
    var rnd = api.rnd;
    var P = api.params || {};

    var count = (P.count != null && P.count > 0) ? Math.floor(P.count) : 24;
    var perPile;
    if (Array.isArray(P.stacks) && P.stacks.length > 0) {
      perPile = P.stacks.map(function (v) { return Math.max(0, Math.floor(v)); });
    } else {
      var nStacks = (P.stacks != null && P.stacks > 0) ? Math.floor(P.stacks) : 3;
      perPile = [];
      var base = Math.floor(count / nStacks);
      var rem = count - base * nStacks;
      for (var i = 0; i < nStacks; i++) {
        perPile.push(base + (i < rem ? 1 : 0));
      }
    }
    var nPiles = perPile.length;
    var coinColor = (P.coin_color != null) ? P.coin_color : 0xFFC93C;

    var stage = api.makeStageBase();
    api.scene.add(stage);

    // pile x positions: spread inside |x| <= 3.2, tallest pile last (right)
    var span = Math.min(6.4, (nPiles - 1) * 2.2);
    var x0 = -span / 2;

    var coinGeo = new THREE.CylinderGeometry(COIN_R, COIN_R, COIN_H, 24);
    var edgeGeo = new THREE.TorusGeometry(COIN_R, 0.045, 8, 24);
    edgeGeo.rotateX(Math.PI / 2);
    var coinMat = new THREE.MeshStandardMaterial({
      color: coinColor, roughness: 0.3, metalness: 0.75,
      emissive: coinColor, emissiveIntensity: 0.12
    });
    var edgeMat = new THREE.MeshStandardMaterial({
      color: 0xB8860B, roughness: 0.4, metalness: 0.8
    });

    var coins = [];
    var order = 0; // global drop order (left pile first, bottom to top)
    var tallestX = x0;
    var tallestH = 0;
    for (var p = 0; p < nPiles; p++) {
      var px = x0 + (nPiles === 1 ? 0 : p * (span / (nPiles - 1)));
      for (var k = 0; k < perPile[p]; k++) {
        var g = new THREE.Group();
        var c = new THREE.Mesh(coinGeo, coinMat);
        g.add(c);
        var edge = new THREE.Mesh(edgeGeo, edgeMat);
        g.add(edge);
        // slight deterministic jitter so the pile looks hand-stacked
        g.position.x = px + (rnd(order * 3 + 1) - 0.5) * 0.12;
        g.position.z = (rnd(order * 5 + 2) - 0.5) * 0.12;
        g.rotation.y = rnd(order * 7 + 3) * Math.PI;
        var restY = 0.4 + COIN_H / 2 + k * COIN_H;
        g.position.y = restY;
        g.visible = false;
        stage.add(g);
        coins.push({ g: g, restY: restY, order: order });
        order++;
      }
      var pileH = 0.4 + perPile[p] * COIN_H;
      if (pileH >= tallestH) { tallestH = pileH; tallestX = px; }
    }

    // growth label above the tallest pile. Wide canvas so a long label
    // (e.g. '10年後 ×2倍') fits, and clamp x so the whole sprite stays
    // inside |x| <= SAFE_X (the tallest pile can sit near the frame edge).
    var label = null;
    if (P.label != null && String(P.label) !== '') {
      label = api.makeLabel(String(P.label), P.label_color || '#FFD200', '#101830', 1.4, 960, 200);
      var labelHalfW = 1.4 / 2;
      var labelX = Math.max(-(api.SAFE_X - labelHalfW), Math.min(api.SAFE_X - labelHalfW, tallestX));
      label.position.set(labelX, tallestH + 1.1, 0.6);
      label.visible = false;
      stage.add(label);
    }

    return {
      stage: stage,
      coins: coins,
      total: order,
      label: label,
      cameraMotion: P.camera_motion || 'zoom_in'
    };
  }

  function render(api, state, t, lt, dur) {
    var frac = dur > 0 ? lt / dur : 0;
    // coins drop in staggered across the first 75% of the clip; each coin
    // falls from 1.6 above its rest position with a small settle bounce.
    var total = Math.max(1, state.total);
    for (var i = 0; i < state.coins.length; i++) {
      var c = state.coins[i];
      var start = (c.order / total) * 0.7;
      var k = api.ss(start, Math.min(0.98, start + 0.12), frac);
      if (k <= 0) {
        c.g.visible = false;
        continue;
      }
      c.g.visible = true;
      // ease-out drop: fast fall, then a tiny bounce at the end
      var drop = (1 - k) * (1 - k) * 1.6;
      var bounce = (k > 0.85) ? Math.sin((k - 0.85) / 0.15 * Math.PI) * 0.06 : 0;
      c.g.position.y = c.restY + drop + bounce;
    }
    if (state.label) {
      state.label.visible = frac > 0.55;
    }

    // ---- camera presets ----
    var cx = 0, cy = 3.3, cz = 15.0, lx = 0, ly = 2.3, lz = 0;
    if (state.cameraMotion === 'zoom_out') {
      cz = api.lerp(13.2, 16.0, frac);
    } else if (state.cameraMotion === 'static') {
      cz = 14.6;
    } else { // zoom_in (default)
      cz = api.lerp(16.0, 13.4, frac);
    }
    api.camera.position.set(cx, cy, cz);
    api.camera.lookAt(lx, ly, lz);
  }

  return { setup: setup, render: render };
})();
