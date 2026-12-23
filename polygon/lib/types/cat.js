// cat.js — sitting cat, tail swishing slowly.
// Plain browser JavaScript: no imports/exports, no Date.now(), no
// Math.random(). Deterministic randomness via api.rnd(seed).
// Low-poly silhouette: ears + curled tail read as "cat"; two small dark
// bead eyes only, no other facial features.
//
// Params (all optional; empty params draws a cat at centre):
//   x             horizontal position     default 0 (clamped to |x| <= 2.6)
//   scale         overall size            default 1
//   color         body color              default 0xE8913A (ginger)
//   eye_size      eye radius              default 0.09
//   eye_dx        eye offset from centre  default 0.25
//   eye_dy        eye height above head centre  default 0.08
//   eye_color     eye color               default 0x1A1A1A
//   camera_motion 'zoom_in' | 'zoom_out' | 'static'   default 'zoom_in'

window.PolygonTemplates = window.PolygonTemplates || {};

window.PolygonTemplates.cat = (function () {
  function setup(api) {
    var THREE = api.THREE;
    var P = api.params || {};
    var x = (P.x != null) ? +P.x : 0;
    x = Math.max(-2.6, Math.min(2.6, x));
    var scale = (P.scale != null && P.scale > 0) ? +P.scale : 1;
    var color = (P.color != null) ? P.color : 0xE8913A;
    var bellyColor = (P.belly_color != null) ? P.belly_color : 0xF7D9A8;

    var stage = api.makeStageBase();
    api.scene.add(stage);

    var mat = new THREE.MeshStandardMaterial({ color: color, roughness: 0.85, flatShading: true });
    var bellyMat = new THREE.MeshStandardMaterial({ color: bellyColor, roughness: 0.9, flatShading: true });

    var g = new THREE.Group();

    // sitting body (egg-shaped sphere)
    var body = new THREE.Mesh(new THREE.SphereGeometry(0.85, 8, 6), mat);
    body.scale.set(1, 1.15, 0.85);
    body.position.y = 0.95;
    g.add(body);
    // lighter belly patch at the front (higher segment count so the top
    // edge reads as a smooth curve, not a faceted V notch)
    var belly = new THREE.Mesh(new THREE.SphereGeometry(0.55, 12, 10), bellyMat);
    belly.scale.set(0.9, 1.1, 0.5);
    belly.position.set(0, 0.85, 0.48);
    g.add(belly);
    // front paws
    [-0.35, 0.35].forEach(function (px) {
      var paw = new THREE.Mesh(new THREE.SphereGeometry(0.22, 7, 5), mat);
      paw.scale.set(1, 0.7, 1.2);
      paw.position.set(px, 0.12, 0.6);
      g.add(paw);
    });
    // head
    var head = new THREE.Mesh(new THREE.SphereGeometry(0.62, 8, 6), mat);
    head.position.y = 2.25;
    g.add(head);
    // small dark bead eyes on the face, one on each side of the head
    var eyeColor = (P.eye_color != null) ? P.eye_color : 0x1A1A1A;
    var eyeR = (P.eye_size != null && P.eye_size > 0) ? +P.eye_size : 0.09;
    var eyeDx = (P.eye_dx != null) ? +P.eye_dx : 0.25;
    var eyeDy = (P.eye_dy != null) ? +P.eye_dy : 0.08;
    var eyeMat = new THREE.MeshStandardMaterial({ color: eyeColor, roughness: 0.6, flatShading: true });
    [-1, 1].forEach(function (s) {
      var eye = new THREE.Mesh(new THREE.SphereGeometry(eyeR, 8, 6), eyeMat);
      eye.scale.set(1, 1, 0.55);
      eye.position.set(s * eyeDx, 2.25 + eyeDy, 0.52);
      g.add(eye);
    });
    // triangular ears (+ pink inner ear)
    var earGeo = new THREE.ConeGeometry(0.28, 0.5, 4);
    var innerGeo = new THREE.ConeGeometry(0.15, 0.3, 4);
    var innerMat = new THREE.MeshStandardMaterial({ color: 0xF2A0A0, roughness: 0.9, flatShading: true });
    [-1, 1].forEach(function (s) {
      var ear = new THREE.Mesh(earGeo, mat);
      ear.position.set(s * 0.38, 2.78, 0);
      ear.rotation.z = -s * 0.15;
      g.add(ear);
      var inner = new THREE.Mesh(innerGeo, innerMat);
      inner.position.set(s * 0.38, 2.74, 0.12);
      inner.rotation.z = -s * 0.15;
      g.add(inner);
    });

    // curled tail (torus arc) at the cat's left side; pivot swishes slowly
    var tailPivot = new THREE.Group();
    tailPivot.position.set(-0.75, 0.45, 0.35);
    g.add(tailPivot);
    var tail = new THREE.Mesh(new THREE.TorusGeometry(0.5, 0.13, 6, 12, Math.PI * 1.1), mat);
    tail.position.set(0.15, 0.45, 0);
    tail.rotation.z = Math.PI * 0.15;
    tailPivot.add(tail);

    g.position.set(x, 0.4, 0);
    g.scale.setScalar(scale);
    stage.add(g);

    return {
      stage: stage,
      group: g,
      tailPivot: tailPivot,
      x: x,
      cameraMotion: P.camera_motion || 'zoom_in'
    };
  }

  function render(api, state, t, lt, dur) {
    var frac = dur > 0 ? lt / dur : 0;
    // tail swishes slowly side to side; a slow breathing scale on the body
    state.tailPivot.rotation.z = Math.sin(lt * 1.1) * 0.3;
    state.group.rotation.y = Math.sin(lt * 0.4) * 0.06;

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
