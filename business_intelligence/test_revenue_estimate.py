"""
Tests for the public-data revenue estimate (business_intelligence/revenue_model).

The estimate is: catchment population × spend per person on the category × share spent
locally × the shop's Huff share, capped by floor area × sales per sq ft. These tests pin the
properties the model must keep whatever the assumption values are, not particular rupee figures.
"""
import math
import re

from django.test import TestCase

from business_intelligence import utils
from business_intelligence.revenue_model import (
    AdminArea,
    CATEGORIES,
    DISCLAIMER,
    MODEL_VERSION,
    assumptions,
    category_for_business,
    category_for_tags,
    estimate_place,
    estimate_site,
    lookup_population,
)
from business_intelligence.revenue_model.estimator import huff_share

LAT, LON = 12.9716, 77.6412
BENGALURU = AdminArea(state='Karnataka', district='Bengaluru Urban', city='Bengaluru', settlement='city')
BIHAR_TOWN = AdminArea(state='Bihar', district='Patna', city='Patna', settlement='city')
DISTRICT_ONLY = AdminArea(state='Karnataka', district='Mysore', city=None, settlement='town')


def ring(n, tags, lat=LAT, lon=LON, start_id=1, max_m=1400.0, min_m=120.0):
    """n places spread on a spiral between min_m and max_m around (lat, lon)."""
    out = []
    for i in range(n):
        r = min_m + (max_m - min_m) * (i + 0.5) / max(n, 1)
        a = i * 2.399963
        out.append({'id': start_id + i, 'type': 'node',
                    'lat': lat + (r * math.cos(a)) / 111_320.0,
                    'lon': lon + (r * math.sin(a)) / (111_320.0 * math.cos(math.radians(lat))),
                    'tags': dict(tags, name=f'{tags.get("shop") or tags.get("amenity")} {start_id + i}')})
    return out


def area(cafes=20, restaurants=40, kiranas=30, supermarkets=3, bakeries=8, jewellers=5):
    return (ring(cafes, {'amenity': 'cafe'}, start_id=1)
            + ring(restaurants, {'amenity': 'restaurant'}, start_id=1000)
            + ring(kiranas, {'shop': 'convenience'}, start_id=2000)
            + ring(supermarkets, {'shop': 'supermarket'}, start_id=3000)
            + ring(bakeries, {'shop': 'bakery'}, start_id=4000)
            + ring(jewellers, {'shop': 'jewelry'}, start_id=5000))


ESTIMATED = ('cafe', 'restaurant', 'fast_food', 'bakery', 'convenience', 'supermarket', 'pharmacy',
             'clothes', 'jewelry', 'electronics', 'salon', 'gym')


class EstimateBoundsTests(TestCase):
    def test_estimate_never_exceeds_demand_or_capacity(self):
        els = area()
        for cat in ESTIMATED:
            est = estimate_site(cat, LAT, LON, els, admin=BENGALURU)
            for name, sc in est['scenarios'].items():
                with self.subTest(category=cat, scenario=name):
                    self.assertLessEqual(sc['estimate'], sc['demand'] + 1e-6)
                    self.assertLessEqual(sc['estimate'], sc['capacity'] + 1e-6)
                    self.assertAlmostEqual(sc['estimate'], min(sc['demand'], sc['capacity']), places=4)
                    self.assertAlmostEqual(est['monthly'][name], sc['estimate'], places=2)

    def test_low_mid_high_are_ordered(self):
        els = area()
        for admin in (BENGALURU, BIHAR_TOWN, DISTRICT_ONLY, None):
            for cat in ESTIMATED:
                with self.subTest(category=cat, admin=admin and admin.state):
                    m = estimate_site(cat, LAT, LON, els, admin=admin)['monthly']
                    self.assertLessEqual(m['low'], m['mid'])
                    self.assertLessEqual(m['mid'], m['high'])
                    self.assertGreater(m['low'], 0)

    def test_limiting_factor_names_the_smaller_side(self):
        est = estimate_site('supermarket', LAT, LON, area(), admin=BENGALURU)
        mid = est['scenarios']['mid']
        expected = 'demand' if mid['demand'] <= mid['capacity'] else 'capacity'
        self.assertEqual(est['limiting_factor'], expected)


