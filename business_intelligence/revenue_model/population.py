"""
Population density around a point: lookup_population() is the only entry point, so a gridded
source (e.g. WorldPop) can replace the Census table later without changing the revenue engine.

Order:
  1. city / town average – Census 2011 A-4 (area and persons of the named town), projected to the
     current year with the state's projected urban growth (ASSUMPTION: the projections are state-level);
  2. district average – the district's listed towns of 50,000+ (A-4) combined; wide range, low confidence;
  3. generic urban / rural density – ASSUMPTION, low confidence.
The result says which one was used ('city average', 'district average', …) so it never reads as
street-level data.
"""
import csv
import functools
import re
from dataclasses import dataclass, field

from . import assumptions as A
from .assumptions import Value


@dataclass(frozen=True)
class AdminArea:
    """Where a point is: from a reverse geocode (OSM Nominatim) or given by the caller."""
    state: str | None = None
    district: str | None = None
    city: str | None = None
    settlement: str | None = None   # 'city' | 'town' | 'village' | None
    source: str = 'given'
    # ((category, mapped shops in the whole city), ...) from one cached Overpass count; None = not known yet.
    city_shops: tuple | None = None

    def shop_count(self, category):
        return dict(self.city_shops or ()).get(category)


@dataclass(frozen=True)
class PopulationEstimate:
    level: str                  # 'city' | 'district' | 'generic'
    label: str                  # 'city average' | 'district average' | 'generic urban density' | …
    place_name: str
    state: str | None
    setting: str                # 'urban' | 'rural'
    density: Value              # people per km²
    year: int
    confidence: str             # 'medium' | 'low'
    notes: tuple = field(default_factory=tuple)
    people: Value | None = None  # whole-city population (city level only), for spending made away from home


_STATE_ALIASES = {
    'nct of delhi': 'Delhi', 'delhi': 'Delhi', 'new delhi': 'Delhi', 'jammu and kashmir': 'Jammu & Kashmir',
    'andaman and nicobar islands': 'Andaman & Nicobar Islands', 'orissa': 'Odisha', 'pondicherry': 'Puducherry',
    'dadra and nagar haveli and daman and diu': 'Dadra & Nagar Haveli and Daman & Diu',
    'dadra and nagar haveli': 'Dadra & Nagar Haveli and Daman & Diu', 'daman and diu': 'Dadra & Nagar Haveli and Daman & Diu',
    'uttaranchal': 'Uttarakhand',
}
# Common / renamed city names -> the Census 2011 A-4 name.
_CITY_ALIASES = {
    'bengaluru': 'bbmp', 'bangalore': 'bbmp', 'brihatbengaluru': 'bbmp', 'bruhatbengaluru': 'bbmp',
    # Greater Bengaluru Authority's five corporations (2025) all lie inside the 2011 BBMP area.
    'bengalurucentral': 'bbmp', 'bengalurueast': 'bbmp', 'bengaluruwest': 'bbmp', 'bengalurunorth': 'bbmp',
    'bengalurusouth': 'bbmp', 'mumbai': 'greatermumbai',
    'bombay': 'greatermumbai', 'delhi': 'delhimunicipal', 'newdelhi': 'delhimunicipal', 'ahmedabad': 'ahmadabad',
    'mysuru': 'mysore', 'mangaluru': 'mangalore', 'belagavi': 'belgaum', 'hubballi': 'hublidharwad',
    'dharwad': 'hublidharwad', 'kalaburagi': 'gulbarga', 'vijayapura': 'bijapur', 'shivamogga': 'shimoga',
    'tumakuru': 'tumkur', 'ballari': 'bellary', 'gurugram': 'gurgaon', 'prayagraj': 'allahabad',
    'puducherry': 'pondicherry', 'kochi': 'kochi', 'cochin': 'kochi', 'thiruvananthapuram': 'thiruvananthapuram',
    'trivandrum': 'thiruvananthapuram', 'vadodara': 'vadodara', 'baroda': 'vadodara', 'visakhapatnam': 'greatervisakhapatnam',
    'calcutta': 'kolkata', 'madras': 'chennai', 'poona': 'pune',
}
_DISTRICT_ALIASES = {
    'bengaluruurban': 'bangalore', 'bangaloreurban': 'bangalore', 'mysuru': 'mysore', 'belagavi': 'belgaum',
    'kalaburagi': 'gulbarga', 'mumbaisuburban': 'mumbai', 'mumbaicity': 'mumbai',
}
_DROP_WORDS = re.compile(r'\b(city corporation|municipal corporation|corporation|municipality|mahanagara palike|'
                         r'nagar nigam|nagar palika|city|m corp|m cl|cmc|tmc|ct)\b')


def _key(name):
    s = _DROP_WORDS.sub(' ', str(name or '').lower().replace('.', ' '))
    return re.sub(r'[^a-z]', '', s)


