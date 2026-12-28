// Tests for static/js/user-requests.js (Supabase session and fetch are stubbed; no network).
const { test, after } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { JSDOM } = require('jsdom');

const SCRIPT = fs.readFileSync(path.join(__dirname, '../../static/js/user-requests.js'), 'utf8');
const PAGE = `<div id="user-requests"><p id="req-status"></p><a id="req-signin" hidden></a><button id="req-retry" hidden></button>
    <button id="req-signout" hidden></button><div id="req-content" hidden><div id="req-messages"></div><div id="req-inquiries"></div></div></div>`;
const windows = [];
after(() => windows.forEach((w) => w.close()));
const tick = () => new Promise((r) => setTimeout(r, 20));

const DATA = () => ({
    success: true, unread: 1, message_total: 1, inquiry_total: 1,
    messages: [{ id: 7, name: '<img src=x onerror=alert(1)>', email: 'a@example.com', subject: 'Hi & bye', message: '<b>hello</b>',
        created_at: '2026-12-28T10:00:00Z', is_read: false }],
    inquiries: [{ id: 1, name: 'Ravi', email: 'r@example.com', phone: '99', business_type: 'Cafe', crowd_intensity: 'high',
        latitude: 12.9, longitude: 77.5, created_at: '2026-12-28T10:00:00Z' }],
});

async function setup({ user = { id: 'u1' }, status = 200, data = DATA() } = {}) {
    const dom = new JSDOM(`<!DOCTYPE html><body>${PAGE}</body>`, { runScripts: 'outside-only', url: 'http://127.0.0.1:8000/user-requests/' });
    const w = dom.window;
    windows.push(w);
    const state = { user, calls: [], change: null, reply: { status, data } };
    w.SupabaseAuth = {
        ready: Promise.resolve(user), getUser: () => state.user, onChange: (cb) => { state.change = cb; }, signOut() {},
        getSession: async () => (state.user ? { access_token: 'tok' } : null),
    };
    w.fetch = async (url, opts) => {
        state.calls.push({ url, opts });
        return { status: state.reply.status, json: async () => state.reply.data };
    };
    w.eval(SCRIPT);
    w.document.dispatchEvent(new w.Event('DOMContentLoaded'));
    await tick();
    return { w, state, $: (id) => w.document.getElementById(id) };
}

test('admin sees requests, and visitor text is never treated as HTML', async () => {
    const { w, state, $ } = await setup();
    assert.equal(state.calls[0].opts.headers.Authorization, 'Bearer tok');
    assert.equal($('req-content').hidden, false);
    assert.equal(w.document.querySelectorAll('#req-content img, #req-content b').length, 0);
    assert.match($('req-messages').textContent, /<b>hello<\/b>/);
    assert.equal($('req-messages').querySelector('a').getAttribute('href'), 'mailto:a%40example.com?subject=Re%3A%20Hi%20%26%20bye');
    assert.match($('req-inquiries').textContent, /Cafe.*99/);
});

test('marking as read updates the server, the card and the count', async () => {
    const { state, $ } = await setup();
    state.reply = { status: 200, data: { success: true } };
    $('req-messages').querySelector('button').click();
    await tick();
    assert.equal(state.calls[1].url, '/api/user-requests/messages/7/read/');
    assert.deepEqual(JSON.parse(state.calls[1].opts.body), { is_read: true });
    assert.match($('req-status').textContent, /^0 unread/);
    assert.equal($('req-messages').querySelector('.unread'), null);
});

test('a failed update leaves the message unread', async () => {
    const { state, $ } = await setup();
    state.reply = { status: 503, data: { error: 'Down' } };
    $('req-messages').querySelector('button').click();
    await tick();
    assert.equal($('req-status').textContent, 'Down');
    assert.ok($('req-messages').querySelector('.unread'));
});

test('guests are asked to sign in and other accounts are refused', async () => {
    const guest = await setup({ user: null });
    assert.equal(guest.state.calls.length, 0);
    assert.equal(guest.$('req-signin').hidden, false);
    const other = await setup({ status: 403, data: { error: 'No admin access' } });
    assert.equal(other.$('req-content').hidden, true);
    assert.equal(other.$('req-signout').hidden, false);
    assert.equal(other.$('req-status').textContent, 'No admin access');
});

test('signing out clears the requests from the page', async () => {
    const { state, $ } = await setup();
    state.user = null;
    state.change(null);
    await tick();
    assert.equal($('req-messages').children.length, 0);
    assert.equal($('req-content').hidden, true);
});
