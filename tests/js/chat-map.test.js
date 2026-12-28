// Tests for static/js/chat-map.js with the real main.js: understanding, results in the chat, and
// clicks that move the map. Leaflet, fetch and the map helpers are stubbed; no network.
const { test, after } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { JSDOM, VirtualConsole } = require('jsdom');

const read = (f) => fs.readFileSync(path.join(__dirname, '../../static/js', f), 'utf8');
const MAIN = read('main.js');
const CHAT = read('chat-map.js');
const windows = [];
after(() => windows.forEach((w) => w.close()));
const wait = (ms = 60) => new Promise((r) => setTimeout(r, ms));

const HITS = [
    { lat: '12.97', lon: '77.64', display_name: 'Indiranagar, Bengaluru, Karnataka, India' },
    { lat: '13.10', lon: '77.60', display_name: 'Indiranagar <b>East</b>, Mysuru, India' },
];
const CAFES = { success: true, total: 12, places: [
    { name: '<img src=x>', lat: 12.971, lon: 77.641, distance_m: 140, address: '100 Feet Road' },
    { name: 'Third Wave', lat: 12.975, lon: 77.645, distance_m: 1240, address: '' }] };
const POPULAR = { success: true, results: [
    { lat: 12.98, lon: 77.65, tags: { name: 'Toit', amenity: 'pub' } }, { lat: 12.9, lon: 77.6, tags: { amenity: 'cafe' } }] };

function setup({ page = '/dashboard/', selected = null, replies = {} } = {}) {
    const vc = new VirtualConsole();
    const onDash = page.startsWith('/dashboard');
    const dom = new JSDOM(`<!DOCTYPE html><body>
        ${onDash ? '<button id="btn-show-map"></button><div id="dynamic-map-container"></div>' : ''}
        <aside id="chatbot-sidebar" class="chatbot-sidebar-open"><button id="chatbot-close-btn"></button>
        <div id="chatbot-messages"></div><input id="chatbot-input"></aside></body>`,
    { runScripts: 'outside-only', url: `http://127.0.0.1:8000${page}`, virtualConsole: vc, pretendToBeVisual: true });
    const w = dom.window;
    windows.push(w);
    const log = { calls: [], selected: [], pages: [], zoom: [], markers: [], sent: [], removed: 0 };
    const answers = { '/search-location/': { success: true, results: HITS }, '/api/nearby-places/': CAFES, '/find-popular-places/': POPULAR, ...replies };
    w.fetch = async (url, opts) => {
        const body = JSON.parse((opts && opts.body) || '{}');
        log.calls.push([url, body]);
        const a = typeof answers[url] === 'function' ? await answers[url](body) : answers[url] || {};
        return { ok: a.success !== false, status: 200, json: async () => a };
    };
    w.WebSocket = function () { return { readyState: 1, send: (d) => log.sent.push(JSON.parse(d)), close() {} }; };
    w.WebSocket.OPEN = 1;
    const map = { zoomIn: (n) => log.zoom.push(n), zoomOut: (n) => log.zoom.push(-n), fitBounds: () => { log.fitted = true; }, removeLayer: () => { log.removed += 1; } };
    w.L = {
        circleMarker: (at) => { const m = { at, addTo: () => m, bindPopup: (p) => { m.popup = p; return m; }, openPopup: () => { m.opened = true; } }; log.markers.push(m); return m; },
        latLngBounds: (b) => b,
    };
    // One eval, so chat-map.js sees main.js's top-level `let`s as it does with two <script> tags.
    w.eval(`${MAIN}\n;window.__t = { socket: (s) => { chatSocket = s; }, places: (p) => { lastPopularPlacesResult = { places: p }; } };\n${CHAT}`);
    w.__t.socket(new w.WebSocket());
    w.goToPage = (url) => log.pages.push(url);
    w.activeMapInstance = () => map;
    w.drawAnalysisRadius = () => {};
    w.zoomToPin = (...a) => log.zoom.push(a);
    w.selectSearchResult = async (...a) => log.selected.push(a);
    if (selected) w.setAnalysisLocation(selected[0], selected[1], selected[2]);
    const say = async (text) => { w.document.getElementById('chatbot-input').value = text; w.sendChatMessage(); await wait(); };
    const bot = () => [...w.document.querySelectorAll('.chatbot-message.bot')].map((d) => d.textContent).join('\n');
    const cards = () => [...w.document.querySelectorAll('.chat-place')];
    return { w, log, say, bot, cards };
}

