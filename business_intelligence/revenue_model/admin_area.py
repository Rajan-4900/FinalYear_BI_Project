"""
State, district and city for a point, from one OpenStreetMap Nominatim reverse lookup per ~1 km
cell, cached for 30 days. Used to pick the state's spending figure and the city's population.
Returns None (unknown: all-India figures, low confidence) when the lookup is off or fails.
"""
import logging

import requests
from django.conf import settings
from django.core.cache import caches

from .city_shops import with_city_shops
from .population import AdminArea

logger = logging.getLogger(__name__)

NOMINATIM_REVERSE = 'https://nominatim.openstreetmap.org/reverse'
CACHE_SECONDS = 30 * 24 * 3600
_MISS = '__none__'


def _cache():
    try:
        return caches['overpass']
    except Exception:  # pragma: no cover – settings without the cache
        return caches['default']


def from_address(address):
    """AdminArea from a Nominatim `address` dict."""
    address = address or {}
    city = address.get('city') or address.get('town') or address.get('municipality')
    if address.get('city'):
        settlement = 'city'
    elif address.get('town') or address.get('municipality'):
        settlement = 'town'
    elif address.get('village') or address.get('hamlet'):
        settlement = 'village'
    else:
        settlement = None
    return AdminArea(state=address.get('state'), district=address.get('state_district') or address.get('county'),
                     city=city, settlement=settlement, source='nominatim')


def resolve_admin_area(lat, lon, timeout=6):
    """AdminArea for (lat, lon), or None when unknown. Off when settings.REVENUE_ADMIN_LOOKUP is False."""
    if lat is None or lon is None or not getattr(settings, 'REVENUE_ADMIN_LOOKUP', True):
        return None
    key = f'admin_area:v1:{round(float(lat), 2)}:{round(float(lon), 2)}'
    cache = _cache()
    hit = cache.get(key)
    if hit is not None:
        if hit == _MISS:
            return None
        hit = {k: v for k, v in hit.items() if k != 'city_shops'}
        return with_city_shops(AdminArea(**hit), lat, lon)
    try:
        r = requests.get(NOMINATIM_REVERSE, timeout=timeout,
                         params={'format': 'jsonv2', 'lat': lat, 'lon': lon, 'zoom': 12, 'addressdetails': 1},
                         headers={'User-Agent': 'CrowdHeatmapApp/1.0', 'Accept-Language': 'en'})
        r.raise_for_status()
        admin = from_address(r.json().get('address'))
    except Exception as exc:
        logger.warning('Reverse geocode failed for %.4f,%.4f: %s', float(lat), float(lon), exc)
        return None  # not cached: try again next time
    cache.set(key, admin.__dict__ if admin.state else _MISS, CACHE_SECONDS)
    return with_city_shops(admin, lat, lon) if admin.state else None


def revenue_inputs_tag(lat, lon):
    """'city' once the area's city-wide shop count is cached, else 'local' (cache reads only, no network).
    Part of the cache keys of computed analyses, so they refresh when the count arrives."""
    from .city_shops import cached_counts
    try:
        hit = _cache().get(f'admin_area:v1:{round(float(lat), 2)}:{round(float(lon), 2)}')
    except Exception:
        return 'local'
    if not isinstance(hit, dict):
        return 'local'
    admin = AdminArea(**{k: v for k, v in hit.items() if k != 'city_shops'})
    return 'city' if cached_counts(admin) else 'local'
