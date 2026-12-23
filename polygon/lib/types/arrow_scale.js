// arrow_scale.js — comparison / profit-and-loss / trade-off.
// Phase 2 template. Two modes:
//   'scale'  (default): a balance scale. The beam tilts toward the heavier
//            side; the tilt comes from params.tilt, or is computed from the
//            two values when tilt is not given. Each pan carries a block
//            whose height reflects its value, with a label above it.
//   'arrows': two vertical arrows side by side (up = bigger/better, down =
//            smaller/worse), each with a label and a value.
// Plain browser JavaScript: no imports/exports, no Date.now(), no
// Math.random(). Deterministic randomness via api.rnd(seed).
//
// Params (all optional; empty params draws a 30-vs-70 scale):
//   mode          'scale' | 'arrows'          default 'scale'
//   left          { label, value }            default { label: 'A', value: 30 }
//   right         { label, value }            default { label: 'B', value: 70 }
//   tilt          beam tilt in radians, + = right side down
//                                         default computed from values
//                                         (clamped to +/-0.38 rad)
//   max_tilt      clamp for the computed tilt default 0.38
//   unit          string appended to values  default ''
//   camera_motion 'zoom_in' | 'zoom_out' | 'static'   default 'zoom_in'

window.PolygonTemplates = window.PolygonTemplates || {};