class CompetitionTests(TestCase):
    def test_more_competitors_never_raise_a_shops_share(self):
        previous = None
        for n in (0, 1, 3, 10, 30, 80):
            rivals = [(p['lat'], p['lon'], 800.0) for p in ring(n, {'amenity': 'cafe'})]
            share = huff_share(LAT, LON, 800.0, rivals, radius_m=1000, unmapped_factor=1.5)
            if previous is not None:
                self.assertLessEqual(share, previous + 1e-12, f'{n} rivals raised the share')
            previous = share

    def test_more_mapped_cafes_never_raise_the_estimate(self):
        few = estimate_site('cafe', LAT, LON, area(cafes=5), admin=BENGALURU)['monthly']['mid']
        many = estimate_site('cafe', LAT, LON, area(cafes=60), admin=BENGALURU)['monthly']['mid']
        self.assertLessEqual(many, few)

    def test_unmapped_shops_lower_the_share(self):
        rivals = [(p['lat'], p['lon'], 800.0) for p in ring(5, {'amenity': 'cafe'})]
        self.assertGreater(huff_share(LAT, LON, 800.0, rivals, 1000, unmapped_factor=1.0),
                           huff_share(LAT, LON, 800.0, rivals, 1000, unmapped_factor=3.0))

    def test_existing_place_is_not_its_own_competitor(self):
        solo = ring(1, {'amenity': 'cafe'})
        est = estimate_place(solo[0], solo, admin=BENGALURU)
        k = est['inputs']['unmapped_factor']['mid']
        self.assertAlmostEqual(est['scenarios']['mid']['share'], 1.0 / k, places=3)
        self.assertEqual(est['inputs']['mapped_competitors']['mid'], 0)


class HourlyPatternTests(TestCase):
    def test_hourly_values_add_up_to_the_daily_total_and_closed_hours_are_zero(self):
        for cat in ESTIMATED:
            est = estimate_site(cat, LAT, LON, area(), admin=BENGALURU)
            with self.subTest(category=cat):
                self.assertEqual(len(est['hourly_share']), 24)
                self.assertAlmostEqual(sum(est['hourly_share']), 1.0, places=9)
                self.assertAlmostEqual(sum(est['hourly_revenue']), est['daily']['mid'], places=2)
                open_hours = set(est['opening_hours']['hours'])
                for h in range(24):
                    if h not in open_hours:
                        self.assertEqual(est['hourly_share'][h], 0.0)
                        self.assertEqual(est['hourly_revenue'][h], 0.0)
                self.assertIn(est['peak_hour']['hour'], open_hours)

    def test_peak_hour_is_not_a_flat_share(self):
        est = estimate_site('cafe', LAT, LON, area(), admin=BENGALURU)
        flat = 1.0 / len(est['opening_hours']['hours'])
        self.assertGreater(est['peak_hour']['share'], flat)
        self.assertAlmostEqual(est['peak_hour']['revenue'], est['daily']['mid'] * est['peak_hour']['share'], places=2)

    def test_restaurants_peak_at_lunch_or_dinner(self):
        est = estimate_site('restaurant', LAT, LON, area(), admin=BENGALURU)
        self.assertIn(est['peak_hour']['hour'], (12, 13, 14, 19, 20, 21, 22))
        self.assertRegex(est['best_time'], r'\d')

    def test_best_time_comes_from_the_same_pattern(self):
        for cat in ESTIMATED:
            est = estimate_site(cat, LAT, LON, area(), admin=BENGALURU)
            with self.subTest(category=cat):
                self.assertNotIn('Generic', est['best_time'])
                self.assertIn(est['peak_hour']['hour'], est['best_time_hours'])

    def test_weekday_pattern_averages_one(self):
        for key, cat in CATEGORIES.items():
            with self.subTest(category=key):
                self.assertAlmostEqual(sum(cat['weekday']) / 7.0, 1.0, places=9)


