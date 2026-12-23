import requests
import math
import random
from datetime import datetime

# --- ADVANCED BUSINESS METRICS & CONFIG ---
BUSINESS_METRICS = {
    'cafe': {
        'avg_spend': 350, 
        'base_conv': 0.18, 
        'label': 'Hospitality',
        'optimal_range': (20, 60),  # Ideal crowd per hour
        'sensitivity': 'high'       # Highly sensitive to overcrowding
    },
    'restaurant': {
        'avg_spend': 1200, 
        'base_conv': 0.10, 
        'label': 'Dining',
        'optimal_range': (40, 100),
        'sensitivity': 'medium'
    },
    'fast_food': {
        'avg_spend': 500, 
        'base_conv': 0.25, 
        'label': 'Dining',
        'optimal_range': (50, 150),
        'sensitivity': 'low'
    },
    'shop': {
        'avg_spend': 2000, 
        'base_conv': 0.08, 
        'label': 'Retail',
        'optimal_range': (10, 50),
        'sensitivity': 'medium'
    },
    'supermarket': {
        'avg_spend': 1800, 
        'base_conv': 0.35, 
        'label': 'Retail',
        'optimal_range': (50, 200),
        'sensitivity': 'low'
    },
    'pharmacy': {
        'avg_spend': 800, 
        'base_conv': 0.40, 
        'label': 'Healthcare',
        'optimal_range': (10, 40),
        'sensitivity': 'high' # People need quick service
    },
    'default': {
        'avg_spend': 600, 
        'base_conv': 0.05, 
        'label': 'General Business',
        'optimal_range': (10, 50),
        'sensitivity': 'medium'
    }
}

# CQI Multipliers (Spending Power)
CQI_MULTIPLIERS = {
    'student': 0.6,    # Low spend
    'professional': 1.8, # High spend
    'family': 1.3,      # Medium-High
    'tourist': 2.5,     # Very High
    'resident': 1.0     # Baseline
}

# --- HELPER FUNCTIONS ---

def get_temporal_multiplier():
    """Smart time-of-day multiplier for crowd quality & volume."""
    hour = datetime.now().hour
    # Late Night (0-6)
    if 0 <= hour < 6: return 0.2
    # Morning Rush (6-10) - High volume, low browse time
    if 6 <= hour < 10: return 0.8
    # Lunch Peak (11-14) - Professionals eating out
    if 11 <= hour < 14: return 1.4
    # Afternoon Slump (14-17)
    if 14 <= hour < 17: return 0.9
    # Evening Peak (17-21) - Leisure + Shopping
    if 17 <= hour < 21: return 1.6
    # Late Evening (21-24)
    return 1.1

def calculate_cqi(area_type):
    """
    Calculate Customer Quality Index (CQI) based on inferred area type.
    Returns: float multiplier for revenue.
    """
    # Simply mapping area types to dominant customer profiles
    if area_type == 'college':
        return CQI_MULTIPLIERS['student']
    elif area_type == 'commercial':
        return CQI_MULTIPLIERS['professional']
    elif area_type == 'market' or area_type == 'mall':
        return CQI_MULTIPLIERS['family']
    elif area_type == 'tourism' or area_type == 'attraction':
        return CQI_MULTIPLIERS['tourist']
    return CQI_MULTIPLIERS['resident']

def get_overload_penalty(current_crowd, optimal_max, sensitivity):
    """
    Apply revenue penalty if crowd exceeds optimal capacity.
    Too many people = bad service = lost revenue.
    """
    if current_crowd <= optimal_max:
        return 1.0 # No penalty
    
    excess_ratio = (current_crowd - optimal_max) / optimal_max
    
    # Penalty severity based on business type
    factor = 0.5 if sensitivity == 'high' else 0.2
    
    # If 50% over capacity, penalty is 1.0 - (0.5 * 0.5) = 0.75 (25% loss)
    penalty = max(0.4, 1.0 - (excess_ratio * factor))
    return penalty

def calculate_crowd_score(elements):
    """Returns a score 0-100 indicating crowd density."""
    if not elements: return 0
    return min(len(elements), 100) # Simple cap for UI score

