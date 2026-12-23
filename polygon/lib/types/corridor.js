// corridor.js — 100 doors / infinite hotel / scale.
// Phase 2 template. Prototype: trial 1 S5 (~/workspace/polygon-prototype/
// scene.html, "corridor") and the same grid already embedded in
// doors.js (phase 1). Here it is a standalone template with its own params:
// the grid size, depth spacing and labels are configurable, so it can show
// any "1 vs the other N-1" scale (100 doors, infinite hotel, ...).
// The camera dollies forward down the corridor (trial 2 style: one clear
// move per scene).
// Plain browser JavaScript: no imports/exports, no Date.now(), no
// Math.random(). Deterministic randomness via api.rnd(seed).
//
// Params (all optional; empty params draws the 100-door corridor):
//   count         total doors                 default 100
//   cols          doors per row               default ceil(sqrt(count))
//   depth         z spacing between rows      default 3.1
//   picked_index  index of the "picked" door  default 4 (front row, left)
//   remain_index  index of the "remaining" door default 5 (front row, right)
//   label_left    label over the picked door  default '1/<count>'
//   label_right   label over the remaining door default '<count-1>/<count>'
//   camera_motion 'zoom_in' | 'zoom_out' | 'static'   default 'zoom_in'

window.PolygonTemplates = window.PolygonTemplates || {};

window.PolygonTemplates.corridor = (function () {
  function setup(api) {
    var THREE = api.THREE;
    var rnd = api.rnd;
    var P = api.params || {};

    var count = (P.count != null && P.count > 0) ? Math.floor(P.count) : 100;
    var cols = (P.cols != null && P.cols > 0) ? Math.floor(P.cols) : Math.ceil(Math.sqrt(count));
    var rows = Math.ceil(count / cols);
    var depth = (P.depth != null && P.depth > 0) ? P.depth : 3.1;
    var pickedIdx = (P.picked_index != null) ? Math.floor(P.picked_index) : 4;
    var remainIdx = (P.remain_index != null) ? Math.floor(P.remain_index) : 5;
    var labelLeft = (P.label_left != null) ? String(P.label_left) : ('1/' + count);
    var labelRight = (P.label_right != null) ? String(P.label_right) : ((count - 1) + '/' + count);

    var corridor = new THREE.Group();
    api.scene.add(corridor);
    var cFloor = new THREE.Mesh(
      new THREE.PlaneGeometry(70, 70),
      new THREE.MeshLambertMaterial({ color: 0x141c33 })
    );
    cFloor.rotation.x = -Math.PI / 2;
    corridor.add(cFloor);

    // front-row highlight doors (picked = red-orange, remaining = yellow)
    var pickedGrp = new THREE.Group();
    var remainGrp = new THREE.Group();
    var doorMeshes = [];
    var idx = 0;
    for (var r = 0; r < rows; r++) {
      for (var c = 0; c < cols; c++) {
        if (idx >= count) break;
        var x = (c - (cols - 1) / 2) * 2.1;
        var z = -2 - r * depth;
        if (idx === pickedIdx) { pickedGrp.position.set(x, 0, z); idx++; continue; }
        if (idx === remainIdx) { remainGrp.position.set(x, 0, z); idx++; continue; }
        var m = new THREE.Mesh(
          new THREE.BoxGeometry(1.5, 2.6, 0.15),
          new THREE.MeshLambertMaterial({
            color: new THREE.Color().setHSL(
              0.55 + rnd(idx * 10 + c) * 0.15, 0.25, 0.16 + rnd(idx * 7 + c) * 0.1
            )
          })
        );
        m.position.set(x, 1.3, z);
        m.rotation.y = -(0.5 + rnd(idx * 13 + c) * 1.1); // opened ajar
        corridor.add(m);
        doorMeshes.push(m);
        idx++;
      }
    }
    function miniDoor(grp, color) {
      var f = new THREE.Mesh(
        new THREE.BoxGeometry(1.7, 2.8, 0.12),
        new THREE.MeshLambertMaterial({ color: 0x0b1226 })
      );
      f.position.y = 1.4;
      grp.add(f);
      var d = new THREE.Mesh(
        new THREE.BoxGeometry(1.5, 2.6, 0.16),
        new THREE.MeshStandardMaterial({ color: color, roughness: 0.85, flatShading: true })
      );
      d.position.y = 1.3;
      grp.add(d);
      corridor.add(grp);
    }
    miniDoor(pickedGrp, 0xe76f51);
    miniDoor(remainGrp, api.YELLOW);

    // labels above the two front doors (positions follow the param indices)
    function doorPos(i) {
      var rr = Math.floor(i / cols), cc = i % cols;
      return { x: (cc - (cols - 1) / 2) * 2.1, z: -2 - rr * depth };
    }
    var pp = doorPos(pickedIdx);
    var rp = doorPos(remainIdx);
    var labLeft = api.makeLabel(labelLeft, '#ffffff', '#101830');
    labLeft.position.set(pp.x, 3.6, pp.z);
    labLeft.scale.set(1.5, 0.66, 1);
    corridor.add(labLeft);
    var labRight = api.makeLabel(labelRight, '#FFD200', '#101830');
    labRight.position.set(rp.x, 3.6, rp.z);
    labRight.scale.set(1.5, 0.66, 1);
    corridor.add(labRight);

    return {
      corridor: corridor,
      doorMeshes: doorMeshes,
      labLeft: labLeft,
      labRight: labRight,
      cameraMotion: P.camera_motion || 'zoom_in'
    };
  }

  function render(api, state, t, lt, dur) {
    var frac = dur > 0 ? lt / dur : 0;
    // labels fade in once the dolly has started (avoid the S5 pitfall where
    // the pill/labels covered the front doors at t=0)
    var show = api.ss(0.08, 0.2, frac) > 0;
    state.labLeft.visible = show;
    state.labRight.visible = show;
    // (ajar doors stay static: deterministic, no per-frame drift)

    // ---- camera presets (trial 1 S5 dolly, generalized) ----
    // NOTE: the prototype's end distance (cz 4.2) puts the camera so close
    // to the front doors that they are cut at the left/right frame edges.
    // The dolly stops at cz 6.2 here so the front doors stay fully in frame.
    var cx = 0, cy = 3.0, cz = 9.5, lx = 0, ly = 1.8, lz = -12;
    if (state.cameraMotion === 'zoom_out') {
      cz = api.lerp(6.2, 9.5, frac);
    } else if (state.cameraMotion === 'static') {
      cz = 7.6;
    } else { // zoom_in (default): dolly forward down the corridor
      cz = api.lerp(9.5, 6.2, frac);
    }
    api.camera.position.set(cx, cy, cz);
    api.camera.lookAt(lx, ly, lz);
  }

  return { setup: setup, render: render };
})();