class ConfidenceAndRangeTests(TestCase):
    def test_confidence_is_never_high(self):
        for admin in (BENGALURU, BIHAR_TOWN, DISTRICT_ONLY, None):
            for cat in ESTIMATED:
                conf = estimate_site(cat, LAT, LON, area(), admin=admin)['confidence']
                self.assertIn(conf, ('medium', 'low'))

    def test_missing_location_data_lowers_confidence_and_widens_the_range(self):
        known = estimate_site('cafe', LAT, LON, area(), admin=BENGALURU)
        unknown = estimate_site('cafe', LAT, LON, area(), admin=None)
        self.assertEqual(unknown['confidence'], 'low')
        width = lambda e: e['monthly']['high'] / e['monthly']['low']
        self.assertGreater(width(unknown), width(known))

    def test_district_fallback_is_low_confidence_and_wider_than_city(self):
        city = lookup_population(LAT, LON, BENGALURU)
        district = lookup_population(LAT, LON, DISTRICT_ONLY)
        self.assertEqual(city.level, 'city')
        self.assertEqual(district.level, 'district')
        self.assertEqual(district.confidence, 'low')
        spread = lambda p: p.density.high / p.density.low
        self.assertGreater(spread(district), spread(city))

    def test_implausible_customers_lower_confidence_and_are_logged(self):
        with self.assertLogs('business_intelligence.revenue_model.estimator', level='WARNING') as logs:
            est = estimate_site('cafe', LAT, LON, area(), admin=BENGALURU,
                                overrides={'avg_bill': (1.0, 1.0, 1.0)})
        self.assertEqual(est['confidence'], 'low')
        self.assertFalse(est['customers_per_day']['plausible'])
        self.assertTrue(any('customers per day' in m for m in logs.output))
        normal = estimate_site('cafe', LAT, LON, area(), admin=BENGALURU)
        self.assertEqual(est['monthly'], normal['monthly'], 'the revenue must not be silently changed')

    def test_results_are_deterministic(self):
        a = estimate_site('bakery', LAT, LON, area(), admin=BENGALURU)
        b = estimate_site('bakery', LAT, LON, area(), admin=BENGALURU)
        self.assertEqual(a, b)


class AssumptionDirectionTests(TestCase):
    def _mid(self, cat, **overrides):
        return estimate_site(cat, LAT, LON, area(), admin=BENGALURU, overrides=overrides or None)['scenarios']['mid']

    def test_more_spend_per_person_raises_demand(self):
        base, more = self._mid('cafe'), self._mid('cafe', mpce=(20000.0, 20000.0, 20000.0))
        self.assertGreater(more['demand'], base['demand'])
        self.assertGreaterEqual(more['estimate'], base['estimate'])

    def test_bigger_floor_area_raises_capacity(self):
        base, more = self._mid('supermarket'), self._mid('supermarket', floor_area_sqft=(50000.0, 50000.0, 50000.0))
        self.assertGreater(more['capacity'], base['capacity'])
        self.assertGreaterEqual(more['estimate'], base['estimate'])

    def test_higher_sales_per_sqft_raises_capacity(self):
        base, more = self._mid('jewelry'), self._mid('jewelry', sales_per_sqft_year=(9e5, 9e5, 9e5))
        self.assertGreater(more['capacity'], base['capacity'])

    def test_more_unmapped_shops_lower_demand(self):
        base, more = self._mid('cafe'), self._mid('cafe', unmapped_factor=(6.0, 6.0, 6.0))
        self.assertLess(more['demand'], base['demand'])

    def test_state_spending_is_used(self):
        ka = estimate_site('cafe', LAT, LON, area(), admin=BENGALURU)
        br = estimate_site('cafe', LAT, LON, area(), admin=BIHAR_TOWN)
        self.assertEqual(ka['inputs']['mpce']['mid'], assumptions.MPCE_2023_24['Karnataka']['urban'].mid)
        self.assertEqual(br['inputs']['mpce']['mid'], assumptions.MPCE_2023_24['Bihar']['urban'].mid)
        self.assertEqual(assumptions.MPCE_2023_24['Karnataka']['urban'].mid, 8076)


