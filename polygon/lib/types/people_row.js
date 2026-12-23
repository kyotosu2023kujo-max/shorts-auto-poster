// people_row.js — Asch conformity experiment: dolls + stage (board via line_board)
// Source prototype: /home/hatch/workspace/polygon-prototype/scene_asch.html
// Beat mapping (prototype scenes S1/S3/S4/S5/S6 -> params.beat):
//   "row"         = S1  wide establishing shot, arms down, no labels, no frames
//   "point_wrong" = S3  confederates raise right arms staggered, frameA (red) on
//   "hesitate"    = S4  arms stay up, subject rocks side to side
//   "ally"        = S5  ally stays up (others drop), ally turns yellow, frameB on
//   "wide"        = S6  closing wide shot, arms down, optional closing question
// Fixes vs prototype:
//   - "hesitate" camera: prototype cz 17->10.8 cut the left-edge doll half off;
//     here cz 17->12.5 and lookAt x 0->2.2 so all 7 dolls stay in frame.
//   - "ally" beat: sakura labels hidden (the big-number pill covered them).
//   - Raised right arm gets a slight inward tilt (rotation.z = -0.3*raise) so it
//     reads as pointing at the board, not a vertical stick.
// The line board itself lives in line_board.js; setup() calls its buildBoard()
// (deduped via api.shared) and keeps frameA/frameB references in state.
// The big-number pill (75%/37%/5%) is drawn by number_pill.js, not here.
// Plain browser JavaScript: no imports/exports, no Date.now(), no Math.random().

window.PolygonTemplates = window.PolygonTemplates || {};