def predict_revenue(dummy_score):
    """Legacy wrapper for simple single-value return (backward compatibility)."""
    score = max(0, min(100, int(dummy_score or 0)))
    # Keep this deterministic and simple for compatibility paths.
    return int(120000 + (score * 7200))

def _infer_area_type(places):
    """Heuristics to guess area type from POIs."""
    counts = {'shop': 0, 'office': 0, 'tourism': 0, 'amenity': 0}
    for p in places:
        tags = p.get('tags', {})
        if 'shop' in tags: counts['shop'] += 1
        if 'office' in tags: counts['office'] += 1
        if 'tourism' in tags: counts['tourism'] += 1
        if 'amenity' in tags: counts['amenity'] += 1
    
    total = len(places)
    if not total: return 'residential'
    
    if counts['office'] > total * 0.2: return 'commercial'
    if counts['tourism'] > total * 0.1: return 'tourism'
    if counts['shop'] > total * 0.4: return 'market'
    return 'residential'

# --- MAIN REVENUE ENGINE ---

def _coord_from_element(el):
    lat = el.get('lat') or (el.get('center') or {}).get('lat')
    lon = el.get('lon') or (el.get('center') or {}).get('lon')
    if lat is None or lon is None:
        return None
    return float(lat), float(lon)


DEPRECATED_REVENUE_FIELDS = ['confidence_score', 'overload_risk', 'hourly_revenue']


def _legacy_revenue_fields(est, hour=None):
    """Old API fields filled from the public-data estimate (kept for compatibility)."""
    daily = est['daily']['mid']
    hour_rev = daily * est['hourly_share'][int(hour) % 24] if hour is not None else est['peak_hour']['revenue']
    return {
        'estimated_daily_revenue': round(daily, 2),
        'estimated_monthly_revenue': round(est['monthly']['mid'], 2),
        'daily_revenue': round(daily, 2),
        'monthly_revenue': round(est['monthly']['mid'], 2),
        'weekly_revenue': round(daily * 7.0, 2),
        'annual_revenue': round(daily * 365.0, 2),
        'peak_hour_revenue': round(est['peak_hour']['revenue'], 2),
        'hourly_revenue': round(hour_rev, 2),
        'revenue_range': {'min': round(est['monthly']['low'], 2), 'max': round(est['monthly']['high'], 2)},
        'confidence': est['confidence'],
        'range_text': est['display']['range_text'],
        'confidence_label': est['display']['confidence_label'],
        'disclaimer': est['display']['disclaimer'],
        'customers_per_day': (round(est['customers_per_day']['value'], 1) if est.get('customers_per_day') else None),
        'best_time': est['best_time'],
        'limiting_factor': est['limiting_factor'],
        'estimate': est,
        'deprecated': list(DEPRECATED_REVENUE_FIELDS),
    }


def _area_admin(places, admin):
    """The area's state/district/city (one cached reverse geocode), unless the caller gave it."""
    if admin is not None:
        return admin
    from .revenue_model import resolve_admin_area
    coords = [c for c in (_coord_from_element(p) for p in places or []) if c]
    if not coords:
        return None
    return resolve_admin_area(sum(c[0] for c in coords) / len(coords), sum(c[1] for c in coords) / len(coords))


