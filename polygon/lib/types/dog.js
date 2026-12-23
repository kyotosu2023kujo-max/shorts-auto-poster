// dog.js — sitting dog, tail wagging, floppy ears.
// Plain browser JavaScript: no imports/exports, no Date.now(), no
// Math.random(). Deterministic randomness via api.rnd(seed).
// Low-poly silhouette: floppy ears + snout + wagging tail.
// Two small dark bead eyes only, no other facial features.
//
// Params (all optional; empty params draws a dog at centre):
//   x             horizontal position     default 0 (clamped to |x| <= 2.6)
//   scale         overall size            default 1
//   color         body color              default 0xB07A45 (brown)
//   eye_size      eye radius              default 0.09
//   eye_dx        eye offset from centre  default 0.23
//   eye_dy        eye height above head centre  default 0.12
//   eye_color     eye color               default 0x1A1A1A
//   camera_motion 'zoom_in' | 'zoom_out' | 'static'   default 'zoom_in'

window.PolygonTemplates = window.PolygonTemplates || {};

window.PolygonTemplates.dog = (function () {
  function setup(api) {
    var THREE = api.THREE;
    var P = api.params || {};
    var x = (P.x != null) ? +P.x : 0;
    x = Math.max(-2.6, Math.min(2.6, x));
    var scale = (P.scale != null && P.scale > 0) ? +P.scale : 1;
    var color = (P.color != null) ? P.color : 0xB07A45;
    var bellyColor = (P.belly_color != null) ? P.belly_color : 0xE8CFA8;

    var stage = api.makeStageBase();
    api.scene.add(stage);

    var mat = new THREE.MeshStandardMaterial({ color: color, roughness: 0.85, flatShading: true });
    var bellyMat = new THREE.MeshStandardMaterial({ color: bellyColor, roughness: 0.9, flatShading: true });
    var darkMat = new THREE.MeshStandardMaterial({ color: 0x2B2118, roughness: 0.9, flatShading: true });

    var g = new THREE.Group();

    // sitting body
    var body = new THREE.Mesh(new THREE.SphereGeometry(0.9, 8, 6), mat);
    body.scale.set(1, 1.1, 0.9);
    body.position.y = 1.0;
    g.add(body);
    var belly = new THREE.Mesh(new THREE.SphereGeometry(0.58, 12, 10), bellyMat);
    belly.scale.set(0.9, 1.05, 0.5);
    belly.position.set(0, 0.9, 0.57);
    g.add(belly);
    // front paws
    [-0.38, 0.38].forEach(function (px) {
      var paw = new THREE.Mesh(new THREE.SphereGeometry(0.24, 7, 5), mat);
      paw.scale.set(1, 0.7, 1.3);
      paw.position.set(px, 0.14, 0.62);
      g.add(paw);
    });
    // head
    var head = new THREE.Mesh(new THREE.SphereGeometry(0.6, 8, 6), mat);
    head.position.y = 2.3;
    g.add(head);
    // small dark bead eyes on the face, above the snout
    var eyeColor = (P.eye_color != null) ? P.eye_color : 0x1A1A1A;
    var eyeR = (P.eye_size != null && P.eye_size > 0) ? +P.eye_size : 0.09;
    var eyeDx = (P.eye_dx != null) ? +P.eye_dx : 0.23;
    var eyeDy = (P.eye_dy != null) ? +P.eye_dy : 0.12;
    var eyeMat = new THREE.MeshStandardMaterial({ color: eyeColor, roughness: 0.6, flatShading: true });
    [-1, 1].forEach(function (s) {
      var eye = new THREE.Mesh(new THREE.SphereGeometry(eyeR, 8, 6), eyeMat);
      eye.scale.set(1, 1, 0.55);
      eye.position.set(s * eyeDx, 2.3 + eyeDy, 0.49);
      g.add(eye);
    });
    // snout + nose
    var snout = new THREE.Mesh(new THREE.BoxGeometry(0.55, 0.35, 0.5), mat);
    snout.position.set(0, 2.15, 0.5);
    g.add(snout);
    var nose = new THREE.Mesh(new THREE.SphereGeometry(0.14, 6, 5), darkMat);
    nose.scale.set(1.2, 0.8, 0.8);
    nose.position.set(0, 2.25, 0.78);
    g.add(nose);
    // floppy ears (flattened, hanging at the sides of the head)
    var earGeo = new THREE.SphereGeometry(0.28, 7, 5);
    var ears = [];
    [-1, 1].forEach(function (s) {
      var pivot = new THREE.Group();
      pivot.position.set(s * 0.5, 2.55, 0);
      g.add(pivot);
      var ear = new THREE.Mesh(earGeo, mat);
      ear.scale.set(0.7, 1.4, 0.45);
      ear.position.y = -0.3;
      pivot.add(ear);
      pivot.rotation.z = s * 0.25;
      ears.push({ pivot: pivot, base: s * 0.25, side: s });
    });

    // tail: short cylinder sticking up at the rear, wagging side to side
    var tailPivot = new THREE.Group();
    tailPivot.position.set(0.7, 0.55, -0.45);
    g.add(tailPivot);
    var tail = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.13, 0.95, 6), mat);
    tail.position.y = 0.45;
    tailPivot.add(tail);
    tailPivot.rotation.z = -0.7;

    g.position.set(x, 0.4, 0);
    g.scale.setScalar(scale);
    stage.add(g);

    return {
      stage: stage,
      group: g,
      tailPivot: tailPivot,
      ears: ears,
      x: x,
      cameraMotion: P.camera_motion || 'zoom_in'
    };
  }

  function render(api, state, t, lt, dur) {
    var frac = dur > 0 ? lt / dur : 0;
    // tail wags fast; ears bob gently in sync
    state.tailPivot.rotation.y = Math.sin(lt * 6) * 0.55;
    state.ears.forEach(function (e) {
      e.pivot.rotation.z = e.base + Math.sin(lt * 6 + e.side) * 0.08;
    });
    state.group.rotation.y = Math.sin(lt * 0.4) * 0.05;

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