window.PolygonTemplates.people_row = {
  setup: function (api) {
    var THREE = api.THREE;
    var params = api.params || {};
    var count = params.count || 7;
    var subjectIndex = (params.subject_index !== undefined) ? params.subject_index : 6;
    var allyIndex = (params.ally_index !== undefined) ? params.ally_index : 5;
    var CONF_COLORS = [0x2a9d8f, 0xe76f51, 0x7b5ea7, 0x4a7fb5, 0x5aa469, 0x9a7b4f];
    var dollX = [-3.3, -2.2, -1.1, 0, 1.1, 2.2, 3.3];

    // ---- stage (as in prototype) ----
    var stage = new THREE.Group();
    api.scene.add(stage);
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

    // ---- dolls (faceless, backs to camera) ----
    function makeDoll(color) {
      var g = new THREE.Group();
      var mat = new THREE.MeshStandardMaterial({ color: color, roughness: 0.85, flatShading: true });
      var body = new THREE.Mesh(new THREE.CylinderGeometry(0.34, 0.48, 1.25, 7), mat);
      body.position.y = 0.95;
      g.add(body);
      var head = new THREE.Mesh(new THREE.SphereGeometry(0.42, 7, 5), mat);
      head.position.y = 1.98;
      g.add(head);
      var legMat = new THREE.MeshLambertMaterial({ color: 0x0b1226 });
      [-0.16, 0.16].forEach(function (x) {
        var leg = new THREE.Mesh(new THREE.CylinderGeometry(0.09, 0.09, 0.45, 6), legMat);
        leg.position.set(x, 0.22, 0);
        g.add(leg);
      });
      var armL = new THREE.Group();
      armL.position.set(-0.44, 1.5, 0);
      g.add(armL);
      var armLm = new THREE.Mesh(new THREE.CylinderGeometry(0.09, 0.09, 0.85, 6), mat);
      armLm.position.y = -0.42;
      armL.add(armLm);
      var armR = new THREE.Group();
      armR.position.set(0.44, 1.5, 0);
      g.add(armR);
      var armRm = new THREE.Mesh(new THREE.CylinderGeometry(0.09, 0.09, 0.85, 6), mat);
      armRm.position.y = -0.42;
      armR.add(armRm);
      g.rotation.y = Math.PI; // face the board (backs to camera)
      return { g: g, armL: armL, armR: armR, mat: mat };
    }

    var dolls = [];
    for (var i = 0; i < count; i++) {
      var isSubject = (i === subjectIndex);
      var color = isSubject ? api.YELLOW : CONF_COLORS[i % CONF_COLORS.length];
      var d = makeDoll(color);
      d.g.position.set(dollX[i], 0.4, 1.4);
      stage.add(d.g);
      dolls.push(d);
    }

    // ---- name labels above heads ----
    var sakuraLabels = [];
    for (var j = 0; j < count; j++) {
      if (j === subjectIndex) continue;
      var lb = api.makeLabel('サクラ', '#ff5a5a', '#ffffff', 1.1, 360, 150);
      lb.position.set(dollX[j], 3.6, 1.4);
      lb.visible = false;
      stage.add(lb);
      sakuraLabels.push(lb);
    }
    var youLabel = api.makeLabel('あなた', '#FFD200', '#101830', 1.1, 360, 150);
    youLabel.position.set(dollX[subjectIndex], 3.6, 1.4);
    youLabel.visible = false;
    stage.add(youLabel);
    var allyLabel = api.makeLabel('仲間', '#FFD200', '#101830', 1.1, 360, 150);
    allyLabel.position.set(dollX[allyIndex], 3.6, 1.4);
    allyLabel.visible = false;
    stage.add(allyLabel);

    // ---- line board (built once, shared via api.shared) ----
    var board = window.PolygonTemplates.line_board.buildBoard(api);

    return {
      stage: stage,
      dolls: dolls,
      dollX: dollX,
      sakuraLabels: sakuraLabels,
      youLabel: youLabel,
      allyLabel: allyLabel,
      frameA: board.frameA,
      frameB: board.frameB,
      subjectIndex: subjectIndex,
      allyIndex: allyIndex,
      allyBaseColor: CONF_COLORS[allyIndex % CONF_COLORS.length]
    };
  },

  render: function (api, state, t, lt, dur) {
    var params = api.params || {};
    var beat = params.beat || 'row';
    var THREE = api.THREE;
    var k = lt / (dur > 0 ? dur : 1);

    function setCamera(cx, cy, cz, lx, ly, lz) {
      api.camera.position.set(cx, cy, cz);
      api.camera.lookAt(lx, ly, lz);
    }
    function setLabels(sakura, you, ally) {
      state.sakuraLabels.forEach(function (lb) { lb.visible = sakura; });
      state.youLabel.visible = you;
      state.allyLabel.visible = ally;
    }
    function setFrames(a, b) {
      state.frameA.visible = a;
      state.frameB.visible = b;
    }
    // raise: 0 = arm down, 1 = arm fully raised (with inward pointing tilt)
    function setConfederateArms(raiseFn) {
      for (var i = 0; i < state.dolls.length; i++) {
        if (i === state.subjectIndex) continue;
        var raise = raiseFn(i);
        state.dolls[i].armR.rotation.x = -2.6 * raise;
        state.dolls[i].armR.rotation.z = -0.3 * raise;
        state.dolls[i].armL.rotation.x = 0;
        state.dolls[i].armL.rotation.z = 0;
      }
    }
    function resetSubject() {
      var s = state.dolls[state.subjectIndex];
      s.armR.rotation.x = 0;
      s.armR.rotation.z = 0;
      s.armL.rotation.x = 0;
      s.armL.rotation.z = 0;
      s.g.rotation.z = 0;
      s.g.position.x = state.dollX[state.subjectIndex];
    }
    function setAllyColor(frac) {
      var ally = state.dolls[state.allyIndex];
      ally.mat.color.setHex(state.allyBaseColor)
        .lerp(new THREE.Color(api.YELLOW), frac);
    }

    if (beat === 'row') {
      // Prototype S1: wide shot, slow push-in.
      setCamera(0, api.lerp(3.6, 3.2, k), api.lerp(18.5, 17.0, k), 0, 2.6, 0);
      setLabels(false, false, false);
      setFrames(false, false);
      setConfederateArms(function () { return 0; });
      resetSubject();
      setAllyColor(0);
    } else if (beat === 'point_wrong') {
      // Prototype S3: pull-back + pan; confederates raise right arms staggered.
      var kp = api.ss(0, 1.5, lt);
      setCamera(
        api.lerp(-0.5, 2.5, kp), api.lerp(3.2, 2.8, kp), api.lerp(17, 10.8, kp),
        api.lerp(0, 3.0, kp), api.lerp(2.6, 1.9, kp), api.lerp(0, 1.4, kp)
      );
      setLabels(true, true, false);
      setFrames(true, false);
      setConfederateArms(function (i) {
        return api.ss(0.3 + i * 0.45, 0.8 + i * 0.45, lt);
      });
      resetSubject();
      setAllyColor(0);
    } else if (beat === 'hesitate') {
      // Prototype S4 camera (cx -> 2.5, cz -> 10.8) cut the left-edge dolls
      // out of frame. Here the camera stays near-centre with only a gentle
      // push-in (cz 17 -> 16), so all 7 dolls stay in frame; the subject's
      // rocking motion and the big-number pill carry the scene.
      var kh = api.ss(0, 1.5, lt);
      setCamera(
        api.lerp(-0.5, 0.2, kh), api.lerp(3.2, 3.0, kh), api.lerp(17, 16, kh),
        api.lerp(0, 0.2, kh), api.lerp(2.6, 2.3, kh), api.lerp(0, 0.5, kh)
      );
      setLabels(true, true, false);
      setFrames(true, false);
      setConfederateArms(function () { return 1; });
      var subj = state.dolls[state.subjectIndex];
      subj.armR.rotation.x = 0;
      subj.armR.rotation.z = 0;
      subj.armL.rotation.x = 0;
      subj.armL.rotation.z = 0;
      subj.g.rotation.z = Math.sin(lt * 4) * 0.05;
      subj.g.position.x = state.dollX[state.subjectIndex] + Math.sin(lt * 2.2) * 0.08;
      setAllyColor(0);
    } else if (beat === 'ally') {
      // Prototype S5: ally stays up, others drop; ally turns yellow.
      var ka = api.ss(0, 1.5, lt);
      setCamera(
        api.lerp(2.5, 0.2, ka), api.lerp(2.8, 3.0, ka), api.lerp(10.8, 15.5, ka),
        api.lerp(3.0, 0.2, ka), api.lerp(1.9, 2.6, ka), api.lerp(1.4, 0, ka)
      );
      // FIX: sakura labels hidden here (the big-number pill covered them).
      setLabels(false, true, true);
      setFrames(false, true);
      setConfederateArms(function (i) {
        return (i === state.allyIndex) ? 1 : 0.25;
      });
      resetSubject();
      setAllyColor(api.ss(0, 1.2, lt));
    } else if (beat === 'wide') {
      // Prototype S6: closing wide shot.
      var kw = api.ss(0, 2.0, lt);
      setCamera(
        api.lerp(0.2, 0, kw), api.lerp(3.0, 3.6, kw), api.lerp(15.5, 17.5, kw),
        api.lerp(0.2, 0, kw), 2.6, 0
      );
      setLabels(false, true, true);
      setFrames(false, false);
      setConfederateArms(function () { return 0; });
      resetSubject();
      setAllyColor(1);
      if (params.question) {
        api.showQuestion(lt > dur - 3.2);
      } else {
        api.showQuestion(false);
      }
    } else {
      // Unknown beat: sane default camera, everything at rest.
      setCamera(0, 3.2, 17, 0, 2.6, 0);
      setLabels(false, false, false);
      setFrames(false, false);
      setConfederateArms(function () { return 0; });
      resetSubject();
      setAllyColor(0);
    }
  }
};
