// Unit tests of web/app.js's pure functions under Node: node tests/test_app.js
// With --orders <data.json> it prints the page's sort orders for every mode and class instead (tests/test_web.py
// compares them with tools/sitelib.py's).
'use strict';

var assert = require('assert');
var path = require('path');
var fs = require('fs');
var app = require(path.join(__dirname, '..', 'web', 'app.js'));

if (process.argv[2] === '--orders') {
  var data = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
  var out = {};
  ['best', 'worst', 'name', 'pkg'].forEach(function (mode) {
    out[mode] = app.sortApps(data.apps, mode, '').map(function (a) { return a['package']; });
    data.tiers.forEach(function (t) {
      out[mode + ':' + t.id] = app.sortApps(data.apps, mode, t.id).map(function (a) { return a['package']; });
    });
  });
  // Synchronous: process.exit right after an async pipe write cuts the output at 64 KB on Linux.
  require('fs').writeSync(1, JSON.stringify(out));
  process.exit(0);
}

var failures = 0;
function test(name, fn) {
  try {
    fn();
    console.log('ok   ' + name);
  } catch (e) {
    failures++;
    console.log('FAIL ' + name + '\n     ' + (e && e.message));
  }
}

function fold(s) {
  return s.normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase();
}

function sample(name, pkg, statuses, aliases, category) {
  var cells = {}, ranks = [];
  Object.keys(statuses).forEach(function (t) {
    cells[t] = { status: statuses[t] };
    ranks.push(app.rankOf(statuses[t]));
  });
  return {
    name: name, name_key: fold(name), 'package': pkg, cells: cells, aliases: aliases || [], category: category || 'app',
    rank_best: ranks.length ? Math.min.apply(null, ranks) : 5,
    rank_worst: ranks.length ? 4 - Math.max.apply(null, ranks) : 5
  };
}

// The same apps and expected orders as tests/test_table.py's SortTest.
var SAMPLE = [
  sample('Zeta', 'com.zeta', { T4: 'works' }),
  sample('alpha', 'com.Alpha', { T1: 'broken', T4: 'works' }),
  sample('Beta', 'com.beta', { T4: 'partial' }, [], 'game'),
  sample('Gamma', 'com.gamma', { T4: 'external' }, ['Гамма']),
  sample('Delta', 'com.delta', {}),
  sample('Épsilon', 'com.epsilon', { T1: 'caveats' })
];
function names(list) { return list.map(function (a) { return a.name; }); }

test('working first', function () {
  assert.deepStrictEqual(names(app.sortApps(SAMPLE, 'best', '')), ['alpha', 'Zeta', 'Épsilon', 'Beta', 'Gamma', 'Delta']);
});
test('problems first', function () {
  assert.deepStrictEqual(names(app.sortApps(SAMPLE, 'worst', '')), ['Gamma', 'alpha', 'Beta', 'Épsilon', 'Zeta', 'Delta']);
});
test('by name without a collator', function () {
  assert.deepStrictEqual(names(app.sortApps(SAMPLE, 'name', '')), ['alpha', 'Beta', 'Delta', 'Épsilon', 'Gamma', 'Zeta']);
});
test('by name with the browser collator', function () {
  assert.deepStrictEqual(names(app.sortApps(SAMPLE, 'name', '', app.nameComparer('en'))),
    ['alpha', 'Beta', 'Delta', 'Épsilon', 'Gamma', 'Zeta']);
});
test('by package without case', function () {
  assert.deepStrictEqual(app.sortApps(SAMPLE, 'pkg', '').map(function (a) { return a['package']; }),
    ['com.Alpha', 'com.beta', 'com.delta', 'com.epsilon', 'com.gamma', 'com.zeta']);
});
test('one class', function () {
  assert.deepStrictEqual(names(app.sortApps(SAMPLE, 'best', 'T1')), ['Épsilon', 'alpha', 'Beta', 'Delta', 'Gamma', 'Zeta']);
  assert.deepStrictEqual(names(app.sortApps(SAMPLE, 'worst', 'T1')), ['alpha', 'Épsilon', 'Beta', 'Delta', 'Gamma', 'Zeta']);
});
test('sorting leaves the list alone', function () {
  var before = names(SAMPLE);
  app.sortApps(SAMPLE, 'name', '');
  assert.deepStrictEqual(names(SAMPLE), before);
});

var ALL = ['T1', 'T2', 'T3', 'T4', 'A64'];
function filter(f) {
  return SAMPLE.filter(function (a) {
    return app.matches(a, { q: f.q || '', cat: f.cat || '', st: f.st || '', tier: f.tier || '', tiers: ALL });
  }).map(function (a) { return a.name; });
}
test('search by name, package and alias', function () {
  assert.deepStrictEqual(filter({ q: 'alp' }), ['alpha']);
  assert.deepStrictEqual(filter({ q: 'com.epsilon' }), ['Épsilon']);
  assert.deepStrictEqual(filter({ q: 'гамма' }), ['Gamma']);
});
test('filter by category and status', function () {
  assert.deepStrictEqual(filter({ cat: 'game' }), ['Beta']);
  assert.deepStrictEqual(filter({ st: 'broken' }), ['alpha']);
  assert.deepStrictEqual(filter({ st: 'works', tier: 'T1' }), []);
  assert.deepStrictEqual(filter({ st: 'untested', tier: 'T4' }), ['Delta', 'Épsilon']);
});

test('language choice', function () {
  var have = ['en', 'ru', 'de', 'pt-BR', 'zh-CN'];
  assert.strictEqual(app.pickLanguage(have, ['pt']), 'pt-BR');
  assert.strictEqual(app.pickLanguage(have, ['pt_PT']), 'pt-BR');
  assert.strictEqual(app.pickLanguage(have, ['zh-TW']), 'zh-CN');
  assert.strictEqual(app.pickLanguage(have, ['ru-RU', 'en']), 'ru');
  assert.strictEqual(app.pickLanguage(have, [undefined, null, '', 'DE']), 'de');
  assert.strictEqual(app.pickLanguage(have, ['xx', 'yy']), 'en');
  assert.strictEqual(app.pickLanguage(have, []), 'en');
});

test('text helpers', function () {
  assert.strictEqual(app.fmt('fix: {v}, {x}', { v: '0.1.0.845' }), 'fix: 0.1.0.845, {x}');
  assert.strictEqual(app.esc('<a href="x">&\'</a>'), '&lt;a href=&quot;x&quot;&gt;&amp;&#39;&lt;/a&gt;');
  assert.strictEqual(app.formatNumber(1.8, ','), '1,8');
  assert.strictEqual(app.formatNumber(29.5, '.'), '29.5');
  assert.strictEqual(app.rankOf('external'), 4);
  assert.strictEqual(app.rankOf('nonsense'), 5);
});

if (failures) {
  console.log(failures + ' failed');
  process.exit(1);
}
console.log('all passed');
