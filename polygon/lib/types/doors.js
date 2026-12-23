// doors.js — Monty Hall ("3 doors") polygon template.
// Source prototype: /home/hatch/workspace/polygon-prototype/scene.html
//   (single-page Three.js r149 scene, 1080x1920, 6 scenes driven by
//   window.__setTime(t) with BOUND = [0.3, 3.86, 14.52, 23.43, 32.99, 44.04, 56.65]).
// Beat mapping (params.beat -> prototype scene si):
//   "row"         -> S1 (si=0)  3 doors bobbing, slow zoom
//   "pick"        -> S2 (si=1)  picked door glows, arrow + "1/3"
//   "reveal_goat" -> S3 (si=2)  host gestures, goat door opens, "ハズレ" / "2/3"
//   "compare"     -> S4 (si=3)  "1/3" vs "2/3" + "ハズレ", goat door stays open
//   "corridor"    -> S5 (si=4)  100-door corridor dolly
//   "prize"       -> S6 (si=5)  prize door opens, spinning star, confetti
// Deviations from the prototype (see also the report):
//   - Host moved from x=4.05 to x=3.55 (spec: keep |x| <= api.SAFE_X = 3.9;
//     at 4.05 the host was half-cut at the frame edge). The prototype's
//     per-frame host sway (+0.15*sin) is dropped so the host stays at 3.55.
//   - "pick" camera: the spec adds the cx 0 -> 0.7 / lookAt-x 0 -> 0.5 drift
//     over lt 0..1.5s; the prototype's S2 camera was static (cz 14.5 only).
//   - BOUND-based absolute timing replaced by lt/dur fractions per beat.
//   - Door/prize/goat indices come from params (picked_index, open_door,
//     prize_door) with the prototype's defaults (1, 0, 2).
//   - DOM telop/subtitle handling is NOT part of this template (the engine
//     owns the DOM); only api.showQuestion is called, in the "prize" beat.
// Plain browser JavaScript: no imports/exports, no Node APIs, no
// Date.now(), no Math.random(). Deterministic randomness via api.rnd(seed).

