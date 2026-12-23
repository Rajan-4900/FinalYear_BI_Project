"""
Public-data revenue estimate for one shop (an existing OSM place or a planned one).

    local_demand    = catchment population × spend per person × price change × category share × local share
    resident_demand = local_demand × the shop's Huff share (mapped rivals, plus unmapped ones)
    away_demand     = city population × spend per person × price change × category share
                      × (1 − local share) × share of that spent elsewhere in the city
                      ÷ (shops of the kind mapped in the city × unmapped factor)      [shared evenly]
    demand_estimate = resident_demand + away_demand
    capacity_limit  = floor area × sales per sq ft per year ÷ 12
    estimate        = min(demand_estimate, capacity_limit)

Run three times: low (every input at its pessimistic end), mid, high. Local share moves the two
demand parts in opposite directions, so low/high try both of its ends and keep the lower/higher. Inputs and sources are in
assumptions.py. Deterministic: no randomness, same inputs -> same output.
"""
import logging
import math
import re

import numpy as np

from . import assumptions as A
from .assumptions import CATEGORIES, DISCLAIMER, Value
from .population import AdminArea, lookup_population

logger = logging.getLogger(__name__)

MODEL_VERSION = 'public-data-2026.12b'
SCENARIOS = ('low', 'mid', 'high')
DAYS_PER_MONTH = 30.0
A.SOURCES.setdefault('osm', {'title': 'OpenStreetMap contributors (Overpass API), places mapped around the site',
                             'year': 'live', 'url': 'https://www.openstreetmap.org/copyright'})

# +1: a higher value means more revenue; -1: less. The low scenario takes each input's pessimistic end.
_DIRECTION = {'population_density': 1, 'mpce': 1, 'price_level': 1, 'category_share': 1, 'local_share': 1,
              'unmapped_factor': -1, 'floor_area_sqft': 1, 'sales_per_sqft_year': 1, 'away_in_city': 1,
              'city_population': 1}


# ---------------------------------------------------------------- categories
def category_for_tags(tags):
    """Revenue category for OSM tags, or None for places that are not shops/restaurants."""
    tags = tags or {}
    for k in ('shop', 'amenity', 'leisure', 'craft'):
        v = str(tags.get(k) or '').strip().lower().replace(' ', '_')
        if v and v in A.TAG_CATEGORIES:
            return A.TAG_CATEGORIES[v]
    return 'other_retail' if tags.get('shop') else None


def category_for_business(name):
    """Revenue category for a business name such as 'coffee_shop' or 'Clothing Store'."""
    key = re.sub(r'[^a-z0-9]+', '_', str(name or '').lower()).strip('_')
    for table in (A.BUSINESS_CATEGORIES, A.TAG_CATEGORIES):
        if key in table:
            return table[key]
    if key in CATEGORIES:
        return key
    for word in key.split('_'):
        for table in (A.BUSINESS_CATEGORIES, A.TAG_CATEGORIES):
            if word in table and table[word] != 'other_retail':
                return table[word]
    return 'other_retail'


def _coords(el):
    lat = el.get('lat') if el.get('lat') is not None else (el.get('center') or {}).get('lat')
    lon = el.get('lon') if el.get('lon') is not None else (el.get('center') or {}).get('lon')
    return (float(lat), float(lon)) if lat is not None and lon is not None else None


def _dist_m(lat1, lon1, lat2, lon2):
    dy = (lat2 - lat1) * 111_320.0
    dx = (lon2 - lon1) * 111_320.0 * math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot(dx, dy)


