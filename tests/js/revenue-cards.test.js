// Popular-place cards show the public-data estimate as the server sends it: a rounded range with a
// confidence label, "Why this number?", customers per day beside the category's typical range, the
// busiest hours from the category pattern and the disclaimer. No generated star ratings, no Crowd Density.
const { test, after } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { JSDOM, VirtualConsole } = require('jsdom');

const SCRIPT = fs.readFileSync(path.join(__dirname, '../../static/js/main.js'), 'utf8');
const DISCLAIMER = 'Estimated from public data. Not based on actual shop sales.';
const windows = [];
after(() => windows.forEach((w) => w.close()));

function setup(page = '/dashboard/') {
    const vc = new VirtualConsole();
    vc.on('jsdomError', (e) => { if (!/navigation|Not implemented/.test(e.message)) console.error(e); });
    const dom = new JSDOM(`<!DOCTYPE html><body>
        <div id="popular-places-flashcards"></div>
        <div id="business-intelligence-panel" class="d-none"></div>
        <span id="bi-estimated-monthly"></span><span id="bi-daily-revenue"></span><span id="bi-peak-hour"></span>
        <span id="bi-overload-risk"></span><span id="bi-potential-score"></span><span id="bi-business-health"></span>
        <div id="business-suggestion-content"></div></body>`,
    { runScripts: 'outside-only', url: `http://127.0.0.1:8000${page}`, virtualConsole: vc, pretendToBeVisual: true });
    const w = dom.window;
    windows.push(w);
    w.fetch = async () => ({ ok: true, status: 200, json: async () => ({}) });
    w.WebSocket = function () { return { readyState: 1, send() {}, close() {} }; };
    w.eval(SCRIPT);
    return w;
}

function estimate(overrides = {}) {
    return Object.assign({
        status: 'estimated', category: 'bakery', category_label: 'Bakery / sweets',
        monthly: { low: 130000, mid: 330000, high: 2200000 }, confidence: 'low',
        confidence_reasons: ['unsourced inputs: floor area sqft'],
        limiting_factor: 'capacity', best_time: '5 pm – 8 pm', best_time_hours: [17, 18, 19],
        peak_hour: { hour: 18, label: '6 pm – 7 pm', share: 0.1, revenue: 1100 },
        customers_per_day: { value: 73.3, typical: { low: 30, high: 500, status: 'ASSUMPTION' }, plausible: true },
        display: { range_text: '₹1.3–22 lakh/month (estimated)', confidence_label: 'Low confidence', disclaimer: DISCLAIMER },
        why: {
            population: '48,200 people within 1 km (city average: BBMP, 2026; 15,350 people/km²)',
            demand: 'Local spend on this kind of shop: ₹36 lakh/month = people × ₹8,076 per person',
            share: "This shop's share: 10.0% (Huff model; 8 similar places mapped)",
            size_limit: 'Size limit: ₹3.3 lakh/month = 400 sq ft (category default) × ₹10,000 per sq ft per year ÷ 12',
            customers_per_day: '≈ 73 customers/day at ₹150 per bill (typical 30–500, ASSUMPTION)',
            limiting_factor: 'The size limit is lower than demand, so shop size sets the estimate.',
        },
    }, overrides);
}

function place(id, name, shop, est) {
    return {
        id, lat: 12.97, lon: 77.64, tags: { name, shop },
        revenue_data: {
            estimated_monthly_revenue: est ? est.monthly.mid : 0, estimated_daily_revenue: est ? est.monthly.mid / 30 : 0,
            peak_hour_revenue: est ? est.peak_hour.revenue : 0, potential_score: 62, business_health: 'Moderate',
            overload_risk: 40, confidence_score: 60, estimate: est || null,
            range_text: est ? est.display.range_text : undefined, confidence: est ? est.confidence : undefined,
            customers_per_day: est ? est.customers_per_day.value : null, best_time: est ? est.best_time : undefined,
            disclaimer: DISCLAIMER, deprecated: ['confidence_score', 'overload_risk', 'hourly_revenue'],
        },
    };
}

test('cards show the range, confidence, disclaimer and "Why this number?"', () => {
    const w = setup();
    w.renderPopularPlacesFlashcards([place(1, 'Sweet Corner', 'bakery', estimate())]);
    const card = w.document.querySelector('.place-flashcard');
    const text = card.textContent;
    assert.match(text, /₹1\.3–22 lakh\/month \(estimated\)/);
    assert.match(text, /Low confidence/);
    assert.match(text, new RegExp(DISCLAIMER.replace('.', '\\.')));
    const why = card.querySelector('.revenue-why');
    assert.ok(why, 'has a "Why this number?" section');
    assert.match(why.textContent, /Why this number\?/);
    for (const part of ['city average', 'Local spend', "This shop's share", 'Size limit', 'customers/day']) {
        assert.ok(why.textContent.includes(part), `why mentions ${part}`);
    }
});

test('no generated star ratings and no Crowd Density on the cards', () => {
    const w = setup();
    w.renderPopularPlacesFlashcards([place(1, 'Sweet Corner', 'bakery', estimate())]);
    const card = w.document.querySelector('.place-flashcard');
    assert.equal(card.querySelector('.place-rating'), null);
    assert.equal(card.querySelector('.fa-star'), null);
    assert.doesNotMatch(card.textContent, /Crowd Density|Overload Risk/);
});

test('customers per day sits beside the typical range, marked ASSUMPTION when unsourced', () => {
    const w = setup();
    w.renderPopularPlacesFlashcards([place(1, 'Sweet Corner', 'bakery', estimate())]);
    const text = w.document.querySelector('.place-flashcard').textContent;
    assert.match(text, /Customers per day \(estimated\)/);
    assert.match(text, /73/);
    assert.match(text, /typical 30–500/);
    assert.match(text, /ASSUMPTION/);
});

test('busiest hours and peak hour come from the estimate', () => {
    const w = setup();
    w.renderPopularPlacesFlashcards([place(1, 'Gold House', 'jewelry', estimate({ category: 'jewelry', best_time: '6 pm – 8 pm' }))]);
    const text = w.document.querySelector('.place-flashcard').textContent;
    assert.match(text, /6 pm – 8 pm/);
    assert.doesNotMatch(text, /Generic/);
    assert.match(text, /₹1,100/);
});

test('places with no estimate say so instead of showing ₹0', () => {
    const w = setup();
    const notEst = { status: 'not_estimated', display: { range_text: 'Not estimated', confidence_label: 'Not estimated', disclaimer: DISCLAIMER } };
    const p = place(2, 'City School', null, null);
    p.tags = { name: 'City School', amenity: 'school' };
    p.revenue_data.estimate = notEst;
    w.renderPopularPlacesFlashcards([p]);
    const text = w.document.querySelector('.place-flashcard').textContent;
    assert.match(text, /Not estimated/);
    assert.doesNotMatch(text, /₹0\b/);
});

test('the side panel shows customers per day instead of the old overload risk', () => {
    const w = setup('/dashboard/?ai=true');
    const est = estimate();
    w.updateBusinessIntelligencePanel({ revenue_data: place(1, 'Sweet Corner', 'bakery', est).revenue_data }, 'Sweet Corner');
    assert.match(w.document.getElementById('bi-overload-risk').textContent, /73\/day \(typical 30–500, ASSUMPTION\)/);
    assert.match(w.document.getElementById('bi-estimated-monthly').textContent, /₹1\.3–22 lakh\/month/);
    assert.match(w.document.getElementById('business-suggestion-content').textContent, /Low confidence/);
});