class CategoryAndSourceTests(TestCase):
    def test_jewellery_and_bakery_are_different_categories(self):
        self.assertEqual(category_for_tags({'shop': 'jewelry'}), 'jewelry')
        self.assertEqual(category_for_tags({'shop': 'bakery'}), 'bakery')
        j = estimate_site('jewelry', LAT, LON, area(), admin=BENGALURU)
        b = estimate_site('bakery', LAT, LON, area(), admin=BENGALURU)
        self.assertNotEqual(j['inputs']['avg_bill']['mid'], b['inputs']['avg_bill']['mid'])
        self.assertNotEqual(j['inputs']['category_share']['mid'], b['inputs']['category_share']['mid'])

    def test_convenience_and_supermarket_have_separate_sizes(self):
        c = CATEGORIES['convenience']['floor_area_sqft']
        s = CATEGORIES['supermarket']['floor_area_sqft']
        self.assertLess(c.high, s.mid)

    def test_non_retail_places_are_not_estimated(self):
        self.assertIsNone(category_for_tags({'amenity': 'school'}))
        self.assertIsNone(category_for_tags({'amenity': 'place_of_worship'}))
        school = {'id': 9, 'lat': LAT, 'lon': LON, 'tags': {'amenity': 'school', 'name': 'A School'}}
        self.assertEqual(estimate_place(school, [school], admin=BENGALURU)['status'], 'not_estimated')

    def test_business_names_map_to_categories(self):
        self.assertEqual(category_for_business('coffee_shop'), 'cafe')
        self.assertEqual(category_for_business('medical_store'), 'pharmacy')
        self.assertEqual(category_for_business('clothing_store'), 'clothes')
        self.assertEqual(category_for_business('grocery_store'), 'convenience')
        self.assertEqual(category_for_business('Gym'), 'gym')
        self.assertEqual(category_for_business('something unusual'), 'other_retail')

    def test_every_value_has_a_source_or_is_marked_assumption(self):
        values = list(assumptions.iter_values())
        self.assertGreater(len(values), 100)
        for name, v in values:
            with self.subTest(value=name):
                self.assertIn(v.status, ('SOURCED', 'DERIVED', 'ASSUMPTION'))
                self.assertLessEqual(v.low, v.mid)
                self.assertLessEqual(v.mid, v.high)
                if v.status != 'ASSUMPTION':
                    src = assumptions.SOURCES[v.source]
                    self.assertTrue(src['title'] and src['year'] and src['url'].startswith('http'), name)

    def test_population_uses_city_average_projected_to_the_current_year(self):
        pop = lookup_population(LAT, LON, BENGALURU)
        self.assertEqual(pop.label, 'city average')
        self.assertIn('BBMP', pop.place_name)
        growth = assumptions.urban_growth('Karnataka', pop.year)
        self.assertAlmostEqual(pop.density.mid, 8495492 / 740.64 * growth, delta=1.0)
        self.assertGreaterEqual(pop.year, 2026)
        self.assertLessEqual(pop.year, 2036)


class DisplayTests(TestCase):
    def test_range_text_and_disclaimer(self):
        est = estimate_site('cafe', LAT, LON, area(), admin=BENGALURU)
        self.assertRegex(est['display']['range_text'],
                         r'^₹[\d.]+(–[\d.]+)? (thousand|lakh|crore)/month \(estimated\)$')
        self.assertEqual(est['display']['disclaimer'], DISCLAIMER)
        self.assertEqual(DISCLAIMER, 'Estimated from public data. Not based on actual shop sales.')
        self.assertIn(est['display']['confidence_label'], ('Medium confidence', 'Low confidence'))
        why = est['why']
        for key in ('demand', 'share', 'size_limit', 'customers_per_day', 'population'):
            self.assertIn(key, why)
        self.assertIn('city average', why['population'])

    def test_model_version_is_set(self):
        self.assertTrue(MODEL_VERSION)
        self.assertEqual(estimate_site('cafe', LAT, LON, [], admin=None)['model_version'], MODEL_VERSION)


