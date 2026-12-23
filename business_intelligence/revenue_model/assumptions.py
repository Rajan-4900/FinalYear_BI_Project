"""
Every number the revenue estimate uses, in one place.

Each value has a low, mid and high figure and a status:
  SOURCED     taken from the publication named in SOURCES (source key, year, link);
  DERIVED     calculated from SOURCED figures (the note shows how);
  ASSUMPTION  a cautious planning figure with no source found. It is listed in the
              docs and widens the revenue range.
The estimate's low / high runs use the low / high figures, so weaker data gives a wider range.
Never add a source here that you have not checked.
"""
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / 'data'


@dataclass(frozen=True)
class Value:
    low: float
    mid: float
    high: float
    unit: str
    status: str            # SOURCED | DERIVED | ASSUMPTION
    source: str = ''       # key into SOURCES (SOURCED / DERIVED, or the anchor of an ASSUMPTION)
    note: str = ''

    def as_dict(self):
        src = SOURCES.get(self.source) or {}
        return {'low': self.low, 'mid': self.mid, 'high': self.high, 'unit': self.unit, 'status': self.status,
                'source': src.get('title', ''), 'year': src.get('year', ''), 'url': src.get('url', ''),
                'note': self.note}


def A(low, mid, high, unit, note='', source=''):
    """An ASSUMPTION."""
    return Value(low, mid, high, unit, 'ASSUMPTION', source, note)


SOURCES = {
    'hces_2023_24': {
        'title': 'Household Consumption Expenditure Survey 2023-24: Fact Sheet (MoSPI, NSO). Statement 7 '
                 '(average MPCE by State/UT, without imputation) and Statements 5 & 6 (item-group shares)',
        'year': '2023-24 (published Dec 2024)',
        'url': 'https://mospi.gov.in/sites/default/files/publication_reports/HCES%20FactSheet%202023-24.pdf'},
    'census_2011_a4': {
        'title': 'Census of India 2011, Table A-4: Towns and urban agglomerations classified by population '
                 'size class (Class I and Class II), area in km² and persons',
        'year': '2011',
        'url': 'https://censusindia.gov.in/nada/index.php/catalog/42876'},
    'tgpp_2019': {
        'title': 'Population Projections for India and States 2011-2036, Report of the Technical Group on '
                 'Population Projections (National Commission on Population, MoHFW), Tables 8 and 9',
        'year': 'Nov 2019',
        'url': 'https://nhm.gov.in/New_Updates_2018/Report_Population_Projection_2019.pdf'},
    'dmart_fy26': {
        'title': 'Avenue Supermarts (DMart) FY26: revenue per sq ft of retail area ₹33,422 (annualised), '
                 '500 stores, 20.6 million sq ft retail area (company FY26 sustainability report, as reported)',
        'year': 'FY2025-26',
        'url': 'https://scanx.trade/stock-market-news/companies/avenue-supermarts-dmart-files-fy26-sustainability-report-with-key-esg-metrics/46362902'},
    'medplus_fy25': {
        'title': 'MedPlus Health Services FY25: revenue from operations ₹6,136 crore, 4,712 stores on 31 Mar 2025 '
                 '(results coverage); average store size 529 sq ft (Q1 FY25 earnings call)',
        'year': 'FY2024-25',
        'url': 'https://telanganatoday.com/hyderabad-based-medplus-sees-12-per-cent-rise-in-net-profit-in-q4-of-fy25'},
    'starbucks_fy25': {
        'title': 'Tata Starbucks FY25: revenue from operations ₹1,277 crore, 479 stores (Tata Consumer annual '
                 'report, as reported)',
        'year': 'FY2024-25',
        'url': 'https://www.outlookbusiness.com/corporate/tata-starbucks-fy25-losses-widen-to-rs-1357-crore-revenue-rises-5-to-rs-1277-crore'},
    'jubilant_ads': {
        'title': "Jubilant FoodWorks: Domino's India mature-store average daily sales ₹85,959 (company filing)",
        'year': 'FY2024-25',
        'url': 'https://bseindia.com/xml-data/corpfiling/AttachHis/d3d3e65d-4f62-47c5-a7b4-5dbce02618fd.pdf'},
    'vmart_fy25': {
        'title': 'V-Mart Retail FY25 revenue per sq ft per year ₹9,296 (Nirmal Bang broker estimate, 4QFY25 '
                 'result update)',
        'year': 'FY2024-25',
        'url': 'https://www.nirmalbang.com/Upload/V-Mart-Retail---4QFY25-Result-Update---06-May-2025.pdf'},
    'kirana_aov': {
        'title': 'Neighbourhood kirana average order value ₹100-200 (JM Financial, Feb 2024, as cited by Dezerv)',
        'year': '2024',
        'url': 'https://www.dezerv.in/blog/the-91-market-share-shocker-why-indias-600-billion-grocery-economy-still-belongs-to-kiranas/'},
    'kirana_share': {
        'title': "Kiranas hold about 91% of India's grocery market (Dezerv industry note)",
        'year': '2025',
        'url': 'https://www.dezerv.in/blog/the-91-market-share-shocker-why-indias-600-billion-grocery-economy-still-belongs-to-kiranas/'},
}

