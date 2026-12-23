"""
How many shops of each category OpenStreetMap maps in the whole city: one Overpass count query
per city (the OSM boundary named like the Nominatim city that contains the point), cached for 30
days and fetched in the background so no request waits for it.

Used to share the spending people make away from home (1 − local share) evenly among the city's
shops of that kind. Until the count arrives, that spending is left out and the estimate says so.
"""
import logging
import re
import threading
from dataclasses import replace

from django.conf import settings
from django.core.cache import caches

from .assumptions import CATEGORIES, TAG_CATEGORIES

logger = logging.getLogger(__name__)

CACHE_SECONDS = 30 * 24 * 3600
MISS_SECONDS = 24 * 3600
QUERY_TIMEOUT_S = 180
CATEGORY_ORDER = tuple(CATEGORIES)
_KEYS = ('shop', 'amenity', 'leisure', 'craft')
_MISS = '__none__'
_inflight = set()
_lock = threading.Lock()


def _cache():
    try:
        return caches['overpass']
    except Exception:  # pragma: no cover
        return caches['default']


def _quote(text):
    """Overpass regex-safe literal: letters, digits, spaces and a few punctuation marks only."""
    return re.escape(re.sub(r'[^\w .\'-]', '', str(text or ''), flags=re.UNICODE)).replace('"', '')


def _statement(category):
    """Overpass union that matches the same tags as estimator.category_for_tags()."""
    values = sorted(v for v, c in TAG_CATEGORIES.items() if c == category)
    if category == 'other_retail':
        listed = '|'.join(sorted(TAG_CATEGORIES))
        return f'(nwr["shop"]["shop"!~"^({listed})$"](area.c);); out count;'
    parts = ''.join(f'nwr["{k}"~"^({"|".join(values)})$"](area.c);' for k in _KEYS)
    return f'({parts}); out count;'


def build_query(city, lat, lon, categories=CATEGORY_ORDER):
    name = _quote(city)
    head = (f'[out:json][timeout:{QUERY_TIMEOUT_S - 10}];\n'
            f'is_in({lat},{lon})->.a;\n'
            f'area.a["boundary"="administrative"][~"^name(:en)?$"~"^{name}$",i]->.c;\n'
            '.c out ids;\n')
    return head + '\n'.join(_statement(c) for c in categories) + '\n'


def parse_counts(data, categories=CATEGORY_ORDER):
    """{category: mapped shops} from the Overpass answer, or None when no city boundary matched."""
    els = (data or {}).get('elements') or []
    if not any(e.get('type') == 'area' for e in els):
        return None
    totals = [int((e.get('tags') or {}).get('total') or 0) for e in els if e.get('type') == 'count']
    if len(totals) != len(categories):
        return None
    return dict(zip(categories, totals))


def _key(admin):
    city = re.sub(r'[^a-z]', '', str(admin.city or '').lower())
    state = re.sub(r'[^a-z]', '', str(admin.state or '').lower())
    return f'city_shops:v1:{state}:{city}'


def _enabled():
    return getattr(settings, 'REVENUE_ADMIN_LOOKUP', True) and getattr(settings, 'REVENUE_CITY_SHOP_COUNTS', True)


BATCH = 4  # categories per query: small enough for busy public servers to answer in time


def _fetch_batch(city, lat, lon, cats):
    """(counts, no_city): counts for `cats`, or None; no_city=True when the city boundary was not found."""
    from business_intelligence.analysis import _OVERPASS_URLS, _post_overpass
    query = build_query(city, lat, lon, cats)
    for url in _OVERPASS_URLS:
        data, error, _ = _post_overpass(url, query, QUERY_TIMEOUT_S)
        if data is None:
            logger.info('City shop count for %s failed on %s: %s', city, url, error)
            continue
        counts = parse_counts(data, cats)
        return counts, counts is None and not any(e.get('type') == 'area' for e in data.get('elements') or [])
    return None, False


def _fetch(key, city, lat, lon):
    try:
        counts = {}
        for i in range(0, len(CATEGORY_ORDER), BATCH):
            part, no_city = _fetch_batch(city, lat, lon, CATEGORY_ORDER[i:i + BATCH])
            if no_city:
                _cache().set(key, _MISS, MISS_SECONDS)
                return
            if part is None:
                logger.warning('City shop count for %s incomplete; will retry on the next request', city)
                return
            counts.update(part)
        _cache().set(key, counts, CACHE_SECONDS)
        logger.warning('City shop counts for %s cached: %s', city, counts)
    except Exception as exc:  # never break an estimate over this
        logger.warning('City shop count for %s failed: %s', city, exc)
    finally:
        with _lock:
            _inflight.discard(key)


def cached_counts(admin):
    """Counts already in the cache (no network), or None."""
    if admin is None or not admin.city:
        return None
    hit = _cache().get(_key(admin))
    return hit if isinstance(hit, dict) else None


def with_city_shops(admin, lat, lon):
    """`admin` with city_shops filled from the cache; starts the background count when missing."""
    if admin is None or not admin.city or not _enabled():
        return admin
    key = _key(admin)
    hit = _cache().get(key)
    if isinstance(hit, dict):
        return replace(admin, city_shops=tuple((c, hit[c]) for c in CATEGORY_ORDER if c in hit))
    if hit is None:
        with _lock:
            start = key not in _inflight
            _inflight.add(key)
        if start:
            threading.Thread(target=_fetch, args=(key, admin.city, lat, lon), daemon=True,
                             name=f'city-shops-{admin.city}').start()
    return admin
