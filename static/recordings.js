/* GuitarPractice "Add my recordings" (the Play along index page). Plain JavaScript, no dependencies.
 *
 * Pick (or drop) many audio files or a whole folder at once; each file is matched to a song first by its exact expected
 * file name (the song's `recording.file`, e.g. "Radiohead - Fake Plastic Trees.mp3", as staged in the recordings
 * folder named in data/site.json), then by its tags (ID3v2 title/artist in MP3s) or a looser reading of its file name
 * ("07 Fake Plastic Trees.m4a"). The match list can be fixed by hand, and
 * the files are stored in this browser's IndexedDB ("gp-play" / "recordings", keyed by song id — the same store
 * the player reads). Nothing is uploaded: the files never leave the device.
 */
(function () {
  'use strict';
  var dataEl = document.getElementById('rec-data');
  if (!dataEl) return;
  var SONGS = JSON.parse(dataEl.textContent);  // [{id, title, artist, level, file}]
  var $ = function (id) { return document.getElementById(id); };
  var AUDIO_EXT = /\.(mp3|m4a|aac|mp4|wav|aif|aiff|flac|ogg|oga|opus|webm|caf|alac)$/i;
  var pending = [];  // [{file, title, artist, match: song id or '', how}]

  // ------------------------------------------------------------------ IndexedDB (shared with player.js)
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
  function tx(mode, fn) {
    return idbOpen().then(function (db) {
      return new Promise(function (res, rej) {
        try {
          var t = db.transaction('recordings', mode), out = {};
          fn(t.objectStore('recordings'), out);
          t.oncomplete = function () { res(out); };
          t.onerror = function () { rej(t.error); };
          t.onabort = function () { rej(t.error); };
        } catch (e) { rej(e); }
      });
    });
  }
  function listStored() {  // -> {song id: {name, size}}
    return tx('readonly', function (st, out) {
      var req = st.openCursor();
      req.onsuccess = function () {
        var c = req.result;
        if (c) { out[c.key] = {name: c.value.name, size: c.value.size || (c.value.blob && c.value.blob.size) || 0}; c.continue(); }
      };
    });
  }

  // ------------------------------------------------------------------ matching
  function norm(s) {
    return String(s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '')
      .replace(/&/g, ' and ').replace(/['’`]/g, '').replace(/\([^)]*\)|\[[^\]]*\]/g, ' ')
      .replace(/\b(remaster(ed)?|mono|stereo|version|live|demo|\d{4})\b/g, ' ')
      .replace(/[^a-z0-9]+/g, ' ').replace(/\bthe\b/g, ' ').replace(/\s+/g, ' ').trim();
  }
  var keys = SONGS.map(function (s) { return {id: s.id, t: norm(s.title), a: norm(s.artist)}; });
  function score(text, artist) {
    var n = norm(text), a = norm(artist), best = {id: '', s: 0};
    if (!n) return best;
    keys.forEach(function (k) {
      var s = 0;
      if (n === k.t) s = 100;
      else if ((' ' + n + ' ').indexOf(' ' + k.t + ' ') >= 0) s = 60 + Math.min(k.t.length, 30);  // "07 radiohead fake plastic trees"
      if (s && a && k.a && (a === k.a || a.indexOf(k.a) >= 0 || k.a.indexOf(a) >= 0)) s += 20;
      else if (s && (' ' + n + ' ').indexOf(' ' + k.a + ' ') >= 0) s += 10;
      if (s > best.s) best = {id: k.id, s: s};
    });
    return best;
  }
  // exact expected file names (case and Unicode form ignored: macOS hands over decomposed accents)
  function fileKey(name) { return String(name || '').normalize('NFC').toLowerCase().trim(); }
  var BY_FILE = {};
  SONGS.forEach(function (s) { if (s.file) BY_FILE[fileKey(s.file)] = s.id; });
  function stripName(name) { return name.replace(/\.[^.]+$/, '').replace(/^\s*(\d{1,2}[-.]?)?\d{1,3}[\s._-]+/, ''); }

  // ID3v2 title/artist (MP3): read the first 128 KB only
  function readTags(file) {
    if (!/\.mp3$/i.test(file.name) || !file.slice || !window.FileReader) return Promise.resolve(null);
    return new Promise(function (res) {
      var fr = new FileReader();
      fr.onload = function () {
        try { res(parseId3(new Uint8Array(fr.result))); } catch (e) { res(null); }
      };
      fr.onerror = function () { res(null); };
      fr.readAsArrayBuffer(file.slice(0, 131072));
    });
  }
  function parseId3(b) {
    if (b[0] !== 0x49 || b[1] !== 0x44 || b[2] !== 0x33) return null;
    var ver = b[3], size = (b[6] << 21) | (b[7] << 14) | (b[8] << 7) | b[9], p = 10, end = Math.min(10 + size, b.length), out = {};
    if (ver < 3) return null;
    while (p + 10 <= end) {
      var id = String.fromCharCode(b[p], b[p + 1], b[p + 2], b[p + 3]);
      if (!/^[A-Z0-9]{4}$/.test(id)) break;
      var len = ver === 4 ? (b[p + 4] << 21) | (b[p + 5] << 14) | (b[p + 6] << 7) | b[p + 7]
        : (b[p + 4] << 24) | (b[p + 5] << 16) | (b[p + 6] << 8) | b[p + 7];
      if (len <= 0 || p + 10 + len > end) break;
      if (id === 'TIT2' || id === 'TPE1') out[id === 'TIT2' ? 'title' : 'artist'] = decodeText(b.subarray(p + 10, p + 10 + len));
      p += 10 + len;
    }
    return out.title ? out : null;
  }
  function decodeText(f) {
    var enc = f[0], body = f.subarray(1), label = ['iso-8859-1', 'utf-16', 'utf-16be', 'utf-8'][enc] || 'utf-8';
    try { return new TextDecoder(label).decode(body).replace(/\u0000.*$/, '').trim(); } catch (e) { return ''; }
  }

  // ------------------------------------------------------------------ gathering files (picker, folder, drop)
  function walkEntry(entry, out) {
    return new Promise(function (res) {
      if (entry.isFile) { entry.file(function (f) { out.push(f); res(); }, function () { res(); }); return; }
      if (!entry.isDirectory) { res(); return; }
      var reader = entry.createReader(), all = [];
      (function more() {
        reader.readEntries(function (batch) {
          if (!batch.length) { Promise.all(all.map(function (e) { return walkEntry(e, out); })).then(res); return; }
          all = all.concat(Array.prototype.slice.call(batch)); more();
        }, function () { res(); });
      })();
    });
  }
  function addFiles(files) {
    files = files.filter(function (f) { return AUDIO_EXT.test(f.name) || /^audio\//.test(f.type || ''); });
    if (!files.length) { msg('No audio files there (MP3, M4A/AAC, WAV, AIFF, FLAC, Ogg).'); return; }
    msg('Reading ' + files.length + ' file' + (files.length === 1 ? '' : 's') + '…');
    Promise.all(files.map(function (f) {
      var exact = BY_FILE[fileKey(f.name)];
      if (exact) return Promise.resolve({file: f, match: exact, how: 'exact file name'});
      return readTags(f).then(function (tags) {
        var byTag = tags ? score(tags.title, tags.artist) : {s: 0};
        var byName = score(stripName(f.name), '');
        var best = byTag.s >= byName.s ? byTag : byName;
        return {file: f, match: best.s >= 60 ? best.id : '', how: best.s >= 60 ? (best === byTag ? 'tags' : 'file name') : ''};
      });
    })).then(function (rows) {
      var seen = {};
      pending.forEach(function (r) { seen[r.file.name + r.file.size] = 1; });
      rows.forEach(function (r) { if (!seen[r.file.name + r.file.size]) pending.push(r); });
      // keep songs to one file each: exact file-name matches first, then the first other match; the rest skip
      var taken = {};
      pending.forEach(function (r) { if (r.how === 'exact file name') taken[r.match] = 1; });
      pending.forEach(function (r) {
        if (r.match && r.how !== 'exact file name') { if (taken[r.match]) { r.match = ''; r.how = 'duplicate'; } else taken[r.match] = 1; }
      });
      pending.sort(function (a, b) { return (a.match ? 0 : 1) - (b.match ? 0 : 1) || a.file.name.localeCompare(b.file.name); });
      drawPending();
      var n = pending.filter(function (r) { return r.match; }).length;
      var exact = pending.filter(function (r) { return r.how === 'exact file name'; }).length;
      var notThere = SONGS.filter(function (s) { return s.file && !taken[s.id]; });
      msg(n + ' of ' + pending.length + ' files matched to a song (' + exact + ' by exact file name). ' +
        (notThere.length ? notThere.length + ' song' + (notThere.length === 1 ? ' has' : 's have') + ' no file in this choice: ' +
          notThere.map(function (s) { return s.file; }).join(', ') + '. ' : 'Every song has a file. ') + 'Check the list, then save.');
    });
  }

  // ------------------------------------------------------------------ drawing
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]; }); }
  function mb(n) { return (n / 1048576).toFixed(n < 10485760 ? 1 : 0) + ' MB'; }
  function msg(t) { $('rec-msg').textContent = t; }
  var OPTIONS = '<option value="">Skip this file</option>' + SONGS.map(function (s) {
    return '<option value="' + s.id + '">' + esc(s.title) + ' — ' + esc(s.artist) + '</option>';
  }).join('');
  function drawPending() {
    var box = $('rec-pending');
    if (!pending.length) { box.hidden = true; return; }
    box.hidden = false;
    $('rec-rows').innerHTML = pending.map(function (r, i) {
      return '<li><span class="rf">' + esc(r.file.name) + ' <span class="muted">' + mb(r.file.size) +
        (r.how ? ' · ' + (r.how === 'duplicate' ? 'another file already matches that song' : 'matched by ' + r.how) : ' · no match') +
        '</span></span><select data-i="' + i + '" aria-label="Song for ' + esc(r.file.name) + '">' + OPTIONS + '</select></li>';
    }).join('');
    Array.prototype.forEach.call(document.querySelectorAll('#rec-rows select'), function (sel) {
      sel.value = pending[+sel.dataset.i].match;
      sel.addEventListener('change', function () { pending[+sel.dataset.i].match = sel.value; });
    });
  }
  function drawStored() {
    return listStored().then(function (st) {
      var total = 0, have = 0;
      var missing = [];
      SONGS.forEach(function (s) {
        var cell = document.querySelector('[data-rec="' + s.id + '"]');
        var r = st[s.id];
        if (r) { total += r.size; have++; } else missing.push(s);
        if (cell) {
          cell.textContent = r ? 'Recording on this device' : 'No recording yet';
          cell.className = 'rec-has ' + (r ? 'yes' : 'no');
          cell.title = r ? r.name : (s.file ? 'Expected file: ' + s.file : '');
        }
      });
      var box = $('rec-missing-box');
      if (box) {
        box.hidden = !have || !missing.length;
        $('rec-missing-sum').textContent = missing.length + ' of ' + SONGS.length + ' songs have no recording on this device yet';
        $('rec-missing').innerHTML = missing.map(function (s) {
          return '<li>' + esc(s.title) + ' — ' + esc(s.artist) + (s.file ? ' <span class="muted">(<code>' + esc(s.file) + '</code>)</span>' : '') + '</li>';
        }).join('');
      }
      $('rec-have').textContent = have ? have + ' of ' + SONGS.length + ' songs have a recording on this device (' + mb(total) + ')' +
        (have === SONGS.length ? ': all loaded.' : '.') : 'No recordings on this device yet: every player runs in metronome mode.';
      $('rec-clear').hidden = !have;
      if (navigator.storage && navigator.storage.estimate) {
        navigator.storage.estimate().then(function (e) {
          if (e && e.quota) $('rec-quota').textContent = 'This site uses ' + mb(e.usage || 0) + ' of about ' + mb(e.quota) + ' the browser allows.';
        }).catch(function () { /* optional */ });
      }
    }).catch(function () {
      $('rec-have').textContent = 'This browser will not store recordings here (private window or storage turned off). The players still work in metronome mode, and each player can open a file for one visit.';
    });
  }

  // ------------------------------------------------------------------ saving and removing
  function save() {
    var rows = pending.filter(function (r) { return r.match; });
    if (!rows.length) { msg('Nothing to save: choose a song for at least one file.'); return; }
    try { if (navigator.storage && navigator.storage.persist) navigator.storage.persist(); } catch (e) { /* optional */ }
    var done = 0, failed = [];
    msg('Saving…');
    rows.reduce(function (p, r) {  // one file per transaction, so a full disk stops cleanly at the file that didn't fit
      return p.then(function () {
        return tx('readwrite', function (st) { st.put({blob: r.file, name: r.file.name, type: r.file.type, size: r.file.size}, r.match); })
          .then(function () { done++; }, function (e) { failed.push(r.file.name + (e && e.name === 'QuotaExceededError' ? ' (storage full)' : '')); });
      });
    }, Promise.resolve()).then(function () {
      pending = pending.filter(function (r) { return !r.match; });
      drawPending();
      msg('Saved ' + done + ' recording' + (done === 1 ? '' : 's') + ' on this device.' + (failed.length ? ' Not saved: ' + failed.join(', ') + '.' : ''));
      drawStored();
    });
  }
  function clearAll() {
    if (!window.confirm('Remove every recording from this browser? Your music files elsewhere are not touched.')) return;
    tx('readwrite', function (st) { st.clear(); }).then(function () { msg('Recordings removed from this device.'); drawStored(); },
      function () { msg('Could not remove them.'); });
  }

  // ------------------------------------------------------------------ wiring
  $('rec-app').hidden = false;
  $('rec-files').addEventListener('change', function (e) { addFiles(Array.prototype.slice.call(e.target.files || [])); e.target.value = ''; });
  var folder = $('rec-folder');
  if ('webkitdirectory' in folder) {
    folder.addEventListener('change', function (e) { addFiles(Array.prototype.slice.call(e.target.files || [])); e.target.value = ''; });
  } else { $('rec-folder-btn').hidden = true; }
  $('rec-save').addEventListener('click', save);
  $('rec-cancel').addEventListener('click', function () { pending = []; drawPending(); msg(''); });
  $('rec-clear').addEventListener('click', clearAll);
  var zone = $('rec-app');
  document.addEventListener('dragover', function (e) { e.preventDefault(); zone.classList.add('drag'); });
  document.addEventListener('dragleave', function (e) { if (!e.relatedTarget) zone.classList.remove('drag'); });
  document.addEventListener('drop', function (e) {
    e.preventDefault(); zone.classList.remove('drag');
    var dt = e.dataTransfer, items = dt && dt.items, out = [];
    if (items && items.length && items[0].webkitGetAsEntry) {
      var entries = Array.prototype.map.call(items, function (it) { return it.webkitGetAsEntry(); }).filter(Boolean);
      Promise.all(entries.map(function (en) { return walkEntry(en, out); })).then(function () { addFiles(out); });
    } else if (dt && dt.files) addFiles(Array.prototype.slice.call(dt.files));
  });
  drawStored();
  window.GPRecordings = {addFiles: addFiles, pending: function () { return pending; }, save: save, score: score, norm: norm,
                         byFile: function (name) { return BY_FILE[fileKey(name)] || ''; }};
})();
