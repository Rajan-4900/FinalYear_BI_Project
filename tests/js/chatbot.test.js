// Frontend tests for the chatbot in static/js/main.js: page commands navigate (not map-search),
// map commands reach the dashboard map (or are replayed there), server action buttons work,
// and questions about a place reach the AI instead of a canned feature card.
const { test, after } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { JSDOM, VirtualConsole } = require('jsdom');

const SCRIPT = fs.readFileSync(path.join(__dirname, '../../static/js/main.js'), 'utf8');
const windows = [];
after(() => windows.forEach((w) => w.close()));

const DASHBOARD_HTML = `
    <button id="btn-show-map"></button>
    <div id="dynamic-map-container" class="d-none">
      <input id="location-search"><button id="search-btn"></button>
      <button id="find-location-btn"></button><button id="dashboard-popular-places-btn"></button>
    </div>
    <a id="sidebar-recs-link"></a><a id="sidebar-startup-form-link"></a>`;

function setup({ page = '/', html = '' } = {}) {
    const vc = new VirtualConsole();
    vc.on('jsdomError', (e) => { if (!/navigation|Not implemented/.test(e.message)) console.error(e); });
    const dom = new JSDOM(`<!DOCTYPE html><body>${html}
        <div id="chatbot-messages"></div><div id="chatbot-search-preview" class="d-none"></div>
        <input id="chatbot-input"></body>`,
    { runScripts: 'outside-only', url: `http://127.0.0.1:8000${page}`, virtualConsole: vc, pretendToBeVisual: true });
    const w = dom.window;
    windows.push(w);
    const log = { pages: [], sent: [], clicks: [] };
    w.fetch = async () => ({ ok: true, status: 200, json: async () => ({}) });
    w.WebSocket = function () {
        return { readyState: 1, send(d) { log.sent.push(JSON.parse(d)); }, close() {} };
    };
    w.WebSocket.OPEN = 1;
    w.eval(SCRIPT + '\n;window.__t = { setSocket: (s) => { chatSocket = s; }, replayPendingChatCommand, handleStructuredChatAction };');
    w.goToPage = (url) => log.pages.push(url);
    w.__t.setSocket(new w.WebSocket());
    w.document.querySelectorAll('button, a').forEach((el) => el.addEventListener('click', () => {
        log.clicks.push(el.id);
        if (el.id === 'btn-show-map') w.document.getElementById('dynamic-map-container').classList.remove('d-none');
    }));
    const say = async (text, wait = 450) => {
        w.document.getElementById('chatbot-input').value = text;
        w.sendChatMessage();
        await new Promise((r) => setTimeout(r, wait));
    };
    const botText = () => [...w.document.querySelectorAll('.chatbot-message.bot')].map((d) => d.textContent).join('\n');
    return { w, log, say, botText };
}

test('page commands navigate instead of searching the map for the page name', async () => {
    const { log, say } = setup({ page: '/' });
    await say('go to favorites');
    await say('show analytics');
    await say('contact us');
    await say('show recommendations');
    assert.deepEqual(log.pages, ['/favorites/', '/dashboard/?ai=true', '/contact/', '/dashboard/?recs=true']);
    assert.equal(log.sent.length, 0);
});

test('a map search typed off the dashboard opens the map and is replayed there', async () => {
    const home = setup({ page: '/' });
    await home.say('search for HSR Layout');
    assert.deepEqual(home.log.pages, ['/dashboard/?auto_map=true']);
    assert.match(home.botText(), /Opening the map to search for "HSR Layout"/);
    assert.equal(home.w.sessionStorage.getItem('pendingChatMapCommand'), 'search for HSR Layout');

    const dash = setup({ page: '/dashboard/?auto_map=true', html: DASHBOARD_HTML });
    dash.w.sessionStorage.setItem('pendingChatMapCommand', 'search for HSR Layout');
    dash.w.__t.replayPendingChatCommand();
    await new Promise((r) => setTimeout(r, 700));
    assert.equal(dash.w.document.getElementById('location-search').value, 'HSR Layout');
    assert.ok(dash.log.clicks.includes('search-btn'));
    assert.equal(dash.w.sessionStorage.getItem('pendingChatMapCommand'), null);
});

