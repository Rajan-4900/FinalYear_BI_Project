"""Named places of one kind around a point, for the chatbot ("cafes near Indiranagar")."""
from .analysis import elements_within

LIMIT = 8
_KEYS = ('shop', 'amenity', 'leisure', 'tourism', 'railway', 'public_transport', 'highway')

# Keys match KINDS in static/js/chat-map.js.
KINDS = {key: frozenset(values.split()) for key, values in {
    'cafe': 'cafe coffee tea',
    'bakery': 'bakery confectionery pastry',
    'restaurant': 'restaurant fast_food food_court',
    'pharmacy': 'pharmacy chemist medical_supply',
    'hospital': 'hospital clinic doctors',
    'grocery': 'supermarket convenience greengrocer grocery general',
    'clothing': 'clothes boutique fabric tailor',
    'electronics': 'electronics mobile_phone computer hifi',
    'salon': 'beauty hairdresser massage',
    'gym': 'fitness_centre sports_centre',
    'hotel': 'hotel hostel guest_house motel',
    'mall': 'mall department_store',
    'bank': 'bank atm',
    'school': 'school college university kindergarten',
    'fuel': 'fuel',
    'park': 'park playground',
    'worship': 'place_of_worship',
    'cinema': 'cinema theatre',
    'transit': 'bus_stop bus_station station',
}.items()}


def nearby_places(elements, lat, lon, kind, radius_m):
    """(nearest named places, number of named places) of `kind` within the radius."""
    wanted, seen, found = KINDS[kind], set(), []
    for el in sorted(elements_within(elements, lat, lon, radius_m), key=lambda e: e['distance_m']):
        tags = el.get('tags') or {}
        name = (tags.get('name:en') or tags.get('name') or '').strip()
        if not name or not any(tags.get(k) in wanted for k in _KEYS):
            continue
        center = el.get('center') or {}
        e_lat, e_lon = float(el.get('lat', center.get('lat'))), float(el.get('lon', center.get('lon')))
        spot = (name.lower(), round(e_lat, 3), round(e_lon, 3))   # one shop mapped as both a point and a building
        if spot in seen:
            continue
        seen.add(spot)
        found.append({'name': name[:120], 'lat': e_lat, 'lon': e_lon, 'distance_m': el['distance_m'],
                      'address': ', '.join(filter(None, (tags.get('addr:street'), tags.get('addr:suburb'))))[:120]})
    return found[:LIMIT], len(found)