# ---------------------------------------------------------------- spending (HCES 2023-24)
# Statement 7: average MPCE (₹ per person per 30 days), WITHOUT imputation of free items –
# the money households actually pay, which is what shops can receive.
_MPCE_TABLE = {
    'Andhra Pradesh': (5327, 7182), 'Arunachal Pradesh': (5995, 9832), 'Assam': (3793, 6794),
    'Bihar': (3670, 5080), 'Chhattisgarh': (2739, 4927), 'Delhi': (7400, 8534), 'Goa': (8048, 9726),
    'Gujarat': (4116, 7175), 'Haryana': (5377, 8428), 'Himachal Pradesh': (5825, 9223),
    'Jharkhand': (2946, 5393), 'Karnataka': (4903, 8076), 'Kerala': (6611, 7783),
    'Madhya Pradesh': (3441, 5538), 'Maharashtra': (4145, 7363), 'Manipur': (4531, 5945),
    'Meghalaya': (3852, 7839), 'Mizoram': (5963, 8709), 'Nagaland': (5155, 8022), 'Odisha': (3357, 5825),
    'Punjab': (5817, 7359), 'Rajasthan': (4510, 6574), 'Sikkim': (9377, 13927), 'Tamil Nadu': (5701, 8165),
    'Telangana': (5435, 8978), 'Tripura': (6259, 8034), 'Uttar Pradesh': (3481, 5395),
    'Uttarakhand': (5003, 7486), 'West Bengal': (3620, 5775), 'Andaman & Nicobar Islands': (7771, 10453),
    'Chandigarh': (8857, 13425), 'Dadra & Nagar Haveli and Daman & Diu': (4311, 6837),
    'Jammu & Kashmir': (4774, 6327), 'Ladakh': (5010, 7533), 'Lakshadweep': (6350, 6377),
    'Puducherry': (7598, 8637), 'All-India': (4122, 6996),
}
MPCE_2023_24 = {
    state: {'rural': Value(r, r, r, '₹/person/month', 'SOURCED', 'hces_2023_24', f'{state}, rural, 2023-24'),
            'urban': Value(u, u, u, '₹/person/month', 'SOURCED', 'hces_2023_24', f'{state}, urban, 2023-24')}
    for state, (r, u) in _MPCE_TABLE.items()
}

# MPCE is in 2023-24 rupees; shops are estimated in today's rupees.
PRICE_LEVEL_SINCE_2023_24 = A(1.00, 1.06, 1.12, '×', 'Price change from 2023-24 to now (no CPI series bundled).')

# Statements 5 (rural) and 6 (urban): % share of each item group in MPCE, 2023-24.
HCES_SHARES = {
    #                                rural   urban
    'cereal':                       (4.97,  3.74),
    'cereal substitutes':           (0.02,  0.02),
    'gram':                         (0.26,  0.18),
    'pulses':                       (1.78,  1.22),
    'sugar & salt':                 (0.89,  0.57),
    'milk & milk products':         (8.44,  7.19),
    'vegetables':                   (6.03,  4.12),
    'fruits (fresh)':               (2.66,  2.61),
    'fruits (dry)':                 (1.19,  1.26),
    'egg, fish & meat':             (4.92,  3.56),
    'edible oil':                   (2.77,  1.82),
    'spices':                       (3.27,  2.30),
    'beverages, processed food':    (9.84, 11.09),   # includes purchased cooked meals
    'toilet articles & household consumables': (5.20, 5.15),
    'medical (non-hospitalisation)': (4.58, 3.89),
    'consumer services excl. conveyance': (5.25, 5.72),  # includes tailoring charges
    'entertainment':                (1.02,  1.77),
    'clothing & bedding':           (5.67,  4.80),
    'footwear':                     (0.96,  0.86),
    'durable goods':                (6.48,  6.87),
    'education':                    (3.24,  5.97),
}
_GROCERY_GROUPS = ('cereal', 'cereal substitutes', 'gram', 'pulses', 'sugar & salt', 'milk & milk products',
                   'vegetables', 'fruits (fresh)', 'fruits (dry)', 'egg, fish & meat', 'edible oil', 'spices',
                   'toilet articles & household consumables')