test('understands place requests and leaves everything else alone', () => {
    const { w } = setup();
    const read1 = (text) => {
        const r = w.ChatMap.parse(text) || w.ChatMap.parse(text, true);
        return r && [r.do, r.kind ? r.kind[0] : undefined, r.area ? r.area.name || r.area.type : r.name].filter((v) => v !== undefined).join(':');
    };
    const expected = {
        'popular places': 'popular:selected', 'Discover popular places in Indiranagar': 'popular:Indiranagar',
        'show me famous spots near MG Road, Bengaluru?': 'popular:MG Road, Bengaluru', 'places near me': 'popular:me',
        'places to visit in Mysuru': 'popular:Mysuru', 'what are the popular places around here': 'popular:selected',
        'find cafes near me': 'category:cafe:me', 'cafés near Indiranagar': 'category:cafe:Indiranagar',
        'can you find a cafe in Koramangala please': 'category:cafe:Koramangala', 'hospitals in Whitefield': 'category:hospital:Whitefield',
        'petrol bunk near Hebbal': 'category:fuel:Hebbal', 'show nearby restaurants': 'category:restaurant:selected',
        'how many gyms are there in HSR Layout': 'category:gym:HSR Layout', 'find mobile shops here': 'category:electronics:selected',
        'search for HSR Layout': 'search:HSR Layout', 'where is Jayanagar?': 'search:Jayanagar', 'take me to Pune': 'search:Pune',
        'show crowd density in Indiranagar': 'search:Indiranagar', 'search for Bakery Road': 'search:Bakery Road',
        'show Goa on the map': 'search:Goa', '12.97, 77.59': 'goto:12.97, 77.59',
        'zoom in': 'zoom', 'recenter the map': 'recenter', 'clear pins': 'clear', 'show the whole area': 'area',
        // not map requests
        'cafe in Koramangala': null, 'open a cafe in Koramangala': null, 'is a cafe feasible in Koramangala': null,
        'where is the best place to open a cafe': null, 'find the best place to open a gym in Pune': null, 'find my location': null,
        'where am I': null, 'what is synergy': null, 'show my favorites': null, 'show me how this works': null, hello: null,
    };
    for (const [text, want] of Object.entries(expected)) assert.equal(read1(text), want, text);
});

test('page commands and feasibility still work as before', async () => {
    const { w, log, say } = setup({ page: '/' });
    const checks = [];
    w.runFeasibilityFlow = (...a) => checks.push(a);
    await say('is a pharmacy feasible in Indiranagar?');
    await say('take me to analytics');
    await wait(450);
    assert.deepEqual(checks, [['Indiranagar', 'pharmacy']]);
    assert.deepEqual(log.pages, ['/dashboard/?ai=true']);
    assert.equal(log.calls.filter(([u]) => u === '/search-location/').length, 0);
});

test('search lists every match, shows the first, and a click moves the map to another', async () => {
    const { w, log, say, cards } = setup();
    await say('search for Indiranagar');
    assert.equal(cards().length, 2);
    assert.deepEqual(log.selected, [[12.97, 77.64, 'Indiranagar, Bengaluru']]);
    assert.equal(w.document.querySelectorAll('.chat-place b').length, 0, 'names are text, not HTML');
    cards()[1].click();
    await wait(10);
    assert.equal(log.selected[1][0], 13.1);
    assert.equal(w.document.querySelector('.typing-indicator'), null);
});

test('off the dashboard, results appear in the chat and a click opens the map there', async () => {
    const { log, say, cards } = setup({ page: '/' });
    await say('find cafes in Indiranagar');
    assert.deepEqual(log.pages, []);
    cards()[1].click();
    assert.deepEqual(log.pages, ['/dashboard/?auto_map=true&lat=12.975&lon=77.645&name=Third%20Wave']);
    await say('popular places in Indiranagar');
    assert.equal(cards().length, 3, 'unnamed places are left out');
});

