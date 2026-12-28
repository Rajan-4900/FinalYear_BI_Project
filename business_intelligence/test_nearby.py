import re
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase

from business_intelligence.nearby import KINDS, LIMIT, nearby_places

LAT, LON = 12.97, 77.59


def place(north_m, name='Cafe', **tags):
    return {'lat': LAT + north_m / 111320, 'lon': LON, 'tags': {**({'name': name} if name else {}), **(tags or {'amenity': 'cafe'})}}


class NearbyPlacesTests(SimpleTestCase):
    def find(self, elements, kind='cafe'):
        return nearby_places(elements, LAT, LON, kind, 5000)

    def test_nearest_first_and_only_named_places_of_that_kind_in_range(self):
        places, total = self.find([place(900, 'Far'), place(100, 'Near'), place(50, None), place(60, 'Bank', amenity='bank'), place(6000, 'Out')])
        self.assertEqual(([p['name'] for p in places], total), (['Near', 'Far'], 2))

    def test_total_counts_all_but_the_list_is_short(self):
        places, total = self.find([place(200 * i, f'C{i}') for i in range(1, 21)])
        self.assertEqual((len(places), total), (LIMIT, 20))

    def test_ways_use_their_centre_and_duplicates_are_merged(self):
        way = {'center': {'lat': LAT, 'lon': LON}, 'tags': {'name': 'Cafe', 'amenity': 'cafe'}}
        self.assertEqual(self.find([way, place(5)])[1], 1)

    def test_chatbot_and_server_know_the_same_kinds(self):
        script = (Path(settings.BASE_DIR) / 'static/js/chat-map.js').read_text(encoding='utf-8')
        block = script[script.index('const KINDS = ['):script.index('const KIND_WORDS')]
        self.assertEqual(set(re.findall(r"^\s+\['(\w+)',", block, re.M)), set(KINDS))

    def post(self, **body):
        return self.client.post('/api/nearby-places/', body, content_type='application/json')

    def test_api(self):
        with patch('business_intelligence.views.fetch_area_pois', return_value={'status': 'ok', 'elements': [place(100)]}):
            data = self.post(latitude=LAT, longitude=LON, category='cafe').json()
        self.assertEqual((data['total'], data['places'][0]['name']), (1, 'Cafe'))
        for bad in ({'category': 'cafe'}, {'latitude': LAT, 'longitude': LON, 'category': 'nope'}, {'latitude': LAT, 'longitude': LON, 'category': ['cafe']}):
            self.assertEqual(self.post(**bad).status_code, 400)

    def test_api_says_pending_while_openstreetmap_answers(self):
        with patch('business_intelligence.views.fetch_area_pois', return_value={'status': 'pending', 'error': 'slow', 'retry_after': 4}):
            response = self.post(latitude=LAT, longitude=LON, category='cafe')
        self.assertEqual((response.status_code, response.json()['pending']), (202, True))