def hces_share(groups, setting):
    """Fraction of MPCE (0-1) spent on the item groups, for 'urban' or 'rural'."""
    i = 1 if setting == 'urban' else 0
    return sum(HCES_SHARES[g][i] for g in groups) / 100.0


# ---------------------------------------------------------------- population
_PROJ = json.loads((DATA_DIR / 'population_projections_2011_2036.json').read_text())

# HCES / OSM state names -> projection table names.
_PROJ_NAMES = {
    'Delhi': 'NCT OF DELHI', 'Jammu & Kashmir': 'JAMMU & KASHMIR', 'Andaman & Nicobar Islands': 'ANDAMAN & NICOBAR ISLANDS',
    'Dadra & Nagar Haveli and Daman & Diu': ('DADRA & NAGAR HAVELI', 'DAMAN & DIU'), 'All-India': 'INDIA',
}


def projection_year(today=None):
    """The current year, within the projection's 2011-2036 coverage."""
    year = (today or date.today()).year
    return max(2011, min(2036, year))


def _proj(table, state, year):
    names = _PROJ_NAMES.get(state, state.upper())
    names = names if isinstance(names, tuple) else (names,)
    total = 0
    for n in names:
        series = _PROJ[table].get(n)
        if series is None:
            return None
        total += series[str(year)]
    return total


def urban_growth(state, year=None):
    """Projected urban population in `year` ÷ 2011 for the state (all-India if unknown)."""
    year = year or projection_year()
    a, b = _proj('urban', state, 2011), _proj('urban', state, year)
    if not a or b is None:
        a, b = _proj('urban', 'All-India', 2011), _proj('urban', 'All-India', year)
    return b / a


def rural_growth(state, year=None):
    year = year or projection_year()
    def rural(y, s):
        t, u = _proj('total', s, y), _proj('urban', s, y)
        return None if t is None or u is None else t - u
    a, b = rural(2011, state), rural(year, state)
    if not a or b is None:
        a, b = rural(2011, 'All-India'), rural(year, 'All-India')
    return b / a


# A city's 2011 density is projected with its STATE's urban growth: the projections stop at state level.
CITY_GROWTH_STEP = A(0.85, 1.0, 1.15, '×', 'City grows at its state\'s projected urban rate (projections are state-level only).',
                     source='tgpp_2019')
# The city average spread over the city: a street can be denser or emptier than the average.
CITY_DENSITY_SPREAD = A(0.70, 1.0, 1.30, '×', 'Range around the city-average density.')
DISTRICT_DENSITY_SPREAD = A(0.35, 1.0, 1.40, '×', 'District fallback: average of the district\'s listed towns; wide range.')
UNKNOWN_URBAN_DENSITY = A(1500, 6000, 15000, 'people/km²', 'No city or district match: generic urban density.')
RURAL_DENSITY = A(150, 450, 1200, 'people/km²', 'Village or rural area: generic rural density.')

# ---------------------------------------------------------------- Huff model
HUFF_DECAY = A(2.0, 2.0, 2.0, 'exponent', 'Distance decay λ in attractiveness ÷ distance^λ (classic Huff values are 1.5-2).')
HUFF_GRID_M = 200          # spacing of the population grid inside the catchment (model setting, not data)
HUFF_MIN_DISTANCE_M = 50   # nearest a customer is assumed to live (model setting)

DISCLAIMER = 'Estimated from public data. Not based on actual shop sales.'

# ---------------------------------------------------------------- categories
# Weekday multipliers (Mon..Sun), each averaging exactly 1.0.
_FOOTFALL = [0.875, 0.875, 0.875, 0.875, 1.05, 1.25, 1.20]
_FLAT = [1.0] * 7
_GYM = [1.1, 1.1, 1.1, 1.1, 1.0, 0.85, 0.75]


def _hours(open_h, close_h, peaks):
    """Relative weight per open hour (close_h exclusive). `peaks` = {hour: weight}; other open hours weigh 1."""
    return {h: float(peaks.get(h, 1.0)) for h in range(open_h, close_h)}