test('category search uses the selected area, pins the results and opens the clicked one', async () => {
    const { w, log, say, bot, cards } = setup({ selected: [12.9, 77.6, 'Jayanagar'] });
    await say('find cafes');
    assert.deepEqual(log.calls.at(-1), ['/api/nearby-places/', { latitude: 12.9, longitude: 77.6, category: 'cafe' }]);
    assert.match(bot(), /12 cafés mapped within 5 km of Jayanagar\. Nearest 2/);
    assert.equal(log.markers.length, 2);
    assert.equal(log.fitted, true);
    assert.equal(w.document.querySelectorAll('.chat-place img').length + log.markers[0].popup.querySelectorAll('img').length, 0);
    cards()[1].click();
    assert.equal(log.markers[1].opened, true);
    assert.deepEqual(log.zoom.at(-1), [12.975, 77.645, 17]);
    await say('zoom out');
    assert.equal(log.zoom.at(-1), -2);
    await say('clear pins');
    assert.equal(log.removed, 2);
});

test('popular places on the dashboard run the real scan for the named area', async () => {
    const { w, log, say, bot, cards } = setup();
    const scans = [];
    w.findPopularPlaces = async (...a) => { scans.push(a); w.__t.places(POPULAR.results); return { success: true }; };
    await say('popular places in Indiranagar');
    assert.equal(scans[0][0], 12.97);
    assert.match(bot(), /1 place around Indiranagar/);
    cards()[0].click();
    assert.deepEqual(log.zoom.at(-1), [12.98, 77.65, 17]);
});

test('clear answers when nothing is found, the server fails, or no area is known', async () => {
    const none = setup({ replies: { '/search-location/': { success: true, results: [] } } });
    await none.say('search for Xyzzy');
    assert.match(none.bot(), /couldn't find "Xyzzy" in India/);
    const down = setup({ replies: { '/api/nearby-places/': { success: false, error: 'OpenStreetMap is busy.' } } });
    await down.say('cafes near Indiranagar');
    assert.match(down.bot(), /OpenStreetMap is busy/);
    const lost = setup();
    await lost.say('find cafes near me');
    assert.match(lost.bot(), /can't read your location/);
    await lost.say('find cafes');
    assert.match(lost.bot(), /Which area\?/);
});

test('a slow answer to an old request never replaces the newer one', async () => {
    const { log, say, bot } = setup({ replies: { '/search-location/': async (b) => {
        if (b.query === 'Pune') await wait(150);
        return { success: true, results: [{ lat: b.query === 'Pune' ? '18.5' : '15.3', lon: '74', display_name: b.query }] };
    } } });
    await say('search for Pune');
    await say('search for Goa');
    await wait(200);
    assert.deepEqual(log.selected.map((s) => s[2]), ['Goa']);
    assert.doesNotMatch(bot(), /Found Pune/);
});

test('the map tells an open chat about a new area once, and AI answers offer the map', async () => {
    const { w, log, bot } = setup();
    const done = () => w.document.dispatchEvent(new w.CustomEvent('analysis:context', { detail: { name: 'Hebbal', lat: 13.03, lng: 77.59 } }));
    done(); done();
    assert.equal(bot().match(/The map now shows Hebbal/g).length, 1);
    w.ChatMap.afterReply({ location_context: { location: { name: 'Whitefield', latitude: 12.96, longitude: 77.75 } } });
    [...w.document.querySelectorAll('.chat-action-btn')].find((b) => /Show on map/.test(b.textContent)).click();
    assert.deepEqual(log.selected[0], [12.96, 77.75, 'Whitefield']);
    w.ChatMap.afterReply({ message: 'hi' });
});

test('a misspelled place shows the closest matches and says so', async () => {
    const near = [
        { lat: '13.0238', lon: '77.5508', display_name: 'Yesvantpur Junction, near Bengaluru, railway station, India', approximate: true },
        { lat: '13.0222', lon: '77.5531', display_name: 'Yeswanthpur, near Bengaluru, suburb, India', approximate: true }];
    const { log, say, bot, cards } = setup({ selected: [12.97, 77.59, 'Bengaluru'], replies: { '/search-location/': { success: true, results: near } } });
    await say('search for yashwanthpur railway station');
    assert.deepEqual(log.calls.find(([u]) => u === '/search-location/')[1], { query: 'yashwanthpur railway station', near: { lat: 12.97, lon: 77.59 } });
    assert.match(bot(), /couldn't find that exact spelling of "yashwanthpur railway station"\. Closest matches: Yesvantpur Junction/);
    assert.equal(cards().length, 2);
    assert.deepEqual(log.selected[0].slice(0, 2), [13.0238, 77.5508]);
});
