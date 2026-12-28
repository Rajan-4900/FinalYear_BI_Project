import json
from unittest.mock import Mock, patch

import requests
from django.core.cache import cache
from django.test import SimpleTestCase

from tracker.ai.orchestrator import _geocode_place
from tracker.geocoding import search_places, similar_places

BENGALURU = (12.97, 77.59)
EXACT = [{'lat': '12.97', 'lon': '77.64', 'display_name': 'Indiranagar, Bengaluru, Karnataka, India'}]


def nominatim(results):
    return patch('tracker.geocoding.requests.get', return_value=Mock(json=lambda: results))


class SimilarPlacesTests(SimpleTestCase):
    def first(self, query, near=None):
        found = similar_places(query, near)
        return found[0]['display_name'] if found else None

    def test_yashwanthpur_railway_station(self):
        found = similar_places('yashwanthpur railway station')
        self.assertEqual(found[0]['display_name'], 'Yesvantpur Junction, near Bengaluru, railway station, India')
        self.assertAlmostEqual(float(found[0]['lat']), 13.0238, places=3)
        self.assertAlmostEqual(float(found[0]['lon']), 77.5508, places=3)
        self.assertTrue(all(r['approximate'] is True for r in found))

    def test_metro_puts_the_metro_station_first(self):
        self.assertIn('metro station', self.first('yashwanthpur metro station'))

    def test_common_spellings(self):
        for query, want in {'koramangla': 'Koramangala', 'whitefeild': 'Whitefield', 'jaynagar': 'Jayanagar',
                            'marathalli': 'Marathahalli', 'banashankri': 'Banashankari', 'hydrabad': 'Hyderabad',
                            'chenai': 'Chennai', 'bengalore': 'Bengaluru'}.items():
            self.assertEqual((self.first(query, BENGALURU) or '').split(',')[0], want, query)

    def test_named_city_decides_between_places_with_the_same_name(self):
        for query in ('jaynagar bangalore', 'jaynagar, bengaluru', 'jaynagar in bangalore, India'):
            self.assertEqual(self.first(query), 'Jayanagar, near Bengaluru, suburb, India', query)

    def test_a_result_can_be_searched_again(self):
        for result in similar_places('yashwanthpur railway station') + similar_places('koramangla', BENGALURU):
            again = similar_places(result['display_name'])
            self.assertEqual(again[0]['display_name'], result['display_name'])

    def test_nonsense_finds_nothing(self):
        for query in ('xyzzyqq', 'qwrtplk station', 'asdfghjkl', 'railway station', '...', '', 'ಯಶವಂತಪುರ', 'a' * 200):
            self.assertEqual(similar_places(query, BENGALURU), [], query)


class SearchPlacesTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def post(self, body):
        return self.client.post('/search-location/', body if isinstance(body, str) else json.dumps(body),
                                content_type='application/json')

    def test_exact_results_are_untouched_and_cached(self):
        with nominatim(EXACT) as get:
            self.assertEqual(search_places('Indiranagar'), EXACT)
            self.assertEqual(search_places('indiranagar '), EXACT)
        self.assertEqual(get.call_count, 1)

    def test_endpoint_falls_back_to_similar_names(self):
        with nominatim([]):
            data = self.post({'query': 'yashwanthpur railway station'}).json()
        self.assertTrue(data['success'])
        self.assertTrue(data['results'][0]['display_name'].startswith('Yesvantpur Junction'))

    def test_near_is_used_and_bad_values_ignored(self):
        with nominatim([]):
            near = self.post({'query': 'jaynagar', 'near': {'lat': 12.97, 'lon': 77.59}}).json()['results']
            self.assertIn('Bengaluru', near[0]['display_name'])
            for bad in ({'lat': 'x', 'lon': 1}, {'lat': 'nan', 'lon': 'nan'}, {'lat': 900, 'lon': 0}, [], 'here', None):
                self.assertTrue(self.post({'query': 'koramangla', 'near': bad}).json()['results'], bad)

    def test_search_service_down(self):
        with patch('tracker.geocoding.requests.get', side_effect=requests.ConnectionError('secret-host')):
            self.assertTrue(self.post({'query': 'koramangla'}).json()['results'])
            data = self.post({'query': 'xyzzyqq'}).json()
        self.assertFalse(data['success'])
        self.assertNotIn('secret-host', json.dumps(data))

    def test_bad_requests(self):
        self.assertEqual(self.post('{').status_code, 400)
        self.assertEqual(self.post('[]').status_code, 400)
        self.assertEqual(self.post({'query': ''}).json(), {'success': True, 'results': []})
        self.assertFalse(self.client.get('/search-location/').json()['success'])

    def test_assistant_uses_the_same_search(self):
        with nominatim([]):
            self.assertTrue(_geocode_place('koramangla')['name'].startswith('Koramangala'))
            self.assertIsNone(_geocode_place('xyzzyqq'))