def enrich_places_with_revenue(places, targets=None, admin=None):
    """
    Revenue for popular places: the public-data estimate (revenue_model) for each target shop, with
    the old location scores (potential, health, risk) from the prediction engine alongside.
    `targets` (e.g. analysis.sample_places_across_sectors) chooses which places to estimate; by
    default the first 30 named businesses are used. All `places` are the competitor context.
    """
    if not places:
        return [], 0.0

    from .prediction_engine import predict_site_revenue
    from .revenue_model import estimate_place

    target_places = list(targets or [])
    for p in ([] if targets else places):
        tags = p.get('tags', {})
        if 'name' in tags and ('amenity' in tags or 'shop' in tags or 'tourism' in tags):
            target_places.append(p)
            if len(target_places) >= 30:
                break
    if not target_places:
        for p in places:
            if _coord_from_element(p):
                target_places.append(p)
                if len(target_places) >= 20:
                    break

    admin = _area_admin(target_places, admin)
    target_ids = {p.get('id') for p in target_places if p.get('id') is not None}
    # For massive Overpass responses (> 50 items), return only the targets to keep the payload small.
    pool = places if len(places) <= 50 else target_places

    enriched_places = []
    total_area_monthly_revenue = 0.0
    for p in pool:
        coords = _coord_from_element(p)
        if not coords:
            continue
        p_lat, p_lon = coords
        tags = p.get('tags') or {}

        if target_ids and p.get('id') not in target_ids:
            enriched = dict(p)
            enriched['revenue_data'] = {
                'estimated_daily_revenue': 0.0, 'estimated_monthly_revenue': 0.0, 'peak_hour_revenue': 0.0,
                'potential_score': 0, 'business_health': 'Weak', 'overload_risk': 0, 'estimate': None,
                'deprecated': list(DEPRECATED_REVENUE_FIELDS),
            }
            enriched_places.append(enriched)
            continue

        est = estimate_place(p, places, admin=admin)

        # Location scores from the prediction engine (not revenue).
        raw_amenity, raw_shop = tags.get('amenity'), tags.get('shop')
        if raw_amenity in ['cafe', 'restaurant', 'fast_food', 'pharmacy']:
            b_type = raw_amenity
        elif raw_amenity in ['pub', 'bar', 'food_court', 'biergarten']:
            b_type = 'restaurant'
        elif raw_shop == 'supermarket':
            b_type = 'supermarket'
        elif raw_shop:
            b_type = 'shop'
        else:
            b_type = 'default'
        local_elements = [o for o in places if (oc := _coord_from_element(o))
                          and _haversine_m(p_lat, p_lon, oc[0], oc[1]) <= ENGINE_CATCHMENT_M]
        scores = predict_site_revenue(p_lat, p_lon, local_elements, b_type).to_dict()

        revenue_data = _legacy_revenue_fields(est)
        revenue_data.update({
            'potential_score': scores['potential_score'],
            'business_health': scores['business_health'],
            'risk_level': scores['risk_level'],
            'top_positive_factors': scores['top_positive_factors'],
            'top_negative_factors': scores['top_negative_factors'],
            'recommendations': scores['actionable_recommendations'],
            'actionable_recommendations': scores['actionable_recommendations'],
            # Deprecated: the old engine's data-density score, not a confidence in the revenue figure.
            'confidence_score': scores['confidence_score'],
            'overload_risk': int(100 - scores['confidence_score']),
        })
        enriched = dict(p)
        enriched['revenue_data'] = revenue_data
        enriched_places.append(enriched)
        total_area_monthly_revenue += revenue_data['estimated_monthly_revenue']

    enriched_places.sort(key=lambda x: x.get('revenue_data', {}).get('estimated_monthly_revenue', 0), reverse=True)
    return enriched_places, round(total_area_monthly_revenue, 2)


def _haversine_m(lat1, lon1, lat2, lon2):
    r = 6371000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlon / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return r * c


def _daypart_multiplier(hour):
    if 5 <= hour < 10:
        return 0.78, "Morning"
    if 10 <= hour < 14:
        return 1.22, "Lunch Spike"
    if 14 <= hour < 17:
        return 0.95, "Afternoon"
    if 17 <= hour < 22:
        return 1.35, "Evening Peak"
    return 0.58, "Night Drop"


def _infer_customer_mix(elements):
    total = max(1, len(elements))
    students = 0
    professionals = 0
    families = 0
    tourists = 0

    for el in elements:
        tags = el.get('tags') or {}
        amenity = str(tags.get('amenity') or '').lower()
        shop = str(tags.get('shop') or '').lower()
        tourism = str(tags.get('tourism') or '').lower()

        if amenity in {'school', 'college', 'university'}:
            students += 2
        if amenity in {'bank', 'office', 'restaurant', 'cafe'}:
            professionals += 2
        if shop in {'supermarket', 'mall', 'clothes', 'clothing', 'department_store'}:
            families += 2
        if tourism:
            tourists += 3
        if amenity in {'park', 'cinema', 'hospital'}:
            families += 1

    # Baseline mix so sparse data still works.
    students += int(total * 0.10)
    professionals += int(total * 0.16)
    families += int(total * 0.14)
    tourists += int(total * 0.08)

    mix_total = max(1, students + professionals + families + tourists)
    return {
        "students": students / mix_total,
        "professionals": professionals / mix_total,
        "families": families / mix_total,
        "tourists": tourists / mix_total,
    }