# Of the spending NOT made near home (1 − local share): the part spent at shops of the same kind
# elsewhere in the city (the rest is online, out of town or another kind of seller). All ASSUMPTION.
AWAY_EATING_OUT = A(0.60, 0.80, 0.95, 'share of the rest', 'Eating out away from home is mostly at other '
                    'places in the city: near work, malls, outings.')
AWAY_SHOPPING = A(0.30, 0.50, 0.70, 'share of the rest', 'The rest is split between shops elsewhere in the city '
                  '(markets, malls) and online or out-of-town buying.')
AWAY_SERVICES = A(0.50, 0.70, 0.90, 'share of the rest', 'Services used near work or elsewhere in the city.')
AWAY_MEDICAL = A(0.20, 0.40, 0.60, 'share of the rest', 'The rest is mostly online and hospital pharmacies.')
AWAY_NONE = A(0.0, 0.0, 0.0, 'share of the rest', 'Local share is a channel share here (kiranas vs vendors / '
              'modern trade), so the rest goes to other kinds of seller, already counted in their own category.')


def _cat(label, pool, pool_fraction, local_share, catchment_m, unmapped, floor, psf, bill, customers,
         hours, weekday, pool_status='DERIVED', away=None):
    return {'label': label, 'pool': pool, 'pool_fraction': pool_fraction, 'local_share': local_share,
            'away_in_city': away or AWAY_SHOPPING,
            'catchment_m': catchment_m, 'unmapped_factor': unmapped, 'floor_area_sqft': floor,
            'sales_per_sqft_year': psf, 'avg_bill': bill, 'typical_customers_per_day': customers,
            'hours': hours, 'weekday': weekday, 'pool_status': pool_status}


SQFT, PSF, BILL, CUST = 'sq ft', '₹/sq ft/year', '₹ per bill', 'customers/day'
EATING_OUT = ('beverages, processed food',)

