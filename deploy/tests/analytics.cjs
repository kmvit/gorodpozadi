// Run with node --test deploy/tests/analytics.cjs. Never contact a real counter.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const source = require('node:fs').readFileSync('seo/static/seo/metrica.js', 'utf8');

function visit({saved = null, settings = false, blocked = false} = {}) {
    const scripts = [], hits = [], listeners = {}, prompt = {}, actions = {};
    const status = {nextElementSibling: {}};
    const window = {
        addEventListener(name, fn) { listeners[name] = fn; },
        ym(...args) { hits.push(args); },
    };
    const buttons = ['yes', 'no'].map(value => ({
        dataset: {analytics: value},
        addEventListener(event, fn) { actions[value] = fn; },
    }));
    const document = {
        currentScript: {dataset: settings ? {} : {counter: '123', goals: 'yes'}},
        querySelector: selector => selector === '.analytics-choice' && !settings ? prompt : null,
        getElementById: () => settings ? status : null,
        querySelectorAll: selector => selector.startsWith('button') ? buttons : [],
        createElement: () => ({}),
        head: {append: s => scripts.push(s.src)},
    };
    const localStorage = {
        getItem() { if (blocked) throw Error(); return saved; },
        setItem(k, v) { if (blocked) throw Error(); saved = v; },
    };
    const location = {origin: 'https://example.org', pathname: '/articles/', search: '?private=123'};
    vm.runInNewContext(source, {window, location, document, localStorage});
    return {hits, scripts, prompt, actions, saved: () => saved};
}

test('no third-party requests before opt-in or after refusal', () => {
    const a = visit();
    assert.equal(a.prompt.hidden, false);
    assert.deepEqual(a.scripts, []);
    a.actions.no();
    assert.deepEqual(a.scripts, []);
    assert.deepEqual(visit({saved: a.saved()}).scripts, []);
    const b = visit({blocked: true});
    b.actions.yes();
    assert.deepEqual(b.scripts, []);
});

test('one page view without query, persistent settings and withdrawal', () => {
    const a = visit();
    a.actions.yes();
    a.actions.yes();
    assert.equal(a.scripts.length, 1);
    assert.equal(a.hits.length, 2);
    assert.equal(a.hits[1][2], 'https://example.org/articles/');
    assert.equal(visit({saved: a.saved()}).scripts.length, 1);
    const b = visit({saved: a.saved(), settings: true});
    b.actions.no();
    assert.deepEqual(b.scripts, []);
    assert.deepEqual(visit({saved: b.saved()}).scripts, []);
    assert.deepEqual(visit({saved: '{"value":"yes","until":1}'}).scripts, []);
});
