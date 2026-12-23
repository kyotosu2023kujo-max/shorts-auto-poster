// penguin.js — penguin standing, waddling gently, flippers swinging.
// Plain browser JavaScript: no imports/exports, no Date.now(), no
// Math.random(). Deterministic randomness via api.rnd(seed).
// Low-poly silhouette: dark body + white belly + orange beak/feet. Two
// small dark bead eyes only, no other facial features.
//
// Params (all optional; empty params draws a penguin at centre):
//   x             horizontal position     default 0 (clamped to |x| <= 2.6)
//   scale         overall size            default 1
//   color         body color              default 0x1F2A44 (dark navy)
//   eye_size      eye radius              default 0.08
//   eye_dx        eye offset from centre  default 0.19
//   eye_dy        eye height above head centre  default 0.07
//   eye_color     eye color               default 0x1A1A1A
//   camera_motion 'zoom_in' | 'zoom_out' | 'static'   default 'zoom_in'

window.PolygonTemplates = window.PolygonTemplates || {};

window.PolygonTemplates.penguin = (function () {
  function setup(api) {
    var THREE = api.THREE;
    var P = api.params || {};
    var x = (P.x != null) ? +P.x : 0;
    x = Math.max(-2.6, Math.min(2.6, x));
    var scale = (P.scale != null && P.scale > 0) ? +P.scale : 1;
    var color = (P.color != null) ? P.color : 0x1F2A44;

    var stage = api.makeStageBase();
    api.scene.add(stage);

    var mat = new THREE.MeshStandardMaterial({ color: color, roughness: 0.85, flatShading: true });
    var bellyMat = new THREE.MeshStandardMaterial({ color: 0xF5F5F0, roughness: 0.9, flatShading: true });
    var orangeMat = new THREE.MeshStandardMaterial({ color: 0xFF9E2C, roughness: 0.7, flatShading: true });

    var g = new THREE.Group();

    // body (upright capsule-ish sphere)
    var body = new THREE.Mesh(new THREE.SphereGeometry(0.95, 8, 6), mat);
    body.scale.set(1, 1.35, 0.9);
    body.position.y = 1.5;
    g.add(body);
    // white belly at the front (higher segment count so the top edge reads
    // as a smooth curve, not a faceted V notch)
    var belly = new THREE.Mesh(new THREE.SphereGeometry(0.8, 12, 10), bellyMat);
    belly.scale.set(0.85, 1.15, 0.5);
    belly.position.set(0, 1.35, 0.52);
    g.add(belly);
    // head
    var head = new THREE.Mesh(new THREE.SphereGeometry(0.55, 8, 6), mat);
    head.position.y = 2.85;
    g.add(head);
    // small dark bead eyes on the face, one on each side of the head
    var eyeColor = (P.eye_color != null) ? P.eye_color : 0x1A1A1A;
    var eyeR = (P.eye_size != null && P.eye_size > 0) ? +P.eye_size : 0.08;
    var eyeDx = (P.eye_dx != null) ? +P.eye_dx : 0.19;
    var eyeDy = (P.eye_dy != null) ? +P.eye_dy : 0.07;
    var eyeMat = new THREE.MeshStandardMaterial({ color: eyeColor, roughness: 0.6, flatShading: true });
    [-1, 1].forEach(function (s) {
      var eye = new THREE.Mesh(new THREE.SphereGeometry(eyeR, 8, 6), eyeMat);
      eye.scale.set(1, 1, 0.55);
      eye.position.set(s * eyeDx, 2.85 + eyeDy, 0.46);
      g.add(eye);
    });
    // beak (orange cone pointing at the camera)
    var beak = new THREE.Mesh(new THREE.ConeGeometry(0.14, 0.4, 4), orangeMat);
    beak.rotation.x = Math.PI / 2;
    beak.position.set(0, 2.8, 0.58);
    g.add(beak);
    // orange feet
    [-0.35, 0.35].forEach(function (px) {
      var foot = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.12, 0.6), orangeMat);
      foot.position.set(px, 0.08, 0.25);
      g.add(foot);
    });
    // flippers (flattened boxes on pivots at the shoulders)
    var flippers = [];
    [-1, 1].forEach(function (s) {
      var pivot = new THREE.Group();
      pivot.position.set(s * 0.85, 2.1, 0);
      g.add(pivot);
      var flip = new THREE.Mesh(new THREE.BoxGeometry(0.18, 1.0, 0.45), mat);
      flip.position.set(s * 0.12, -0.45, 0);
      pivot.add(flip);
      pivot.rotation.z = s * 0.12;
      flippers.push({ pivot: pivot, base: s * 0.12, side: s });
    });

    g.position.set(x, 0.4, 0);
    g.scale.setScalar(scale);
    stage.add(g);

    return {
      stage: stage,
      group: g,
      flippers: flippers,
      x: x,
      cameraMotion: P.camera_motion || 'zoom_in'
    };
  }

  function render(api, state, t, lt, dur) {
    var frac = dur > 0 ? lt / dur : 0;
    // waddle: rock side to side, shift x a little; flippers swing with it
    state.group.rotation.z = Math.sin(lt * 2) * 0.05;
    state.group.position.x = state.x + Math.sin(lt * 2) * 0.08;
    state.flippers.forEach(function (f) {
      f.pivot.rotation.z = f.base + f.side * Math.sin(lt * 2) * 0.1;
    });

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
