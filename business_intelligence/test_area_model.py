import csv
import json
from unittest.mock import patch

import numpy as np
from django.test import SimpleTestCase

from business_intelligence import analysis, area_model as am
from business_intelligence.management.commands import train_area_model as training

LAT, LON = 12.97, 77.59


def place(north_m, **tags):
    return {'lat': LAT + north_m / 111320, 'lon': LON, 'tags': tags}


def busy_area(**extra):
    kinds = [dict(shop='clothes'), dict(shop='supermarket'), dict(amenity='restaurant'), dict(amenity='bank'),
             dict(shop='mobile_phone'), dict(amenity='school'), dict(shop='hairdresser'), dict(office='company')]
    return [place(50 * i, **tags) for i in range(1, 9) for tags in kinds]


class AreaModelTests(SimpleTestCase):
    def test_counts_split_by_distance_and_read_way_centres(self):
        way = {'center': {'lat': LAT, 'lon': LON}, 'tags': {'shop': 'chemist'}}
        counts = am.count_kinds(LAT, LON, am.to_points([way, place(1500, amenity='pharmacy'), place(2500, amenity='pharmacy'), {'tags': {}}]))
        self.assertEqual(counts[:, am.KINDS.index('pharmacy')].tolist(), [1, 1])
        self.assertEqual(counts.sum(), 2)

    def test_the_answer_is_hidden_from_the_inputs(self):
        for category in am.CATEGORIES:
            counts = np.ones((1, 2, len(am.KINDS)))
            more = counts.copy()
            more[0, 0, am.KINDS.index(category)] = 50
            np.testing.assert_array_equal(am.features(counts, category), am.features(more, category))

    def test_too_few_places_gives_no_answer(self):
        self.assertIsNone(am.assess_area(LAT, LON, []))
        self.assertIsNone(am.assess_area(LAT, LON, busy_area()[:am.MIN_PLACES - 1]))

    def test_verdicts_follow_the_confidence_limit_and_supported_come_first(self):
        rows = am.assess_area(LAT, LON, busy_area())
        self.assertEqual(len(rows), len(am.CATEGORIES))
        for r in rows:
            expected = 'supported' if r['probability'] >= .75 else 'unlikely' if r['probability'] <= .25 else 'unsure'
            self.assertEqual(r['verdict'], expected)
        order = [('supported', 'unsure', 'unlikely').index(r['verdict']) for r in rows]
        self.assertEqual(order, sorted(order))
        json.dumps(rows)

    def test_test_cities_are_not_development_cities(self):
        self.assertFalse(set(training.DEV) & set(training.TEST))

    def test_saved_model_reproduces_the_published_test_score(self):
        with open(training.AREAS_CSV, newline='') as f:
            rows = [r for r in list(csv.reader(f))[1:] if r[0] in training.TEST]
        counts = np.array([[int(v) for v in r[3:]] for r in rows]).reshape(len(rows), 2, -1)
        right, sure = [], []
        for category, w in am.load_model()['categories'].items():
            p = 1 / (1 + np.exp(-((am.features(counts, category) - w['mean']) / w['scale'] @ np.array(w['coef']) + w['intercept'])))
            right.append((p > .5) == (counts[:, 0, am.KINDS.index(category)] > 0))
            sure.append(np.maximum(p, 1 - p) >= am.CONFIDENT)
        right, sure = np.array(right), np.array(sure)
        published = am.load_model()['evaluation']['test_unseen_cities']
        self.assertAlmostEqual(right.mean(), published['accuracy_all'], delta=0.002)
        self.assertAlmostEqual(right[sure].mean(), published['accuracy_confident'], delta=0.002)


class RecommendationTests(SimpleTestCase):
    def test_site_uses_the_area_model(self):
        rows = am.assess_area(LAT, LON, busy_area())
        block = analysis.build_business_prediction('high', busy_area(), LAT, LON)
        self.assertEqual(block['primary'], rows[0]['business'])
        self.assertEqual(block['area_model'], rows)

    def test_sparse_area_falls_back_and_says_so(self):
        block = analysis.build_business_prediction('low', [], LAT, LON)
        self.assertTrue(block['primary'])
        self.assertIsNone(block['area_model'])

    def test_every_page_gives_the_same_pick(self):
        with patch.object(analysis, 'predict_business', side_effect=AssertionError('old lookup used')):
            verdict = analysis.evaluate_feasibility(analysis.feasibility_elements(busy_area()), LAT, LON, 'zoo', area_elements=busy_area())
        pick = analysis.build_business_prediction('high', busy_area(), LAT, LON)['primary']
        self.assertEqual(verdict['recommended_business'], pick.lower().replace(' ', '_'))