class SameEstimateEverywhereTests(TestCase):
    """Cards, Top 5, synergy, PDF and the 3D graph all read the one estimate."""

    def test_popular_place_cards_carry_the_estimate(self):
        els = area()
        targets = ([p for p in els if p['tags'].get('shop') == 'jewelry'][:2]
                   + [p for p in els if p['tags'].get('shop') == 'bakery'][:2])
        enriched, total = utils.enrich_places_with_revenue(els, targets=targets, admin=BENGALURU)
        by_id = {p['id']: p for p in enriched}
        for t in targets:
            rd = by_id[t['id']]['revenue_data']
            direct = estimate_place(t, els, admin=BENGALURU)
            self.assertEqual(rd['estimate']['monthly'], direct['monthly'])
            self.assertEqual(rd['estimated_monthly_revenue'], round(direct['monthly']['mid'], 2))
            self.assertAlmostEqual(rd['estimated_daily_revenue'], direct['daily']['mid'], places=2)
            self.assertAlmostEqual(rd['peak_hour_revenue'], direct['peak_hour']['revenue'], places=2)
            self.assertEqual(rd['revenue_range'], {'min': round(direct['monthly']['low'], 2),
                                                   'max': round(direct['monthly']['high'], 2)})
            self.assertNotIn('rating', rd)
        self.assertAlmostEqual(total, sum(by_id[t['id']]['revenue_data']['estimated_monthly_revenue'] for t in targets), places=1)
        jewel = next(by_id[t['id']] for t in targets if t['tags']['shop'] == 'jewelry')['revenue_data']
        bakery = next(by_id[t['id']] for t in targets if t['tags']['shop'] == 'bakery')['revenue_data']
        self.assertNotEqual(jewel['estimate']['category'], bakery['estimate']['category'])

    def test_site_forecast_is_the_estimate(self):
        els = area()
        rev = utils.calculate_smart_revenue(els, business_type='cafe', lat=LAT, lon=LON, admin=BENGALURU)
        direct = estimate_site('cafe', LAT, LON, els, admin=BENGALURU)
        self.assertEqual(rev['estimate']['monthly'], direct['monthly'])
        self.assertEqual(rev['monthly_revenue'], round(direct['monthly']['mid'], 2))
        self.assertAlmostEqual(rev['daily_revenue'] * 30, rev['monthly_revenue'], delta=1.0)  # daily is rounded to the paisa
        self.assertEqual(rev['confidence'], direct['confidence'])
        self.assertIn('deprecated', rev)
        self.assertIn('confidence_score', rev['deprecated'])

    def test_3d_graph_uses_the_category_hourly_pattern(self):
        from business_intelligence import revenue_timeseries as rts
        els = area()
        targets = [p for p in els if p['tags'].get('amenity') == 'restaurant'][:5]
        enriched, _ = utils.enrich_places_with_revenue(els, targets=targets, admin=BENGALURU)
        base = rts.base_from_places(enriched, len(els))
        cat = next(c for c in base['categories'] if c['key'] == 'restaurant')
        daily_sum = sum(p['revenue_data']['estimated_daily_revenue'] for p in enriched if p['id'] in {t['id'] for t in targets})
        self.assertAlmostEqual(cat['daily'], daily_sum, places=2)
        self.assertEqual(len(cat['hour_share']), 24)
        self.assertAlmostEqual(sum(cat['hour_share']), 1.0, places=9)
        self.assertEqual(cat['hour_share'][4], 0.0, 'restaurants are closed at 4 am')
        self.assertEqual(rts.payload(base, 'X')['assumptions']['disclaimer'], DISCLAIMER)


