// line_board.js — Asch conformity experiment: the line-comparison board
// Source prototype: /home/hatch/workspace/polygon-prototype/scene_asch.html
// Beat mapping (prototype scene S2 -> params.beat):
//   "compare" = S2  big dolly-in on the board, correct line B highlighted + pulsing
//   any other beat: render() touches nothing (another template owns the camera
//   and the highlight frames in those beats).
// buildBoard() is shared: people_row.js calls it from its setup() so the board
// is built exactly once per page (deduped via api.shared.board). This module is
// also usable standalone — setup() just returns buildBoard(api).
// Board texture (from prototype): cream bg, 基準線 + どれと同じ長さ？ header,
// standard line 200 units, A=150 (wrong), B=200 (correct), C=260.
// Fixes vs prototype: none (the board itself was faithful); frames start hidden
// and the calling template decides visibility per beat.
// Plain browser JavaScript: no imports/exports, no Date.now(), no Math.random().

window.PolygonTemplates = window.PolygonTemplates || {};

window.PolygonTemplates.line_board = {
  buildBoard: function (api) {
    if (api.shared.board) return api.shared.board;
    var THREE = api.THREE;

    // ---- board texture (canvas 1024x560, as in prototype) ----
    function makeBoardTexture() {
      var cv = document.createElement('canvas');
      cv.width = 1024;
      cv.height = 560;
      var g = cv.getContext('2d');
      g.fillStyle = '#f7f5ee';
      g.fillRect(0, 0, 1024, 560);
      g.fillStyle = '#101830';
      g.font = '900 46px "Noto Sans CJK JP", sans-serif';
      g.textAlign = 'center';
      g.textBaseline = 'middle';
      g.fillText('基準線', 230, 60);
      g.fillText('どれと同じ長さ？', 760, 60);
      g.strokeStyle = '#101830';
      g.lineCap = 'round';
      // standard line (200 units)
      g.lineWidth = 16;
      g.beginPath(); g.moveTo(80, 300); g.lineTo(380, 300); g.stroke();
      // A (150, wrong)
      g.lineWidth = 16;
      g.beginPath(); g.moveTo(560, 150); g.lineTo(710, 150); g.stroke();
      // B (200, correct)
      g.beginPath(); g.moveTo(560, 300); g.lineTo(760, 300); g.stroke();
      // C (260)
      g.beginPath(); g.moveTo(560, 450); g.lineTo(820, 450); g.stroke();
      g.font = '900 52px "Noto Sans CJK JP", sans-serif';
      g.fillText('A', 520, 150);
      g.fillText('B', 520, 300);
      g.fillText('C', 520, 450);
      var tex = new THREE.CanvasTexture(cv);
      tex.encoding = THREE.sRGBEncoding;
      return tex;
    }

    var board = new THREE.Mesh(
      new THREE.PlaneGeometry(9.5, 5.2),
      new THREE.MeshLambertMaterial({ map: makeBoardTexture() })
    );
    board.position.set(0, 4.6, -2.5);
    api.scene.add(board);

    // board frame bars
    var frameMat = new THREE.MeshLambertMaterial({ color: 0x0b1226 });
    [[0, 5.2 / 2 + 0.1, 9.7, 0.2], [0, -5.2 / 2 - 0.1, 9.7, 0.2]].forEach(function (p) {
      var f = new THREE.Mesh(new THREE.BoxGeometry(p[2], p[3], 0.1), frameMat);
      f.position.set(p[0], 4.6 + p[1], -2.5);
      api.scene.add(f);
    });
    [[-9.5 / 2 - 0.1, 0], [9.5 / 2 + 0.1, 0]].forEach(function (p) {
      var f = new THREE.Mesh(new THREE.BoxGeometry(0.2, 5.4, 0.1), frameMat);
      f.position.set(p[0], 4.6, -2.5);
      api.scene.add(f);
    });

    // highlight frames over lines
    // (board local -> world: x=(cx-512)/1024*9.5, y=4.6+(280-cy)/560*5.2)
    function makeFrameRect(w, h, color) {
      var grp = new THREE.Group();
      var m = new THREE.MeshBasicMaterial({ color: color });
      var t = new THREE.Mesh(new THREE.BoxGeometry(w, 0.09, 0.05), m);
      t.position.y = h / 2;
      grp.add(t);
      var b = new THREE.Mesh(new THREE.BoxGeometry(w, 0.09, 0.05), m);
      b.position.y = -h / 2;
      grp.add(b);
      var l = new THREE.Mesh(new THREE.BoxGeometry(0.09, h, 0.05), m);
      l.position.x = -w / 2;
      grp.add(l);
      var r = new THREE.Mesh(new THREE.BoxGeometry(0.09, h, 0.05), m);
      r.position.x = w / 2;
      grp.add(r);
      return grp;
    }
    // A line: canvas x 560..710 -> world x 0.45..1.84 ; canvas y 150 -> world y 5.81
    var frameA = makeFrameRect(1.85, 0.75, 0xff5a5a);
    frameA.position.set(1.14, 5.81, -2.32);
    frameA.visible = false;
    api.scene.add(frameA);
    // B line: canvas x 560..760 -> world x 0.45..2.30 ; canvas y 300 -> world y 4.41
    var frameB = makeFrameRect(2.3, 0.75, api.YELLOW);
    frameB.position.set(1.37, 4.41, -2.32);
    frameB.visible = false;
    api.scene.add(frameB);

    api.shared.board = { board: board, frameA: frameA, frameB: frameB };
    return api.shared.board;
  },

  setup: function (api) {
    return window.PolygonTemplates.line_board.buildBoard(api);
  },

  render: function (api, state, t, lt, dur) {
    var params = api.params || {};
    var beat = params.beat || 'compare';
    if (beat !== 'compare') {
      // Another template owns the camera (and the frames) in other beats;
      // do not touch either.
      return;
    }
    // Prototype S2: big dolly-in on the board, then a slow push.
    var k = api.ss(0, 3.0, lt);
    var cx = api.lerp(0, 1.9, k);
    var cy = api.lerp(3.2, 5.0, k);
    var cz = api.lerp(17.0, 5.2, k);
    var lx = api.lerp(0, 1.9, k);
    var ly = api.lerp(2.6, 5.0, k);
    var lz = api.lerp(0, -2.5, k);
    cz = api.lerp(cz, 4.8, api.ss(3.0, dur, lt));
    cy = api.lerp(cy, 4.8, api.ss(3.0, dur, lt));
    api.camera.position.set(cx, cy, cz);
    api.camera.lookAt(lx, ly, lz);

    // Focused line gets the highlight + pulse; the other frame stays hidden.
    var focusA = (params.focus === 'A');
    var focusFrame = focusA ? state.frameA : state.frameB;
    var otherFrame = focusA ? state.frameB : state.frameA;
    focusFrame.visible = true;
    otherFrame.visible = false;
    focusFrame.scale.setScalar(1 + 0.05 * Math.sin(lt * 5));
    otherFrame.scale.setScalar(1);
  }
};
