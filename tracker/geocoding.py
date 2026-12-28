"""
Place search for India, tolerant of spelling.

Nominatim needs near-exact spelling, but Indian names have many English ones (Yashwanthpur /
Yeshwanthpur / Yesvantpur). When it finds nothing or fails, the name is matched by sound against
tracker/data/places_in.tsv: ~22,000 cities, towns, suburbs and stations from OpenStreetMap
(© OpenStreetMap contributors, ODbL; downloaded 2026-12-28). Such results carry approximate=True
so the page can say that the match is not exact.
"""
import logging
import math
import re
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

import requests
from django.core.cache import cache

logger = logging.getLogger(__name__)
GAZETTEER = Path(__file__).resolve().parent / 'data' / 'places_in.tsv'
_KIND_LABEL = {'station': 'railway station', 'metro': 'metro station'}
_KIND_BONUS = {'city': 0.12, 'town': 0.04}
_STATION = re.compile(r'\b(?:(?:railway|metro|train|rail)\s+)?(?:station|staion|stn|junction|jn)\b|\b(?:railway|metro)\b', re.I)


def _letters(text):
    text = unicodedata.normalize('NFKD', text)
    return re.sub(r'[^a-z0-9]', '', text.lower())


def _sound(letters):
    """Consonant skeleton, with letters that are swapped freely in Indian names made equal."""
    s = letters.replace('ph', 'f').replace('ck', 'k').replace('q', 'k').replace('w', 'v').replace('z', 'j').replace('c', 'k')
    s = s[:1] + re.sub(r'[aeiouh]', '', s[1:])
    if s[:1] in 'aeiou':
        s = 'a' + s[1:]
    return re.sub(r'(.)\1+', r'\1', s)


def _km(lat1, lon1, lat2, lon2):
    return 111.32 * math.hypot(lat1 - lat2, (lon1 - lon2) * math.cos(math.radians((lat1 + lat2) / 2)))


@lru_cache(maxsize=1)
def _gazetteer():
    """({sound: [(letters, row)]}, cities); row = (kind, lat, lon, display name)."""
    index, cities = {}, []
    with open(GAZETTEER, encoding='utf-8') as fh:
        for line in fh:
            kind, lat, lon, names = line.rstrip('\n').split('\t')
            names = names.split('|')
            row = (kind, float(lat), float(lon), names[0])
            if kind == 'city':
                cities.append(row)
            for name in names:
                letters = _letters(_STATION.sub(' ', name)) or _letters(name)
                if letters:
                    index.setdefault(_sound(letters), []).append((letters, row))
    return index, cities


def _city_named(text):
    letters = _letters(text)
    found = [row for spelling, row in _gazetteer()[0].get(_sound(letters), [])
             if row[0] == 'city' and SequenceMatcher(None, letters, spelling).ratio() >= 0.75] if letters else []
    return found[0] if found else None


def similar_places(query, near=None, limit=5):
    """Places whose name sounds like `query`, best first. `near` = (lat, lon) prefers that area."""
    index, cities = _gazetteer()
    text = re.sub(r',?\s*\bindia\b\s*$', '', query.strip(), flags=re.I)
    name, _, rest = text.partition(',')
    city = next((c for c in (_city_named(re.sub(r'^\s*near\s+', '', part)) for part in rest.split(',')) if c), None) if rest else None
    words = name.split()
    if not city and len(words) > 1:          # "yashwanthpur bangalore"
        city = _city_named(words[-1])
        if city:
            name = re.sub(r'\s+(?:in|near|at)$', '', ' '.join(words[:-1]), flags=re.I)
    if city:
        near = (city[1], city[2])

    wants_station = bool(_STATION.search(text))
    other = 'station' if re.search(r'\bmetro\b', text, re.I) else 'metro' if re.search(r'\b(railway|train|rail|junction|jn)\b', text, re.I) else None
    letters = _letters(_STATION.sub(' ', name))
    if len(letters) < 4:
        return []
    sound = _sound(letters)
    pool, needed = index.get(sound, []), 0.6
    if not pool:                             # a letter missing or extra
        pool, needed = [hit for key, hits in index.items() if key[:1] == sound[:1] and abs(len(key) - len(sound)) <= 1
                        for hit in hits], 0.85
    scored = []
    matcher = SequenceMatcher(None, '', letters)
    for spelling, row in pool:
        matcher.set_seq1(spelling)
        if matcher.real_quick_ratio() < needed or matcher.quick_ratio() < needed:
            continue
        score = matcher.ratio()
        if score < needed:
            continue
        distance = _km(near[0], near[1], row[1], row[2]) if near else 0
        if city and distance > 150:
            continue
        score += _KIND_BONUS.get(row[0], 0) - 0.4 * min(distance, 400) / 400
        if wants_station:
            score += (0.05 if row[0] == other else 0.25) if row[0] in _KIND_LABEL else -0.2
        scored.append((score, row))

    if scored:                               # drop far weaker matches than the best one
        best = max(score for score, _row in scored)
        scored = [item for item in scored if item[0] >= best - 0.5]
    results = []
    for _score, (kind, lat, lon, title) in sorted(scored, key=lambda item: -item[0]):
        if any(r['_kind'] == kind and _km(lat, lon, r['_at'][0], r['_at'][1]) < 1 for r in results):
            continue
        parts = [title]
        if kind != 'city':
            nearest = min(cities, key=lambda c: _km(lat, lon, c[1], c[2]))
            parts.append(f'near {nearest[3]}')
        parts += [_KIND_LABEL.get(kind, kind), 'India']
        results.append({'display_name': ', '.join(parts), 'lat': str(lat), 'lon': str(lon), 'approximate': True,
                        '_kind': kind, '_at': (lat, lon)})
        if len(results) == limit:
            break
    return [{k: v for k, v in r.items() if k[0] != '_'} for r in results]


def search_places(query, near=None, limit=5):
    """Nominatim results for `query` in India; if there are none, places that sound like it."""
    query = ' '.join(str(query or '').split())[:200]
    if not query:
        return []
    key = 'geocode:v2:' + str(limit) + ':' + ''.join(f'{ord(c):x}.' if not c.isalnum() or ord(c) > 127 else c for c in query.lower())[:180]
    found = cache.get(key)
    if found:
        return found
    error = None
    try:
        response = requests.get(
            'https://nominatim.openstreetmap.org/search', timeout=8, headers={'User-Agent': 'CrowdHeatmapApp/1.0'},
            params={'q': query, 'format': 'json', 'limit': limit, 'addressdetails': 1, 'countrycodes': 'in',
                    'viewbox': '68,37.5,97.5,6.5', 'bounded': 1})
        response.raise_for_status()
        found = response.json()
        if found:
            cache.set(key, found, 24 * 3600)
            return found
    except (requests.RequestException, ValueError) as exc:
        logger.warning('Nominatim search failed: %s', exc)
        error = exc
    similar = similar_places(query, near, limit)
    if error and not similar:
        raise error
    return similar
