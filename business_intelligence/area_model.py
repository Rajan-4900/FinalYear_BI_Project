"""
Which business categories does an area support? Trained on real OpenStreetMap data.

For each category the model answers "would an area with these surroundings normally have one
within 1 km?" from counts of the *other* places within 1 km and all places 1-2 km away. The
category's own count within 1 km is hidden from it, in training and here, so it cannot just look
up the answer. Below CONFIDENT it says 'unsure'.

It measures agreement with what is mapped, not whether a new business would succeed.
Training, evaluation and data: manage.py train_area_model, docs/AREA_MODEL.md.
"""
import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np

DATA_DIR = Path(__file__).resolve().parent / 'area_model_data'
MODEL_PATH = DATA_DIR / 'model.json'
INNER_M, OUTER_M = 1000, 2000
MIN_PLACES = 10     # areas with fewer mapped places within 1 km are outside the training data
CONFIDENT = 0.75    # fixed on the development cities before the test cities were scored

# category: (business name used across the site, OSM shop/amenity/leisure values)
CATEGORIES = {
    'food': ('Restaurant', 'restaurant fast_food food_court bar pub ice_cream'),
    'cafe': ('Cafe', 'cafe coffee tea bakery confectionery pastry'),
    'grocery': ('Grocery Store', 'supermarket convenience greengrocer grocery general dairy butcher'),
    'pharmacy': ('Pharmacy', 'pharmacy chemist medical_supply'),
    'clothing': ('Clothing Store', 'clothes shoes boutique tailor fabric jewelry fashion_accessories bag'),
    'electronics': ('Electronics Store', 'electronics mobile_phone computer hifi'),
    'beauty': ('Salon', 'beauty hairdresser cosmetics massage'),
    'fitness': ('Gym', 'fitness_centre sports_centre dance'),
    'vehicle': ('Auto Repair Shop', 'car_repair motorcycle_repair car motorcycle car_parts tyres bicycle motorcycle_parts'),
    'hardware': ('Hardware Store', 'hardware doityourself paint furniture electrical houseware trade'),
    'stationery': ('Stationery Shop', 'books stationery copyshop newsagent'),
}
_CONTEXT = {
    'clinic': 'clinic doctors dentist hospital',
    'bank': 'bank atm',
    'school': 'school college university library kindergarten',
    'worship': 'place_of_worship',
    'hotel': 'hotel guest_house hostel attraction museum',
    'fuel': 'fuel',
    'park': 'park playground',
}
KINDS = [*CATEGORIES, *_CONTEXT, 'office', 'transit', 'othershop', 'other']
_KIND_OF = {value: KINDS.index(kind)
            for kind, values in [*((k, v[1]) for k, v in CATEGORIES.items()), *_CONTEXT.items()]
            for value in values.split()}


def kind_of(tags):
    """Index into KINDS for one OSM element."""
    for key in ('shop', 'amenity', 'leisure', 'tourism'):
        if tags.get(key) in _KIND_OF:
            return _KIND_OF[tags[key]]
    if tags.get('office'):
        return KINDS.index('office')
    if tags.get('railway') or tags.get('public_transport') or tags.get('highway') == 'bus_stop':
        return KINDS.index('transit')
    return KINDS.index('othershop' if tags.get('shop') else 'other')


def to_points(elements):
    """(lat array, lon array, kind array) of the elements that have coordinates."""
    rows = []
    for el in elements or []:
        center = el.get('center') or {}
        lat, lon = el.get('lat', center.get('lat')), el.get('lon', center.get('lon'))
        if lat is not None and lon is not None:
            rows.append((float(lat), float(lon), kind_of(el.get('tags') or {})))
    table = np.array(rows, dtype=float).reshape(-1, 3)
    return table[:, 0], table[:, 1], table[:, 2].astype(int)


def count_kinds(lat, lon, points):
    """2 x len(KINDS) counts: within INNER_M, and between INNER_M and OUTER_M."""
    lats, lons, kinds = points
    dy = (lats - lat) * 111320.0
    dx = (lons - lon) * 111320.0 * math.cos(math.radians(lat))
    dist = np.hypot(dx, dy)
    return np.stack([np.bincount(kinds[dist <= INNER_M], minlength=len(KINDS)),
                     np.bincount(kinds[(dist > INNER_M) & (dist <= OUTER_M)], minlength=len(KINDS))])


def features(counts, category):
    """Model inputs for one category from an (n, 2, kinds) count array; its own inner count is hidden."""
    counts = np.array(counts, dtype=float)
    counts[:, 0, KINDS.index(category)] = 0
    return np.log1p(np.concatenate([counts.reshape(len(counts), -1), counts.sum(2),
                                    (counts[:, 0] > 0).sum(1, keepdims=True)], axis=1))


@lru_cache(maxsize=1)
def load_model():
    return json.loads(MODEL_PATH.read_text())


def assess_area(lat, lon, elements):
    """
    One row per category, best opportunity first, or None when too few places are mapped.

    `elements` must cover 2 km around the point with every tag the site fetches. Order: categories
    the model is confident the area supports, fewest existing outlets first compared with similar
    supporting areas; then the unsure ones; then the unlikely ones. The order is a rule of thumb;
    only `verdict` has a measured accuracy.
    """
    counts = count_kinds(float(lat), float(lon), to_points(elements))
    if counts[0].sum() < MIN_PLACES:
        return None
    rows = []
    for category, weights in load_model()['categories'].items():
        x = (features(counts[None], category)[0] - weights['mean']) / weights['scale']
        probability = 1 / (1 + math.exp(-float(np.dot(x, weights['coef']) + weights['intercept'])))
        verdict = ('supported' if probability >= CONFIDENT else
                   'unlikely' if probability <= 1 - CONFIDENT else 'unsure')
        existing = int(counts[0, KINDS.index(category)])
        rows.append({'category': category, 'business': CATEGORIES[category][0], 'probability': round(probability, 3),
                     'verdict': verdict, 'existing_within_1km': existing,
                     '_supply': existing / weights['typical_count']})
    rank = {'supported': 0, 'unsure': 1, 'unlikely': 2}
    rows.sort(key=lambda r: (rank[r['verdict']], r['_supply'] if r['verdict'] == 'supported' else -r['probability']))
    for row in rows:
        del row['_supply']
    return rows
