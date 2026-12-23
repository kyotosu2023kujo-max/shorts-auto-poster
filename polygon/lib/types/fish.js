// fish.js — fish swimming sideways, tail fin waving.
// Plain browser JavaScript: no imports/exports, no Date.now(), no
// Math.random(). Deterministic randomness via api.rnd(seed).
// Faceless low-poly silhouette, side view: tail fin + dorsal fin.
//
// Params (all optional; empty params draws a fish at centre):
//   x             horizontal position     default 0 (clamped to |x| <= 2.0)
//   scale         overall size            default 1
//   color         body color              default 0xFF8C42 (orange)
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

    var g = new THREE.Group();

    // long body (side view, nose pointing +x)
    var body = new THREE.Mesh(new THREE.SphereGeometry(0.9, 10, 8), mat);
    body.scale.set(1.8, 0.85, 0.55);
    body.position.y = 2.2;
    g.add(body);
    // dorsal fin on top (flattened cone)
    var dorsal = new THREE.Mesh(new THREE.ConeGeometry(0.4, 0.6, 4), finMat);
    dorsal.scale.set(1, 1, 0.3);
    dorsal.position.set(-0.1, 2.95, 0);
    dorsal.rotation.z = -0.2;
    g.add(dorsal);
    // pectoral fin at the side
    var fin = new THREE.Mesh(new THREE.ConeGeometry(0.22, 0.6, 4), finMat);
    fin.scale.set(1, 1, 0.3);
    fin.position.set(0.3, 1.85, 0.45);
    fin.rotation.x = 0.7;
    fin.rotation.z = 0.6;
    g.add(fin);
    // tail fin: flat vertical fan at the rear, pivoting side to side
    var tailPivot = new THREE.Group();
    tailPivot.position.set(-1.55, 2.2, 0);
    g.add(tailPivot);
    var tail = new THREE.Mesh(new THREE.ConeGeometry(0.62, 0.95, 4), finMat);
    tail.scale.set(1, 1, 0.22);
    tail.rotation.z = Math.PI / 2;
    tail.position.x = -0.45;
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