window.PolygonTemplates = window.PolygonTemplates || {};
window.PolygonTemplates.doors = (function () {
  var DOOR_W = 1.9;
  var DOOR_H = 3.4;
  var DOOR_COLORS = [0x2a9d8f, 0xe76f51, 0x7b5ea7];
  var DOOR_X = [-2.6, 0, 2.6];

  function setup(api) {
    var THREE = api.THREE;
    var scene = api.scene;
    var ss = api.ss;
    var rnd = api.rnd;

    var P = api.params || {};
    var picked = (P.picked_index != null) ? P.picked_index : 1;
    var openDoor = (P.open_door != null) ? P.open_door : 0;
    var prizeDoor = (P.prize_door != null) ? P.prize_door : 2;

    // NOTE: scene background/fog and the hemisphere + directional lights are
    // provided once by the engine boot script; adding them here would double
    // the lighting. Only the prize point light belongs to this template.
    var prizeLight = new THREE.PointLight(api.YELLOW, 0, 9);
    prizeLight.position.set(DOOR_X[prizeDoor], 3.4, 1.6);
    scene.add(prizeLight);

    // ---------- stage ----------
    var stage = new THREE.Group();
    scene.add(stage);
    var floor = new THREE.Mesh(
      new THREE.PlaneGeometry(70, 70),
      new THREE.MeshLambertMaterial({ color: 0x131c36 })
    );
    floor.rotation.x = -Math.PI / 2;
    stage.add(floor);
    var wall = new THREE.Mesh(
      new THREE.PlaneGeometry(40, 16),
      new THREE.MeshLambertMaterial({ color: 0x0e1526 })
    );
    wall.position.set(0, 8, -4);
    stage.add(wall);
    var platform = new THREE.Mesh(
      new THREE.BoxGeometry(13, 0.4, 7),
      new THREE.MeshLambertMaterial({ color: 0x232f52 })
    );
    platform.position.set(0, 0.2, 0);
    stage.add(platform);
    // side glow strips on platform
    [-6.4, 6.4].forEach(function (x) {
      var s = new THREE.Mesh(
        new THREE.BoxGeometry(0.18, 0.5, 7),
        new THREE.MeshLambertMaterial({ color: api.YELLOW, emissive: api.YELLOW, emissiveIntensity: 0.7 })
      );
      s.position.set(x, 0.45, 0);
      stage.add(s);
    });

    // ---------- doors ----------
    var doors = [];
    DOOR_X.forEach(function (x, i) {
      // 4-piece frame so the doorway is genuinely open (goat/prize visible)
      var fm = new THREE.MeshLambertMaterial({ color: 0x0b1226 });
      var top = new THREE.Mesh(new THREE.BoxGeometry(DOOR_W + 0.28, 0.14, 0.12), fm);
      top.position.set(x, 0.4 + DOOR_H + 0.07, 0.02);
      stage.add(top);
      var bot = new THREE.Mesh(new THREE.BoxGeometry(DOOR_W + 0.28, 0.14, 0.12), fm);
      bot.position.set(x, 0.4 - 0.07, 0.02);
      stage.add(bot);
      [-1, 1].forEach(function (sgn) {
        var st = new THREE.Mesh(new THREE.BoxGeometry(0.14, DOOR_H + 0.28, 0.12), fm);
        st.position.set(x + sgn * (DOOR_W / 2 + 0.07), 0.4 + DOOR_H / 2, 0.02);
        stage.add(st);
      });
      var pivot = new THREE.Group();
      pivot.position.set(x - DOOR_W / 2, 0.4, 0.12);
      stage.add(pivot);
      var mat = new THREE.MeshStandardMaterial({
        color: DOOR_COLORS[i], roughness: 0.85, metalness: 0.05, flatShading: true
      });
      var door = new THREE.Mesh(new THREE.BoxGeometry(DOOR_W, DOOR_H, 0.16), mat);
      door.position.set(DOOR_W / 2, DOOR_H / 2, 0);
      pivot.add(door);
      // panels
      [0.85, 2.15].forEach(function (py) {
        var p = new THREE.Mesh(
          new THREE.BoxGeometry(1.3, 0.85, 0.05),
          new THREE.MeshLambertMaterial({ color: 0x000000, transparent: true, opacity: 0.18 })
        );
        p.position.set(DOOR_W / 2, py, 0.1);
        pivot.add(p);
      });
      var knob = new THREE.Mesh(
        new THREE.SphereGeometry(0.11, 8, 6),
        new THREE.MeshStandardMaterial({ color: api.YELLOW, roughness: 0.3, metalness: 0.7 })
      );
      knob.position.set(DOOR_W - 0.28, 1.7, 0.14);
      pivot.add(knob);
      var num = api.makeLabel(String(i + 1), '#FFD200', '#101830');
      num.position.set(x, 0.4 + DOOR_H + 0.75, 0);
      stage.add(num);
      doors.push({ pivot: pivot, mat: mat, num: num });
    });

    // probability labels (positions follow the param door indices)
    var lab13a = api.makeLabel('1/3', '#ffffff', '#101830');
    lab13a.position.set(DOOR_X[picked], 5.6, 0.4);
    stage.add(lab13a);
    var lab23a = api.makeLabel('2/3', '#FFD200', '#101830');
    lab23a.position.set(DOOR_X[picked], 5.6, 0.4);
    stage.add(lab23a);
    var lab23b = api.makeLabel('2/3', '#FFD200', '#101830');
    lab23b.position.set(DOOR_X[prizeDoor], 5.6, 0.4);
    stage.add(lab23b);
    var lab13b = api.makeLabel('1/3', '#ffffff', '#101830');
    lab13b.position.set(DOOR_X[picked], 5.6, 0.4);
    stage.add(lab13b);
    var labLose = api.makeLabel('ハズレ', '#ff5a5a', '#ffffff');
    labLose.position.set(DOOR_X[openDoor], 5.6, 0.4);
    stage.add(labLose);
    var labWin = api.makeLabel('当たり', '#FFD200', '#101830');
    labWin.position.set(DOOR_X[prizeDoor], 5.6, 0.4);
    stage.add(labWin);
    // down arrow over picked door
    var arrow = new THREE.Mesh(
      new THREE.ConeGeometry(0.34, 0.75, 4),
      new THREE.MeshStandardMaterial({ color: api.YELLOW, roughness: 0.5, flatShading: true })
    );
    arrow.rotation.x = Math.PI;
    arrow.position.set(DOOR_X[picked], 6.4, 0.4);
    stage.add(arrow);

    // ---------- host (simple low-poly person) ----------
    // Prototype x was 4.05 (half-cut at the frame edge); moved to 3.55
    // per spec so the host stays inside |x| <= api.SAFE_X (3.9).
    var host = new THREE.Group();
    host.position.set(3.55, 0.4, 1.2);
    host.scale.set(0.85, 0.85, 0.85);
    stage.add(host);
    var hBody = new THREE.Mesh(
      new THREE.CylinderGeometry(0.42, 0.55, 1.5, 7),
      new THREE.MeshStandardMaterial({ color: api.YELLOW, roughness: 0.8, flatShading: true })
    );
    hBody.position.y = 1.15;
    host.add(hBody);
    var hHead = new THREE.Mesh(
      new THREE.SphereGeometry(0.5, 7, 5),
      new THREE.MeshStandardMaterial({ color: 0xf2c89b, roughness: 0.8, flatShading: true })
    );
    hHead.position.y = 2.35;
    host.add(hHead);
    var hHat = new THREE.Mesh(
      new THREE.ConeGeometry(0.42, 0.7, 7),
      new THREE.MeshStandardMaterial({ color: api.NAVY, roughness: 0.8, flatShading: true })
    );
    hHat.position.y = 2.95;
    host.add(hHat);
    var hLegL = new THREE.Mesh(
      new THREE.CylinderGeometry(0.13, 0.13, 0.5, 6),
      new THREE.MeshLambertMaterial({ color: 0x0b1226 })
    );
    hLegL.position.set(-0.2, 0.25, 0);
    host.add(hLegL);
    var hLegR = hLegL.clone();
    hLegR.position.x = 0.2;
    host.add(hLegR);
    var armL = new THREE.Group();
    armL.position.set(-0.48, 1.8, 0);
    host.add(armL);
    var armLm = new THREE.Mesh(
      new THREE.CylinderGeometry(0.11, 0.11, 1.0, 6),
      new THREE.MeshStandardMaterial({ color: api.YELLOW, roughness: 0.8, flatShading: true })
    );
    armLm.position.y = -0.5;
    armL.add(armLm);
    var armR = new THREE.Group();
    armR.position.set(0.48, 1.8, 0);
    host.add(armR);
    var armRm = armLm.clone();
    armRm.position.y = -0.5;
    armR.add(armRm);
    host.rotation.y = -0.5;

    // ---------- goat (behind the open door) ----------
    var goat = new THREE.Group();
    goat.position.set(DOOR_X[openDoor], 0.4, -0.9);
    stage.add(goat);
    var gBody = new THREE.Mesh(
      new THREE.BoxGeometry(1.0, 0.62, 0.55),
      new THREE.MeshStandardMaterial({ color: 0xf5f0e6, roughness: 0.9, flatShading: true })
    );
    gBody.position.y = 0.75;
    goat.add(gBody);
    var gHead = new THREE.Mesh(
      new THREE.SphereGeometry(0.34, 7, 5),
      new THREE.MeshStandardMaterial({ color: 0xf5f0e6, roughness: 0.9, flatShading: true })
    );
    gHead.position.set(0.55, 1.15, 0);
    goat.add(gHead);
    [-0.14, 0.14].forEach(function (dz) {
      var horn = new THREE.Mesh(
        new THREE.ConeGeometry(0.07, 0.34, 5),
        new THREE.MeshStandardMaterial({ color: 0xd8c49a, roughness: 0.8, flatShading: true })
      );
      horn.position.set(0.5, 1.45, dz);
      horn.rotation.z = -0.4;
      goat.add(horn);
    });
    [[-0.32, -0.18], [0.32, -0.18], [-0.32, 0.18], [0.32, 0.18]].forEach(function (p) {
      var leg = new THREE.Mesh(
        new THREE.CylinderGeometry(0.08, 0.08, 0.5, 5),
        new THREE.MeshLambertMaterial({ color: 0xd8cfc0 })
      );
      leg.position.set(p[0], 0.25, p[1]);
      goat.add(leg);
    });
    goat.rotation.y = 0.4;

    // ---------- prize (gold star behind the prize door) ----------
    var prize = new THREE.Group();
    prize.position.set(DOOR_X[prizeDoor], 1.9, -0.9);
    stage.add(prize);
    var star = new THREE.Mesh(
      new THREE.IcosahedronGeometry(0.72, 0),
      new THREE.MeshStandardMaterial({
        color: api.YELLOW, roughness: 0.25, metalness: 0.8,
        flatShading: true, emissive: api.YELLOW, emissiveIntensity: 0.35
      })
    );
    prize.add(star);
    var ped = new THREE.Mesh(
      new THREE.CylinderGeometry(0.5, 0.65, 0.5, 8),
      new THREE.MeshLambertMaterial({ color: 0x8a6d1b })
    );
    ped.position.y = -1.15;
    prize.add(ped);

    // ---------- corridor: 100 doors ----------
    var corridor = new THREE.Group();
    scene.add(corridor);
    var cFloor = new THREE.Mesh(
      new THREE.PlaneGeometry(70, 70),
      new THREE.MeshLambertMaterial({ color: 0x141c33 })
    );
    cFloor.rotation.x = -Math.PI / 2;
    corridor.add(cFloor);
    var pickedGrp = new THREE.Group();
    var remainGrp = new THREE.Group();
    for (var r = 0; r < 10; r++) {
      for (var c = 0; c < 10; c++) {
        var x = (c - 4.5) * 2.1;
        var z = -2 - r * 3.1;
        if (r === 0 && c === 4) { pickedGrp.position.set(x, 0, z); continue; }
        if (r === 0 && c === 5) { remainGrp.position.set(x, 0, z); continue; }
        var m = new THREE.Mesh(
          new THREE.BoxGeometry(1.5, 2.6, 0.15),
          new THREE.MeshLambertMaterial({
            color: new THREE.Color().setHSL(
              0.55 + rnd(r * 10 + c) * 0.15, 0.25, 0.16 + rnd(r * 7 + c) * 0.1
            )
          })
        );
        m.position.set(x, 1.3, z);
        m.rotation.y = -(0.5 + rnd(r * 13 + c) * 1.1); // opened ajar
        corridor.add(m);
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
    var lab1100 = api.makeLabel('1/100', '#ffffff', '#101830');
    lab1100.position.set(-1.05, 3.6, -2);
    lab1100.scale.set(1.5, 0.66, 1);
    corridor.add(lab1100);
    var lab99100 = api.makeLabel('99/100', '#FFD200', '#101830');
    lab99100.position.set(1.05, 3.6, -2);
    lab99100.scale.set(1.5, 0.66, 1);
    corridor.add(lab99100);

    // ---------- confetti ----------
    var confetti = new THREE.Group();
    scene.add(confetti);
    var confettiPieces = [];
    for (var i = 0; i < 70; i++) {
      var col = [api.YELLOW, 0xffffff, 0x2a9d8f, 0xe76f51][i % 4];
      var p = new THREE.Mesh(
        new THREE.BoxGeometry(0.14, 0.14, 0.02),
        new THREE.MeshLambertMaterial({ color: col })
      );
      var sx = (rnd(i * 3) - 0.5) * 11;
      var sy = rnd(i * 7) * 8 + 1;
      var sz = (rnd(i * 11) - 0.5) * 5;
      confetti.add(p);
      confettiPieces.push({
        m: p, sx: sx, sy: sy, sz: sz,
        spin: 1 + rnd(i * 5) * 3, ph: rnd(i * 13) * 6.28
      });
    }

    return {
      stage: stage,
      corridor: corridor,
      confetti: confetti,
      confettiPieces: confettiPieces,
      doors: doors,
      picked: picked,
      openDoor: openDoor,
      prizeDoor: prizeDoor,
      lab13a: lab13a,
      lab23a: lab23a,
      lab23b: lab23b,
      lab13b: lab13b,
      labLose: labLose,
      labWin: labWin,
      lab1100: lab1100,
      lab99100: lab99100,
      arrow: arrow,
      host: host,
      armL: armL,
      armR: armR,
      goat: goat,
      prize: prize,
      star: star,
      prizeLight: prizeLight
    };
  }

  function render(api, state, t, lt, dur) {
    var THREE = api.THREE;
    var camera = api.camera;
    var ss = api.ss;
    var lerp = api.lerp;
    var P = api.params || {};
    var beat = P.beat || 'row';
    var frac = dur > 0 ? lt / dur : 0;
    var picked = state.picked;
    var openDoor = state.openDoor;
    var prizeDoor = state.prizeDoor;

    var inCorridor = (beat === 'corridor');
    var isPrize = (beat === 'prize');
    var hostOn = (beat === 'reveal_goat' || isPrize) && P.host !== false;

    // groups
    state.stage.visible = !inCorridor;
    state.corridor.visible = inCorridor;
    state.confetti.visible = isPrize;
    state.host.visible = hostOn;

    // ---- doors: open amounts ----
    var d1open = 0;
    var d3open = 0;
    if (beat === 'reveal_goat') d1open = ss(1.5, 2.6, lt);
    else if (beat === 'compare') d1open = 1;
    if (isPrize) d3open = ss(1.0, 2.2, lt);
    state.doors[openDoor].pivot.rotation.y = -1.85 * d1open;
    state.doors[prizeDoor].pivot.rotation.y = -1.85 * d3open;
    state.doors[picked].pivot.rotation.y = 0;

    // ---- picked-door highlight (emissive pulse) ----
    var pulse;
    if (beat === 'pick') pulse = 0.55 + 0.35 * Math.sin(lt * 5);
    else if (beat === 'reveal_goat' || beat === 'compare') pulse = 0.85;
    else pulse = 0.15;
    state.doors[picked].mat.emissive = new THREE.Color(api.YELLOW);
    state.doors[picked].mat.emissiveIntensity = pulse;
    state.doors[openDoor].mat.emissive = new THREE.Color(0x000000);
    state.doors[prizeDoor].mat.emissive = new THREE.Color(0x000000);

    // ---- door bob (row beat only; prototype used absolute t) ----
    if (beat === 'row') {
      state.doors.forEach(function (d, i) {
        d.pivot.position.y = 0.05 * Math.sin(t * 2 + i);
      });
    } else {
      state.doors.forEach(function (d) { d.pivot.position.y = 0; });
    }

    // ---- goat peek (bobs only once the goat door is open, reveal beat) ----
    state.goat.position.y = 0.4 + 0.06 * Math.sin(lt * 3) * ((beat === 'reveal_goat' && d1open > 0.5) ? 1 : 0);

    // ---- prize star + light ----
    state.star.rotation.y = lt * 1.2;
    state.star.rotation.x = 0.3;
    state.star.position.y = Math.sin(lt * 2) * 0.12 * d3open;
    state.prizeLight.intensity = 2.2 * d3open;

    // ---- host gesture ----
    // Full raise in reveal_goat; prototype's 0.2-scaled raise elsewhere.
    var armScale = (beat === 'reveal_goat') ? 1 : 0.2;
    state.armR.rotation.z = lerp(-0.3, -2.4, ss(0.3, 1.4, lt)) * armScale;
    state.armL.rotation.z = 0.3;

    // ---- arrow bob (visible in pick beat only) ----
    state.arrow.position.y = 6.4 + 0.25 * Math.sin(lt * 4);

    // ---- label visibility ----
    [state.lab13a, state.lab23a, state.lab23b, state.lab13b,
     state.labLose, state.labWin, state.arrow,
     state.lab1100, state.lab99100].forEach(function (o) { o.visible = false; });
    if (beat === 'pick') {
      state.lab13a.visible = true;
      state.arrow.visible = true;
    }
    if (beat === 'reveal_goat') {
      state.lab23b.visible = true;
      state.labLose.visible = lt > 2.2;
    }
    if (beat === 'compare') {
      state.lab13b.visible = true;
      state.lab23b.visible = true;
      state.labLose.visible = true;
    }
    if (beat === 'corridor') {
      state.lab1100.visible = true;
      state.lab99100.visible = true;
    }
    if (isPrize) {
      state.labWin.visible = lt > 1.8;
    }

    // ---- confetti fall (prize beat only) ----
    if (isPrize) {
      state.confettiPieces.forEach(function (p) {
        var y = ((p.sy - lt * 2.0) % 8 + 8) % 8;
        p.m.position.set(p.sx, y, p.sz);
        p.m.rotation.set(lt * p.spin + p.ph, lt * p.spin * 0.7, 0);
      });
    }

    // ---- closing question (prize beat only) ----
    if (isPrize) {
      if (P.question) api.showQuestion(lt > dur - 3.2);
      else api.showQuestion(false);
    } else {
      api.showQuestion(false);
    }

    // ---- camera (set every call) ----
    var cx = 0, cy = 3.4, cz = 14.5, lx = 0, ly = 2.4, lz = 0;
    if (beat === 'row') {
      cz = lerp(15.5, 13.8, frac);
    } else if (beat === 'pick') {
      cx = lerp(0, 0.7, ss(0, 1.5, lt));
      lx = lerp(0, 0.5, ss(0, 1.5, lt));
      cz = 14.5;
    } else if (beat === 'reveal_goat') {
      cx = lerp(0, 0.7, ss(0, 1.5, lt));
      lx = lerp(0, 0.5, ss(0, 1.5, lt));
      cz = 14.5;
    } else if (beat === 'compare') {
      cz = lerp(14.5, 15.8, frac);
    } else if (beat === 'corridor') {
      cz = lerp(8.5, 4.2, frac);
      cy = 3.0;
      ly = 1.8;
      lz = -12;
    } else if (isPrize) {
      cz = lerp(14.8, 13.8, frac);
      cx = lerp(0, 1.0, ss(0, 1.5, lt));
      lx = lerp(0, 0.9, ss(0, 1.5, lt));
    }
    camera.position.set(cx, cy, cz);
    camera.lookAt(lx, ly, lz);
  }

  return { setup: setup, render: render };
})();