window.PolygonTemplates.arrow_scale = (function () {
  var PAN_X = 2.6;      // pan distance from the centre post
  var BEAM_Y = 4.6;     // beam height

  function makeBlock(api, value, maxValue, color) {
    var THREE = api.THREE;
    var h = 0.5 + 2.2 * (maxValue > 0 ? Math.max(0, value / maxValue) : 0);
    var geo = new THREE.BoxGeometry(1.15, 1, 1.15);
    geo.translate(0, 0.5, 0);
    var mesh = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({
      color: color, roughness: 0.75, flatShading: true
    }));
    mesh.scale.y = h;
    return { mesh: mesh, height: h };
  }

  function setup(api) {
    var THREE = api.THREE;
    var P = api.params || {};
    var mode = (P.mode === 'arrows') ? 'arrows' : 'scale';
    var left = P.left || {};
    var right = P.right || {};
    var lLabel = (left.label != null) ? String(left.label) : 'A';
    var rLabel = (right.label != null) ? String(right.label) : 'B';
    var lVal = (left.value != null) ? left.value : 30;
    var rVal = (right.value != null) ? right.value : 70;
    var unit = (P.unit != null) ? String(P.unit) : '';
    var maxVal = Math.max(lVal, rVal, 1);
    var maxTilt = (P.max_tilt != null) ? P.max_tilt : 0.38;
    var tilt;
    if (P.tilt != null) {
      tilt = P.tilt;
    } else if (lVal + rVal > 0) {
      tilt = ((rVal - lVal) / (lVal + rVal)) * maxTilt;
    } else {
      tilt = 0;
    }
    tilt = Math.max(-maxTilt, Math.min(maxTilt, tilt));

    var stage = api.makeStageBase();
    api.scene.add(stage);

    var state = {
      stage: stage, mode: mode, tilt: tilt,
      cameraMotion: P.camera_motion || 'zoom_in'
    };

    if (mode === 'arrows') {
      // ---- arrows mode: up arrow on the bigger side, down on the smaller ----
      var lUp = lVal >= rVal;
      function makeArrow(x, up, color) {
        var grp = new THREE.Group();
        var shaft = new THREE.Mesh(
          new THREE.BoxGeometry(0.55, 2.2, 0.25),
          new THREE.MeshStandardMaterial({ color: color, roughness: 0.6, flatShading: true })
        );
        shaft.position.y = up ? -0.4 : 0.4;
        grp.add(shaft);
        var head = new THREE.Mesh(
          new THREE.ConeGeometry(0.62, 1.1, 4),
          new THREE.MeshStandardMaterial({ color: color, roughness: 0.6, flatShading: true })
        );
        head.rotation.x = up ? 0 : Math.PI;
        head.rotation.y = Math.PI / 4;
        head.position.y = up ? 1.25 : -1.25;
        grp.add(head);
        grp.position.set(x, 3.0, 0);
        stage.add(grp);
        return grp;
      }
      state.arrowL = makeArrow(-2.2, lUp, lUp ? api.YELLOW : 0xff5a5a);
      state.arrowR = makeArrow(2.2, !lUp, !lUp ? api.YELLOW : 0xff5a5a);
      state.labL = api.makeLabel(lLabel + ' ' + lVal + unit, '#ffffff', '#101830', 1.3, 480, 160);
      state.labL.position.set(-2.2, 5.5, 0.5);
      stage.add(state.labL);
      state.labR = api.makeLabel(rLabel + ' ' + rVal + unit, '#FFD200', '#101830', 1.3, 480, 160);
      state.labR.position.set(2.2, 5.5, 0.5);
      stage.add(state.labR);
      return state;
    }

    // ---- scale mode ----
    // centre post
    var post = new THREE.Mesh(
      new THREE.CylinderGeometry(0.16, 0.22, BEAM_Y - 0.4, 8),
      new THREE.MeshLambertMaterial({ color: 0x8fa3d9 })
    );
    post.position.set(0, 0.4 + (BEAM_Y - 0.4) / 2, 0);
    stage.add(post);
    var postBase = new THREE.Mesh(
      new THREE.CylinderGeometry(0.55, 0.7, 0.25, 8),
      new THREE.MeshLambertMaterial({ color: 0x8fa3d9 })
    );
    postBase.position.set(0, 0.52, 0);
    stage.add(postBase);
    // beam (rotates around the post top)
    var beamGrp = new THREE.Group();
    beamGrp.position.set(0, BEAM_Y, 0);
    stage.add(beamGrp);
    var beam = new THREE.Mesh(
      new THREE.BoxGeometry(PAN_X * 2 + 1.0, 0.22, 0.3),
      new THREE.MeshStandardMaterial({ color: 0xFFD200, roughness: 0.6, flatShading: true })
    );
    beamGrp.add(beam);
    // pans hang from the beam ends; each pan is a group so it can be kept
    // level while the beam tilts (counter-rotation in render)
    function makePan(sideX) {
      var panGrp = new THREE.Group();
      panGrp.position.set(sideX, 0, 0);
      beamGrp.add(panGrp);
      [-0.5, 0.5].forEach(function (dx) {
        var rod = new THREE.Mesh(
          new THREE.CylinderGeometry(0.035, 0.035, 1.1, 6),
          new THREE.MeshLambertMaterial({ color: 0x8fa3d9 })
        );
        rod.position.set(dx, -0.55, 0);
        panGrp.add(rod);
      });
      var dish = new THREE.Mesh(
        new THREE.CylinderGeometry(0.85, 0.55, 0.18, 12),
        new THREE.MeshStandardMaterial({ color: 0x4a5a8a, roughness: 0.7, flatShading: true })
      );
      dish.position.y = -1.15;
      panGrp.add(dish);
      return panGrp;
    }
    var panL = makePan(-PAN_X);
    var panR = makePan(PAN_X);
    // value blocks sit on the dishes (children of the pans, so they tilt too)
    var blockL = makeBlock(api, lVal, maxVal, 0x4a7fb5);
    blockL.mesh.position.set(0, -1.06, 0);
    panL.add(blockL.mesh);
    var blockR = makeBlock(api, rVal, maxVal, api.YELLOW);
    blockR.mesh.position.set(0, -1.06, 0);
    panR.add(blockR.mesh);
    // labels above each side (world-space, not children of the beam).
    // z=1.2 puts them in front of the value blocks (block front face is at
    // z=0.575); without this the taller block hides its own label.
    state.labL = api.makeLabel(lLabel + ' ' + lVal + unit, '#ffffff', '#101830', 1.3, 480, 160);
    state.labL.position.set(-PAN_X, BEAM_Y + 1.2, 1.2);
    stage.add(state.labL);
    state.labR = api.makeLabel(rLabel + ' ' + rVal + unit, '#FFD200', '#101830', 1.3, 480, 160);
    state.labR.position.set(PAN_X, BEAM_Y + 1.2, 1.2);
    stage.add(state.labR);
    state.beamGrp = beamGrp;
    state.panL = panL;
    state.panR = panR;
    state.blockL = blockL;
    state.blockR = blockR;
    return state;
  }

  function render(api, state, t, lt, dur) {
    var frac = dur > 0 ? lt / dur : 0;
    // beam settles into its tilt over the first half of the clip
    var k = api.ss(0.15, 0.55, frac);
    if (state.mode === 'arrows') {
      // the winning arrow bobs gently once it has appeared
      var bob = Math.sin(lt * 3) * 0.12 * k;
      state.arrowL.position.y = 3.0 + bob;
      state.arrowR.position.y = 3.0 - bob;
    } else {
      var tiltNow = state.tilt * k;
      state.beamGrp.rotation.z = -tiltNow;
      // keep the pans level
      state.panL.rotation.z = tiltNow;
      state.panR.rotation.z = tiltNow;
      // blocks grow onto the pans as the beam settles
      state.blockL.mesh.scale.y = Math.max(0.001, state.blockL.height * api.ss(0.05, 0.4, frac));
      state.blockR.mesh.scale.y = Math.max(0.001, state.blockR.height * api.ss(0.05, 0.4, frac));
    }

    // ---- camera presets ----
    var cx = 0, cy = 3.3, cz = 15.0, lx = 0, ly = 2.6, lz = 0;
    if (state.cameraMotion === 'zoom_out') {
      cz = api.lerp(13.4, 16.2, frac);
    } else if (state.cameraMotion === 'static') {
      cz = 14.8;
    } else { // zoom_in (default)
      cz = api.lerp(16.0, 13.8, frac);
    }
    api.camera.position.set(cx, cy, cz);
    api.camera.lookAt(lx, ly, lz);
  }

  return { setup: setup, render: render };
})();