# ---------------------------------------------------------------- busy areas (spend is not lost)
BENGALURU_COUNTED = AdminArea(state='Karnataka', district='Bengaluru Urban', city='Bengaluru', settlement='city',
                              city_shops=(('cafe', 1000), ('restaurant', 3700), ('bakery', 800),
                                          ('convenience', 5000), ('supermarket', 600)))


class SpendConservationTests(TestCase):
    """Busy areas: residents' spending must all reach some shop, near home or elsewhere in the city."""

    def test_rivals_out_of_a_customers_reach_do_not_take_their_spend(self):
        # Shops 1 km apart with a 1 km reach: total spending captured = spending of the cells
        # that can reach at least one shop (no spend handed to shops a customer cannot reach).
        from business_intelligence.revenue_model.estimator import _huff_base
        radius, grid = 1000.0, 100.0
        step = 1000.0 / 111_320.0
        shops = [(LAT, LON + i * step / math.cos(math.radians(LAT)), 800.0) for i in range(3)]
        captured = 0.0
        for i, s in enumerate(shops):
            rivals = [r for j, r in enumerate(shops) if j != i]
            n_cells = sum(1 for x in range(-10, 11) for y in range(-10, 11) if (x * grid) ** 2 + (y * grid) ** 2 <= radius ** 2)
            captured += _huff_base(s[0], s[1], 800.0, rivals, radius, 2.0, grid) * n_cells
        # cells within 1 km of any shop on a 100 m grid around three shops 1 km apart
        union = set()
        for i in range(3):
            for x in range(-10, 11):
                for y in range(-10, 11):
                    if (x * grid) ** 2 + (y * grid) ** 2 <= radius ** 2:
                        union.add((x + 10 * i, y))
        self.assertAlmostEqual(captured, len(union), delta=0.02 * len(union))

    def test_spending_elsewhere_in_the_city_is_added(self):
        without = estimate_site('cafe', LAT, LON, area(cafes=60), admin=BENGALURU)['scenarios']['mid']
        with_city = estimate_site('cafe', LAT, LON, area(cafes=60), admin=BENGALURU_COUNTED)['scenarios']['mid']
        self.assertEqual(without['away_demand'], 0.0)
        self.assertGreater(with_city['away_demand'], 0.0)
        self.assertAlmostEqual(with_city['demand'], with_city['resident_demand'] + with_city['away_demand'], places=4)
        self.assertGreater(with_city['demand'], without['demand'])

    def test_away_spending_follows_the_formula(self):
        est = estimate_site('cafe', LAT, LON, area(), admin=BENGALURU_COUNTED)
        mid, inp = est['scenarios']['mid'], est['inputs']
        expected = (inp['city_population']['mid'] * inp['mpce']['mid'] * inp['price_level']['mid']
                    * inp['category_share']['mid'] * (1 - inp['local_share']['mid']) * inp['away_in_city']['mid']
                    / (1000 * inp['unmapped_factor']['mid']))
        self.assertAlmostEqual(mid['away_demand'], expected, delta=expected * 1e-6)

    def test_more_shops_in_the_city_lower_the_away_share(self):
        few = AdminArea(**{**BENGALURU_COUNTED.__dict__, 'city_shops': (('cafe', 500),)})
        many = AdminArea(**{**BENGALURU_COUNTED.__dict__, 'city_shops': (('cafe', 5000),)})
        a = estimate_site('cafe', LAT, LON, area(), admin=few)['scenarios']['mid']['away_demand']
        b = estimate_site('cafe', LAT, LON, area(), admin=many)['scenarios']['mid']['away_demand']
        self.assertGreater(a, b)

    def test_away_spending_is_the_same_city_average_in_busy_and_quiet_spots(self):
        busy = estimate_site('cafe', LAT, LON, area(cafes=80), admin=BENGALURU_COUNTED)['scenarios']['mid']
        quiet = estimate_site('cafe', LAT, LON, area(cafes=2), admin=BENGALURU_COUNTED)['scenarios']['mid']
        self.assertAlmostEqual(busy['away_demand'], quiet['away_demand'], places=4)
        self.assertLess(busy['resident_demand'], quiet['resident_demand'])

    def test_grocery_has_no_away_spending(self):
        for cat in ('convenience', 'supermarket'):
            with self.subTest(category=cat):
                sc = estimate_site(cat, LAT, LON, area(), admin=BENGALURU_COUNTED)['scenarios']['mid']
                self.assertEqual(sc['away_demand'], 0.0)

    def test_no_city_count_is_said_and_lowers_confidence(self):
        est = estimate_site('cafe', LAT, LON, area(), admin=BENGALURU)
        self.assertTrue(any('elsewhere in the city' in r for r in est['confidence_reasons']))
        self.assertIn('not included', est['why']['away'])
        counted = estimate_site('cafe', LAT, LON, area(), admin=BENGALURU_COUNTED)
        self.assertIn('3,7', estimate_site('restaurant', LAT, LON, area(), admin=BENGALURU_COUNTED)['why']['away'])
        self.assertIn('evenly', counted['why']['away'])

    def test_ranges_stay_ordered_with_city_spending(self):
        for cat in ESTIMATED:
            with self.subTest(category=cat):
                m = estimate_site(cat, LAT, LON, area(cafes=80, restaurants=120), admin=BENGALURU_COUNTED)['monthly']
                self.assertLessEqual(m['low'], m['mid'])
                self.assertLessEqual(m['mid'], m['high'])

    def test_away_share_never_exceeds_what_is_not_spent_near_home(self):
        for key, cat in CATEGORIES.items():
            with self.subTest(category=key):
                v = cat['away_in_city']
                self.assertGreaterEqual(v.low, 0.0)
                self.assertLessEqual(v.high, 1.0)

    def test_city_population_is_the_census_town_projected(self):
        pop = lookup_population(LAT, LON, BENGALURU)
        growth = assumptions.urban_growth('Karnataka', pop.year)
        self.assertAlmostEqual(pop.people.mid, 8495492 * growth, delta=1.0)
        self.assertIsNone(lookup_population(LAT, LON, DISTRICT_ONLY).people)