# ---------------------------------------------------------------- Huff
def _huff_base(lat, lon, self_attr, rivals, radius_m, decay, grid_m):
    """
    Mean over a uniform population grid in the catchment of U_self / (U_self + Σ U_rival), where a
    customer only weighs shops within their reach (`radius_m`), so a rival can never take spending
    from a customer who would not go to it. Summed over shops, every customer's spending is shared out once.
    """
    n = max(1, int(radius_m // grid_m))
    ax = np.arange(-n, n + 1) * float(grid_m)
    gx, gy = np.meshgrid(ax, ax)
    inside = gx ** 2 + gy ** 2 <= radius_m ** 2
    gx, gy = gx[inside], gy[inside]
    mind = float(A.HUFF_MIN_DISTANCE_M)
    u_self = self_attr / np.maximum(mind, np.hypot(gx, gy)) ** decay
    u_rival = np.zeros_like(u_self)
    if rivals:
        cos = math.cos(math.radians(lat))
        r = np.array(rivals, dtype=float)
        px = (r[:, 1] - lon) * 111_320.0 * cos
        py = (r[:, 0] - lat) * 111_320.0
        d = np.hypot(gx[:, None] - px[None, :], gy[:, None] - py[None, :])
        u = r[None, :, 2] / np.maximum(mind, d) ** decay
        u_rival = np.where(d <= radius_m, u, 0.0).sum(axis=1)
    return float(np.mean(u_self / (u_self + u_rival)))


def huff_share(lat, lon, self_attr, rivals, radius_m, unmapped_factor, decay=None, grid_m=None):
    """
    The shop's share of its catchment's spending. `rivals` = [(lat, lon, attractiveness)] of mapped
    same-category shops. OSM maps about 1 in `unmapped_factor` such shops (this one included), so
    every mapped shop stands for `unmapped_factor` shops of similar pull. Adding rivals or raising
    the factor never raises the share.
    """
    decay = A.HUFF_DECAY.mid if decay is None else decay
    grid_m = grid_m or A.HUFF_GRID_M
    return _huff_base(lat, lon, self_attr, rivals, radius_m, decay, grid_m) / max(1.0, float(unmapped_factor))


# ---------------------------------------------------------------- hours
def _hour_label(h):
    h %= 24
    return f"{12 if h % 12 == 0 else h % 12} {'am' if h < 12 else 'pm'}"


def _hourly(cat):
    weights = cat['hours']
    total = sum(weights.values())
    share = [weights.get(h, 0.0) / total for h in range(24)]
    peak = max(range(24), key=lambda h: (share[h], -h))
    window = [peak]
    for step in (-1, 1):
        h = peak + step
        while 0 <= h < 24 and share[h] >= 0.85 * share[peak]:
            window.append(h)
            h += step
    window.sort()
    open_hours = sorted(weights)
    return share, peak, window, {'open': open_hours[0], 'close': (open_hours[-1] + 1) % 24, 'hours': open_hours,
                                 'label': f'{_hour_label(open_hours[0])} – {_hour_label(open_hours[-1] + 1)}',
                                 'status': 'ASSUMPTION'}


# ---------------------------------------------------------------- display
def _unit(v):
    for size, word in ((1e7, 'crore'), (1e5, 'lakh'), (1e3, 'thousand')):
        if v >= size:
            return size, word
    return 1.0, ''


def _num(x):
    if x >= 10:
        return str(int(round(x)))
    if x >= 1:
        return f'{x:.1f}'.rstrip('0').rstrip('.')
    return f'{x:.2f}'.rstrip('0').rstrip('.')


def range_text(low, high, per='month'):
    """'₹18–35 lakh/month (estimated)'."""
    size, word = _unit(high)
    lo, hi = _num(low / size), _num(high / size)
    amount = lo if lo == hi else f'{lo}–{hi}'
    return f"₹{amount}{(' ' + word) if word else ''}/{per} (estimated)"


def inr_text(v):
    size, word = _unit(v)
    return f"₹{_num(v / size)}{(' ' + word) if word else ''}"


# ---------------------------------------------------------------- estimate
def _pick(value, scenario, direction):
    if scenario == 'mid':
        return value.mid
    pessimistic = value.low if direction > 0 else value.high
    optimistic = value.high if direction > 0 else value.low
    return pessimistic if scenario == 'low' else optimistic


def _input(value, **extra):
    d = value.as_dict()
    d.update(extra)
    return d


def not_estimated(reason, category=None):
    zero = {s: 0.0 for s in SCENARIOS}
    return {'model_version': MODEL_VERSION, 'status': 'not_estimated', 'category': category, 'reason': reason,
            'monthly': dict(zero), 'daily': dict(zero), 'confidence': 'low', 'limiting_factor': None,
            'hourly_share': [0.0] * 24, 'hourly_revenue': [0.0] * 24,
            'peak_hour': {'hour': None, 'label': '—', 'share': 0.0, 'revenue': 0.0}, 'best_time': '—',
            'best_time_hours': [], 'weekday_multipliers': [1.0] * 7, 'inputs': {}, 'scenarios': {},
            'customers_per_day': None, 'warnings': [],
            'display': {'range_text': 'Not estimated', 'confidence_label': 'Not estimated', 'disclaimer': DISCLAIMER},
            'why': {'summary': reason}}


def estimate_site(category, lat, lon, elements, admin: AdminArea | None = None, overrides=None, exclude_id=None):
    """Estimate for a shop of `category` at (lat, lon). `elements` = OSM places around it (rivals)."""
    if category not in CATEGORIES:
        return not_estimated('This kind of place is not a shop or restaurant, so no sales estimate is made.', category)
    cat = CATEGORIES[category]
    overrides = overrides or {}

    def val(name, default):
        if name in overrides:
            lo, mid, hi = overrides[name]
            return Value(lo, mid, hi, default.unit, 'OVERRIDE', note='set by caller')
        return default

    pop = lookup_population(lat, lon, admin)
    state = pop.state or 'All-India'
    radius = float(cat['catchment_m'].mid)
    area_km2 = math.pi * (radius / 1000.0) ** 2
    pool_frac = cat['pool_fraction']
    base_share = A.hces_share(cat['pool'], pop.setting)
    cat_share_value = Value(base_share * pool_frac.low, base_share * pool_frac.mid, base_share * pool_frac.high,
                            'share of MPCE', 'ASSUMPTION' if pool_frac.status == 'ASSUMPTION' else 'DERIVED',
                            'hces_2023_24' if pool_frac.status != 'ASSUMPTION' else pool_frac.source,
                            f"HCES {pop.setting} share of {', '.join(cat['pool']) if len(cat['pool']) < 4 else 'grocery groups'} "
                            f"({base_share:.2%}) × {pool_frac.mid:g} for this category. {pool_frac.note}".strip())
    values = {
        'population_density': val('population_density', pop.density),
        'mpce': val('mpce', A.MPCE_2023_24.get(state, A.MPCE_2023_24['All-India'])[pop.setting]),
        'price_level': val('price_level', A.PRICE_LEVEL_SINCE_2023_24),
        'category_share': val('category_share', cat_share_value),
        'local_share': val('local_share', cat['local_share']),
        'unmapped_factor': val('unmapped_factor', cat['unmapped_factor']),
        'floor_area_sqft': val('floor_area_sqft', cat['floor_area_sqft']),
        'sales_per_sqft_year': val('sales_per_sqft_year', cat['sales_per_sqft_year']),
        'away_in_city': val('away_in_city', cat['away_in_city']),
    }
    city_count = admin.shop_count(category) if admin is not None else None
    away_on = cat['away_in_city'].high > 0 and pop.people is not None and city_count is not None
    if pop.people is not None:
        values['city_population'] = val('city_population', pop.people)
    avg_bill = val('avg_bill', cat['avg_bill'])

    # Rivals: mapped places of the same category close enough to draw on this catchment.
    rivals = []
    attr = float(cat['floor_area_sqft'].mid)  # same-category shops get the same default size (no outlines in the data)
    for el in elements or []:
        if exclude_id is not None and el.get('id') == exclude_id:
            continue
        if category_for_tags(el.get('tags')) != category:
            continue
        c = _coords(el)
        if c and _dist_m(lat, lon, c[0], c[1]) <= 2 * radius:
            rivals.append((c[0], c[1], attr))
    base = _huff_base(lat, lon, attr, rivals, radius, A.HUFF_DECAY.mid, A.HUFF_GRID_M)

    def run(v):
        people = v['population_density'] * area_km2
        spend = v['mpce'] * v['price_level'] * v['category_share']
        local_demand = people * spend * v['local_share']
        share = base / max(1.0, v['unmapped_factor'])
        resident = local_demand * share
        away = 0.0
        if away_on:
            away = (v['city_population'] * spend * (1.0 - v['local_share']) * v['away_in_city']
                    / max(1.0, city_count * max(1.0, v['unmapped_factor'])))
        demand = resident + away
        capacity = v['floor_area_sqft'] * v['sales_per_sqft_year'] / 12.0
        return {'people': people, 'local_demand': local_demand, 'share': share, 'resident_demand': resident,
                'away_demand': away, 'demand': demand, 'local_share_used': v['local_share'],
                'capacity': capacity, 'estimate': min(demand, capacity),
                'limited_by': 'demand' if demand <= capacity else 'capacity'}

    scenarios = {}
    for s in SCENARIOS:
        v = {k: _pick(values[k], s, _DIRECTION[k]) for k in values if k != 'local_share'}
        tries = [values['local_share'].mid] if s == 'mid' else [values['local_share'].low, values['local_share'].high]
        runs = [run(dict(v, local_share=ls)) for ls in tries]
        scenarios[s] = (min if s == 'low' else max)(runs, key=lambda r: r['demand'])
    monthly = {s: scenarios[s]['estimate'] for s in SCENARIOS}
    daily = {s: monthly[s] / DAYS_PER_MONTH for s in SCENARIOS}
    mid = scenarios['mid']
    limiting = mid['limited_by']

    share_h, peak, window, opening = _hourly(cat)
    hourly_revenue = [daily['mid'] * x for x in share_h]

    customers = daily['mid'] / avg_bill.mid if avg_bill.mid else 0.0
    typical = cat['typical_customers_per_day']
    plausible = typical.low <= customers <= typical.high
    warnings = []
    if not plausible:
        msg = (f'{cat["label"]}: {customers:,.0f} customers per day is outside the typical '
               f'{typical.low:g}–{typical.high:g} ({typical.status}); confidence lowered, estimate unchanged.')
        warnings.append(msg)
        logger.warning('Implausible customers per day at %.5f,%.5f – %s', lat, lon, msg)

    key_inputs = (['population_density', 'mpce', 'category_share', 'local_share', 'unmapped_factor']
                  + (['away_in_city'] if away_on else [])
                  if limiting == 'demand' else ['floor_area_sqft', 'sales_per_sqft_year'])
    weak = [k for k in key_inputs if values[k].status in ('ASSUMPTION', 'OVERRIDE')]
    reasons = []
    if pop.confidence != 'medium':
        reasons.append(f'population is a {pop.label}')
    if pop.state is None:
        reasons.append('state unknown, so all-India spending is used')
    if weak:
        reasons.append('unsourced inputs: ' + ', '.join(k.replace('_', ' ') for k in weak))
    if cat['away_in_city'].high > 0 and not away_on:
        reasons.append('spending made elsewhere in the city is not included (no city-wide shop count yet)')
    if not plausible:
        reasons.append('customers per day outside the typical range')
    confidence = 'low' if reasons else 'medium'

    inputs = {k: _input(values[k]) for k in values}
    inputs['avg_bill'] = _input(avg_bill)
    inputs['catchment_m'] = _input(cat['catchment_m'])
    inputs['typical_customers_per_day'] = _input(typical)
    if city_count is not None:
        inputs['city_shops'] = {'low': city_count, 'mid': city_count, 'high': city_count, 'unit': 'places',
                                'status': 'SOURCED', 'source': 'osm',
                                'note': f'{cat["label"]} places mapped in all of {admin.city}'}
    inputs['mapped_competitors'] = _input(Value(len(rivals), len(rivals), len(rivals), 'places', 'SOURCED', 'osm',
                                                f'Same-category places within {2 * radius / 1000:g} km'))
    inputs['population'] = {'level': pop.level, 'label': pop.label, 'place': pop.place_name, 'state': pop.state,
                            'setting': pop.setting, 'year': pop.year, 'notes': list(pop.notes)}

    unit_text = 'per sq ft per year'
    why = {
        'population': (f"{mid['people']:,.0f} people within {radius / 1000:g} km ({pop.label}: {pop.place_name}, "
                       f"{pop.year}; {values['population_density'].mid:,.0f} people/km²)"),
        'demand': (f"Spend near home on this kind of shop: {inr_text(mid['local_demand'])}/month = people × "
                   f"₹{values['mpce'].mid:,.0f} per person ({state} {pop.setting}, HCES 2023-24) × "
                   f"{values['price_level'].mid:g} price change × {values['category_share'].mid:.2%} spent on the "
                   f"category × {values['local_share'].mid:.0%} spent locally"),
        'share': (f"This shop's share: {mid['share']:.1%} (Huff model; {len(rivals)} similar places mapped within "
                  f"{2 * radius / 1000:g} km, about {values['unmapped_factor'].mid:g}× as many assumed to exist) "
                  f"→ {inr_text(mid['resident_demand'])}/month from people nearby"),
        'away': _away_text(cat, values, mid, away_on, city_count, admin, pop),
        'size_limit': (f"Size limit: {inr_text(mid['capacity'])}/month = {values['floor_area_sqft'].mid:,.0f} sq ft "
                       f"(category default) × ₹{values['sales_per_sqft_year'].mid:,.0f} {unit_text} ÷ 12"),
        'customers_per_day': (f"≈ {customers:,.0f} customers/day at ₹{avg_bill.mid:,.0f} per bill "
                              f"(typical {typical.low:g}–{typical.high:g}, {typical.status})"),
        'limiting_factor': ('Demand is lower than the size limit, so demand sets the estimate.' if limiting == 'demand'
                            else 'The size limit is lower than demand, so shop size sets the estimate.'),
    }

    return {
        'model_version': MODEL_VERSION,
        'status': 'estimated',
        'category': category,
        'category_label': cat['label'],
        'monthly': monthly,
        'daily': daily,
        'confidence': confidence,
        'confidence_reasons': reasons,
        'limiting_factor': limiting,
        'scenarios': scenarios,
        'inputs': inputs,
        'customers_per_day': {'value': customers, 'typical': {'low': typical.low, 'high': typical.high,
                                                              'status': typical.status},
                              'plausible': plausible},
        'hourly_share': share_h,
        'hourly_revenue': hourly_revenue,
        'peak_hour': {'hour': peak, 'label': f'{_hour_label(peak)} – {_hour_label(peak + 1)}',
                      'share': share_h[peak], 'revenue': daily['mid'] * share_h[peak]},
        'best_time': f'{_hour_label(window[0])} – {_hour_label(window[-1] + 1)}',
        'best_time_hours': window,
        'opening_hours': opening,
        'weekday_multipliers': list(cat['weekday']),
        'warnings': warnings,
        'display': {'range_text': range_text(monthly['low'], monthly['high']),
                    'confidence_label': f'{confidence.capitalize()} confidence',
                    'disclaimer': DISCLAIMER},
        'why': why,
    }


def _away_text(cat, values, mid, away_on, city_count, admin, pop):
    if cat['away_in_city'].high <= 0:
        return 'Spending from elsewhere in the city: none for this kind of shop (see its local share).'
    if not away_on:
        why = ('the city-wide shop count is not available yet' if pop.people is not None
               else f'population is a {pop.label}, not a city')
        return f'Spending from elsewhere in the city: not included, because {why}. The estimate may be low.'
    away_frac = (1 - values['local_share'].mid) * values['away_in_city'].mid
    return (f"Spending from elsewhere in the city: {inr_text(mid['away_demand'])}/month = "
            f"{values['city_population'].mid:,.0f} people in {pop.place_name} × spend on the category × "
            f"{away_frac:.0%} spent away from home at this kind of shop (ASSUMPTION), shared evenly among "
            f"{city_count:,} mapped places in {admin.city} × {values['unmapped_factor'].mid:g} for unmapped ones. "
            'A busy area may draw more than this city average; that is not modelled.')


def estimate_place(element, elements, admin: AdminArea | None = None, overrides=None):
    """Estimate for an existing OSM place; it is not counted as its own competitor."""
    category = category_for_tags((element or {}).get('tags'))
    c = _coords(element or {})
    if category is None or c is None:
        return not_estimated('This kind of place is not a shop or restaurant, so no sales estimate is made.', category)
    est = estimate_site(category, c[0], c[1], elements, admin=admin, overrides=overrides, exclude_id=element.get('id'))
    est['place'] = (element.get('tags') or {}).get('name')
    return est