def _customer_quality_index(mix):
    return (
        mix["students"] * CQI_MULTIPLIERS["student"] +
        mix["professionals"] * CQI_MULTIPLIERS["professional"] +
        mix["families"] * CQI_MULTIPLIERS["family"] +
        mix["tourists"] * CQI_MULTIPLIERS["tourist"]
    )


def _competition_density(elements, business_type):
    if not elements:
        return 0.0
    needle = (business_type or '').strip().lower().replace(' ', '_')
    if not needle:
        return 0.2
    same = 0
    for el in elements:
        tags = el.get('tags') or {}
        poi = str(tags.get('amenity') or tags.get('shop') or tags.get('tourism') or '').lower().replace(' ', '_')
        if poi and (poi == needle or needle in poi or poi in needle):
            same += 1
    return min(1.0, same / max(1, len(elements)))


def _recommendations_from_metrics(metrics):
    recs = []
    if metrics['overload_risk'] >= 70:
        recs.append("High overload risk detected: add queue automation and split peak-hour staffing.")
    elif metrics['overload_risk'] >= 40:
        recs.append("Moderate overload risk: introduce time-slot discounts to flatten spikes.")
    else:
        recs.append("Low overload risk: scale marketing during lunch/evening to capture unused capacity.")

    if metrics['conversion_rate'] < 0.08:
        recs.append("Conversion is weak: improve storefront visibility and local ad targeting.")
    else:
        recs.append("Conversion is healthy: prioritize upsell bundles to lift average spend.")

    if metrics['customer_quality'] < 1.1:
        recs.append("Customer quality is budget-sensitive: offer value packs and loyalty rewards.")
    elif metrics['customer_quality'] > 1.6:
        recs.append("High-spend audience detected: premium positioning can materially increase revenue.")

    return recs[:3]


# The engine models a local catchment: its competition term is exp(-gamma * n)
# over every same-category place it is given. Feeding it a whole 2-5 km area
# (thousands of places in a city) drove modelled categories to ~0 revenue, so
# callers' elements are cut to this radius around the site, the same catchment
# enrich_places_with_revenue uses for per-place estimates.
ENGINE_CATCHMENT_M = 1500


def engine_catchment(elements, lat, lon, radius_m=ENGINE_CATCHMENT_M):
    """Elements within `radius_m` of (lat, lon): the input the revenue engine is designed for."""
    out = []
    for el in elements or []:
        coords = _coord_from_element(el)
        if coords and _haversine_m(lat, lon, coords[0], coords[1]) <= radius_m:
            out.append(el)
    return out


def calculate_smart_revenue(elements, business_type='default', hour=None, lat=None, lon=None, admin=None):
    """
    Revenue for a planned business of `business_type` at (lat, lon): the public-data estimate
    (revenue_model, same as the map cards) plus the prediction engine's location scores
    (potential, health, risk, factors) on its 1.5 km catchment. Old keys are kept; see 'deprecated'.
    """
    from .prediction_engine import predict_site_revenue, FeatureExtractor
    from .revenue_model import category_for_business, estimate_site, resolve_admin_area

    all_elements = elements or []
    if lat is None or lon is None:
        lats, lons = [], []
        for el in all_elements:
            c = _coord_from_element(el)
            if c:
                lats.append(c[0])
                lons.append(c[1])
        lat = sum(lats) / len(lats) if lats else 19.0760
        lon = sum(lons) / len(lons) if lons else 72.8777
    lat, lon = float(lat), float(lon)
    catchment = engine_catchment(all_elements, lat, lon)

    if admin is None:
        admin = resolve_admin_area(lat, lon)
    est = estimate_site(category_for_business(business_type), lat, lon, all_elements, admin=admin)
    scores = predict_site_revenue(lat, lon, catchment, business_type, hour).to_dict()

    result = _legacy_revenue_fields(est, hour)
    result.update({
        'potential_score': scores['potential_score'],
        'business_health': scores['business_health'],
        'risk_level': scores['risk_level'],
        'top_positive_factors': scores['top_positive_factors'],
        'top_negative_factors': scores['top_negative_factors'],
        'recommendations': scores['actionable_recommendations'],
        'actionable_recommendations': scores['actionable_recommendations'],
        # Deprecated: the old engine's data-density score, not a confidence in the revenue figure.
        'confidence_score': scores['confidence_score'],
        'overload_risk': int(100 - scores['confidence_score']),
    })

    features = FeatureExtractor(lat, lon, business_type).extract_features(catchment)
    now_hour = datetime.now().hour if hour is None else int(hour) % 24
    from .prediction_engine.config import TEMPORAL_PATTERNS
    _, daypart = TEMPORAL_PATTERNS.get(now_hour, (1.0, "Active"))
    result.update({
        'daypart': daypart,
        'footfall': features.expected_visitors,
        'conversion_rate': round(features.competition_score / 1000.0, 4),  # mock proxy (legacy)
        'customer_quality': round(features.income_proxy / 40.0, 3),  # mock proxy (legacy)
        'dynamic_avg_spend': round(features.income_proxy * 10.0, 2),  # mock proxy (legacy)
        'effective_customers': round(features.expected_visitors * 0.1, 2),
    })
    return result


