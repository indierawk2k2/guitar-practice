/* GuitarPractice play-along player. Plain JavaScript, no dependencies.
 *
 * The page carries the song as JSON (<script id="play-data">, written by engine/pages.py from engine/play.py):
 * every bar of the running order with its meter, chords, metronome clicks and strum row. This script runs that
 * chart against a clock: a Web Audio metronome (metronome mode) or the player's own recording, loaded from a
 * file on this device (nothing is uploaded). A timing map (bar -> seconds in the recording) lines the two up.
 *
 * Timeline: T[i] = the time (seconds of song / recording time) at which bar i starts, for i = 0..N (T[N] = end).
 * Metronome mode builds T from the tempo; recording mode from the timing map. Speed scales the clock (metronome)
 * or the playback rate with pitch preserved (recording), so T never changes with speed.
 */
(function () {
  'use strict';
  var dataEl = document.getElementById('play-data');
  if (!dataEl) return;
  var D = JSON.parse(dataEl.textContent);
  var $ = function (id) { return document.getElementById(id); };
  var NB = D.bars.length;
  var KEY = 'gp-play:' + D.id + ':';

  // ------------------------------------------------------------------ storage (per device, always optional)
  function lsGet(k, dflt) {
    try { var v = window.localStorage.getItem(KEY + k); return v === null ? dflt : JSON.parse(v); } catch (e) { return dflt; }
  }
  function lsSet(k, v) {
    try { if (v === null) window.localStorage.removeItem(KEY + k); else window.localStorage.setItem(KEY + k, JSON.stringify(v)); } catch (e) { /* private mode */ }
  }
  function idbOpen() {
    return new Promise(function (res, rej) {
      try {
        var r = window.indexedDB.open('gp-play', 1);
        r.onupgradeneeded = function () { r.result.createObjectStore('recordings'); };
        r.onsuccess = function () { res(r.result); };
        r.onerror = function () { rej(r.error); };
      } catch (e) { rej(e); }
    });
  }
  function idb(mode, fn) {
    return idbOpen().then(function (db) {
      return new Promise(function (res, rej) {
        try {
          var tx = db.transaction('recordings', mode);
          var req = fn(tx.objectStore('recordings'));
          tx.oncomplete = function () { res(req && req.result); };
          tx.onerror = function () { rej(tx.error); };
          tx.onabort = function () { rej(tx.error); };
        } catch (e) { rej(e); }
      });
    });
  }

  // ------------------------------------------------------------------ the chart in numbers
  var Q = new Float64Array(NB + 1);  // quarters from the top to the start of bar i
  for (var i = 0; i < NB; i++) Q[i + 1] = Q[i] + D.meters[D.bars[i].m].q;
  var lineOf = new Int32Array(NB);
  D.lines.forEach(function (ln, k) { for (var b = ln[0]; b < ln[1]; b++) lineOf[b] = k; });
  var occOf = new Int32Array(NB);
  D.occs.forEach(function (o, k) { for (var b = o.first; b < o.first + o.n; b++) occOf[b] = k; });

  function spqAt(bpm) { return 60 / (bpm * D.qpb); }  // seconds per quarter note

  /* A timing map: {anchors: [[bar (1-based; N+1 = the end), seconds], ...], tempo: bpm or null}. Between two
   * anchors the bars share the time in proportion to their length; outside them the map's tempo (else the
   * nearest pair's tempo, else the song's) carries on. */
  function computeT(map) {
    var T = new Float64Array(NB + 1);
    var A = (map.anchors || []).map(function (a) { return [Math.min(Math.max(a[0] - 1, 0), NB), a[1]]; });
    var dflt = spqAt(map.tempo || D.tempo);
    if (!A.length) { for (var i = 0; i <= NB; i++) T[i] = Q[i] * dflt; return T; }
    function seg(k) { return (A[k + 1][1] - A[k][1]) / Math.max(Q[A[k + 1][0]] - Q[A[k][0]], 1e-9); }
    function out(k) { return map.tempo ? dflt : (A.length > 1 ? seg(k) : dflt); }
    var k = -1;
    for (var j = 0; j <= NB; j++) {
      while (k + 1 < A.length && A[k + 1][0] <= j) k++;
      if (k === -1) T[j] = A[0][1] - (Q[A[0][0]] - Q[j]) * out(0);
      else if (k === A.length - 1) T[j] = A[k][1] + (Q[j] - Q[A[k][0]]) * out(Math.max(A.length - 2, 0));
      else T[j] = A[k][1] + (Q[j] - Q[A[k][0]]) * seg(k);
    }
    return T;
  }

  // ------------------------------------------------------------------ state
  var S = {
    mode: 'metro',          // 'metro' | 'audio'
    playing: false,
    speed: clampSpeed(lsGet('speed', 100)) / 100,
    click: lsGet('click', true),
    countIn: lsGet('countin', false),
    loop: null,             // {a, b}: first and last bar (0-based, inclusive)
    counting: null,         // {bar, start (perf ms), dur (ms)}
    anchorPerf: 0, anchorSong: 0,   // metronome clock
    T: computeT({anchors: [[1, 0]], tempo: D.tempo}),
    map: null, mapSource: 'none',   // the recording's map and where it came from: data | device | estimate
    rec: null,              // {name, source: 'device' | 'local' | 'file', url}
    tap: null,              // tap-along: {mode: 'bars' | 'sections', targets: [bar], k, taps: [[bar1, t]]}
    lastBar: -2, lastLine: -2, lastEv: '', lastStep: -1
  };
  var audio = new Audio();
  audio.preload = 'auto';
  setPitch();
  var ctx = null, master = null, pending = [], schedUpTo = 0, wakeLock = null;

  function clampSpeed(p) { p = Math.round(+p || 100); return Math.min(100, Math.max(50, p)); }
  function setPitch() {
    try { audio.preservesPitch = true; audio.mozPreservesPitch = true; audio.webkitPreservesPitch = true; } catch (e) { /* old browser */ }
  }
  function now() { return performance.now(); }

  // ------------------------------------------------------------------ Web Audio click
  function ensureCtx() {
    if (!ctx) {
      var AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      try { ctx = new AC(); master = ctx.createGain(); master.gain.value = 0.7; master.connect(ctx.destination); } catch (e) { ctx = null; }
    }
    if (ctx && ctx.state === 'suspended') { try { ctx.resume(); } catch (e) { /* needs a gesture */ } }
    return ctx;
  }
  function perfToCtx(p) {
    if (ctx.getOutputTimestamp) {
      var o = ctx.getOutputTimestamp();
      if (o && o.performanceTime) return o.contextTime + (p - o.performanceTime) / 1000;
    }
    return ctx.currentTime + (p - now()) / 1000;
  }
  function clickAt(perfMs, accent) {
    if (!ctx) return;
    var t = Math.max(perfToCtx(perfMs), ctx.currentTime);
    var osc = ctx.createOscillator(), g = ctx.createGain();
    osc.type = 'sine';
    osc.frequency.value = accent ? 1760 : 1175;
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(accent ? 0.9 : 0.45, t + 0.002);
    g.gain.exponentialRampToValueAtTime(0.0001, t + 0.05);
    osc.connect(g); g.connect(master);
    osc.start(t); osc.stop(t + 0.07);
    pending.push({g: g, t: t});
    if (pending.length > 64) pending = pending.filter(function (p) { return p.t > ctx.currentTime - 0.2; });
  }
  function cancelClicks() {
    if (!ctx) { pending = []; return; }
    pending.forEach(function (p) { if (p.t > ctx.currentTime) { try { p.g.disconnect(); } catch (e) { /* gone */ } } });
    pending = [];
  }
  function barClicks(b) { return D.meters[D.bars[b].m].clicks; }

  // ------------------------------------------------------------------ the clock
  function songTime() {
    if (S.counting) return S.T[S.counting.bar];
    if (S.mode === 'audio') return audio.currentTime || 0;
    return S.playing ? S.anchorSong + (now() - S.anchorPerf) / 1000 * S.speed : S.anchorSong;
  }
  function songToPerf(ts) { return S.anchorPerf + (ts - S.anchorSong) / S.speed * 1000; }
  function locate(t) {  // -> bar index (-1 before bar 1, NB after the end) and fraction through it
    var T = S.T;
    if (t < T[0]) return {bar: -1, f: 0};
    if (t >= T[NB]) return {bar: NB, f: 0};
    var lo = 0, hi = NB - 1;
    while (lo < hi) { var mid = (lo + hi + 1) >> 1; if (T[mid] <= t) lo = mid; else hi = mid - 1; }
    return {bar: lo, f: (t - T[lo]) / Math.max(T[lo + 1] - T[lo], 1e-9)};
  }

  function scheduleClicks() {
    if (S.mode !== 'metro' || !S.playing || S.counting || !S.click || !ctx) return;
    var t = songTime(), horizon = t + 0.12 * S.speed;
    var end = S.loop ? S.T[S.loop.b + 1] : S.T[NB];
    var from = schedUpTo;
    var upto = Math.min(horizon, end - 1e-6);
    var b = Math.max(locate(Math.max(from, S.T[0])).bar, 0);
    for (; b < NB && S.T[b] <= upto; b++) {
      var dur = S.T[b + 1] - S.T[b], q = D.meters[D.bars[b].m].q;
      barClicks(b).forEach(function (c) {
        var ts = S.T[b] + c[0] * dur / q;
        if (ts > from && ts <= upto) clickAt(songToPerf(ts), c[1]);
      });
    }
    if (S.loop && !S.countIn && horizon >= end) {  // the loop's first downbeat lands exactly on the wrap
      if (from < end) clickAt(songToPerf(end), 1);
    }
    schedUpTo = Math.max(schedUpTo, horizon >= end && S.loop ? end : upto);
  }

  // ------------------------------------------------------------------ transport
  function startRunning(at) {
    S.counting = null;
    S.playing = true;
    if (S.mode === 'audio') {
      if (at !== undefined) audio.currentTime = Math.max(0, at);
      audio.playbackRate = S.speed; setPitch();
      var p = audio.play();
      if (p && p.catch) p.catch(function (e) { S.playing = false; status('Press play again to start the recording (' + e.name + ').'); refreshButtons(); });
    } else {
      S.anchorSong = at !== undefined ? at : S.anchorSong;
      S.anchorPerf = now();
      schedUpTo = S.anchorSong - 1e-6;
    }
    keepAwake(true);
    refreshButtons();
  }
  function play() {
    ensureCtx();
    var t = songTime(), L = locate(t);
    var startBar = L.bar;
    if (L.bar >= NB) { startBar = S.loop ? S.loop.a : 0; t = S.T[startBar]; }
    if (S.loop && (L.bar < S.loop.a || L.bar > S.loop.b)) { startBar = S.loop.a; t = S.T[startBar]; }
    if (S.countIn) {
      if (startBar < 0) startBar = 0;
      if (L.f > 0.02 || L.bar !== startBar) t = S.T[startBar];
      startCountIn(startBar);
    } else {
      startRunning(t);
    }
  }
  function pause() {
    if (S.mode === 'audio') audio.pause();
    else S.anchorSong = songTime();
    if (S.counting) { S.anchorSong = S.T[S.counting.bar]; if (S.mode === 'audio') audio.currentTime = Math.max(0, S.T[S.counting.bar]); }
    S.counting = null;
    S.playing = false;
    cancelClicks();
    keepAwake(false);
    refreshButtons();
  }
  function toggle() { if (S.playing || S.counting) pause(); else play(); }
  function startCountIn(bar) {
    bar = Math.max(0, Math.min(bar, NB - 1));
    if (S.mode === 'audio') { audio.pause(); audio.currentTime = Math.max(0, S.T[bar]); }
    S.anchorSong = S.T[bar];
    cancelClicks();
    var dur = (S.T[bar + 1] - S.T[bar]) / S.speed * 1000, start = now() + 60;
    S.counting = {bar: bar, start: start, dur: dur};
    S.playing = true;
    ensureCtx();
    var q = D.meters[D.bars[bar].m].q;
    barClicks(bar).forEach(function (c) { clickAt(start + c[0] / q * dur, c[1]); });
    keepAwake(true);
    refreshButtons();
  }
  function seek(t, keepCount) {
    if (S.counting && !keepCount) { S.counting = null; }
    cancelClicks();
    if (S.mode === 'audio') {
      audio.currentTime = Math.max(0, t);
    } else {
      S.anchorSong = t; S.anchorPerf = now(); schedUpTo = t - 1e-6;
    }
    S.lastBar = -2;
    draw();
  }
  function seekBar(b) {
    b = Math.max(0, Math.min(b, NB - 1));
    if (S.loop && (b < S.loop.a || b > S.loop.b)) setLoop(null);
    var wasCounting = !!S.counting;
    seek(S.T[b]);
    if (wasCounting) startRunning(S.T[b]);
  }
  function curBar() { var L = locate(songTime()); return Math.max(0, Math.min(L.bar, NB - 1)); }
  function stepBar(d) { seekBar(curBar() + d); }
  function stepSection(d) {
    var b = curBar(), o = occOf[b];
    if (d < 0 && b > D.occs[o].first && locate(songTime()).f + (b - D.occs[o].first) > 0.5) seekBar(D.occs[o].first);
    else seekBar(D.occs[Math.max(0, Math.min(D.occs.length - 1, o + d))].first);
  }
  function setSpeed(p) {
    var t = songTime();
    S.speed = clampSpeed(p) / 100;
    lsSet('speed', Math.round(S.speed * 100));
    if (S.mode === 'audio') { audio.playbackRate = S.speed; setPitch(); }
    else if (S.playing && !S.counting) { S.anchorSong = t; S.anchorPerf = now(); cancelClicks(); schedUpTo = t; }
    $('pl-speed').value = Math.round(S.speed * 100);
    showSpeed();
  }

  // ------------------------------------------------------------------ loop
  function setLoop(l) {
    S.loop = l ? {a: Math.max(0, Math.min(l.a, l.b)), b: Math.min(NB - 1, Math.max(l.a, l.b))} : null;
    if (S.loop) {
      var b = locate(songTime()).bar;
      if (b < S.loop.a || b > S.loop.b) {
        if (S.playing && !S.counting) seek(S.T[S.loop.a]); else if (!S.playing) seek(S.T[S.loop.a]);
      }
    }
    cancelClicks(); schedUpTo = songTime();
    refreshLoop();
  }
  function loopOcc(k) {
    var o = D.occs[k];
    var on = S.loop && S.loop.a === o.first && S.loop.b === o.first + o.n - 1;
    setLoop(on ? null : {a: o.first, b: o.first + o.n - 1});
  }
  function toggleLoop() { if (S.loop) setLoop(null); else loopOcc(occOf[curBar()]); }
  function checkCountIn() {  // the count-in bar is over: start the bar it counted in
    var c = S.counting;
    if (c && now() >= c.start + c.dur) {
      S.counting = null; startRunning(S.T[c.bar]);
      if (S.mode === 'metro') S.anchorPerf = c.start + c.dur;  // on the beat, not when the timer noticed
    }
  }
  function checkLoop() {
    checkCountIn();
    if (!S.loop || !S.playing || S.counting) return;
    var t = songTime(), end = S.T[S.loop.b + 1];
    if (t >= end - 0.004) {
      if (S.countIn) { startCountIn(S.loop.a); return; }
      if (S.mode === 'audio') { audio.currentTime = Math.max(0, S.T[S.loop.a]); }
      else {  // carry the overshoot so the clock stays continuous with the click already scheduled on the wrap
        var over = Math.max(t - end, 0), sched = schedUpTo - end;
        S.anchorSong = S.T[S.loop.a] + over; S.anchorPerf = now();
        schedUpTo = S.T[S.loop.a] + Math.max(sched, 1e-6);
      }
    }
  }
  function checkEnd() {
    if (S.mode !== 'metro' || !S.playing || S.counting || S.loop) return;
    if (songTime() >= S.T[NB]) { pause(); S.anchorSong = S.T[NB]; status('End of the song. Press play to start again.'); }
  }

  // ------------------------------------------------------------------ wake lock
  function keepAwake(on) {
    if (!('wakeLock' in navigator)) return;
    if (on && !wakeLock) {
      navigator.wakeLock.request('screen').then(function (w) { wakeLock = w; w.addEventListener('release', function () { wakeLock = null; }); })
        .catch(function () { /* not allowed now */ });
    } else if (!on && wakeLock) { try { wakeLock.release(); } catch (e) { /* gone */ } wakeLock = null; }
  }
  document.addEventListener('visibilitychange', function () { if (document.visibilityState === 'visible' && S.playing) keepAwake(true); });

  // ------------------------------------------------------------------ drawing
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]; }); }
  function nm(sym) { return sym ? (D.names[sym] || sym) : 'N.C.'; }
  function fmt(t) {
    if (!isFinite(t)) return '–:––';
    var neg = t < 0; t = Math.abs(t);
    var m = Math.floor(t / 60), s = Math.floor(t % 60);
    return (neg ? '−' : '') + m + ':' + (s < 10 ? '0' : '') + s;
  }
  function barHtml(b, cur) {
    var bar = D.bars[b], ev = bar.c, mt = D.meters[bar.m];
    var parts = ev.map(function (e, k) {
      var len = (k + 1 < ev.length ? ev[k + 1][0] : 1) - e[0];
      var name = nm(e[1]), w = name.length / Math.max(len * ev.length, 1);  // long names in narrow slots get smaller type
      return '<span class="ch' + (e[2] ? ' carry' : '') + (e[1] ? '' : ' nc') + (w > 4.2 ? ' xl' : w > 3.2 ? ' l' : '') + '" data-k="' + k +
        '" style="flex-grow:' + Math.max(len, 0.01).toFixed(3) + '">' + esc(name).replace(/\//g, '<wbr>/') + '</span>';
    }).join('');
    var sig = mt.sig !== D.time ? '<span class="sig">' + esc(mt.sig) + '</span>' : '';
    return '<button type="button" class="bar' + (cur ? ' now' : '') + '" data-bar="' + b + '" aria-label="Bar ' + (b + 1) +
      '"><span class="bn">' + (b + 1) + '</span>' + sig + '<span class="chs">' + parts + '</span></button>';
  }
  function lineHtml(k, curBarIx) {
    if (k < 0 || k >= D.lines.length) return '<div class="bars empty"><span class="muted">End</span></div>';
    var ln = D.lines[k], h = '';
    for (var b = ln[0]; b < ln[1]; b++) h += barHtml(b, b === curBarIx);
    var o = D.occs[occOf[ln[0]]];
    return (ln[0] === o.first ? '<span class="lbl">Next: ' + esc(o.label) + passTxt(o, ln[0]) + '</span>' : '') +
      '<div class="bars" style="--n:' + (ln[1] - ln[0]) + '">' + h + '</div>';
  }
  function passTxt(o, b) {
    if (o.passes < 2) return '';
    return ' · pass ' + (Math.floor((b - o.first) / o.per) + 1) + ' of ' + o.passes;
  }
  function eventAt(b, f) {
    var ev = D.bars[b].c, k = 0;
    for (var j = 0; j < ev.length; j++) if (ev[j][0] <= f + 1e-9) k = j;
    return k;
  }
  function nextChord(b, k) {
    var cur = D.bars[b].c[k][1];
    for (var x = b, j = k + 1; x < NB && x < b + 64; x++, j = 0) {
      var ev = D.bars[x].c;
      for (; j < ev.length; j++) if (!ev[j][2] && ev[j][1] !== cur) return {sym: ev[j][1], bar: x};
    }
    return null;
  }
  function diagram(id, sym, label) {
    var f = $(id);
    if (sym === undefined) { f.innerHTML = '<figcaption><span class="dl">' + label + '</span><span class="dn">–</span></figcaption>'; return; }
    var svg = sym && D.diagrams[sym] ? D.diagrams[sym] : '<div class="nodg">' + (sym ? '' : 'no chord') + '</div>';
    f.innerHTML = '<figcaption><span class="dl">' + label + '</span><span class="dn">' + esc(nm(sym)) + '</span></figcaption>' + svg;
  }
  function strumHtml(b) {
    var k = D.bars[b].s;
    if (k === null || k === undefined) return '<p class="strum-note muted">No strum pattern for this song.</p>';
    var st = D.strums[k];
    if (st.style !== 'strum') {
      return '<p class="strum-h"><strong>' + esc(st.style[0].toUpperCase() + st.style.slice(1)) + '</strong> — no strum pattern</p>' +
        '<p class="strum-note">' + esc(st.note) + '</p>';
    }
    var cells = '';
    for (var j = 0; j < st.steps.length; j++) {
      var c = st.steps[j], cnt = st.counts ? st.counts[j] : '';
      cells += '<span class="st' + (c === '-' ? ' rest' : '') + (cnt && /\d/.test(cnt) ? ' beat' : '') + '" data-j="' + j + '"><b>' +
        (c === '-' ? '–' : c) + '</b><i>' + esc(cnt || '') + '</i></span>';
    }
    return '<p class="strum-h"><strong>Suggested strum</strong>' + (st.auto ? ' <span class="muted">(this bar: one down-stroke per beat)</span>' : '') +
      (st.note ? ' <span class="muted">· ' + esc(st.note) + '</span>' : '') + '</p><div class="strokes" style="--n:' + st.steps.length + '">' + cells + '</div>';
  }

  function draw() {
    checkLoop();  // wrap before drawing, so the bar after a loop never flashes up
    var t = songTime(), L = locate(t), b = L.bar;
    var shown = Math.max(0, Math.min(b, NB - 1));
    var line = lineOf[shown];
    if (b !== S.lastBar) {
      if (line !== S.lastLine || true) {
        $('pl-line0').innerHTML = lineHtml(line, shown);
        $('pl-line1').innerHTML = lineHtml(line + 1, -1);
        S.lastLine = line;
      }
      var o = D.occs[occOf[shown]];
      $('pl-sec').textContent = b < 0 ? 'Before bar 1' : b >= NB ? 'End' : o.label;
      $('pl-pass').textContent = b < 0 || b >= NB ? '' : (o.passes > 1 ? 'pass ' + (Math.floor((b - o.first) / o.per) + 1) + '/' + o.passes + ' · ' : '') +
        'bar ' + ((b - o.first) % o.per + 1) + ' of ' + o.per;
      $('pl-strum').innerHTML = strumHtml(shown);
      document.querySelectorAll('#pl-occs li.now').forEach(function (li) { li.classList.remove('now'); });
      var li = document.querySelector('#pl-occs li[data-o="' + occOf[shown] + '"]');
      if (li) li.classList.add('now');
      document.querySelectorAll('#pl-occs .bar.now').forEach(function (x) { x.classList.remove('now'); });
      var chip = document.querySelector('#pl-occs .bar[data-bar="' + (o.first + (shown - o.first) % o.per) + '"]');
      if (chip && b >= 0 && b < NB) chip.classList.add('now');
      S.lastBar = b; S.lastEv = ''; S.lastStep = -1;
    }
    // chord highlight and diagrams
    var counting = !!S.counting;
    var k = b >= 0 && b < NB && !counting ? eventAt(b, L.f) : -1;
    var evKey = shown + ':' + k + ':' + counting;
    if (evKey !== S.lastEv) {
      document.querySelectorAll('#pl-line0 .ch.on').forEach(function (x) { x.classList.remove('on'); });
      if (k >= 0) {
        var span = document.querySelector('#pl-line0 .bar[data-bar="' + b + '"] .ch[data-k="' + k + '"]');
        if (span) span.classList.add('on');
        var sym = D.bars[b].c[k][1];
        diagram('pl-dnow', sym, 'Now');
        var nx = nextChord(b, k);
        diagram('pl-dnext', nx ? nx.sym : undefined, 'Next');
      } else {
        var first = D.bars[shown].c[0][1];
        diagram('pl-dnow', counting || b < 0 ? first : undefined, counting || b < 0 ? 'First' : 'Now');
        var n2 = nextChord(shown, 0);
        diagram('pl-dnext', counting || b < 0 ? (n2 ? n2.sym : undefined) : undefined, 'Next');
      }
      S.lastEv = evKey;
    }
    // strum step
    var st = D.bars[shown].s, step = -1;
    if (st !== null && st !== undefined && D.strums[st].steps && b >= 0 && b < NB && !counting) step = Math.floor(L.f * D.strums[st].steps.length);
    if (step !== S.lastStep) {
      var prev = document.querySelector('#pl-strum .st.on');
      if (prev) prev.classList.remove('on');
      var cell = step >= 0 ? document.querySelector('#pl-strum .st[data-j="' + step + '"]') : null;
      if (cell) cell.classList.add('on');
      S.lastStep = step;
    }
    // position and count-in
    var cnt = '';
    if (counting) {
      var c = S.counting, el = (now() - c.start) / c.dur;
      var clicks = barClicks(c.bar), q = D.meters[D.bars[c.bar].m].q, beat = 0;
      for (var j = 0; j < clicks.length; j++) if (clicks[j][0] / q <= el) beat = j + 1;
      cnt = 'Count-in ' + (beat > 0 ? beat : '·');
    }
    $('pl-count').textContent = cnt;
    $('pl-count').hidden = !cnt;
    var pos = b < 0 ? 'Before bar 1' : b >= NB ? 'End' : 'Bar ' + (b + 1) + ' of ' + NB;
    $('pl-pos').textContent = pos;
    $('pl-time').textContent = fmt(t) + ' / ' + fmt(S.mode === 'audio' && isFinite(audio.duration) ? audio.duration : S.T[NB]);
  }

  // ------------------------------------------------------------------ sections list
  function buildSections() {
    var h = '';
    D.occs.forEach(function (o, k) {
      var bars = '';
      for (var b = o.first; b < o.first + o.per; b++) bars += barHtml(b, false);
      h += '<li data-o="' + k + '"><div class="occ-h"><button type="button" class="occ-jump" data-o="' + k + '"><strong>' + esc(o.label) +
        '</strong> <span class="muted">bars ' + (o.first + 1) + '–' + (o.first + o.n) + (o.passes > 1 ? ' · ' + o.per + ' bars ×' + o.passes : '') +
        '</span></button><button type="button" class="occ-loop" data-o="' + k + '" aria-pressed="false" title="Loop ' + esc(o.label) + '">' +
        ICON.loop + '<span>Loop</span></button></div><div class="occ-bars">' + bars + '</div></li>';
    });
    $('pl-occs').innerHTML = h;
    var opts = D.occs.map(function (o, k) { return '<option value="' + k + '">' + esc(o.label) + ' (' + (o.first + 1) + '–' + (o.first + o.n) + ')</option>'; }).join('');
    $('pl-from').innerHTML = opts; $('pl-to').innerHTML = opts;
    $('pl-bara').max = NB; $('pl-barb').max = NB; $('pl-barb').value = Math.min(4, NB);
  }
  function refreshLoop() {
    document.querySelectorAll('.occ-loop').forEach(function (btn) {
      var o = D.occs[+btn.dataset.o];
      btn.setAttribute('aria-pressed', S.loop && S.loop.a === o.first && S.loop.b === o.first + o.n - 1 ? 'true' : 'false');
    });
    $('pl-loop').setAttribute('aria-pressed', S.loop ? 'true' : 'false');
    var txt = 'Not looping.';
    if (S.loop) {
      var oa = D.occs[occOf[S.loop.a]], ob = D.occs[occOf[S.loop.b]];
      var name = oa === ob && S.loop.a === oa.first && S.loop.b === oa.first + oa.n - 1 ? oa.label
        : (S.loop.a === oa.first && S.loop.b === ob.first + ob.n - 1 ? oa.label + ' to ' + ob.label : 'bars ' + (S.loop.a + 1) + '–' + (S.loop.b + 1));
      txt = 'Looping ' + name + ' (bars ' + (S.loop.a + 1) + '–' + (S.loop.b + 1) + ').';
    }
    $('pl-loopstate').textContent = txt;
    $('pl-loopname').textContent = S.loop ? txt.replace(/^Looping /, '').replace(/\.$/, '') : '';
  }

  // ------------------------------------------------------------------ speed, mode, buttons
  function localBpm() {
    var b = curBar();
    var spq = (S.T[b + 1] - S.T[b]) / D.meters[D.bars[b].m].q;
    return 60 / (spq * D.qpb);
  }
  function showSpeed() {
    var p = Math.round(S.speed * 100), bpm = (S.mode === 'audio' ? localBpm() : D.tempo) * S.speed;
    $('pl-speedout').textContent = p + '% · ♩ ' + Math.round(bpm);
  }
  function refreshButtons() {
    var on = S.playing || !!S.counting;
    var b = $('pl-play');
    b.innerHTML = on ? ICON.pause : ICON.play;
    b.setAttribute('aria-label', on ? 'Pause' : 'Play');
    $('pl-click').setAttribute('aria-pressed', S.click ? 'true' : 'false');
    $('pl-click').hidden = S.mode !== 'metro';
    $('pl-countin').checked = S.countIn;
  }
  function status(msg) { $('pl-status').textContent = msg || ''; }

  function setMode(mode) {
    if (mode === S.mode) return;
    var b = curBar();
    pause();
    S.mode = mode;
    if (mode === 'audio') { loadMap(); }
    else { S.T = computeT({anchors: [[1, 0]], tempo: D.tempo}); }
    S.anchorSong = S.T[b];
    if (mode === 'audio') { try { audio.currentTime = Math.max(0, S.T[b]); } catch (e) { /* not loaded yet */ } }
    document.querySelectorAll('[data-mode]').forEach(function (x) { x.setAttribute('aria-pressed', x.dataset.mode === mode ? 'true' : 'false'); });
    $('pl-stage').dataset.mode = mode;
    S.lastBar = -2;
    refreshButtons(); showSpeed(); refreshSync(); draw();
  }

  // ------------------------------------------------------------------ recordings
  function useRecording(src, name, source) {
    if (S.rec && S.rec.url && S.rec.source !== 'local') { try { URL.revokeObjectURL(S.rec.url); } catch (e) { /* fine */ } }
    var url = typeof src === 'string' ? src : URL.createObjectURL(src);
    S.rec = {name: name, source: source, url: url};
    audio.src = url;
    audio.load();
    $('pl-modes').hidden = false;
    $('pl-forget').hidden = source !== 'device';
    $('pl-recname').textContent = name;
    $('pl-recsrc').textContent = SOURCE_LABEL[source] || source;
    if (source === 'file' || !S.modeChosen) { S.mode = 'metro'; setMode('audio'); }  // a found recording doesn't override a choice made meanwhile
    else refreshSync();
  }
  function chooseFile(file) {
    if (!file) return;
    if (file.type && !/^audio\/|^video\//.test(file.type)) { status('That file is not audio.'); return; }
    useRecording(file, file.name, 'file');
    try { if (navigator.storage && navigator.storage.persist) navigator.storage.persist(); } catch (e) { /* optional */ }
    idb('readwrite', function (st) { return st.put({blob: file, name: file.name, type: file.type, size: file.size}, D.id); })
      .then(function () { S.rec.source = 'device'; $('pl-forget').hidden = false; $('pl-recsrc').textContent = SOURCE_LABEL.device; })
      .catch(function () { status('Loaded for this visit (this browser would not remember it).'); });
  }
  function forget() {
    idb('readwrite', function (st) { return st.delete(D.id); }).catch(function () { /* nothing stored */ });
    if (S.rec && S.rec.url) { try { URL.revokeObjectURL(S.rec.url); } catch (e) { /* fine */ } }
    audio.removeAttribute('src'); audio.load();
    S.rec = null;
    $('pl-modes').hidden = true; $('pl-forget').hidden = true;
    $('pl-recname').textContent = 'No recording loaded';
    $('pl-recsrc').textContent = 'metronome mode';
    setMode('metro');
  }
  /* Where a recording can come from, tried in order when the page opens. Each source's find() resolves to
   * {src: Blob or URL, name} or null. A file picked on this page is the third kind ('file', then 'device' once
   * stored). Everything is on this device: there is deliberately no remote source. */
  var SOURCES = [
    {id: 'device', find: function () {  // stored by this page's picker or by "Add my recordings"
      return idb('readonly', function (st) { return st.get(D.id); })
        .then(function (r) { return r && r.blob ? {src: r.blob, name: r.name || 'recording'} : null; });
    }},
    {id: 'local', find: function () {  // `python3 build.py serve` on the Mac serves local/audio/ at /local-audio/
      if (!/^(localhost|127\.0\.0\.1|\[::1\])$/.test(location.hostname) || location.protocol.indexOf('http') !== 0 || !window.fetch) {
        return Promise.resolve(null);
      }
      return fetch('../local-audio/manifest.json', {cache: 'no-store'}).then(function (r) { return r.ok ? r.json() : null; })
        .then(function (m) { var f = m && m.songs && m.songs[D.id]; return f ? {src: '../local-audio/' + encodeURIComponent(f), name: f} : null; });
    }}
  ];
  var SOURCE_LABEL = {device: 'remembered on this device', local: 'from local/audio (build.py serve)', file: 'this visit only'};
  function restoreRecording() {
    var i = 0;
    (function next() {
      if (i >= SOURCES.length || S.rec) return;
      var s = SOURCES[i++];
      var p;
      try { p = s.find(); } catch (e) { p = Promise.resolve(null); }
      p.then(function (r) { if (r && !S.rec) useRecording(r.src, r.name, s.id); else next(); }, next);
    })();
  }
  audio.addEventListener('ended', function () { if (S.mode === 'audio') { S.playing = false; keepAwake(false); refreshButtons(); } });
  audio.addEventListener('pause', function () { if (S.mode === 'audio' && !S.counting && S.playing && !audio.ended) { S.playing = false; refreshButtons(); } });
  audio.addEventListener('loadedmetadata', function () { refreshSync(); draw(); });
  audio.addEventListener('error', function () { if (S.rec) status('This browser cannot play that file. Try an MP3, M4A/AAC or WAV.'); });

  // ------------------------------------------------------------------ timing maps and the sync panel
  function loadMap() {
    var dev = lsGet('timing', null);
    if (dev && dev.anchors && dev.anchors.length) { S.map = dev; S.mapSource = 'device'; }
    else if (D.timing) { S.map = {anchors: D.timing.anchors.slice(), tempo: D.timing.tempo || null}; S.mapSource = 'data'; }
    else { S.map = {anchors: [[1, 0]], tempo: null}; S.mapSource = 'estimate'; }
    S.T = computeT(S.map);
  }
  function applyMap(save) {
    S.T = computeT(S.map);
    if (save) { lsSet('timing', S.map); S.mapSource = 'device'; }
    S.lastBar = -2;
    refreshSync(); showSpeed(); draw();
  }
  function shiftMap(d) {
    S.map.anchors = S.map.anchors.map(function (a) { return [a[0], Math.max(0, Math.round((a[1] + d) * 1000) / 1000)]; });
    applyMap(true);
  }
  function mapTempo() { return S.map.tempo || D.tempo; }
  function exportJson() {
    var m = {recording: S.rec && isFinite(audio.duration) ? 'Recording ' + fmt(audio.duration) + ' long' : 'Recording',
      anchors: S.map.anchors.map(function (a) { return [a[0], Math.round(a[1] * 100) / 100]; })};
    if (S.map.tempo) m.tempo = Math.round(S.map.tempo * 10) / 10;
    return JSON.stringify(m);
  }
  function refreshSync() {
    var audioMode = S.mode === 'audio';
    $('pl-sync-off').hidden = audioMode;
    $('pl-sync-on').hidden = !audioMode;
    if (!audioMode || !S.map) return;
    var src = {device: 'your timing, saved on this device', data: 'the timing map in the song data',
      estimate: 'not synced yet: bar 1 at 0:00 and the song tempo. Set where bar 1 starts, or tap along'}[S.mapSource];
    $('pl-mapsrc').textContent = src + ' (' + S.map.anchors.length + ' anchor' + (S.map.anchors.length === 1 ? '' : 's') + ').';
    $('pl-offset').textContent = (Math.round(S.T[0] * 100) / 100).toFixed(2) + ' s';
    $('pl-tempo').textContent = (Math.round(mapTempo() * 10) / 10).toFixed(1);
    $('pl-tempo-h').textContent = S.map.anchors.length > 1 ? ' (only used outside the tapped bars)' : '';
    $('pl-reset').hidden = S.mapSource !== 'device';
    var tp = S.tap;
    $('pl-tapstart').hidden = !!tp; $('pl-tapdone').hidden = !tp; $('pl-tap').hidden = !tp; $('pl-tapundo').hidden = !tp; $('pl-tapcancel').hidden = !tp;
    if (tp) {
      var target = tp.targets[tp.k];
      $('pl-tapnext').textContent = target === undefined ? 'All taps done: press Finish.' :
        'Tap on the downbeat of ' + (tp.mode === 'sections' ? D.occs[occOf[target]].label + ' (bar ' + (target + 1) + ')' : 'bar ' + (target + 1) +
        ' (' + D.occs[occOf[target]].label + ')') + '. ' + tp.taps.length + ' tapped.';
    } else $('pl-tapnext').textContent = '';
    $('pl-json').value = exportJson();
  }
  function tapStart() {
    if (S.mode !== 'audio') return;
    var mode = $('pl-tapmode').value, targets = [];
    if (mode === 'sections') D.occs.forEach(function (o) { targets.push(o.first); });
    else for (var b = 0; b < NB; b++) targets.push(b);
    var k = 0, t = audio.currentTime || 0;  // start from the first target still ahead of the playhead
    if (t > 0.5) { var cb = locate(t).bar; while (k < targets.length && targets[k] < cb) k++; }
    S.tap = {mode: mode, targets: targets, k: k, taps: []};
    refreshSync();
    if (!S.playing) play();
  }
  function tap() {
    var tp = S.tap;
    if (!tp || S.mode !== 'audio' || tp.k >= tp.targets.length) return;
    tp.taps.push([tp.targets[tp.k] + 1, Math.round(audio.currentTime * 1000) / 1000]);
    tp.k++;
    var btn = $('pl-tap'); btn.classList.remove('hit'); void btn.offsetWidth; btn.classList.add('hit');
    refreshSync();
  }
  function tapUndo() { var tp = S.tap; if (tp && tp.taps.length) { tp.taps.pop(); tp.k--; refreshSync(); } }
  function tapDone() {
    var tp = S.tap; S.tap = null;
    if (tp && tp.taps.length) {
      var keep = tp.taps.length > 1 ? null : S.map.tempo;
      S.map = {anchors: tp.taps, tempo: keep};
      applyMap(true);
      status('Timing saved on this device: ' + tp.taps.length + ' taps. Export it to keep it in the song data.');
    } else refreshSync();
  }

  // ------------------------------------------------------------------ icons (inline SVG, follow the text colour)
  function svgI(d) { return '<svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" focusable="false"><path fill="currentColor" d="' + d + '"/></svg>'; }
  var ICON = {
    play: svgI('M8 5v14l11-7z'),
    pause: svgI('M6 5h4v14H6zM14 5h4v14h-4z'),
    prev: svgI('M6 6h2v12H6zM9.5 12L18 18V6z'),
    next: svgI('M16 6h2v12h-2zM6 18l8.5-6L6 6z'),
    restart: svgI('M12 5V2L7 6l5 4V7a5 5 0 1 1-5 5H5a7 7 0 1 0 7-7z'),
    loop: svgI('M7 7h10v3l4-4-4-4v3H5v6h2zM17 17H7v-3l-4 4 4 4v-3h12v-6h-2z'),
    click: svgI('M10 2h4l1 4h-6zM8.5 8h7L19 22H5zM12 10l5-6 1.4 1-5 6z')
  };

  // ------------------------------------------------------------------ wiring
  function on(id, ev, fn) { var e = $(id); if (e) e.addEventListener(ev, fn); }
  function init() {
    $('pl-play').innerHTML = ICON.play;
    $('pl-restart').innerHTML = ICON.restart;
    $('pl-prev').innerHTML = ICON.prev;
    $('pl-next').innerHTML = ICON.next;
    $('pl-loop').innerHTML = ICON.loop + '<span>Loop</span>';
    $('pl-click').innerHTML = ICON.click + '<span>Click</span>';
    buildSections();
    $('pl-speed').value = Math.round(S.speed * 100);
    $('pl-app').hidden = false;

    on('pl-play', 'click', toggle);
    on('pl-restart', 'click', function () { seekBar(S.loop ? S.loop.a : 0); });
    on('pl-prev', 'click', function () { stepBar(-1); });
    on('pl-next', 'click', function () { stepBar(1); });
    on('pl-loop', 'click', toggleLoop);
    on('pl-click', 'click', function () { S.click = !S.click; lsSet('click', S.click); if (!S.click) cancelClicks(); else schedUpTo = songTime(); refreshButtons(); });
    on('pl-speed', 'input', function (e) { setSpeed(e.target.value); });
    on('pl-slower', 'click', function () { setSpeed(Math.round(S.speed * 100) - 1); });
    on('pl-faster', 'click', function () { setSpeed(Math.round(S.speed * 100) + 1); });
    document.querySelectorAll('[data-speed]').forEach(function (b) { b.addEventListener('click', function () { setSpeed(+b.dataset.speed); }); });
    on('pl-countin', 'change', function (e) { S.countIn = e.target.checked; lsSet('countin', S.countIn); });
    document.querySelectorAll('[data-mode]').forEach(function (b) { b.addEventListener('click', function () { S.modeChosen = true; setMode(b.dataset.mode); }); });
    on('pl-file', 'change', function (e) { chooseFile(e.target.files && e.target.files[0]); e.target.value = ''; });
    on('pl-forget', 'click', forget);
    // clicking a bar anywhere (the two chart lines or the section list) jumps to it
    document.addEventListener('click', function (e) {
      var bar = e.target.closest && e.target.closest('#pl-app .bar[data-bar]');
      if (bar) {
        var b = +bar.dataset.bar, li = bar.closest('#pl-occs li');
        if (li) {  // a bar in the section list is drawn once for all passes: stay in the current pass
          var o = D.occs[+li.dataset.o], cb = curBar();
          if (cb >= o.first && cb < o.first + o.n) b += Math.floor((cb - o.first) / o.per) * o.per;
        }
        seekBar(b); return;
      }
      var j = e.target.closest && e.target.closest('.occ-jump');
      if (j) { var k = +j.dataset.o; if (S.loop) loopOcc(k); else seekBar(D.occs[k].first); return; }
      var l = e.target.closest && e.target.closest('.occ-loop');
      if (l) { loopOcc(+l.dataset.o); }
    });
    on('pl-loopsecs', 'click', function () {
      var a = D.occs[+$('pl-from').value], b = D.occs[+$('pl-to').value];
      if (+$('pl-to').value < +$('pl-from').value) { var x = a; a = b; b = x; }
      setLoop({a: a.first, b: b.first + b.n - 1});
    });
    on('pl-loopbars', 'click', function () {
      var a = parseInt($('pl-bara').value, 10), b = parseInt($('pl-barb').value, 10);
      if (!(a >= 1 && b >= 1)) { $('pl-loopstate').textContent = 'Give two bar numbers between 1 and ' + NB + '.'; return; }
      setLoop({a: Math.min(a, b) - 1, b: Math.min(Math.max(a, b), NB) - 1});
    });
    on('pl-loopoff', 'click', function () { setLoop(null); });
    // sync panel
    on('pl-bar1', 'click', function () {
      var t = audio.currentTime || 0, d = t - S.T[0];
      if (S.map.anchors.length === 1) { S.map.anchors = [[1, Math.round(t * 1000) / 1000]]; applyMap(true); } else shiftMap(d);
    });
    document.querySelectorAll('[data-nudge]').forEach(function (b) { b.addEventListener('click', function () { shiftMap(+b.dataset.nudge); }); });
    document.querySelectorAll('[data-tempo]').forEach(function (b) {
      b.addEventListener('click', function () {
        S.map.tempo = Math.max(20, Math.round((mapTempo() + (+b.dataset.tempo)) * 10) / 10); applyMap(true);
      });
    });
    on('pl-tapstart', 'click', tapStart);
    on('pl-tap', 'pointerdown', function (e) { e.preventDefault(); tap(); });
    on('pl-tap', 'keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); tap(); } });
    on('pl-tapundo', 'click', tapUndo);
    on('pl-tapdone', 'click', tapDone);
    on('pl-tapcancel', 'click', function () { S.tap = null; refreshSync(); });
    on('pl-reset', 'click', function () { lsSet('timing', null); loadMap(); applyMap(false); status('Using ' + (D.timing ? 'the timing in the song data.' : 'the estimate (bar 1 at 0:00).')); });
    on('pl-copy', 'click', function () {
      var txt = exportJson();
      $('pl-json').value = txt;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(txt).then(function () { status('Timing copied.'); }, function () { $('pl-json').select(); status('Select the text and copy it.'); });
      } else { $('pl-json').select(); status('Select the text and copy it.'); }
    });
    on('pl-download', 'click', function () {
      var a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([JSON.stringify(JSON.parse(exportJson()), null, 2) + '\n'], {type: 'application/json'}));
      a.download = D.id + '.timing.json';
      document.body.appendChild(a); a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
    });
    on('pl-import', 'click', function () {
      try {
        var m = JSON.parse($('pl-json').value);
        var an = m.anchors.filter(function (a) { return a.length === 2 && a[0] >= 1 && a[0] <= NB + 1 && a[1] >= 0; })
          .sort(function (x, y) { return x[0] - y[0]; });
        if (!an.length) throw new Error('no anchors');
        S.map = {anchors: an, tempo: m.tempo || null};
        applyMap(true); status('Pasted timing in use and saved on this device.');
      } catch (e) { status('That is not a timing map: it needs {"anchors": [[bar, seconds], ...]}.'); }
    });
    // drag and drop a recording anywhere on the page
    var drop = $('pl-rec');
    document.addEventListener('dragover', function (e) { if (e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types || [], 'Files') >= 0) { e.preventDefault(); drop.classList.add('drag'); } });
    document.addEventListener('dragleave', function (e) { if (!e.relatedTarget) drop.classList.remove('drag'); });
    document.addEventListener('drop', function (e) {
      if (!e.dataTransfer || !e.dataTransfer.files || !e.dataTransfer.files.length) return;
      e.preventDefault(); drop.classList.remove('drag'); chooseFile(e.dataTransfer.files[0]);
    });
    // keyboard
    document.addEventListener('keydown', function (e) {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      var tg = e.target, tag = tg && tg.tagName;
      if (tag === 'TEXTAREA' || tag === 'SELECT' || (tag === 'INPUT' && tg.type !== 'range' && tg.type !== 'checkbox') || (tg && tg.isContentEditable)) return;
      var k = e.key;
      if (k === ' ' || k === 'Spacebar') { e.preventDefault(); if (S.tap) tap(); else toggle(); }
      else if (k === 'ArrowLeft' && tag !== 'INPUT') { e.preventDefault(); if (e.shiftKey) stepSection(-1); else stepBar(-1); }
      else if (k === 'ArrowRight' && tag !== 'INPUT') { e.preventDefault(); if (e.shiftKey) stepSection(1); else stepBar(1); }
      else if (k === 'ArrowUp' && tag !== 'INPUT') { e.preventDefault(); stepSection(-1); }
      else if (k === 'ArrowDown' && tag !== 'INPUT') { e.preventDefault(); stepSection(1); }
      else if (k === 'l' || k === 'L') toggleLoop();
      else if (k === 'm' || k === 'M') $('pl-click').click();
      else if (k === 't' || k === 'T') tap();
      else if (k === '-' || k === '_') setSpeed(Math.round(S.speed * 100) - 1);
      else if (k === '=' || k === '+') setSpeed(Math.round(S.speed * 100) + 1);
      else if (k === 'Home') { e.preventDefault(); seekBar(0); }
    });

    refreshButtons(); refreshLoop(); showSpeed(); refreshSync();
    $('pl-stage').dataset.mode = S.mode;
    draw();
    restoreRecording();
    setInterval(function () { checkLoop(); checkEnd(); scheduleClicks(); if (document.hidden) draw(); }, 10);
    (function frame() { draw(); window.requestAnimationFrame(frame); })();
  }

  // a small API for testing and for the curious (window.GPPlayer.info() in the console)
  window.GPPlayer = {
    info: function () {
      checkLoop();
      var t = songTime(), L = locate(t), b = Math.max(0, Math.min(L.bar, NB - 1));
      var k = L.bar >= 0 && L.bar < NB ? eventAt(L.bar, L.f) : -1;
      return {mode: S.mode, playing: S.playing, counting: !!S.counting, t: t, bar: L.bar, f: L.f, bars: NB,
        section: D.occs[occOf[b]].label, chord: k >= 0 ? D.bars[L.bar].c[k][1] : null, speed: S.speed,
        loop: S.loop, mapSource: S.mapSource, T0: S.T[0], barDur: S.T[b + 1] - S.T[b], end: S.T[NB],
        rec: S.rec && S.rec.name, strumStep: S.lastStep, audioTime: audio.currentTime, audioReady: audio.readyState,
        audioError: audio.error && audio.error.code};
    },
    play: play, pause: pause, seekBar: seekBar, setSpeed: setSpeed, setLoop: function (a, b) { setLoop(a === null ? null : {a: a, b: b}); },
    loopSection: loopOcc, setCountIn: function (v) { S.countIn = !!v; refreshButtons(); },
    setMode: function (m) { S.modeChosen = true; setMode(m); },
    useUrl: function (url, name) { useRecording(url, name || url, 'file'); },
    setMap: function (m) { S.map = {anchors: m.anchors, tempo: m.tempo || null}; applyMap(false); S.mapSource = 'test'; },
    times: function () { return Array.prototype.slice.call(S.T); },
    data: D
  };

  init();
})();
