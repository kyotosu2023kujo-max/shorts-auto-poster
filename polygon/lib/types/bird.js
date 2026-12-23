// bird.js — bird perched on a branch, wings fluttering slightly, beak.
// Plain browser JavaScript: no imports/exports, no Date.now(), no
// Math.random(). Deterministic randomness via api.rnd(seed).
// Low-poly silhouette: beak + wings + tail feathers. Two small dark bead
// eyes only, no other facial features.
//
// Params (all optional; empty params draws a bird at centre):
//   x             horizontal position     default 0 (clamped to |x| <= 2.6)
//   scale         overall size            default 1
//   color         body color              default 0x4A90D9 (blue)
//   eye_size      eye radius              default 0.075
//   eye_dx        eye offset from centre  default 0.19
//   eye_dy        eye height above head centre  default 0.07
//   eye_color     eye color               default 0x1A1A1A
//   camera_motion 'zoom_in' | 'zoom_out' | 'static'   default 'zoom_in'

window.PolygonTemplates = window.PolygonTemplates || {};

window.PolygonTemplates.bird = (function () {
  function setup(api) {
    var THREE = api.THREE;
    var P = api.params || {};
    var x = (P.x != null) ? +P.x : 0;
    x = Math.max(-2.6, Math.min(2.6, x));
    var scale = (P.scale != null && P.scale > 0) ? +P.scale : 1;
    var color = (P.color != null) ? P.color : 0x4A90D9;
    var bellyColor = (P.belly_color != null) ? P.belly_color : 0xF2E6B8;

    var stage = api.makeStageBase();
    api.scene.add(stage);

    var mat = new THREE.MeshStandardMaterial({ color: color, roughness: 0.85, flatShading: true });
    var bellyMat = new THREE.MeshStandardMaterial({ color: bellyColor, roughness: 0.9, flatShading: true });
    var branchMat = new THREE.MeshStandardMaterial({ color: 0x7A5230, roughness: 0.95, flatShading: true });
    var beakMat = new THREE.MeshStandardMaterial({ color: 0xFFB400, roughness: 0.7, flatShading: true });

    var g = new THREE.Group();

    // branch to perch on
    var branch = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.12, 3.4, 6), branchMat);
    branch.rotation.z = Math.PI / 2;
    branch.position.y = 1.0;
    g.add(branch);
    // legs
    [-0.22, 0.22].forEach(function (px) {
      var leg = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.06, 0.4, 5), beakMat);
      leg.position.set(px, 1.2, 0);
      g.add(leg);
    });
    // body
    var body = new THREE.Mesh(new THREE.SphereGeometry(0.75, 8, 6), mat);
    body.scale.set(1, 1.15, 0.9);
    body.position.y = 1.9;
    g.add(body);
    // pale belly at the front (higher segment count so the top edge reads
    // as a smooth curve, not a faceted V notch)
    var belly = new THREE.Mesh(new THREE.SphereGeometry(0.5, 12, 10), bellyMat);
    belly.scale.set(0.85, 1.05, 0.5);
    belly.position.set(0, 1.85, 0.43);
    g.add(belly);
    // head
    var head = new THREE.Mesh(new THREE.SphereGeometry(0.5, 8, 6), mat);
    head.position.set(0, 2.85, 0.1);
    g.add(head);
    // small dark bead eyes on the face, one on each side of the head
    var eyeColor = (P.eye_color != null) ? P.eye_color : 0x1A1A1A;
    var eyeR = (P.eye_size != null && P.eye_size > 0) ? +P.eye_size : 0.075;
    var eyeDx = (P.eye_dx != null) ? +P.eye_dx : 0.19;
    var eyeDy = (P.eye_dy != null) ? +P.eye_dy : 0.07;
    var eyeMat = new THREE.MeshStandardMaterial({ color: eyeColor, roughness: 0.6, flatShading: true });
    [-1, 1].forEach(function (s) {
      var eye = new THREE.Mesh(new THREE.SphereGeometry(eyeR, 8, 6), eyeMat);
      eye.scale.set(1, 1, 0.55);
      eye.position.set(s * eyeDx, 2.85 + eyeDy, 0.52);
      g.add(eye);
    });
    // beak (cone pointing at the camera)
    var beak = new THREE.Mesh(new THREE.ConeGeometry(0.16, 0.5, 4), beakMat);
    beak.rotation.x = Math.PI / 2;
    beak.position.set(0, 2.85, 0.65);
    g.add(beak);
    // tail feathers behind
    var tail = new THREE.Mesh(new THREE.BoxGeometry(0.4, 0.9, 0.12), mat);
    tail.position.set(0, 1.25, -0.65);
    tail.rotation.x = 0.5;
    g.add(tail);
    // wings (flattened boxes on pivots at the shoulders)
    var wings = [];
    [-1, 1].forEach(function (s) {
      var pivot = new THREE.Group();
      pivot.position.set(s * 0.6, 2.1, 0);
      g.add(pivot);
      var wing = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.95, 0.6), mat);
      wing.position.set(s * 0.25, -0.15, 0);
      pivot.add(wing);
      pivot.rotation.z = s * 0.15;
      wings.push({ pivot: pivot, base: s * 0.15, side: s });
    });

    g.position.set(x, 0.4, 0);
    g.scale.setScalar(scale);
    stage.add(g);

    return {
      stage: stage,
      group: g,
      wings: wings,
      x: x,
      cameraMotion: P.camera_motion || 'zoom_in'
    };
  }

  function render(api, state, t, lt, dur) {
    var frac = dur > 0 ? lt / dur : 0;
    // wings flutter slightly; a small head-bob via the whole group
    state.wings.forEach(function (w) {
      w.pivot.rotation.z = w.base + w.side * Math.sin(lt * 2.2) * 0.18;
    });
    state.group.rotation.y = Math.sin(lt * 0.6) * 0.08;
    state.group.position.y = 0.4 + Math.abs(Math.sin(lt * 2.2)) * 0.05;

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