def generate_best_location_candidates(base_lat, base_lon, elements, top_n=3, admin=None):
    """
    Generate 1-3 best locations around a selected point using feasibility scoring.
    Revenue is the public-data estimate (same as the cards); the score is the engine's location score.
    """
    from .revenue_model import category_for_business, estimate_site, resolve_admin_area
    if admin is None:
        admin = resolve_admin_area(base_lat, base_lon)
    offsets = [
        (0.0000, 0.0000), (0.0080, 0.0045), (-0.0080, -0.0040),
        (0.0065, -0.0060), (-0.0060, 0.0065), (0.0120, 0.0000),
        (0.0000, -0.0120), (-0.0110, 0.0020)
    ]

    candidates = []
    for i, (dlat, dlon) in enumerate(offsets, start=1):
        c_lat = float(base_lat) + dlat
        c_lon = float(base_lon) + dlon

        # Build local neighborhood for each candidate.
        local = []
        for el in (elements or []):
            coord = _coord_from_element(el)
            if not coord:
                continue
            if _haversine_m(c_lat, c_lon, coord[0], coord[1]) <= 1700:
                local.append(el)

        # Use our new feature extractor to determine local factors
        from .prediction_engine import FeatureExtractor, predict_site_revenue
        extractor = FeatureExtractor(c_lat, c_lon, 'default')
        features = extractor.extract_features(local)
        
        # Determine the best business type using features
        rec_business = 'supermarket'
        if features.income_proxy > 60.0 and features.competition_score < 45.0:
            rec_business = 'restaurant'
        elif features.demand_supply_ratio > 1.3 and features.expected_visitors > 300:
            rec_business = 'cafe'
        elif features.competition_score > 60.0:
            rec_business = 'pharmacy'

        # Run our prediction engine for this candidate site
        res = predict_site_revenue(c_lat, c_lon, local, rec_business)
        est = estimate_site(category_for_business(rec_business), c_lat, c_lon, elements or [], admin=admin)
        revenue_data = _legacy_revenue_fields(est)
        revenue_data.update({'potential_score': res.potential_score, 'business_health': res.business_health,
                             'risk_level': res.risk_level, 'confidence_score': res.confidence_score,
                             'overload_risk': int(100 - res.confidence_score)})

        # Map factors for candidate representation
        factors = {
            'footfall_potential': round(features.expected_visitors / 10.0, 2), # normalized
            'competition_density': round(features.competition_score, 2),
            'spending_power': round(features.income_proxy, 2),
            'area_growth': round(features.accessibility_score, 2),
            'demand_supply_gap': round(features.demand_supply_ratio * 40.0, 2)
        }

        candidates.append({
            'lat': round(c_lat, 6),
            'lng': round(c_lon, 6),
            'name': f"AI Zone {i}",
            'business_type': rec_business.replace('_', ' ').title(),
            'score': round(res.potential_score, 1),
            'estimated_revenue': revenue_data['estimated_monthly_revenue'],
            'range_text': revenue_data['range_text'],
            'confidence': revenue_data['confidence'],
            'feasibility_factors': factors,
            'revenue_data': revenue_data,
        })

    candidates.sort(key=lambda x: x['score'], reverse=True)
    return candidates[:max(1, min(3, int(top_n or 3)))]
