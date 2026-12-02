/* Megler compatibility table.
 *
 * Plain ES5 on purpose: the page must work in Edge on Windows 10 Mobile (EdgeHTML 14-16) and other old browsers. No
 * arrow functions, template literals, let/const, classes, for-of, spread, optional chaining, fetch or Promise; no
 * Element.closest, NodeList.forEach or String.includes. tests/test_web.py checks for those.
 *
 * The data and the English strings come inside the page (script elements megler-data and megler-i18n-en); other
 * languages are loaded from i18n/<code>.json with XMLHttpRequest when chosen.
 */
(function () {
  'use strict';

  var ORDER = ['works', 'caveats', 'partial', 'broken', 'external', 'untested'];
  var UNTESTED = 5;
  var LAST_STATUS = 4;

  // ---------------------------------------------------------------------------------------------------------------
  // Pure helpers (also run under Node by tests/test_app.js)

  function rankOf(status) {
    var i = ORDER.indexOf(status);
    return i < 0 ? UNTESTED : i;
  }

  function cellRank(app, tier) {
    var cell = app.cells[tier];
    return cell ? rankOf(cell.status) : UNTESTED;
  }

  // The keys mirror tools/sitelib.py (app_ranks, sort_apps): best = the best status, worst = problems first
  // (external, broken, partial, caveats, works); untested last in both.
  function bestKey(app, tier) {
    return tier ? cellRank(app, tier) : app.rank_best;
  }

  function worstKey(app, tier) {
    if (!tier) return app.rank_worst;
    var r = cellRank(app, tier);
    return r === UNTESTED ? UNTESTED : LAST_STATUS - r;
  }

  function cmpStr(a, b) {
    return a < b ? -1 : (a > b ? 1 : 0);
  }

  function nameComparer(langTag) {
    var coll = null;
    try {
      if (typeof Intl !== 'undefined' && Intl.Collator) coll = new Intl.Collator(langTag, { sensitivity: 'base', numeric: true });
    } catch (e) {
      coll = null;
    }
    if (coll) {
      return function (x, y) { return coll.compare(x.name, y.name) || cmpStr(x.name_key, y.name_key); };
    }
    return function (x, y) { return cmpStr(x.name_key, y.name_key); };
  }

  function plainNameComparer() {
    return function (x, y) { return cmpStr(x.name_key, y.name_key); };
  }

  // Packages compare without case (com.YoStar... among the com.y...), then as written.
  function cmpPackage(x, y) {
    return cmpStr(x['package'].toLowerCase(), y['package'].toLowerCase()) || cmpStr(x['package'], y['package']);
  }

  function sortApps(apps, mode, tier, byName) {
    var compareNames = byName || plainNameComparer();
    var copy = apps.slice();
    // Old engines do not sort stably, so the comparer only says 0 for the same app: the package settles ties.
    copy.sort(function (x, y) {
      var d = 0;
      if (mode === 'pkg') return cmpPackage(x, y);
      if (mode === 'worst') d = worstKey(x, tier) - worstKey(y, tier);
      else if (mode !== 'name') d = bestKey(x, tier) - bestKey(y, tier);
      return d || compareNames(x, y) || cmpPackage(x, y);
    });
    return copy;
  }

  // f: {q, cat, st, tier, tiers: [ids]}
  function matches(app, f) {
    var i, ids, q = f.q;
    if (q) {
      var hit = app.name.toLowerCase().indexOf(q) >= 0 || app['package'].toLowerCase().indexOf(q) >= 0;
      for (i = 0; !hit && i < app.aliases.length; i++) hit = app.aliases[i].toLowerCase().indexOf(q) >= 0;
      if (!hit) return false;
    }
    if (f.cat && app.category !== f.cat) return false;
    if (f.st) {
      ids = f.tier ? [f.tier] : f.tiers;
      for (i = 0; i < ids.length; i++) {
        if (ORDER[cellRank(app, ids[i])] === f.st) return true;
      }
      return false;
    }
    return true;
  }

  function fmt(text, params) {
    return String(text).replace(/\{([a-z]+)\}/g, function (all, key) {
      return params && params.hasOwnProperty(key) ? String(params[key]) : all;
    });
  }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  // available: [codes]; wanted: [tags], most wanted first. Exact tag first, then the same language (pt -> pt-BR).
  function pickLanguage(available, wanted) {
    var i, j, w, lower = [];
    for (j = 0; j < available.length; j++) lower.push(available[j].toLowerCase());
    for (i = 0; i < wanted.length; i++) {
      w = String(wanted[i] || '').toLowerCase().replace('_', '-');
      if (!w) continue;
      j = lower.indexOf(w);
      if (j >= 0) return available[j];
      for (j = 0; j < lower.length; j++) {
        if (lower[j].split('-')[0] === w.split('-')[0]) return available[j];
      }
    }
    return 'en';
  }

  function formatNumber(n, decimal) {
    var s = String(n);
    return decimal && decimal !== '.' ? s.replace('.', decimal) : s;
  }

  var api = {
    ORDER: ORDER, rankOf: rankOf, bestKey: bestKey, worstKey: worstKey, sortApps: sortApps, nameComparer: nameComparer,
    matches: matches, fmt: fmt, esc: esc, pickLanguage: pickLanguage, formatNumber: formatNumber
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (typeof document === 'undefined') return;

  // ---------------------------------------------------------------------------------------------------------------
  // The page

  var DATA, EN, T, lang = 'en';
  var cache = {};
  var open = {};
  var STORE_KEY = 'megler-compat-lang';

  function $(id) { return document.getElementById(id); }

  function readJsonElement(id) {
    var el = $(id);
    return el ? JSON.parse(el.textContent || el.text || el.innerHTML) : null;
  }

  // A string of the current language, else English, else the key.
  function tr(key) {
    if (T && typeof T[key] === 'string') return T[key];
    return typeof EN[key] === 'string' ? EN[key] : key;
  }

  function trIn(group, key) {
    if (T && T[group] && typeof T[group][key] === 'string') return T[group][key];
    if (EN[group] && typeof EN[group][key] === 'string') return EN[group][key];
    return key;
  }

  function langTag() { return lang; }

  function forEach(list, fn) {
    for (var i = 0; i < list.length; i++) fn(list[i], i);
  }

  function map(list, fn) {
    var out = [];
    for (var i = 0; i < list.length; i++) out.push(fn(list[i], i));
    return out;
  }

  function tierIds() { return map(DATA.tiers, function (t) { return t.id; }); }

  function tierLabel(id) { return id + ' ' + trIn('tierNames', id); }

  function enMark() {
    return lang === 'en' ? '' : '<span class="en-mark" title="' + esc(tr('enTitle')) + '">EN</span>';
  }

  function approxMark(conf, field) {
    return conf && conf[field] ? '<span class="approx" title="' + esc(tr('approx')) + '">≈</span>' : '';
  }

  function chip(status) {
    return '<span class="chip st-' + status + '"><span class="dot"></span>' + esc(trIn('st', status)) + '</span>';
  }

  function graphicsText(list) {
    return list && list.length ? list.join(' · ') : '—';
  }

  function fixText(fix) {
    if (!fix) return '';
    return fix.state === 'in-progress' ? tr('fixWork') : fmt(tr('fixWait'), { v: fix.megler });
  }

  function fpsText(fps) {
    if (!fps) return '';
    var d = tr('decimal');
    var lo = formatNumber(fps.min, d), hi = formatNumber(fps.max, d);
    return (fps.min === fps.max ? lo : lo + '–' + hi) + ' fps';
  }

  function needText(need) {
    var text = trIn('needs', need.id);
    return need.hasOwnProperty('n') ? fmt(text, { n: formatNumber(need.n, tr('decimal')) }) : text;
  }

  // "Lumia 930, Lumia Icon, HP Elite x3" -> "Lumia 930, Icon, HP Elite x3"
  function modelList(models) {
    var out = [], prev = '';
    forEach(models, function (m) {
      var first = m.name.split(' ')[0];
      out.push(first === prev ? m.name.substring(first.length + 1) : m.name);
      prev = first;
    });
    return out.join(', ');
  }

  function socList(socs) {
    var out = [], prev = '';
    forEach(socs, function (s) {
      var parts = s.split(' '), model = parts.pop(), family = parts.join(' ');
      out.push(family === prev ? model : s);
      prev = family;
    });
    return out.join('/');
  }

  // ---------------------------------------------------------------------------------------------------------------

  function fillSelect(sel, items, keep) {
    var cur = keep ? sel.value : '';
    sel.innerHTML = map(items, function (it) {
      return '<option value="' + esc(it[0]) + '">' + esc(it[1]) + '</option>';
    }).join('');
    var found = false;
    forEach(items, function (it) { if (it[0] === cur) found = true; });
    if (found) sel.value = cur;
  }

  function applyLang() {
    document.documentElement.lang = lang;
    forEach(document.querySelectorAll('[data-i]'), function (el) {
      el.textContent = tr(el.getAttribute('data-i'));
    });
    document.title = tr('title');
    $('q').setAttribute('placeholder', tr('search'));
    $('q').setAttribute('aria-label', tr('search'));
    fillSelect($('lang'), map(DATA.languages, function (l) { return [l.code, l.name]; }), false);
    $('lang').value = lang;
    fillSelect($('cat'), [['', tr('all')], ['game', tr('games')], ['app', tr('apps')]], true);
    fillSelect($('st'), [['', tr('any')]].concat(map(ORDER, function (s) { return [s, trIn('st', s)]; })), true);
    fillSelect($('tierf'), [['', tr('allTiers')]].concat(map(DATA.tiers, function (t) { return [t.id, tierLabel(t.id)]; })), true);
    fillSelect($('sort'), [['best', tr('sortBest')], ['worst', tr('sortWorst')], ['name', tr('sortName')], ['pkg', tr('sortPkg')]], true);
    renderTiers();
    $('updated').textContent = DATA.updated ? fmt(tr('updated'), { date: DATA.updated }) + ' ·' : '';
    render();
  }

  function renderTiers() {
    $('tiers').innerHTML = map(DATA.tiers, function (t) {
      var ram = t.ram_gb.min === t.ram_gb.max ? formatNumber(t.ram_gb.min, tr('decimal'))
        : formatNumber(t.ram_gb.min, tr('decimal')) + '–' + formatNumber(t.ram_gb.max, tr('decimal'));
      var spec = ram + ' ' + tr('gb') + ' · ' + socList(t.socs) + (t.arch === 'arm64' ? ' ' + tr('armBuild') : '');
      var devs = modelList(t.models) + (t.models_note ? ' (' + t.models_note + ')' : '') + (t.others_hypothetical ? '; ' + tr('othersHypo') : '');
      var facts = map(t.facts, function (f) {
        return f.hasOwnProperty('n') ? fmt(tr(f.key), { n: formatNumber(f.n, tr('decimal')) }) : tr(f.key);
      });
      return '<div class="tier' + (t.separate_build ? ' hypo' : '') + '">' +
        '<div class="code">' + esc(t.id) + (t.separate_build ? ' · ' + esc(tr('sepBuild')) : '') + '</div>' +
        '<h3>' + esc(trIn('tierNames', t.id)) + '</h3>' +
        '<div class="spec">' + esc(spec) + '</div>' +
        '<div class="devs">' + esc(devs) + '</div>' +
        '<div class="tech">' + esc([t.tech].concat(facts).join(' · ')) + '</div></div>';
    }).join('');
  }

  function filters() {
    return {
      q: $('q').value.replace(/^\s+|\s+$/g, '').toLowerCase(),
      cat: $('cat').value,
      st: $('st').value,
      tier: $('tierf').value,
      tiers: tierIds()
    };
  }

  function cellHtml(cell) {
    if (!cell) return '<div class="cell">' + chip('untested') + '</div>';
    var marks = cell.flags.length || cell.settings.length ? ' · ' + esc(tr('flags')) : '';
    var fix = fixText(cell.fix);
    return '<div class="cell">' + chip(cell.status) +
      '<span class="ver">Megler ' + esc(cell.megler) + '</span>' +
      '<span class="gfx">' + esc(graphicsText(cell.graphics)) + marks + '</span>' +
      (fix ? '<span class="fixwait">' + esc(fix) + '</span>' : '') +
      (cell.status !== 'works' && cell.note ? '<span class="cellnote">' + esc(shortNote(cell.note)) + enMark() + '</span>' : '') +
      '</div>';
  }

  // A cell's note, cut at a sentence or 90 characters: the whole of it is in the row.
  function shortNote(text) {
    var s = String(text);
    var dot = s.indexOf('. ');
    if (dot > 0 && dot < 90) s = s.substring(0, dot + 1);
    return s.length > 90 ? s.substring(0, 88) + '…' : s;
  }

  function noteCard(id, cell) {
    var flags = cell.flags.concat(cell.settings);
    var fix = fixText(cell.fix);
    return '<div class="note-card"><b>' + esc(tierLabel(id)) + '</b> · Megler ' + esc(cell.megler) + ' · ' +
      esc(graphicsText(cell.graphics)) +
      (flags.length ? '<div class="line">' + esc(tr('flagsLine')) + ': ' + esc(flags.join(', ')) + '</div>' : '') +
      '<div class="text">' + esc(cell.note) + enMark() + '</div>' +
      (fix ? '<div class="fixwait">' + esc(fix) + '</div>' : '') + '</div>';
  }

  function historyRow(run) {
    var flags = (run.flags || []).concat(run.settings || []);
    var conf = run.confidence;
    return '<tr><td class="mono">' + esc(run.date) + approxMark(conf, 'date') + '</td>' +
      '<td class="mono">' + esc(run.tier) + '</td>' +
      '<td>' + esc(run.device) + approxMark(conf, 'device') +
      (run.os_build ? '<span class="sub mono">' + esc(run.os_build) + approxMark(conf, 'os_build') + '</span>' : '') + '</td>' +
      '<td class="mono">' + esc(run.megler) +
      (run.app_version ? '<span class="sub">' + esc(fmt(tr('appVersion'), { v: run.app_version })) + '</span>' : '') + '</td>' +
      '<td>' + esc(run.graphics || '—') + '</td>' +
      '<td>' + chip(run.status) +
      (run.status_confidence ? '<span class="sub">' + esc(fmt(tr('confLine'), { c: trIn('conf', run.status_confidence) })) + '</span>' : '') + '</td>' +
      '<td class="mono">' + esc(fpsText(run.fps)) + '</td>' +
      '<td>' + esc(run.notes) + enMark() +
      (flags.length ? '<span class="sub">' + esc(tr('flagsLine')) + ': ' + esc(flags.join(', ')) + '</span>' : '') +
      '</td></tr>';
  }

  function detailHtml(app, span) {
    var notes = [];
    forEach(DATA.tiers, function (t) {
      if (app.cells[t.id]) notes.push(noteCard(t.id, app.cells[t.id]));
    });
    var head = map(['hDate', 'hClass', 'hPhone', 'hMegler', 'hGfx', 'hStatus', 'hFps', 'hWhat'], function (k) {
      return '<th scope="col">' + esc(tr(k)) + '</th>';
    }).join('');
    return '<tr class="detail"><td colspan="' + span + '"><div class="detail-inner">' +
      '<div class="notes">' + notes.join('') + '</div>' +
      '<h3>' + esc(tr('allRuns')) + '</h3>' +
      '<div class="hist-wrap"><table class="hist"><thead><tr>' + head + '</tr></thead><tbody>' +
      map(app.history, historyRow).join('') + '</tbody></table></div></div></td></tr>';
  }

  var nameCounts = null;
  // True when another app in the table carries the same name (one game, two packages).
  function sameName(app) {
    if (!nameCounts) {
      nameCounts = {};
      forEach(DATA.apps, function (a) {
        var k = a.name_key || a.name.toLowerCase();
        nameCounts[k] = (nameCounts[k] || 0) + 1;
      });
    }
    return nameCounts[app.name_key || app.name.toLowerCase()] > 1;
  }

  function rowHtml(app, f) {
    var isOpen = open.hasOwnProperty(app['package']);
    var tags = '<span class="tag">' + esc(app.category === 'game' ? tr('tagGame') : tr('tagApp')) + '</span>' +
      (sameName(app) ? '<span class="tag dup">' + esc(tr('sameName')) + '</span>' : '') +
      map(app.needs, function (n) { return '<span class="tag">' + esc(needText(n)) + '</span>'; }).join('') +
      map(app.abis || [], function (a) { return '<span class="tag abi">' + esc(a) + '</span>'; }).join('');
    var cells = map(DATA.tiers, function (t) {
      return '<td' + (f.tier === t.id ? ' class="sel"' : '') + ' data-tier="' + esc(tierLabel(t.id)) + '">' + cellHtml(app.cells[t.id]) + '</td>';
    }).join('');
    var row = '<tr class="row' + (isOpen ? ' open' : '') + '" data-id="' + esc(app['package']) + '" tabindex="0" aria-expanded="' + isOpen + '">' +
      '<td class="appcol"><div class="app-name"><span class="caret" aria-hidden="true">▶</span>' + esc(app.name) + '</div>' +
      '<div class="app-meta mono">' + esc(app['package']) + '</div><div>' + tags + '</div></td>' + cells + '</tr>';
    return isOpen ? row + detailHtml(app, DATA.tiers.length + 1) : row;
  }

  function renderSummary() {
    // Each app once, by its best tested class, so the chips add up to the apps with a run.
    var counts = {};
    forEach(DATA.apps, function (a) {
      var best = -1;
      forEach(DATA.tiers, function (t) {
        var c = a.cells[t.id];
        if (c) {
          var r = ORDER.indexOf(c.status);
          if (r >= 0 && (best < 0 || r < best)) best = r;
        }
      });
      if (best >= 0) counts[ORDER[best]] = (counts[ORDER[best]] || 0) + 1;
    });
    var html = '<span class="chip st-untested">' + esc(fmt(tr('countApps'), { n: DATA.apps.length })) + '</span>';
    forEach(ORDER, function (s) {
      if (counts[s]) html += '<span class="chip st-' + s + '"><span class="dot"></span>' + esc(trIn('st', s)) + ': ' + counts[s] + '</span>';
    });
    html += '<span class="sum-hint">' + esc(tr('countBest')) + '</span>';
    $('summary').innerHTML = html;
  }

  function render() {
    var f = filters();
    var rows = [];
    forEach(DATA.apps, function (a) { if (matches(a, f)) rows.push(a); });
    rows = sortApps(rows, $('sort').value || 'best', f.tier, nameComparer(langTag()));
    renderSummary();
    $('head').innerHTML = '<th class="appcol" scope="col">' + esc(tr('appCol')) + '</th>' + map(DATA.tiers, function (t) {
      return '<th scope="col"' + (f.tier === t.id ? ' class="sel"' : '') + '><span class="tcode">' + esc(t.id) + '</span>' +
        esc(trIn('tierNames', t.id)) + '</th>';
    }).join('');
    if (!rows.length) {
      $('body').innerHTML = '<tr><td colspan="' + (DATA.tiers.length + 1) + '" class="empty">' + esc(tr('empty')) + '</td></tr>';
      return;
    }
    $('body').innerHTML = map(rows, function (a) { return rowHtml(a, f); }).join('');
    fitDetails();
  }

  // An open row's notes span the whole table, which is wider than a phone: keep them as wide as the visible part of
  // the table (and, where sticky works, in view while the table scrolls sideways).
  function fitDetails() {
    var wrap = $('wrap'), width = wrap ? wrap.clientWidth : 0;
    if (!width) return;
    forEach($('body').getElementsByTagName('div'), function (div) {
      if (div.className === 'detail-inner') div.style.width = width + 'px';
    });
  }

  function rowFor(el) {
    while (el && el !== document) {
      if (el.nodeType === 1 && el.tagName === 'TR' && (' ' + el.className + ' ').indexOf(' row ') >= 0) return el;
      if (el.nodeType === 1 && el.tagName === 'TR') return null;
      el = el.parentNode;
    }
    return null;
  }

  function focusRow(id) {
    forEach($('body').getElementsByTagName('tr'), function (row) {
      if (row.getAttribute('data-id') === id) {
        try { row.focus(); } catch (e) { /* old browsers */ }
      }
    });
  }

  function setHash(id) {
    if (!window.history || !window.history.replaceState) return;
    try {
      window.history.replaceState(null, '', id ? '#' + id : window.location.pathname + window.location.search);
    } catch (e) { /* file: pages in some browsers */ }
  }

  function toggle(id, keepFocus) {
    if (open.hasOwnProperty(id)) {
      delete open[id];
      setHash('');
    } else {
      open[id] = true;
      setHash(id);
    }
    render();
    if (keepFocus) focusRow(id);
  }

  function showNotice(text) {
    var n = $('notice');
    n.textContent = text;
    n.hidden = !text;
  }

  function getJSON(url, ok, fail) {
    var xhr;
    try {
      xhr = new XMLHttpRequest();
      xhr.open('GET', url, true);
    } catch (e) {
      fail();
      return;
    }
    xhr.onreadystatechange = function () {
      if (xhr.readyState !== 4) return;
      var good = (xhr.status >= 200 && xhr.status < 300) || (xhr.status === 0 && xhr.responseText);
      var data = null;
      if (good) {
        try { data = JSON.parse(xhr.responseText); } catch (e) { data = null; }
      }
      if (data) ok(data); else fail();
    };
    try { xhr.send(null); } catch (e) { fail(); }
  }

  function setLanguage(code, save) {
    if (save) {
      try { window.localStorage.setItem(STORE_KEY, code); } catch (e) { /* storage off */ }
    }
    if (code === 'en') {
      lang = 'en';
      T = EN;
      showNotice('');
      applyLang();
      return;
    }
    if (cache[code]) {
      lang = code;
      T = cache[code];
      showNotice('');
      applyLang();
      return;
    }
    getJSON('i18n/' + code + '.json?v=' + DATA.build, function (strings) {
      cache[code] = strings;
      lang = code;
      T = strings;
      showNotice('');
      applyLang();
    }, function () {
      lang = 'en';
      T = EN;
      applyLang();
      showNotice(EN.loadError);
    });
  }

  function wantedLanguages() {
    var out = [], saved = null, m;
    try { saved = window.localStorage.getItem(STORE_KEY); } catch (e) { saved = null; }
    m = /[?&]lang=([A-Za-z-]+)/.exec(window.location.search);
    if (m) out.push(m[1]);
    if (saved) out.push(saved);
    var nav = window.navigator || {};
    if (nav.languages) for (var i = 0; i < nav.languages.length; i++) out.push(nav.languages[i]);
    out.push(nav.language, nav.userLanguage, nav.browserLanguage);
    return out;
  }

  function onFilter() { render(); }

  function start() {
    DATA = readJsonElement('megler-data');
    EN = readJsonElement('megler-i18n-en');
    T = EN;
    var hash = window.location.hash ? window.location.hash.substring(1) : '';
    forEach(DATA.apps, function (a) { if (a['package'] === hash) open[hash] = true; });

    $('body').onclick = function (e) {
      e = e || window.event;
      var target = e.target || e.srcElement;
      if (target && target.tagName === 'A') return;
      var row = rowFor(target);
      if (row) toggle(row.getAttribute('data-id'), false);
    };
    $('body').onkeydown = function (e) {
      e = e || window.event;
      var target = e.target || e.srcElement;
      var key = e.key, code = e.keyCode;
      var activate = key === 'Enter' || key === ' ' || key === 'Spacebar' || code === 13 || code === 32;
      if (!activate || !target || target.tagName !== 'TR' || target.getAttribute('data-id') === null) return;
      if (e.preventDefault) e.preventDefault(); else e.returnValue = false;
      toggle(target.getAttribute('data-id'), true);
    };
    var q = $('q');
    q.oninput = onFilter;
    q.onkeyup = onFilter;
    q.onchange = onFilter;
    forEach(['cat', 'st', 'tierf', 'sort'], function (id) { $(id).onchange = onFilter; });
    $('lang').onchange = function () { setLanguage($('lang').value, true); };
    window.onresize = fitDetails;

    var codes = map(DATA.languages, function (l) { return l.code; });
    var wanted = pickLanguage(codes, wantedLanguages());
    applyLang();
    if (wanted !== 'en') setLanguage(wanted, false);
    if (hash && open[hash]) {
      forEach($('body').getElementsByTagName('tr'), function (row) {
        if (row.getAttribute('data-id') === hash && row.scrollIntoView) row.scrollIntoView();
      });
    }
  }

  try {
    start();
  } catch (e) {
    var n = document.getElementById('notice');
    if (n) {
      n.textContent = 'The table could not be shown: ' + (e && e.message ? e.message : e);
      n.hidden = false;
    }
  }
})();