class CityShopCountTests(TestCase):
    def test_query_has_one_count_per_category_in_order(self):
        from business_intelligence.revenue_model.city_shops import CATEGORY_ORDER, build_query
        q = build_query('Bengaluru', 12.97, 77.64)
        self.assertEqual(q.count('out count;'), len(CATEGORY_ORDER))
        self.assertIn('is_in(12.97,77.64)', q)
        self.assertIn('Bengaluru', q)
        self.assertEqual(set(CATEGORY_ORDER), set(CATEGORIES))

    def test_query_escapes_the_city_name(self):
        from business_intelligence.revenue_model.city_shops import build_query
        self.assertNotIn('"]; out', build_query('X"]; out', 1, 2).split('->.c')[0].split('name')[-1])

    def test_counts_are_parsed_in_category_order(self):
        from business_intelligence.revenue_model.city_shops import CATEGORY_ORDER, parse_counts
        els = [{'type': 'area', 'id': 1, 'tags': {'name': 'Bengaluru'}}]
        els += [{'type': 'count', 'tags': {'total': str(10 + i)}} for i in range(len(CATEGORY_ORDER))]
        counts = parse_counts({'elements': els})
        self.assertEqual(counts[CATEGORY_ORDER[0]], 10)
        self.assertEqual(counts[CATEGORY_ORDER[-1]], 10 + len(CATEGORY_ORDER) - 1)
        self.assertIsNone(parse_counts({'elements': els[1:]}), 'no city area -> no counts')

    def test_lookup_is_off_in_tests(self):
        from business_intelligence.revenue_model.city_shops import with_city_shops
        self.assertIsNone(with_city_shops(BENGALURU, LAT, LON).city_shops)
