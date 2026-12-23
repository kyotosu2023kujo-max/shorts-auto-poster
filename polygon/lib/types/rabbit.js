// rabbit.js — sitting rabbit, long ears twitching.
// Plain browser JavaScript: no imports/exports, no Date.now(), no
// Math.random(). Deterministic randomness via api.rnd(seed).
// Low-poly silhouette: long ears + fluffy tail read as "rabbit". Two small
// dark bead eyes only, no other facial features.
//
// Params (all optional; empty params draws a rabbit at centre):
//   x             horizontal position     default 0 (clamped to |x| <= 2.6)
//   scale         overall size            default 1
//   color         body color              default 0xE8E6E1 (light grey)
//   eye_size      eye radius              default 0.085
//   eye_dx        eye offset from centre  default 0.22
//   eye_dy        eye height above head centre  default 0.08
//   eye_color     eye color               default 0x1A1A1A
//   camera_motion 'zoom_in' | 'zoom_out' | 'static'   default 'zoom_in'

window.PolygonTemplates = window.PolygonTemplates || {};

window.PolygonTemplates.rabbit = (function () {
  function setup(api) {
    var THREE = api.THREE;
    var P = api.params || {};
    var x = (P.x != null) ? +P.x : 0;
    x = Math.max(-2.6, Math.min(2.6, x));
    var scale = (P.scale != null && P.scale > 0) ? +P.scale : 1;
    var color = (P.color != null) ? P.color : 0xE8E6E1;
    var bellyColor = (P.belly_color != null) ? P.belly_color : 0xFFFFFF;

    var stage = api.makeStageBase();
    api.scene.add(stage);

    var mat = new THREE.MeshStandardMaterial({ color: color, roughness: 0.9, flatShading: true });
    var bellyMat = new THREE.MeshStandardMaterial({ color: bellyColor, roughness: 0.95, flatShading: true });
    var innerMat = new THREE.MeshStandardMaterial({ color: 0xF2A0A0, roughness: 0.9, flatShading: true });

    var g = new THREE.Group();

    // sitting body
    var body = new THREE.Mesh(new THREE.SphereGeometry(0.85, 8, 6), mat);
    body.scale.set(1, 1.2, 0.9);
    body.position.y = 1.0;
    g.add(body);
    // lighter belly at the front (higher segment count so the top edge
    // reads as a smooth curve, not a faceted V notch)
    var belly = new THREE.Mesh(new THREE.SphereGeometry(0.55, 12, 10), bellyMat);
    belly.scale.set(0.9, 1.1, 0.5);
    belly.position.set(0, 0.9, 0.51);
    g.add(belly);
    // front paws
    [-0.32, 0.32].forEach(function (px) {
      var paw = new THREE.Mesh(new THREE.SphereGeometry(0.2, 7, 5), mat);
      paw.scale.set(1, 0.7, 1.3);
      paw.position.set(px, 0.12, 0.62);
      g.add(paw);
    });
    // fluffy tail at the back
    var tail = new THREE.Mesh(new THREE.SphereGeometry(0.28, 7, 5), bellyMat);
    tail.position.set(0, 0.7, -0.8);
    g.add(tail);
    // head
    var head = new THREE.Mesh(new THREE.SphereGeometry(0.58, 8, 6), mat);
    head.position.y = 2.3;
    g.add(head);
    // small dark bead eyes on the face, one on each side of the head
    var eyeColor = (P.eye_color != null) ? P.eye_color : 0x1A1A1A;
    var eyeR = (P.eye_size != null && P.eye_size > 0) ? +P.eye_size : 0.085;
    var eyeDx = (P.eye_dx != null) ? +P.eye_dx : 0.22;
    var eyeDy = (P.eye_dy != null) ? +P.eye_dy : 0.08;
    var eyeMat = new THREE.MeshStandardMaterial({ color: eyeColor, roughness: 0.6, flatShading: true });
    [-1, 1].forEach(function (s) {
      var eye = new THREE.Mesh(new THREE.SphereGeometry(eyeR, 8, 6), eyeMat);
      eye.scale.set(1, 1, 0.55);
      eye.position.set(s * eyeDx, 2.3 + eyeDy, 0.48);
      g.add(eye);
    });
    // long ears on pivots (twitch independently)
    var ears = [];
    [-1, 1].forEach(function (s, idx) {
      var pivot = new THREE.Group();
      pivot.position.set(s * 0.25, 2.72, 0);
      g.add(pivot);
      var ear = new THREE.Mesh(new THREE.SphereGeometry(0.3, 7, 5), mat);
      ear.scale.set(0.55, 2.1, 0.45);
      ear.position.y = 0.55;
      pivot.add(ear);
      var inner = new THREE.Mesh(new THREE.SphereGeometry(0.3, 7, 5), innerMat);
      inner.scale.set(0.28, 1.7, 0.2);
      inner.position.set(0, 0.55, 0.1);
      pivot.add(inner);
      pivot.rotation.z = -s * 0.1;
      ears.push({ pivot: pivot, base: -s * 0.1, phase: idx * 1.7 });
    });

    g.position.set(x, 0.4, 0);
    g.scale.setScalar(scale);
    stage.add(g);

    return {
      stage: stage,
      group: g,
      ears: ears,
      x: x,
      cameraMotion: P.camera_motion || 'zoom_in'
    };
  }

  function render(api, state, t, lt, dur) {
    var frac = dur > 0 ? lt / dur : 0;
    // ears twitch in short bursts: sin^12 is near zero most of the time,
    // with a brief spike each cycle (left and right out of phase)
    state.ears.forEach(function (e) {
      var tw = Math.pow(Math.max(0, Math.sin(lt * 2.3 + e.phase)), 12);
      e.pivot.rotation.z = e.base + tw * 0.3;
    });
    // tiny nose wiggle via the whole head group is skipped; body breathes
    state.group.rotation.y = Math.sin(lt * 0.5) * 0.05;

    var cx = 0, cy = 3.4, cz = 15.0, lx = state.x * 0.5, ly = 2.0, lz = 0;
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