def canonical_state(name):
    if not name:
        return None
    low = str(name).strip().lower().replace('&', 'and')
    if low in _STATE_ALIASES:
        return _STATE_ALIASES[low]
    for state in A.MPCE_2023_24:
        if state.lower().replace('&', 'and') == low:
            return state
    return None


@functools.lru_cache(maxsize=1)
def _towns():
    rows = []
    with open(A.DATA_DIR / 'census2011_towns.csv', newline='') as f:
        for r in csv.DictReader(f):
            area, pop = float(r['area_km2']), int(r['pop_2011'])
            if area <= 0 or pop <= 0:
                continue
            rows.append({'name': r['name'], 'key': _key(r['name']), 'district': r['district'],
                         'district_key': _key(r['district']), 'kind': r['kind'], 'area': area, 'pop': pop})
    return rows


def _match_town(admin):
    names = [admin.city] if admin.city else []
    keys = []
    for n in names:
        k = _key(n)
        keys += [k, _CITY_ALIASES.get(k, k)]
    keys = [k for k in dict.fromkeys(keys) if len(k) >= 3]
    if not keys:
        return None
    district_key = _DISTRICT_ALIASES.get(_key(admin.district), _key(admin.district)) if admin.district else None
    cands = [t for t in _towns() if t['key'] in keys and t['kind'] == 'town']
    if district_key:
        in_district = [t for t in cands if t['district_key'] == district_key]
        cands = in_district or cands
    return max(cands, key=lambda t: t['pop']) if cands else None


def _match_district(admin):
    if not admin.district:
        return None
    k = _key(admin.district)
    k = _DISTRICT_ALIASES.get(k, k)
    towns = [t for t in _towns() if t['district_key'] == k and t['kind'] == 'town']
    if not towns:
        return None
    return {'name': admin.district, 'area': sum(t['area'] for t in towns), 'pop': sum(t['pop'] for t in towns),
            'towns': len(towns)}


def _scaled(spread, mid, unit='people/km²'):
    return Value(mid * spread.low, mid, mid * spread.high, unit, 'DERIVED', 'census_2011_a4')


def lookup_population(lat, lon, admin: AdminArea | None, year=None) -> PopulationEstimate:
    """Density (people/km²) to use around (lat, lon). `lat`/`lon` are kept for a gridded source later."""
    year = year or A.projection_year()
    admin = admin or AdminArea()
    state = canonical_state(admin.state)
    rural = admin.settlement == 'village'
    setting = 'rural' if rural else 'urban'

    if not rural:
        town = _match_town(admin)
        if town:
            growth = A.urban_growth(state or 'All-India', year)
            mid = town['pop'] / town['area'] * growth
            spread = A.Value(A.CITY_DENSITY_SPREAD.low * A.CITY_GROWTH_STEP.low, 1.0,
                             A.CITY_DENSITY_SPREAD.high * A.CITY_GROWTH_STEP.high, '×', 'ASSUMPTION')
            notes = (f"Census 2011: {town['pop']:,} people on {town['area']:,.1f} km² ({town['name']}).",
                     f"ASSUMPTION: grown to {year} at {state or 'all-India'}'s projected urban rate (×{growth:.3f}).")
            people_mid = town['pop'] * growth
            people = Value(people_mid * A.CITY_GROWTH_STEP.low, people_mid, people_mid * A.CITY_GROWTH_STEP.high,
                           'people', 'DERIVED', 'census_2011_a4',
                           f"{town['name']}: Census 2011 {town['pop']:,} grown to {year} (×{growth:.3f}, ASSUMPTION)")
            return PopulationEstimate('city', 'city average', town['name'], state, setting, _scaled(spread, mid), year,
                                      'medium' if state else 'low', notes, people)
        district = _match_district(admin)
        if district:
            growth = A.urban_growth(state or 'All-India', year)
            mid = district['pop'] / district['area'] * growth
            notes = (f"Census 2011: {district['towns']} listed towns in {district['name']} district combined.",
                     f"ASSUMPTION: grown to {year} at {state or 'all-India'}'s projected urban rate (×{growth:.3f}); "
                     'wide range because the point may not be in one of those towns.')
            return PopulationEstimate('district', 'district average', district['name'], state, setting,
                                      _scaled(A.DISTRICT_DENSITY_SPREAD, mid), year, 'low', notes)
        return PopulationEstimate('generic', 'generic urban density (no city match)', admin.city or 'unknown place',
                                  state, setting, A.UNKNOWN_URBAN_DENSITY, year, 'low',
                                  ('ASSUMPTION: no Census town matched this location.',))
    return PopulationEstimate('generic', 'generic rural density', admin.city or admin.district or 'rural area', state,
                              setting, A.RURAL_DENSITY, year, 'low', ('ASSUMPTION: generic rural density.',))
