// dolphin.js — dolphin swimming, bobbing up and down, tail flukes waving.
// Plain browser JavaScript: no imports/exports, no Date.now(), no
// Math.random(). Deterministic randomness via api.rnd(seed).
// Low-poly silhouette, side view: beak + dorsal fin + flukes, one small
// dark bead eye on the visible side of the head.
//
// Params (all optional; empty params draws a dolphin at centre):
//   x             horizontal position     default 0 (clamped to |x| <= 2.0)
//   scale         overall size            default 1
//   color         body color              default 0x5B8DBF (blue-grey)
//   fin_color     fin color (dorsal / pectoral / flukes)  default 0x2F5D8A
//   eye_size      eye radius              default 0.10
//   eye_x         eye x position          default 1.55
//   eye_y         eye y position          default 2.45
//   eye_color     eye color               default 0x1A1A1A
//   camera_motion 'zoom_in' | 'zoom_out' | 'static'   default 'zoom_in'

window.PolygonTemplates = window.PolygonTemplates || {};

window.PolygonTemplates.dolphin = (function () {
  function setup(api) {
    var THREE = api.THREE;
    var P = api.params || {};
    var x = (P.x != null) ? +P.x : 0;
    x = Math.max(-2.0, Math.min(2.0, x));
    var scale = (P.scale != null && P.scale > 0) ? +P.scale : 1;
    var color = (P.color != null) ? P.color : 0x5B8DBF;
    var bellyColor = (P.belly_color != null) ? P.belly_color : 0xDCE9F2;
    var finColor = (P.fin_color != null) ? P.fin_color : 0x2F5D8A;

    var stage = api.makeStageBase();
    api.scene.add(stage);

    var mat = new THREE.MeshStandardMaterial({ color: color, roughness: 0.6, flatShading: true });
    var bellyMat = new THREE.MeshStandardMaterial({ color: bellyColor, roughness: 0.8, flatShading: true });
    var finMat = new THREE.MeshStandardMaterial({ color: finColor, roughness: 0.6, flatShading: true });
    var eyeColor = (P.eye_color != null) ? P.eye_color : 0x1A1A1A;
    var eyeMat = new THREE.MeshStandardMaterial({ color: eyeColor, roughness: 0.6, flatShading: true });

    var g = new THREE.Group();

    // long body (side view, nose pointing +x)
    var body = new THREE.Mesh(new THREE.SphereGeometry(1.0, 10, 8), mat);
    body.scale.set(2.2, 0.85, 0.8);
    body.position.y = 2.2;
    g.add(body);
    // pale belly
    var belly = new THREE.Mesh(new THREE.SphereGeometry(1.0, 12, 10), bellyMat);
    belly.scale.set(2.0, 0.55, 0.62);
    belly.position.set(0.1, 1.85, 0);
    g.add(belly);
    // beak
    var beak = new THREE.Mesh(new THREE.ConeGeometry(0.32, 0.7, 8), mat);
    beak.rotation.z = -Math.PI / 2;
    beak.position.set(2.25, 2.1, 0);
    g.add(beak);
    // small dark bead eye on the visible (+z) side of the head, just
    // behind the beak
    var eyeR = (P.eye_size != null && P.eye_size > 0) ? +P.eye_size : 0.10;
    var eyeX = (P.eye_x != null) ? +P.eye_x : 1.55;
    var eyeY = (P.eye_y != null) ? +P.eye_y : 2.45;
    var eye = new THREE.Mesh(new THREE.SphereGeometry(eyeR, 8, 6), eyeMat);
    eye.scale.set(1, 1, 0.5);
    eye.position.set(eyeX, eyeY, 0.5);
    g.add(eye);
    // dorsal fin: tall swept fin, thin side-to-side (z), clearly darker
    // than the body
    var dorsal = new THREE.Mesh(new THREE.ConeGeometry(0.5, 1.1, 4), finMat);
    dorsal.scale.set(1, 1, 0.25);
    dorsal.position.set(0.2, 3.1, 0);
    dorsal.rotation.z = -0.35;
    g.add(dorsal);
    // pectoral fins: large flat blades at the sides, angled down
    [-1, 1].forEach(function (s) {
      var fin = new THREE.Mesh(new THREE.ConeGeometry(0.32, 1.2, 4), finMat);
      fin.scale.set(1, 1, 0.3);
      fin.position.set(0.5, 1.55, s * 0.8);
      fin.rotation.x = s * 1.0;
      fin.rotation.z = 0.5;
      g.add(fin);
    });
    // tail stock tapering to the rear
    var stock = new THREE.Mesh(new THREE.ConeGeometry(0.55, 1.1, 8), mat);
    stock.rotation.z = Math.PI / 2;
    stock.position.set(-2.3, 2.2, 0);
    g.add(stock);
    // tail flukes: two large flat lobes spreading in +/-z, pivoting up/down.
    // Each lobe is a cone laid along z (rotation.x ~ +/-90 deg), thinned
    // in world y via the local-z scale, and swept back (rotation.z) so the
    // blades read clearly from the side view as well.
    var flukePivot = new THREE.Group();
    flukePivot.position.set(-2.8, 2.2, 0);
    g.add(flukePivot);
    [-1, 1].forEach(function (s) {
      var lobe = new THREE.Mesh(new THREE.ConeGeometry(0.45, 1.5, 4), finMat);
      lobe.scale.set(1.1, 1, 0.22);
      lobe.position.set(-0.1, 0, s * 0.75);
      lobe.rotation.x = s * (Math.PI / 2 - 0.15);
      lobe.rotation.z = 0.35;
      flukePivot.add(lobe);
    });

    g.position.set(x, 0.4, 0);
    g.scale.setScalar(scale);
    stage.add(g);

    return {
      stage: stage,
      group: g,
      flukePivot: flukePivot,
      x: x,
      cameraMotion: P.camera_motion || 'zoom_in'
    };
  }

  function render(api, state, t, lt, dur) {
    var frac = dur > 0 ? lt / dur : 0;
    // gentle bob + slight pitch; flukes wave up and down (dolphin stroke)
    state.group.position.y = 0.4 + Math.sin(lt * 1.5) * 0.25;
    state.group.rotation.z = Math.sin(lt * 1.5 + 0.5) * 0.06;
    state.flukePivot.rotation.z = Math.sin(lt * 3) * 0.35;

    var cx = 0, cy = 3.4, cz = 15.0, lx = state.x * 0.5, ly = 2.1, lz = 0;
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