CATEGORIES = {
    'convenience': _cat(
        'Kirana / convenience store', _GROCERY_GROUPS, Value(1, 1, 1, '×', 'DERIVED', 'hces_2023_24',
                                                            'Grocery groups + toilet/household consumables'),
        A(0.70, 0.80, 0.91, 'share', 'Share of grocery spend at kiranas; 91% is the industry figure, lowered for '
          'street vendors and weekly markets.', 'kirana_share'),
        A(500, 500, 500, 'm', 'Walking catchment'), A(2.0, 3.0, 5.0, '×', 'Kiranas are heavily under-mapped in OSM.'),
        A(150, 300, 600, SQFT), A(8000, 15000, 25000, PSF),
        Value(100, 150, 200, BILL, 'SOURCED', 'kirana_aov', 'JM Financial range ₹100-200; mid is the midpoint'),
        A(50, 130, 400, CUST, 'Unverified industry estimate of ~3,950 orders/month (~130/day) not used as a source.'),
        _hours(7, 22, {8: 1.6, 9: 1.6, 10: 1.2, 13: 0.7, 14: 0.6, 15: 0.6, 18: 1.6, 19: 1.8, 20: 1.6}), _FOOTFALL, away=AWAY_NONE),
    'supermarket': _cat(
        'Supermarket', _GROCERY_GROUPS, Value(1, 1, 1, '×', 'DERIVED', 'hces_2023_24',
                                              'Grocery groups + toilet/household consumables'),
        A(0.03, 0.06, 0.10, 'share', 'Modern-trade share of grocery spend.'),
        A(2500, 2500, 2500, 'm', 'Short drive / bus catchment'), A(1.1, 1.3, 1.8, '×'),
        A(2000, 5000, 15000, SQFT, 'Neighbourhood supermarket; DMart\'s average (≈41,200 sq ft, FY26) is far larger.',
          'dmart_fy26'),
        A(8000, 15000, 33422, PSF, 'High = DMart FY26 ₹33,422/sq ft/year, a national-leader benchmark, not a normal shop.',
          'dmart_fy26'),
        A(400, 800, 1500, BILL), A(150, 600, 3000, CUST),
        _hours(9, 22, {10: 0.7, 11: 0.8, 17: 1.3, 18: 1.6, 19: 1.8, 20: 1.7, 21: 1.2}), _FOOTFALL, away=AWAY_NONE),
    'restaurant': _cat(
        'Restaurant', EATING_OUT, A(0.20, 0.30, 0.40, 'share of group', 'Share of "beverages, processed food incl. '
                                                                         'purchased cooked meals" spent at restaurants.'),
        A(0.60, 0.80, 0.90, 'share', 'Spent with restaurants inside the catchment (incl. delivery from them).'),
        A(1500, 1500, 1500, 'm'), A(1.2, 1.5, 2.5, '×'),
        A(800, 1500, 3000, SQFT), A(6000, 10000, 18000, PSF), A(300, 600, 1200, BILL), A(30, 120, 600, CUST),
        _hours(11, 23, {12: 1.6, 13: 2.6, 14: 2.0, 15: 0.6, 16: 0.4, 17: 0.5, 18: 0.9, 19: 1.8, 20: 2.8, 21: 2.6, 22: 1.4}),
        _FOOTFALL, pool_status='ASSUMPTION', away=AWAY_EATING_OUT),
    'cafe': _cat(
        'Café', EATING_OUT, A(0.03, 0.06, 0.10, 'share of group', 'Share of the eating-out group spent at cafés.'),
        A(0.60, 0.80, 0.90, 'share'), A(1000, 1000, 1000, 'm'), A(1.2, 1.5, 2.5, '×'),
        A(400, 800, 1500, SQFT),
        A(4000, 8000, 17800, PSF, 'High ≈ Tata Starbucks FY25 ₹2.67 crore per store ÷ an assumed 1,500 sq ft.',
          'starbucks_fy25'),
        A(150, 300, 500, BILL), A(30, 150, 500, CUST),
        _hours(8, 23, {9: 1.2, 10: 1.6, 11: 1.6, 12: 1.2, 16: 1.3, 17: 1.8, 18: 1.9, 19: 1.6, 22: 0.6}), _FOOTFALL,
        pool_status='ASSUMPTION', away=AWAY_EATING_OUT),
    'fast_food': _cat(
        'Fast food', EATING_OUT, A(0.08, 0.15, 0.22, 'share of group'),
        A(0.60, 0.80, 0.90, 'share'), A(1000, 1000, 1000, 'm'), A(1.2, 1.5, 2.5, '×'),
        A(300, 600, 1200, SQFT),
        A(6000, 12000, 26000, PSF, "High ≈ Domino's mature-store ADS ₹85,959 × 365 ÷ an assumed 1,200 sq ft.",
          'jubilant_ads'),
        A(150, 300, 500, BILL), A(50, 200, 800, CUST),
        _hours(11, 24, {12: 1.4, 13: 2.0, 14: 1.4, 16: 0.6, 17: 0.7, 19: 1.6, 20: 2.2, 21: 2.2, 22: 1.6, 23: 0.8}),
        _FOOTFALL, pool_status='ASSUMPTION', away=AWAY_EATING_OUT),
    'bakery': _cat(
        'Bakery / sweets', EATING_OUT, A(0.05, 0.10, 0.15, 'share of group'),
        A(0.60, 0.80, 0.90, 'share'), A(1000, 1000, 1000, 'm'), A(1.5, 2.0, 3.0, '×'),
        A(200, 400, 800, SQFT), A(6000, 10000, 18000, PSF), A(80, 150, 300, BILL), A(30, 150, 500, CUST),
        _hours(7, 22, {8: 1.6, 9: 1.4, 13: 0.7, 14: 0.7, 17: 1.6, 18: 1.8, 19: 1.6}), _FOOTFALL,
        pool_status='ASSUMPTION', away=AWAY_EATING_OUT),
    'pharmacy': _cat(
        'Pharmacy', ('medical (non-hospitalisation)',), A(0.45, 0.60, 0.75, 'share of group',
                                                          'Medicines\' share of non-hospital medical spending.'),
        A(0.60, 0.75, 0.85, 'share', 'Not bought online or at hospital pharmacies.'),
        A(1000, 1000, 1000, 'm'), A(1.5, 2.0, 3.0, '×'),
        Value(250, 529, 800, SQFT, 'SOURCED', 'medplus_fy25', 'Mid = MedPlus average store (529 sq ft); low/high ASSUMPTION'),
        A(8000, 15000, 24600, PSF, 'High ≈ MedPlus FY25 ₹6,136 crore ÷ 4,712 stores ÷ 529 sq ft (includes non-store revenue).',
          'medplus_fy25'),
        A(200, 400, 700, BILL), A(30, 120, 400, CUST),
        _hours(8, 23, {10: 1.4, 11: 1.4, 12: 1.2, 14: 0.8, 15: 0.8, 18: 1.3, 19: 1.6, 20: 1.6, 21: 1.3}), _FLAT,
        pool_status='ASSUMPTION', away=AWAY_MEDICAL),
    'clothes': _cat(
        'Clothing store', ('clothing & bedding',), A(0.60, 0.80, 0.90, 'share of group', 'Excludes bedding.'),
        A(0.25, 0.40, 0.55, 'share', 'Not bought online or in malls outside the catchment.'),
        A(3000, 3000, 3000, 'm'), A(1.5, 2.0, 3.0, '×'),
        A(500, 1200, 3000, SQFT),
        A(5000, 9296, 15000, PSF, 'Mid = V-Mart FY25 ₹9,296/sq ft/year (broker estimate, value fashion).', 'vmart_fy25'),
        A(800, 1500, 3000, BILL), A(5, 40, 150, CUST),
        _hours(10, 22, {10: 0.5, 11: 0.7, 17: 1.4, 18: 1.8, 19: 2.0, 20: 1.8, 21: 1.0}), _FOOTFALL,
        pool_status='ASSUMPTION'),
    'shoes': _cat(
        'Footwear store', ('footwear',), A(0.80, 0.95, 1.0, 'share of group'), A(0.25, 0.40, 0.55, 'share'),
        A(3000, 3000, 3000, 'm'), A(1.5, 2.0, 3.0, '×'), A(300, 600, 1200, SQFT), A(5000, 9000, 15000, PSF),
        A(600, 1200, 2500, BILL), A(5, 30, 100, CUST),
        _hours(10, 22, {17: 1.4, 18: 1.8, 19: 2.0, 20: 1.8}), _FOOTFALL, pool_status='ASSUMPTION'),
    'jewelry': _cat(
        'Jewellery shop', ('durable goods',), A(0.08, 0.15, 0.25, 'share of group',
                                                'Jewellery\'s share of HCES durable goods.'),
        A(0.30, 0.50, 0.70, 'share'), A(3000, 3000, 3000, 'm'), A(1.3, 1.6, 2.5, '×'),
        A(300, 800, 2500, SQFT), A(40000, 80000, 150000, PSF), A(5000, 20000, 60000, BILL), A(1, 10, 60, CUST),
        _hours(10, 21, {11: 1.2, 12: 1.3, 17: 1.4, 18: 1.6, 19: 1.5}), _FOOTFALL, pool_status='ASSUMPTION'),
    'electronics': _cat(
        'Electronics / mobile store', ('durable goods',), A(0.20, 0.30, 0.40, 'share of group'),
        A(0.20, 0.35, 0.50, 'share', 'Much of this is bought online.'),
        A(3000, 3000, 3000, 'm'), A(1.5, 2.0, 3.0, '×'), A(300, 800, 2000, SQFT), A(15000, 25000, 40000, PSF),
        A(1500, 5000, 15000, BILL), A(3, 25, 120, CUST),
        _hours(10, 22, {17: 1.4, 18: 1.7, 19: 1.9, 20: 1.7}), _FOOTFALL, pool_status='ASSUMPTION'),
    'furniture': _cat(
        'Furniture store', ('durable goods',), A(0.05, 0.10, 0.15, 'share of group'), A(0.25, 0.40, 0.55, 'share'),
        A(3000, 3000, 3000, 'm'), A(1.3, 1.8, 2.5, '×'), A(1000, 2500, 6000, SQFT), A(3000, 6000, 10000, PSF),
        A(5000, 15000, 40000, BILL), A(1, 6, 30, CUST),
        _hours(10, 21, {11: 1.2, 12: 1.2, 17: 1.3, 18: 1.4}), _FOOTFALL, pool_status='ASSUMPTION'),
    'hardware': _cat(
        'Hardware / paint store', ('durable goods',), A(0.04, 0.08, 0.12, 'share of group'), A(0.40, 0.60, 0.75, 'share'),
        A(2000, 2000, 2000, 'm'), A(1.5, 2.0, 3.0, '×'), A(300, 800, 2000, SQFT), A(5000, 10000, 18000, PSF),
        A(300, 800, 2000, BILL), A(10, 50, 200, CUST),
        _hours(9, 20, {10: 1.5, 11: 1.6, 12: 1.3, 14: 0.7, 15: 0.8}), _FLAT, pool_status='ASSUMPTION'),
    'optician': _cat(
        'Optician', ('medical (non-hospitalisation)',), A(0.01, 0.03, 0.05, 'share of group'),
        A(0.40, 0.60, 0.75, 'share'), A(2000, 2000, 2000, 'm'), A(1.5, 2.0, 3.0, '×'),
        A(200, 400, 700, SQFT), A(5000, 10000, 18000, PSF), A(800, 2000, 4000, BILL), A(2, 10, 40, CUST),
        _hours(10, 21, {11: 1.2, 12: 1.2, 17: 1.3, 18: 1.4, 19: 1.3}), _FOOTFALL, pool_status='ASSUMPTION', away=AWAY_MEDICAL),
    'salon': _cat(
        'Salon / beauty parlour', ('consumer services excl. conveyance',), A(0.08, 0.15, 0.25, 'share of group'),
        A(0.60, 0.80, 0.90, 'share'), A(1000, 1000, 1000, 'm'), A(1.5, 2.5, 4.0, '×'),
        A(300, 600, 1200, SQFT), A(3000, 6000, 10000, PSF), A(200, 500, 1200, BILL), A(5, 25, 80, CUST),
        _hours(9, 21, {10: 1.2, 11: 1.3, 16: 1.2, 17: 1.5, 18: 1.7, 19: 1.6}), _FOOTFALL, pool_status='ASSUMPTION', away=AWAY_SERVICES),
    'gym': _cat(
        'Gym / fitness centre', ('entertainment',), A(0.05, 0.15, 0.25, 'share of group'),
        A(0.60, 0.75, 0.90, 'share'), A(1500, 1500, 1500, 'm'), A(1.3, 1.8, 2.5, '×'),
        A(1500, 3000, 6000, SQFT), A(1000, 2000, 4000, PSF),
        A(80, 120, 200, BILL, 'Membership ÷ visits (≈ ₹2,500-3,000/month over ~25 visits).'), A(20, 120, 400, CUST),
        _hours(5, 23, {6: 2.2, 7: 2.4, 8: 1.8, 9: 1.0, 12: 0.4, 13: 0.4, 14: 0.4, 15: 0.5, 17: 1.6, 18: 2.4, 19: 2.4, 20: 1.8,
                       22: 0.5}), _GYM, pool_status='ASSUMPTION', away=AWAY_SERVICES),
    'stationery': _cat(
        'Stationery / books', ('education',), A(0.04, 0.08, 0.12, 'share of group'), A(0.40, 0.60, 0.75, 'share'),
        A(1000, 1000, 1000, 'm'), A(1.5, 2.0, 3.0, '×'), A(150, 300, 600, SQFT), A(4000, 8000, 14000, PSF),
        A(50, 150, 400, BILL), A(10, 50, 200, CUST),
        _hours(9, 21, {9: 1.5, 10: 1.4, 17: 1.4, 18: 1.5}), _FLAT, pool_status='ASSUMPTION'),
    'laundry': _cat(
        'Laundry / dry cleaning', ('consumer services excl. conveyance',), A(0.02, 0.05, 0.08, 'share of group'),
        A(0.60, 0.80, 0.90, 'share'), A(1000, 1000, 1000, 'm'), A(1.5, 2.5, 4.0, '×'),
        A(150, 300, 600, SQFT), A(2000, 4000, 8000, PSF), A(100, 250, 500, BILL), A(5, 25, 80, CUST),
        _hours(9, 21, {9: 1.4, 10: 1.4, 18: 1.4, 19: 1.4}), _FLAT, pool_status='ASSUMPTION', away=AWAY_SERVICES),
    'tailor': _cat(
        'Tailor', ('consumer services excl. conveyance',), A(0.02, 0.05, 0.08, 'share of group'),
        A(0.60, 0.80, 0.90, 'share'), A(1000, 1000, 1000, 'm'), A(1.5, 2.5, 4.0, '×'),
        A(100, 200, 400, SQFT), A(2000, 4000, 8000, PSF), A(200, 500, 1000, BILL), A(3, 10, 40, CUST),
        _hours(10, 21, {11: 1.2, 17: 1.3, 18: 1.4, 19: 1.3}), _FLAT, pool_status='ASSUMPTION', away=AWAY_SERVICES),
    'other_retail': _cat(
        'Other shop', ('durable goods',), A(0.02, 0.05, 0.10, 'share of group', 'Generic shop of an unlisted kind.'),
        A(0.25, 0.40, 0.60, 'share'), A(1500, 1500, 1500, 'm'), A(1.5, 2.0, 3.0, '×'),
        A(200, 500, 1200, SQFT), A(4000, 8000, 15000, PSF), A(200, 500, 1500, BILL), A(5, 30, 200, CUST),
        _hours(10, 21, {17: 1.3, 18: 1.5, 19: 1.5, 20: 1.3}), _FOOTFALL, pool_status='ASSUMPTION'),
}

