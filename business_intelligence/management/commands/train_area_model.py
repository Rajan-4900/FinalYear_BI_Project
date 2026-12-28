import csv
import json
import math
import time

import numpy as np
import requests
from django.core.management.base import BaseCommand, CommandError
from pathlib import Path

from business_intelligence import analysis, area_model as am

# Development cities: every setting was chosen by leaving one of these out at a time.
DEV = {
    'bengaluru': (12.9716, 77.5946), 'chennai': (13.0604, 80.2496), 'hyderabad': (17.4126, 78.4482),
    'mumbai': (19.0896, 72.8656), 'delhi': (28.6139, 77.2090), 'pune': (18.5204, 73.8567),
    'kolkata': (22.5626, 88.3630), 'ahmedabad': (23.0300, 72.5600), 'jaipur': (26.9124, 75.7873),
    'kochi': (9.9816, 76.2999),
}
# Test cities: never used for training or for choosing settings.
TEST = {
    'mysuru': (12.3052, 76.6552), 'coimbatore': (11.0168, 76.9558), 'lucknow': (26.8467, 80.9462),
    'chandigarh': (30.7333, 76.7794),
}
CITY_RADIUS_M = 8000
GRID_M = range(-6000, 6001, 1500)
AREAS_CSV = am.DATA_DIR / 'areas.csv'


def fit(counts, category):
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    y = counts[:, 0, am.KINDS.index(category)] > 0
    scaler = StandardScaler()
    x = scaler.fit_transform(am.features(counts, category))
    return scaler, LogisticRegression(C=0.02, max_iter=1000).fit(x, y), y.mean() > 0.5


def score(train, test):
    """(truth, probability, most-common-answer baseline), each len(test) x categories."""
    truth, prob, base = [], [], []
    for category in am.CATEGORIES:
        scaler, model, common = fit(train, category)
        truth.append(test[:, 0, am.KINDS.index(category)] > 0)
        prob.append(model.predict_proba(scaler.transform(am.features(test, category)))[:, 1])
        base.append(np.full(len(test), common))
    return tuple(np.array(a).T for a in (truth, prob, base))


def summary(truth, prob, base):
    right, sure = (prob > 0.5) == truth, np.maximum(prob, 1 - prob) >= am.CONFIDENT
    out = {
        'areas': len(truth), 'decisions': int(truth.size),
        'accuracy_all': right.mean(), 'baseline_all': (base == truth).mean(),
        'balanced_accuracy_all': (right[truth].mean() + right[~truth].mean()) / 2,
        'confident_share': sure.mean(), 'accuracy_confident': right[sure].mean(),
        'baseline_confident': (base == truth)[sure].mean(),
        'accuracy_when_supported': right[sure & (prob > 0.5)].mean(),
        'accuracy_when_unlikely': right[sure & (prob <= 0.5)].mean(),
        'by_category': {c: {'accuracy_all': round(float(right[:, i].mean()), 3),
                            'baseline_all': round(float((base == truth)[:, i].mean()), 3)}
                        for i, c in enumerate(am.CATEGORIES)},
    }
    return {k: round(float(v), 3) if isinstance(v, np.floating) else v for k, v in out.items()}


class Command(BaseCommand):
    help = 'Train the area model and measure it on unseen cities. --osm-dir also rebuilds the dataset.'

    def add_arguments(self, parser):
        parser.add_argument('--osm-dir', help='Folder for raw city downloads (missing cities are fetched).')
        parser.add_argument('--final', action='store_true', help='Score the test cities and save the model.')

    def handle(self, *args, **options):
        if options['osm_dir']:
            self.build(Path(options['osm_dir']))
        with open(AREAS_CSV, newline='') as f:
            rows = list(csv.reader(f))[1:]
        city = np.array([r[0] for r in rows])
        counts = np.array([[int(v) for v in r[3:]] for r in rows]).reshape(len(rows), 2, len(am.KINDS))

        folds = [score(counts[np.isin(city, [c for c in DEV if c != left])], counts[city == left]) for left in DEV]
        report = {'development_leave_one_city_out': summary(*map(np.concatenate, zip(*folds)))}
        if options['final']:
            dev = counts[np.isin(city, list(DEV))]
            tested = {c: score(dev, counts[city == c]) for c in TEST}
            report['test_unseen_cities'] = summary(*map(np.concatenate, zip(*tested.values())))
            report['test_by_city'] = {c: {k: summary(*s)[k] for k in ('areas', 'accuracy_all', 'accuracy_confident', 'confident_share')}
                                      for c, s in tested.items()}
            self.save(dev, report)
        self.stdout.write(json.dumps(report, indent=1))

    def save(self, counts, report):
        # The saved model is the one that was tested: development cities only.
        categories = {}
        for category in am.CATEGORIES:
            scaler, model, _ = fit(counts, category)
            own = counts[:, 0, am.KINDS.index(category)]
            categories[category] = {
                'mean': scaler.mean_.round(5).tolist(), 'scale': scaler.scale_.round(5).tolist(),
                'coef': model.coef_[0].round(5).tolist(), 'intercept': round(float(model.intercept_[0]), 5),
                'typical_count': float(np.median(own[own > 0])),
            }
        am.MODEL_PATH.write_text(json.dumps({'confident': am.CONFIDENT, 'evaluation': report, 'categories': categories}))

    def build(self, folder):
        folder.mkdir(parents=True, exist_ok=True)
        with open(AREAS_CSV, 'w', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['city', 'lat', 'lon', *(f'{ring}_{k}' for ring in ('within_1km', '1_to_2km') for k in am.KINDS)])
            for name, (lat0, lon0) in {**DEV, **TEST}.items():
                points = am.to_points(self.city(folder / f'{name}.json', lat0, lon0))
                for north in GRID_M:
                    for east in GRID_M:
                        lat = lat0 + north / 111320
                        lon = lon0 + east / (111320 * math.cos(math.radians(lat0)))
                        counts = am.count_kinds(lat, lon, points)
                        if counts[0].sum() >= am.MIN_PLACES:
                            writer.writerow([name, round(lat, 5), round(lon, 5), *counts.ravel()])

    def city(self, path, lat, lon):
        if not path.exists():
            query = analysis._build_overpass_query(lat, lon, CITY_RADIUS_M).replace('[timeout:25]', '[timeout:90]')
            for _ in range(4):
                response = requests.post('https://overpass-api.de/api/interpreter', data={'data': query},
                                         headers={'User-Agent': 'osm-area-model/1.0'}, timeout=110)
                if response.ok and response.json().get('elements') and 'error' not in response.json().get('remark', ''):
                    path.write_text(response.text)
                    break
                time.sleep(15)
            else:
                raise CommandError(f'OpenStreetMap did not return {path.stem}; run the command again later.')
        return json.loads(path.read_text())['elements']
