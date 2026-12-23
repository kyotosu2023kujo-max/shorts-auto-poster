// fish.js — fish swimming sideways, tail fin waving.
// Plain browser JavaScript: no imports/exports, no Date.now(), no
// Math.random(). Deterministic randomness via api.rnd(seed).
// Low-poly silhouette, side view: tail fin + dorsal fin, one small dark
// bead eye on the visible side of the head.
//
// Params (all optional; empty params draws a fish at centre):
//   x             horizontal position     default 0 (clamped to |x| <= 2.0)
//   scale         overall size            default 1
//   color         body color              default 0xFF8C42 (orange)
//   fin_color     fin color               default 0xE86A1C (deeper orange)
//   eye_size      eye radius              default 0.09
//   eye_x         eye x position          default 1.15
//   eye_y         eye y position          default 2.35
//   eye_color     eye color               default 0x1A1A1A
//   camera_motion 'zoom_in' | 'zoom_out' | 'static'   default 'zoom_in'

window.PolygonTemplates = window.PolygonTemplates || {};

window.PolygonTemplates.fish = (function () {
  function setup(api) {
    var THREE = api.THREE;
    var P = api.params || {};
    var x = (P.x != null) ? +P.x : 0;
    x = Math.max(-2.0, Math.min(2.0, x));
    var scale = (P.scale != null && P.scale > 0) ? +P.scale : 1;
    var color = (P.color != null) ? P.color : 0xFF8C42;
    var finColor = (P.fin_color != null) ? P.fin_color : 0xE86A1C;

    var stage = api.makeStageBase();
    api.scene.add(stage);

    var mat = new THREE.MeshStandardMaterial({ color: color, roughness: 0.6, flatShading: true });
    var finMat = new THREE.MeshStandardMaterial({ color: finColor, roughness: 0.7, flatShading: true });
    var eyeColor = (P.eye_color != null) ? P.eye_color : 0x1A1A1A;
    var eyeMat = new THREE.MeshStandardMaterial({ color: eyeColor, roughness: 0.6, flatShading: true });

    var g = new THREE.Group();

    // long body (side view, nose pointing +x)
    var body = new THREE.Mesh(new THREE.SphereGeometry(0.9, 10, 8), mat);
    body.scale.set(1.8, 0.85, 0.55);
    body.position.y = 2.2;
    g.add(body);
    // small dark bead eye on the visible (+z) side of the head
    var eyeR = (P.eye_size != null && P.eye_size > 0) ? +P.eye_size : 0.09;
    var eyeX = (P.eye_x != null) ? +P.eye_x : 1.15;
    var eyeY = (P.eye_y != null) ? +P.eye_y : 2.35;
    var eye = new THREE.Mesh(new THREE.SphereGeometry(eyeR, 8, 6), eyeMat);
    eye.scale.set(1, 1, 0.5);
    eye.position.set(eyeX, eyeY, 0.33);
    g.add(eye);
    // dorsal fin on top (large flattened cone, thin side-to-side)
    var dorsal = new THREE.Mesh(new THREE.ConeGeometry(0.55, 0.95, 4), finMat);
    dorsal.scale.set(1, 1, 0.3);
    dorsal.position.set(-0.1, 3.0, 0);
    dorsal.rotation.z = -0.2;
    g.add(dorsal);
    // pectoral fins on both sides, angled down and back
    [-1, 1].forEach(function (s) {
      var fin = new THREE.Mesh(new THREE.ConeGeometry(0.3, 0.95, 4), finMat);
      fin.scale.set(1, 1, 0.3);
      fin.position.set(0.3, 1.8, s * 0.5);
      fin.rotation.x = s * 0.7;
      fin.rotation.z = 0.6;
      g.add(fin);
    });
    // tail fin: large flat vertical fan at the rear, pivoting side to side.
    // Cone tip points at the body (+x) so the wide fan spreads at the rear.
    var tailPivot = new THREE.Group();
    tailPivot.position.set(-1.55, 2.2, 0);
    g.add(tailPivot);
    var tail = new THREE.Mesh(new THREE.ConeGeometry(0.8, 1.35, 4), finMat);
    tail.scale.set(1, 1, 0.22);
    tail.rotation.z = -Math.PI / 2;
    tail.position.x = -0.65;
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
    // gentle bob + slight sway; tail fin waves side to side (fish stroke)
    state.group.position.y = 0.4 + Math.sin(lt * 1.8) * 0.2;
    state.group.rotation.z = Math.sin(lt * 1.8 + 0.6) * 0.05;
    state.tailPivot.rotation.y = Math.sin(lt * 4) * 0.5;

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
