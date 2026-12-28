/**
 * Chatbot <-> map: place search, popular places, "cafes near X" and map controls from the chat,
 * with clickable results. Loaded after main.js, whose helpers it uses (runOnDashboardMap,
 * selectSearchResult, findPopularPlaces, postAreaAnalysis…). handleChatCommand() asks
 * ChatMap.handle() first. Results appear in the chat on every page; clicking one shows it on
 * the dashboard map. Place names come from OpenStreetMap, so they are only inserted as text.
 */
(function () {
    'use strict';

    // [key in business_intelligence/nearby.py, singular, plural, words that mean it]
    const KINDS = [
        ['cafe', 'café', 'cafés', 'caf[eé]s?|coffee\\s*(?:shops?|houses?)|tea\\s*(?:stalls?|shops?)'],
        ['bakery', 'bakery', 'bakeries', 'baker(?:y|ies)|cake\\s*shops?|sweet\\s*shops?'],
        ['restaurant', 'restaurant', 'restaurants', 'restaurants?|eateries|food\\s*(?:places|joints)|fast\\s*food(?:\\s*(?:places|joints|outlets))?|food'],
        ['pharmacy', 'pharmacy', 'pharmacies', 'pharmac(?:y|ies)|medical\\s*(?:shops?|stores?)|chemists?'],
        ['hospital', 'hospital or clinic', 'hospitals and clinics', 'hospitals?|clinics?|doctors?'],
        ['grocery', 'grocery shop', 'grocery shops', 'supermarkets?|grocer(?:y|ies)(?:\\s*(?:shops?|stores?))?|kiranas?(?:\\s*(?:shops?|stores?))?'],
        ['clothing', 'clothing shop', 'clothing shops', 'cloth(?:es|ing)\\s*(?:shops?|stores?)|boutiques?|garment\\s*(?:shops?|stores?)'],
        ['electronics', 'electronics shop', 'electronics shops', '(?:electronics?|mobile|phone|computer)\\s*(?:shops?|stores?)'],
        ['salon', 'salon', 'salons', 'salons?|beauty\\s*parlou?rs?|spas?|barbers?'],
        ['gym', 'gym', 'gyms', 'gyms?|fitness\\s*cent(?:re|er)s?'],
        ['hotel', 'hotel', 'hotels', 'hotels?|hostels?|guest\\s*houses?|lodges?'],
        ['mall', 'mall', 'malls', '(?:shopping\\s*)?malls?|shopping\\s*cent(?:re|er)s?'],
        ['bank', 'bank or ATM', 'banks and ATMs', 'banks?|atms?'],
        ['school', 'school or college', 'schools and colleges', 'schools?|colleges?|universit(?:y|ies)'],
        ['fuel', 'fuel station', 'fuel stations', '(?:petrol|fuel|gas)\\s*(?:bunks?|pumps?|stations?)'],
        ['park', 'park', 'parks', 'parks?|playgrounds?'],
        ['worship', 'place of worship', 'places of worship', 'temples?|mosques?|church(?:es)?|places\\s*of\\s*worship'],
        ['cinema', 'cinema', 'cinemas', 'cinemas?|movie\\s*theat(?:re|er)s?|theat(?:re|er)s?'],
        ['transit', 'bus stop or station', 'bus stops and stations', 'bus\\s*(?:stops?|stations?|stands?)|metro(?:\\s*stations?)?|(?:railway|train)\\s*stations?'],
    ];
    const KIND_WORDS = KINDS.map((k) => k[3]).join('|');
    const VERB = '(?:(?:find|show|discover|explore|search|list|get|see|give|display|locate|look)(?:\\s+(?:for|me|us|all|out))*\\s+|(?:what|which|where)\\s+(?:are|is)\\s+)';
    const FILLER = '(?:(?:the|some|any|all|a|an|most|good|nice|nearby|nearest|closest|popular|famous|best|top|trending|interesting)\\s+)*';
    const TAIL = '(?:\\s+(?:to\\s+(?:visit|see|go)))?(?:\\s+(?:are\\s+)?(nearby|around\\s+here|around|here|there|(?:in|near|around|at|by|within|close\\s+to|next\\s+to)\\s+(.+)))?$';
    const HERE = /^(?:here|there|this\s+(?:area|place|location|spot)|(?:the|my)\s+(?:area|selected\s+area|current\s+area)|(?:the\s+)?map|it)$/i;
    const ME = /^(?:me|us|my\s+(?:current\s+)?location|where\s+i\s+am)$/i;
    const POPULAR = new RegExp(`^${VERB}?${FILLER}(?:places|spots|hotspots|hangouts|attractions)${TAIL}`, 'i');
    const CATEGORY = new RegExp(`^(${VERB}|how\\s+many\\s+)?(${FILLER})(${KIND_WORDS})(?:\\s+(?:are|is)(?:\\s+there)?)?${TAIL}`, 'i');
    const COORDS = /^(?:(?:go\s+to|show|search(?:\s+for)?)\s+)?(-?\d{1,2}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)$/i;
    const WHERE = /^(?:where\s+is|where's|take\s+me\s+to|navigate\s+to|fly\s+to|move\s+(?:the\s+map\s+)?to|zoom\s+(?:in\s+)?(?:to|on)|point\s+to|pin|mark)\s+(.+)$/i;
    const SEARCH = /^(?:search(?:\s+for)?|find|locate|show(?:\s+me)?|go\s+to|look\s+up)\s+(.+)$/i;
    // Questions and advice, not place names: these go to the AI.
    const NOT_A_PLACE = /^(?:my|your|how|what|why|which|when|who|if)\b|\b(?:best|better|should|business(?:es)?|open|start|invest|revenue|profit|feasib\w*|competit\w*|recommend\w*|report)\b/i;
    const CROWD = /^(?:the\s+)?(?:crowd(?:\s+(?:density|intensity|level))?|heat\s*map|footfall|density|location|area|place|city|map)\s+(?:in|of|at|for|near|around|called|named)\s+/i;

    let request = 0;            // newest chat request; answers to older ones are dropped
    let resultMarkers = [];
    let chatSpot = null;        // area the chat itself moved to, so it does not announce it back
    let announcedSpot = null;

    const dashboard = () => !!document.getElementById('dynamic-map-container');
    const km = (m) => (m < 950 ? `${Math.max(10, Math.round(m / 10) * 10)} m` : `${(m / 1000).toFixed(1)} km`);
    const nice = (s) => String(s || '').replace(/[_;]/g, ' ').trim();
    const bold = (s) => `**${String(s).replace(/\*/g, '')}**`;
    const shortName = (s) => String(s || '').split(',').slice(0, 2).join(',').trim();

    // ---- understanding ------------------------------------------------------
    function clean(text) {
        return String(text || '').trim().replace(/[?!.\s]+$/, '')
            .replace(/^(?:hey\s+|ok\s+)?(?:(?:please|can\s+you|could\s+you|will\s+you|i\s+want\s+to|i\s+want\s+you\s+to|help\s+me(?:\s+to)?)\s+)+/i, '')
            .replace(/\s+(?:please|on\s+(?:the\s+)?map)$/i, '').trim();
    }

    function area(near, place) {
        if (!near) return { type: 'selected' };
        const name = (place || '').replace(/^the\s+/i, '').trim();
        if (!place || HERE.test(place.trim())) return { type: 'selected' };
        return ME.test(name) ? { type: 'me' } : { type: 'named', name };
    }

    /** What a message asks of the map, or null. `loose` also reads "find X" / "where is X" as a place name. */
    function parse(text, loose) {
        const t = clean(text);
        let m;
        if (/^zoom\s*(?:in|closer)(?:\s+more)?$/i.test(t)) return { do: 'zoom', by: 1 };
        if (/^zoom\s*out(?:\s+more)?$/i.test(t)) return { do: 'zoom', by: -1 };
        if (/^(?:re-?cent(?:er|re)|reset)(?:\s+(?:the\s+)?(?:map|view))?$/i.test(t)) return { do: 'recenter' };
        if (/^(?:show\s+)?(?:the\s+)?(?:whole|full|entire|5\s*km)\s+(?:area|radius|circle)$/i.test(t)) return { do: 'area' };
        if (/^(?:clear|remove|hide)\s+(?:the\s+|all\s+)*(?:map\s+)?(?:pins?|markers?|results?)$/i.test(t)) return { do: 'clear' };
        m = t.match(COORDS);
        if (m && Math.abs(m[1]) <= 90 && Math.abs(m[2]) <= 180) return { do: 'goto', lat: Number(m[1]), lon: Number(m[2]), name: `${m[1]}, ${m[2]}` };
        m = t.match(POPULAR);
        if (m) return { do: 'popular', area: area(m[1], m[2]) };
        m = t.match(CATEGORY);
        // "cafe in Koramangala" on its own stays a feasibility question; "cafes in…" / "find a cafe in…" lists them.
        if (m) {
            const kind = KINDS.find((k) => new RegExp(`^(?:${k[3]})$`, 'i').test(m[3]));
            const plural = /s$/i.test(m[3]);
            if (kind && (m[1] || (m[2] || '').trim() || (plural && m[4]) || /^(?:near|around|close)/i.test(m[4] || ''))) {
                return { do: 'category', kind, area: area(m[4], m[5]) };
            }
        }
        m = loose && (t.match(WHERE) || t.match(SEARCH));
        if (m) {
            const name = m[1].replace(CROWD, '').replace(/^the\s+/i, '').trim();
            if (ME.test(name) || /^(?:i|am\s+i)$/i.test(name) || /^(?:map|heat\s*map)$/i.test(name)) return null;
            if (HERE.test(name)) return { do: 'recenter' };
            if (NOT_A_PLACE.test(name)) return null;
            return name.length > 1 ? { do: 'search', name } : null;
        }
        return null;
    }

    // ---- chat output --------------------------------------------------------
    function say(message, { items = [], chips = [] } = {}) {
        addChatMessage(message, 'bot');
        const bubbles = document.querySelectorAll('#chatbot-messages .chatbot-message.bot');
        const bubble = bubbles[bubbles.length - 1];
        if (!bubble) return;
        if (items.length) {
            const list = document.createElement('div');
            list.className = 'chat-place-list';
            items.forEach((item) => {
                const button = document.createElement('button');
                button.type = 'button';
                button.className = 'chat-place';
                const title = document.createElement('strong');
                title.textContent = item.title;
                const sub = document.createElement('span');
                sub.textContent = item.sub;
                button.append(title, sub);
                button.addEventListener('click', item.open);
                list.append(button);
            });
            bubble.append(list);
        }
        if (chips.length) {
            const row = document.createElement('div');
            row.className = 'chat-actions-container';
            chips.forEach(([label, run]) => {
                const button = document.createElement('button');
                button.type = 'button';
                button.className = 'chat-action-btn';
                button.textContent = label;
                button.addEventListener('click', typeof run === 'function' ? run : () => ask(run));
                row.append(button);
            });
            bubble.append(row);
        }
    }

    /** Run a command as if the user had typed it. */
    function ask(text) {
        addChatMessage(text, 'user');
        const result = handle(text, true);
        if (result) say(result.feedback);
    }

    const areaChips = () => [['📍 Popular places', 'popular places here'], ['☕ Cafés', 'find cafes here'],
        ['🍽️ Restaurants', 'find restaurants here'], ['💊 Pharmacies', 'find pharmacies here']];

    // ---- places -------------------------------------------------------------
    async function geocode(name) {
        const at = getCurrentAnalysisLocation();   // prefers this area when the spelling has to be guessed
        const res = await fetch('/search-location/', {
            method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCookie('csrftoken') },
            body: JSON.stringify({ query: name, near: at ? { lat: at.lat, lon: at.lng } : undefined }),
        });
        const data = await res.json();
        if (!data.success) throw new Error('search failed');
        return (data.results || []).map((r) => ({ lat: Number(r.lat), lon: Number(r.lon), full: r.display_name || name, name: shortName(r.display_name || name), approximate: r.approximate === true }))
            .filter((r) => Number.isFinite(r.lat) && Number.isFinite(r.lon));
    }

    function gps() {
        return new Promise((resolve) => {
            if (!navigator.geolocation) { resolve(null); return; }
            navigator.geolocation.getCurrentPosition(
                (p) => resolve({ lat: p.coords.latitude, lon: p.coords.longitude, name: 'My location' }),
                () => resolve(null), { enableHighAccuracy: true, timeout: 12000, maximumAge: 60000 });
        });
    }

    /** {lat, lon, name} for the area a request names, or null after telling the user why not. */
    async function resolveArea(where) {
        if (where.type === 'named') {
            const found = await geocode(where.name);
            if (found.length) return found[0];
            say(`I couldn't find "${where.name}" in India. Try adding the city, for example *"MG Road, Bengaluru"*.`);
            return null;
        }
        const selected = getCurrentAnalysisLocation();
        if (where.type === 'selected' && selected) return { lat: Number(selected.lat), lon: Number(selected.lng), name: selected.name };
        const here = await gps();
        if (here) return here;
        say(where.type === 'me'
            ? 'I can\'t read your location. Allow location access in your browser, or name a place: *"cafes near Indiranagar"*.'
            : 'Which area? Name a place, for example *"popular places in Indiranagar"*.');
        return null;
    }

    function hideChatOnPhone() {
        if (window.innerWidth <= 768) document.getElementById('chatbot-close-btn')?.click();
    }

    /** Move the map to an area and analyse it; from another page, open the map there. */
    function showArea(spot) {
        chatSpot = spot;
        hideChatOnPhone();
        if (!dashboard()) {
            goToPage(`/dashboard/?auto_map=true&lat=${spot.lat}&lon=${spot.lon}&name=${encodeURIComponent(spot.name)}`);
            return;
        }
        runOnDashboardMap('', () => selectSearchResult(spot.lat, spot.lon, spot.name));
    }

    function clearResults() {
        const m = activeMapInstance();
        resultMarkers.forEach((marker) => { try { m.removeLayer(marker); } catch (_e) { /* map replaced */ } });
        resultMarkers = [];
    }

    function openMarker(marker, lat, lon) {
        zoomToPin(lat, lon, 17);
        if (marker) marker.openPopup();
    }

    // ---- actions ------------------------------------------------------------
    async function search(name, current) {
        const found = await geocode(name);
        if (!current()) return;
        if (!found.length) {
            say(`I couldn't find "${name}" in India. Check the spelling or add the city, for example *"MG Road, Bengaluru"*.`);
            return;
        }
        const onMap = dashboard();
        const guessed = found[0].approximate;
        say((guessed ? `🔎 I couldn't find that exact spelling of "${name}". Closest ${found.length === 1 ? 'match' : 'matches'}: ${bold(found.map((r) => r.name).filter((n, i, all) => all.indexOf(n) === i).join(' / '))}. `
            : `🔎 ${found.length === 1 ? 'Found' : `Found ${found.length} matches for`} ${bold(found.length === 1 ? found[0].name : name)}. `)
            + (onMap ? `Showing ${found.length === 1 ? 'it' : 'the first one'} on the map.` : 'Tap to open it on the map.'), {
            items: found.map((r) => ({ title: r.name, sub: r.full, open: () => showArea(r) })),
            chips: [['📍 Popular places', `popular places in ${found[0].full}`], ['☕ Cafés', `find cafes in ${found[0].full}`]],
        });
        if (onMap) {
            chatSpot = found[0];
            runOnDashboardMap('', () => selectSearchResult(found[0].lat, found[0].lon, found[0].name));
        }
    }

    async function popular(where, current) {
        const spot = await resolveArea(where);
        if (!spot || !current()) return;
        chatSpot = spot;
        const show = (places) => {
            const rows = places.map((p) => ({ p, ll: placeLatLon(p) })).filter((r) => r.ll && r.p.tags && r.p.tags.name)
                .map((r) => ({ ...r, dist: distanceMeters(spot.lat, spot.lon, r.ll[0], r.ll[1]) }));
            if (!rows.length) { say(`No named places are mapped within 5 km of ${bold(spot.name)}.`); return; }
            say(`📍 ${bold(`${rows.length} ${rows.length === 1 ? 'place' : 'places'} around ${spot.name}`)}, from across the 5 km area${rows.length > 8 ? ' (first 8 shown)' : ''}. Tap one to see it on the map.`, {
                items: rows.slice(0, 8).map((r) => ({
                    title: r.p.tags.name, sub: `${nice(r.p.tags.amenity || r.p.tags.shop || r.p.tags.tourism)} · ${km(r.dist)}`,
                    open: () => {
                        if (!dashboard()) { showArea({ lat: r.ll[0], lon: r.ll[1], name: r.p.tags.name }); return; }
                        hideChatOnPhone();
                        runOnDashboardMap('', () => openMarker(popularPlacesMarkers.find((m) => {
                            const at = m.getLatLng();
                            return at.lat === r.ll[0] && at.lng === r.ll[1];
                        }), r.ll[0], r.ll[1]));
                    },
                })),
                chips: areaChips().slice(1),
            });
        };
        const failed = (error) => say(`⚠️ I couldn't load places around ${bold(spot.name)}: ${error || 'please try again in a minute.'}`);
        if (!dashboard()) {
            const res = await postAreaAnalysis('/find-popular-places/', { latitude: spot.lat, longitude: spot.lon, name: spot.name });
            if (!current()) return;
            if (!res.ok) { failed(res.data && res.data.error); return; }
            setAnalysisLocation(spot.lat, spot.lon, spot.name);
            show(res.data.results || []);
            return;
        }
        await onMap(async () => {
            popularPlacesPanelRequested = true;   // draws the pins and fills the panel, like the button
            document.getElementById('dashboard-analytics-section')?.classList.remove('d-none');
            document.getElementById('popular-places-panel')?.classList.remove('d-none');
            const res = await findPopularPlaces(spot.lat, spot.lon, false, { name: spot.name, view: 'area' });
            if (!current() || res.superseded) return;
            if (res.success) show(lastPopularPlacesResult.places); else failed(res.error);
        });
    }

    async function category(kind, where, current) {
        const [key, one, many] = kind;
        const spot = await resolveArea(where);
        if (!spot || !current()) return;
        const res = await postAreaAnalysis('/api/nearby-places/', { latitude: spot.lat, longitude: spot.lon, category: key });
        if (!current()) return;
        if (!res.ok) {
            say(`⚠️ I couldn't load ${many} around ${bold(spot.name)}: ${(res.data && res.data.error) || 'please try again in a minute.'}`);
            return;
        }
        chatSpot = spot;
        setAnalysisLocation(spot.lat, spot.lon, spot.name);
        const { places, total } = res.data;
        if (!total) {
            say(`No ${many} are mapped within 5 km of ${bold(spot.name)}. OpenStreetMap may be missing some.`, { chips: [areaChips()[0]] });
            return;
        }
        const markers = new Map();
        say(`📍 ${bold(`${total} ${total === 1 ? one : many}`)} mapped within 5 km of ${bold(spot.name)}${total > places.length ? `. Nearest ${places.length}` : ''}:`, {
            items: places.map((p) => ({
                title: p.name, sub: [p.address, km(p.distance_m)].filter(Boolean).join(' · '),
                open: () => {
                    if (!dashboard()) { showArea({ lat: p.lat, lon: p.lon, name: p.name }); return; }
                    hideChatOnPhone();
                    runOnDashboardMap('', () => openMarker(markers.get(p), p.lat, p.lon));
                },
            })),
            chips: [['📍 Popular places', 'popular places here']],
        });
        if (!dashboard()) return;
        await onMap(() => {
            const m = activeMapInstance();
            if (!m || !current()) return;
            clearResults();
            drawAnalysisRadius(spot.lat, spot.lon, { fit: false });
            places.forEach((p) => {
                const popup = document.createElement('div');
                const title = document.createElement('strong');
                title.textContent = p.name;
                popup.append(title, document.createElement('br'), `${one} · ${km(p.distance_m)}`);
                const marker = L.circleMarker([p.lat, p.lon], { radius: 9, color: '#ffffff', weight: 2, fillColor: '#7c3aed', fillOpacity: 1 })
                    .addTo(m).bindPopup(popup);
                markers.set(p, marker);
                resultMarkers.push(marker);
            });
            m.fitBounds(L.latLngBounds([[spot.lat, spot.lon], ...places.map((p) => [p.lat, p.lon])]), { padding: [40, 40], maxZoom: 16 });
        });
    }

    /** Run `action` once the dashboard map is showing (it may need opening and a sign-in first). */
    function onMap(action) {
        return new Promise((resolve, reject) => {
            const how = runOnDashboardMap('', () => { Promise.resolve().then(action).then(resolve, reject); });
            if (how !== 'now') resolve();
        });
    }

    function control(request_) {
        const m = activeMapInstance();
        const container = document.getElementById('dynamic-map-container');
        if (!m || !container || container.classList.contains('d-none')) {
            return 'The map isn\'t open yet. Search for a place, for example *"search HSR Layout"*, and I\'ll open it.';
        }
        const loc = getCurrentAnalysisLocation();
        if (request_.do === 'zoom') { if (request_.by > 0) m.zoomIn(2); else m.zoomOut(2); return request_.by > 0 ? '🔍 Zooming in.' : '🔍 Zooming out.'; }
        if (request_.do === 'clear') { clearResults(); clearPopularPlaceMarkers(m); return '🧹 Cleared the place pins.'; }
        if (!loc) return 'No area is selected yet. Search for a place first.';
        if (request_.do === 'area') { drawAnalysisRadius(loc.lat, loc.lng, { fit: true }); return `🗺️ Showing the 5 km area around ${bold(loc.name)}.`; }
        zoomToPin(loc.lat, loc.lng);
        return `🎯 Back to ${bold(loc.name)}.`;
    }

    function start(work) {
        const mine = ++request;
        const current = () => mine === request;
        setTimeout(() => { if (current()) showTypingIndicator(); }, 0);
        // The work starts after the "Searching…" reply is on screen.
        setTimeout(() => {
            work(current).catch((err) => {
                console.error('Chat map request failed:', err);
                if (current()) say('⚠️ Something went wrong while loading that. Please try again.');
            }).finally(() => { if (current()) hideTypingIndicator(); });
        }, 10);
    }

    function handle(text, loose = false) {
        const r = parse(text, loose);
        if (!r) return null;
        const done = (feedback) => ({ handled: true, feedback, suppressLLM: true });
        const where = r.area && (r.area.type === 'named' ? `in ${r.area.name}` : r.area.type === 'me' ? 'near you' : 'in this area');
        if (r.do === 'search') { start((c) => search(r.name, c)); return done(`🔎 Searching for "${r.name}"...`); }
        if (r.do === 'popular') { start((c) => popular(r.area, c)); return done(`📍 Finding popular places ${where}...`); }
        if (r.do === 'category') { start((c) => category(r.kind, r.area, c)); return done(`📍 Finding ${r.kind[2]} ${where}...`); }
        if (r.do === 'goto') { showArea(r); return done(`📍 Going to ${r.name}...`); }
        return done(control(r));
    }

    // ---- the map talks back -------------------------------------------------
    /** After an AI answer about a place: offer to show that place. */
    function afterReply(data) {
        const loc = data && data.location_context && data.location_context.location;
        const lat = Number(loc && loc.latitude), lon = Number(loc && loc.longitude);
        if (!loc || !loc.name || !Number.isFinite(lat) || !Number.isFinite(lon)) return;
        const name = shortName(loc.name);
        say(`Want to see ${bold(name)}?`, {
            chips: [['🗺️ Show on map', () => showArea({ lat, lon, name })], ['📍 Popular places', `popular places in ${loc.name}`]],
        });
    }

    // A finished analysis the user started on the map (click, search box, GPS): offer next steps in an open chat.
    document.addEventListener('analysis:context', (e) => {
        const spot = e.detail;
        const open = document.querySelector('#chatbot-sidebar.chatbot-sidebar-open');
        if (!open || !spot || (chatSpot && sameSpot(chatSpot, spot, 150)) || (announcedSpot && sameSpot(announcedSpot, spot, 150))) return;
        announcedSpot = spot;
        say(`🗺️ The map now shows ${bold(spot.name)}. What would you like to see there?`, { chips: areaChips() });
    });

    window.ChatMap = { handle, parse, afterReply, KINDS };
})();