test('on the dashboard, map commands open the map first and click the real buttons', async () => {
    const { log, say } = setup({ page: '/dashboard/', html: DASHBOARD_HTML });
    await say('popular places', 1400);
    assert.deepEqual(log.clicks.slice(0, 2), ['btn-show-map', 'dashboard-popular-places-btn']);
    await say('find my location');
    assert.equal(log.clicks.at(-1), 'find-location-btn');
    await say('open form');
    assert.equal(log.clicks.at(-1), 'sidebar-startup-form-link');
    assert.equal(log.pages.length, 0);
});

test('questions about a place go to the AI; feature questions get the feature card', async () => {
    const { log, say, botText } = setup({ page: '/' });
    await say('how much footfall is there in Whitefield');
    assert.equal(log.sent.length, 1);
    assert.equal(log.sent[0].message, 'how much footfall is there in Whitefield');
    await say('help');
    assert.equal(log.sent.length, 2, '"help" goes to the server, which lists every feature');
    await say('synergy score');
    assert.match(botText(), /Synergy Analysis/);
    assert.equal(log.sent.length, 2);
});

test('server action buttons: feasibility gets (place, business), tour and recommendations work', async () => {
    const { w, log } = setup({ page: '/' });
    const calls = [];
    w.runFeasibilityFlow = (place, biz) => calls.push([place, biz]);
    w.__t.handleStructuredChatAction({ intent: 'check_feasibility', location: 'Koramangala', business_type: 'Cafe' });
    w.__t.handleStructuredChatAction({ intent: 'check_feasibility', business_type: 'Gym' });
    assert.deepEqual(calls, [['Koramangala', 'Cafe'], ['this area', 'Gym']]);

    let tourStarted = null;
    w.Onboarding = { start: (i) => { tourStarted = i; } };
    w.__t.handleStructuredChatAction({ intent: 'start_tour' });
    assert.equal(tourStarted, 0);
    w.__t.handleStructuredChatAction({ intent: 'open_recommendations' });
    w.__t.handleStructuredChatAction({ intent: 'open_form' });
    w.__t.handleStructuredChatAction({ intent: 'view_heatmap' });
    assert.deepEqual(log.pages, ['/dashboard/?recs=true', '/dashboard/?form=startup', '/dashboard/?auto_map=true']);
});

test('bot replies are shown, never run: examples in the help text do not trigger map actions', async () => {
    const { w, log, botText } = setup({ page: '/' });
    const calls = [];
    w.runFeasibilityFlow = (...a) => calls.push(a);
    let socket = null;
    w.WebSocket = function () { socket = { readyState: 1, send() {}, close() {} }; return socket; };
    w.WebSocket.OPEN = 1;
    w.connectChatbot();
    socket.onmessage({ data: JSON.stringify({
        message: 'Try *"Is a cafe feasible in Koramangala?"*, *"Find my location"* or *"Search for HSR Layout"*',
        structured_actions: [{ intent: 'start_tour', label: 'Guided Tour' }],
    }) });
    await new Promise((r) => setTimeout(r, 50));
    assert.deepEqual(calls, []);
    assert.deepEqual(log.pages, []);
    assert.match(botText(), /Is a cafe feasible in Koramangala/);
    assert.equal(w.document.querySelector('.chat-action-btn').textContent, 'Guided Tour');
});

test('feasibility questions pass a clean business and place to the check', async () => {
    const { w, say } = setup({ page: '/' });
    const calls = [];
    w.runFeasibilityFlow = (place, biz) => calls.push([place, biz]);
    await say('is a pharmacy feasible in Indiranagar?', 20);
    await say('open a cafe in Koramangala', 20);
    assert.deepEqual(calls, [['Indiranagar', 'pharmacy'], ['Koramangala', 'cafe']]);
});
