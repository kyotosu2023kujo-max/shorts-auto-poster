// counter.js — count-up / changing probability.
// Phase 2 template. The number counts up (eased) from params.from to
// params.to and is shown in the DOM big-number pill (api.setBignum), the
// same pill number_pill.js uses; a 3D progress bar underneath fills in sync
// so the scene is not empty when the pill is hidden. With
// show_pill: false the number is drawn as a 3D label sprite instead (its
// canvas texture is redrawn only when the displayed integer changes).
// Plain browser JavaScript: no imports/exports, no Date.now(), no
// Math.random(). Deterministic randomness via api.rnd(seed).
//
// Params (all optional; empty params counts 0 -> 100%):
//   from          start value               default 0
//   to            end value                 default 100
//   unit          suffix shown with the number  default '%'
//   decimals      decimal places            default 0
//   yellow        yellow pill (vs white)    default true
//   label         small caption below the 3D bar
//                                         default null (no caption)
//   show_pill     use the DOM big-number pill  default true
//   camera_motion 'zoom_in' | 'zoom_out' | 'static'   default 'zoom_in'

window.PolygonTemplates = window.PolygonTemplates || {};

window.PolygonTemplates.counter = (function () {
  var BAR_W = 6.0;   // 3D progress bar width (inside |x| <= 3.9)
  var BAR_Y = 2.1;   // 3D progress bar height

  function formatValue(v, decimals, unit) {
    return v.toFixed(decimals) + unit;
  }

  function setup(api) {
    var THREE = api.THREE;
    var P = api.params || {};
    var from = (P.from != null) ? P.from : 0;
    var to = (P.to != null) ? P.to : 100;
    var unit = (P.unit != null) ? String(P.unit) : '%';
    var decimals = (P.decimals != null) ? Math.floor(P.decimals) : 0;
    var yellow = (P.yellow !== undefined) ? !!P.yellow : true;
    var showPill = (P.show_pill !== undefined) ? !!P.show_pill : true;

    var stage = api.makeStageBase();
    api.scene.add(stage);

    // 3D progress bar: dark track + yellow fill that grows left to right.
    var track = new THREE.Mesh(
      new THREE.BoxGeometry(BAR_W + 0.3, 0.5, 0.3),
      new THREE.MeshLambertMaterial({ color: 0x0b1226 })
    );
    track.position.set(0, BAR_Y, 0);
    stage.add(track);
    var fillGeo = new THREE.BoxGeometry(1, 0.34, 0.34);
    fillGeo.translate(0.5, 0, 0); // origin at the left end: scale.x grows right
    var fill = new THREE.Mesh(fillGeo, new THREE.MeshStandardMaterial({
      color: api.YELLOW, roughness: 0.5, flatShading: true,
      emissive: api.YELLOW, emissiveIntensity: 0.25
    }));
    fill.position.set(-BAR_W / 2, BAR_Y, 0);
    fill.scale.x = 0.001;
    stage.add(fill);

    // tick marks above the bar (0/25/50/75/100% of the range)
    var ticks = [];
    for (var i = 0; i <= 4; i++) {
      var tick = new THREE.Mesh(
        new THREE.BoxGeometry(0.07, 0.35, 0.07),
        new THREE.MeshBasicMaterial({ color: 0x8fa3d9 })
      );
      tick.position.set(-BAR_W / 2 + (BAR_W * i) / 4, BAR_Y + 0.45, 0);
      stage.add(tick);
      ticks.push(tick);
    }

    // optional caption label BELOW the bar: the DOM number pill occupies
    // the screen band above the bar (y ~600-850px), so a caption at bar
    // height + 1.6 would be hidden behind the pill.
    var caption = null;
    if (P.label != null && String(P.label) !== '') {
      caption = api.makeLabel(String(P.label), '#ffffff', '#101830', 1.6, 640, 180);
      caption.position.set(0, BAR_Y - 1.1, 0.5);
      stage.add(caption);
    }

    // 3D number sprite (only used when show_pill is false)
    var numSprite = null;
    var numCanvas = null;
    var numTex = null;
    if (!showPill) {
      numCanvas = document.createElement('canvas');
      numCanvas.width = 640;
      numCanvas.height = 240;
      numTex = new THREE.CanvasTexture(numCanvas);
      numTex.encoding = THREE.sRGBEncoding;
      numSprite = new THREE.Sprite(new THREE.SpriteMaterial({
        map: numTex, transparent: true, depthWrite: false
      }));
      numSprite.scale.set(3.4, 3.4 * 240 / 640, 1);
      numSprite.position.set(0, 4.4, 0.5);
      stage.add(numSprite);
    }

    return {
      stage: stage,
      from: from, to: to, unit: unit, decimals: decimals,
      yellow: yellow, showPill: showPill,
      fill: fill, ticks: ticks, caption: caption,
      numSprite: numSprite, numCanvas: numCanvas, numTex: numTex,
      lastShown: null,
      cameraMotion: P.camera_motion || 'zoom_in'
    };
  }

  function render(api, state, t, lt, dur) {
    var frac = dur > 0 ? lt / dur : 0;
    // eased count-up over the first 85% of the clip, then hold
    var k = api.ss(0.05, 0.85, frac);
    var value = state.from + (state.to - state.from) * k;
    var shown = formatValue(value, state.decimals, state.unit);

    if (state.showPill) {
      api.setBignum(shown, state.yellow);
    } else if (state.numSprite && shown !== state.lastShown) {
      // redraw the 3D number only when the displayed text changes
      state.lastShown = shown;
      var g = state.numCanvas.getContext('2d');
      g.clearRect(0, 0, 640, 240);
      g.fillStyle = state.yellow ? '#FFD200' : '#ffffff';
      g.beginPath();
      if (typeof g.roundRect === 'function') {
        g.roundRect(6, 28, 628, 182, 36);
      } else {
        g.rect(6, 28, 628, 182);
      }
      g.fill();
      g.fillStyle = '#101830';
      g.font = '900 110px "Noto Sans CJK JP", sans-serif';
      g.textAlign = 'center';
      g.textBaseline = 'middle';
      g.fillText(shown, 320, 125);
      state.numTex.needsUpdate = true;
    }

    // 3D progress bar + ticks fill in sync with the count
    state.fill.scale.x = Math.max(0.001, BAR_W * k);
    for (var i = 0; i < state.ticks.length; i++) {
      var on = k >= i / 4;
      state.ticks[i].material.color.setHex(on ? api.YELLOW : 0x8fa3d9);
    }

    // ---- camera presets ----
    var cx = 0, cy = 3.3, cz = 15.0, lx = 0, ly = 2.5, lz = 0;
    if (state.cameraMotion === 'zoom_out') {
      cz = api.lerp(13.4, 16.0, frac);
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