# OSM tag value -> category. Anything not listed (schools, temples, banks, offices…) is not estimated,
# except an unlisted shop=* which becomes 'other_retail'.
TAG_CATEGORIES = {
    'convenience': 'convenience', 'grocery': 'convenience', 'general': 'convenience', 'greengrocer': 'convenience',
    'dairy': 'convenience', 'butcher': 'convenience', 'kiosk': 'convenience', 'rice': 'convenience',
    'supermarket': 'supermarket', 'department_store': 'supermarket', 'wholesale': 'supermarket',
    'restaurant': 'restaurant', 'food_court': 'restaurant', 'bar': 'restaurant', 'pub': 'restaurant',
    'biergarten': 'restaurant',
    'cafe': 'cafe', 'coffee_shop': 'cafe', 'coffee': 'cafe', 'tea': 'cafe',
    'fast_food': 'fast_food', 'ice_cream': 'fast_food', 'juice': 'fast_food',
    'bakery': 'bakery', 'confectionery': 'bakery', 'pastry': 'bakery', 'sweets': 'bakery',
    'pharmacy': 'pharmacy', 'chemist': 'pharmacy', 'medical_supply': 'pharmacy',
    'clothes': 'clothes', 'boutique': 'clothes', 'fashion': 'clothes', 'fabric': 'clothes', 'saree': 'clothes',
    'shoes': 'shoes',
    'jewelry': 'jewelry', 'jewellery': 'jewelry',
    'electronics': 'electronics', 'mobile_phone': 'electronics', 'computer': 'electronics', 'appliance': 'electronics',
    'furniture': 'furniture',
    'hardware': 'hardware', 'doityourself': 'hardware', 'paint': 'hardware', 'trade': 'hardware',
    'optician': 'optician',
    'hairdresser': 'salon', 'beauty': 'salon',
    'fitness_centre': 'gym', 'sports_centre': 'gym', 'gym': 'gym',
    'stationery': 'stationery', 'books': 'stationery',
    'laundry': 'laundry', 'dry_cleaning': 'laundry',
    'tailor': 'tailor',
}

