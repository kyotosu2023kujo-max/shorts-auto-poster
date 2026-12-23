// number_pill.js — Asch conformity experiment: DOM big-number pill (#bignum)
// Source prototype: /home/hatch/workspace/polygon-prototype/scene_asch.html
// Beat mapping (prototype scenes S4/S5 -> params.bignum):
//   hesitate beat: params.bignum = { texts: ["75%", "37%"], switch_at: 0.55 }
//                  (prototype S4: '75%' while lt < dur*0.55, then '37%')
//   ally beat:     params.bignum = { text: "5%", yellow: true }
//                  (prototype S5: '5%' on a yellow pill)
//   other beats:   params.bignum absent/null -> pill hidden.
// This module has no 3D content and never touches the camera; it only drives
// the DOM pill through the engine-provided api.setBignum(textOrNull, yellow).
// Fixes vs prototype: none (the pill logic is a direct port of the prototype's
// per-scene bignum code, generalized to the three param shapes above).
// Plain browser JavaScript: no imports/exports, no Date.now(), no Math.random().

window.PolygonTemplates = window.PolygonTemplates || {};

window.PolygonTemplates.number_pill = {
  setup: function (api) {
    return {};
  },

  render: function (api, state, t, lt, dur) {
    var params = api.params || {};
    var bignum = params.bignum;
    if (bignum === undefined || bignum === null) {
      api.setBignum(null);
      return;
    }
    if (typeof bignum === 'string') {
      api.setBignum(bignum, false);
      return;
    }
    if (Array.isArray(bignum.texts) && bignum.texts.length > 0) {
      var switchAt = (bignum.switch_at !== undefined) ? bignum.switch_at : 0.55;
      var frac = lt / (dur > 0 ? dur : 1);
      var text = (frac < switchAt)
        ? bignum.texts[0]
        : (bignum.texts[1] !== undefined ? bignum.texts[1] : bignum.texts[0]);
      api.setBignum(text, !!bignum.yellow);
      return;
    }
    if (typeof bignum.text === 'string') {
      api.setBignum(bignum.text, !!bignum.yellow);
      return;
    }
    api.setBignum(null);
  }
};