# Business names used by the recommendations / startup form -> category.
BUSINESS_CATEGORIES = {
    'cafe': 'cafe', 'coffee_shop': 'cafe', 'juice_bar': 'fast_food', 'restaurant': 'restaurant',
    'food_court': 'restaurant', 'fast_food': 'fast_food', 'street_food_stall': 'fast_food',
    'tiffin_service': 'fast_food', 'ice_cream_parlour': 'fast_food', 'bakery': 'bakery', 'sweet_shop': 'bakery',
    'supermarket': 'supermarket', 'grocery_store': 'convenience', 'grocery': 'convenience',
    'vegetable_shop': 'convenience', 'fruit_shop': 'convenience', 'milk_booth': 'convenience',
    'convenience': 'convenience', 'kirana': 'convenience', 'pharmacy': 'pharmacy', 'medical_store': 'pharmacy',
    'optical_store': 'optician', 'gym': 'gym', 'salon': 'salon', 'laundry_service': 'laundry',
    'tailoring_shop': 'tailor', 'clothing_store': 'clothes', 'clothing_boutique': 'clothes', 'clothes': 'clothes',
    'footwear_store': 'shoes', 'mobile_shop': 'electronics', 'electronics_store': 'electronics',
    'hardware_store': 'hardware', 'stationery_shop': 'stationery', 'jewelry': 'jewelry', 'jewellery': 'jewelry',
    'jewellery_shop': 'jewelry', 'furniture': 'furniture', 'shop': 'other_retail', 'default': 'other_retail',
}


def iter_values():
    """(name, Value) for every value in this file (used by tests and the docs)."""
    for state, d in MPCE_2023_24.items():
        for setting, v in d.items():
            yield f'mpce.{state}.{setting}', v
    for name in ('PRICE_LEVEL_SINCE_2023_24', 'CITY_GROWTH_STEP', 'CITY_DENSITY_SPREAD', 'DISTRICT_DENSITY_SPREAD',
                 'UNKNOWN_URBAN_DENSITY', 'RURAL_DENSITY', 'HUFF_DECAY'):
        yield name.lower(), globals()[name]
    for name in ('AWAY_EATING_OUT', 'AWAY_SHOPPING', 'AWAY_SERVICES', 'AWAY_MEDICAL', 'AWAY_NONE'):
        yield name.lower(), globals()[name]
    for key, cat in CATEGORIES.items():
        for field in ('pool_fraction', 'local_share', 'catchment_m', 'unmapped_factor', 'floor_area_sqft',
                      'sales_per_sqft_year', 'avg_bill', 'typical_customers_per_day', 'away_in_city'):
            yield f'{key}.{field}', cat[field]
