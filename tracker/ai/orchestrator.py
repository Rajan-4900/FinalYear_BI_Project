"""
Centralized AI Orchestrator.
Coordinates Gemini (Primary) and Grok (Secondary) with live platform data.
"""

import re
import json
import logging
from typing import Dict, Any, Optional, Tuple

import requests
from django.core.cache import cache

from .validators import sanitize_input, is_platform_relevant, validate_structured_action
from .prompts import OUT_OF_SCOPE_RESPONSE
from .gemini_service import analyze_location as gemini_analyze
from .grok_service import review_location as grok_review
from .response_merger import merge_ai_results

logger = logging.getLogger(__name__)

# Default reference center (Bangalore, India)
DEFAULT_CENTER = {"lat": 12.9716, "lon": 77.5946, "name": "Bengaluru, Karnataka"}


def _extract_location_and_business_from_query(query: str) -> Tuple[Optional[str], Optional[str]]:
    """Extract location name and business type from natural language queries."""
    trimmed = query.strip()
    
    # 1. "open/start <business> in <place>"
    m1 = re.search(r'\b(?:open|start)\s+(?:a\s+)?(.+?)\s+in\s+(.+)', trimmed, re.I)
    if m1 and m1.group(1).strip() and m1.group(2).strip():
        return m1.group(2).strip(), m1.group(1).strip()
        
    # 2. "<business> in <place>"
    m2 = re.search(r'\b(cafe|restaurant|shop|store|pharmacy|supermarket|gym|salon|bakery|boutique|hotel|warehouse|food\s*court)\s+in\s+(.+)', trimmed, re.I)
    if m2 and m2.group(2).strip():
        return m2.group(2).strip(), m2.group(1).strip()
        
    # 3. "analyze/check/about <place>", keeping a business named elsewhere ("is a cafe feasible in X")
    m3 = re.search(r'\b(?:analyze|check|about|explore|in|at)\s+([A-Za-z0-9\s,\.-]+)', trimmed, re.I)
    if m3 and len(m3.group(1).strip()) > 2:
        biz = re.search(r'\b(cafe|restaurant|pharmacy|supermarket|gym|salon|bakery|boutique|hotel|warehouse|'
                        r'food\s*court|clothing\s*store|book\s*store|dairy\s*shop|fast\s*food)\b', trimmed, re.I)
        return m3.group(1).strip(), (biz.group(1).lower() if biz else None)
        
    return None, None


# Questions about the platform's own features, answered directly with a button to the feature.
# Each entry: (trigger phrases, reply, actions). Checked in order; first match wins.
FEATURE_ANSWERS = [
    (('synergy',),
     "🔗 **Synergy analysis** shows how the businesses already around a location help (or hurt) the one you want to open. "
     "For each recommendation it gives a **synergy score out of 100**, a level (High / Medium / Low), the main nearby "
     "businesses that feed you customers, and the revenue **with synergy** (conservative / moderate / optimistic uplift, "
     "each capped) next to the base projection.\n\nYou'll find it on the dashboard under the recommendation cards, in "
     "**Business Analytics**, and in Section 7 of the PDF report. Analyse a location on the map first.",
     [{"intent": "view_synergy", "label": "🔗 Open Synergy Analysis"},
      {"intent": "view_heatmap", "label": "🔥 View Heatmap"}]),
    (('3d', 'revenue graph', 'revenue chart', 'projected revenue', 'revenue timeline', 'revenue trend', 'live revenue',
      'analytics graph', 'bar graph'),
     "📊 The **Projected revenue 3D graph** (Business Analytics) shows the revenue engine's estimate for every business "
     "category within the 5 km radius, spread over time. Switch between **Live, Daily, Weekly and Monthly** views, drag to "
     "rotate, scroll to zoom, and use **View as table** for the exact numbers. The cards above it show the total projected "
     "revenue, peak period, top category and growth.\n\nThese are model projections from OpenStreetMap places, not real "
     "sales. Analyse a location on the map first so the graph has data.",
     [{"intent": "view_revenue_graph", "label": "📊 Open Revenue Graph"},
      {"intent": "view_heatmap", "label": "🔥 View Heatmap"}]),
    (('favorite', 'favourite', 'saved place', 'saved location', 'saved spot', 'my places', 'compare places',
      'compare saved'),
     "❤️ **Favorites**: tap the heart on the map (next to the selected place's name) to save a location. On the "
     "**Favorites** page every saved place shows its latest analysis: projected monthly revenue and synergy score. "
     "Select several places and generate a **Favorites comparison report** (PDF) that ranks them side by side with "
     "crowd level, revenue estimate, potential score, competitors, a Go / No-Go verdict and a SWOT for each place.",
     [{"intent": "open_favorites", "label": "❤️ Open Favorites"}]),
    (('recommendation', 'top 5', 'which business should', 'what business should'),
     "💡 **Business Recommendations** (dashboard sidebar) lists the **Top 5 businesses** for the area you analysed on "
     "the map, each with projected monthly revenue, break-even, competition and a synergy score. Tap the ❤️ on a card to "
     "save it to Favorites.\n\nSearch a place or use *\"find my location\"* on the map first so the cards have an area. "
     "Needs sign-in.",
     [{"intent": "open_recommendations", "label": "💡 Open Recommendations"},
      {"intent": "view_heatmap", "label": "🔥 View Heatmap"}]),
    (('startup form', 'business form', 'feasibility form', 'feasibility engine'),
     "📋 The **Startup Form** (dashboard sidebar) takes your name, email, phone, the **business type**, the **location** "
     "and the **crowd intensity** you want (High / Medium / Low). On submit it saves your inquiry, checks feasibility for "
     "that business at that place, and takes you to the matching area on the map.\n\nFor a quick check without the form, "
     "just ask me: *\"is a cafe feasible in Koramangala?\"*",
     [{"intent": "open_form", "label": "📋 Open Startup Form"}]),
    (('guided tour', 'the tour', 'a tour', 'start tour', 'walkthrough', 'tutorial', 'onboarding'),
     "🧭 The **Guided Tour** walks you through the platform step by step: the map, Business Analytics, Recommendations, "
     "the Startup Form and Favorites. Start it from **Guided Tour** in the dashboard sidebar, or with the button below.",
     [{"intent": "start_tour", "label": "🧭 Start Guided Tour"}]),
    (('report',),
     "📄 The **PDF report** covers the selected location in 11 sections: executive summary, location overview, crowd "
     "heatmap, business recommendations, competition, revenue forecast, synergy, feasibility, roadmap, risks and a final "
     "checklist. The summary opens with a **Key points at a glance** box (verdict, base-case sales, biggest advantage, "
     "biggest risk, first step), and important figures (₹ amounts, %, scores) and keywords are highlighted throughout. "
     "Every figure is labelled Observed, Estimate, AI text or Template text.\n\nSelect a location, then say "
     "*\"generate a report\"*.",
     [{"intent": "generate_report", "label": "📄 Generate PDF report"},
      {"intent": "open_favorites", "label": "❤️ Compare Favorites"}]),
]

_FEATURE_QUESTION = re.compile(
    r'^\s*(what|how|where|why|which|explain|tell\s+me|show|open|take\s+me|go\s+to|can\s+i|can\s+you|do\s+you|is\s+there|'
    r'i\s+want\s+to\s+see|view|see)\b', re.IGNORECASE)


# "in Indiranagar", "near MG Road": the question is about a place, so the AI answers it with live data.
_NAMES_A_PLACE = re.compile(r'\b(?:in|at|near)\s+(?!the\b|my\b|this\b|that\b|a\b|an\b|it\b|me\b)[a-z]{3,}', re.IGNORECASE)


def _feature_answer(query: str) -> Optional[Dict[str, Any]]:
    """Answer questions about the platform's features (synergy, 3D graph, favorites, report)."""
    lower = query.lower()
    if _NAMES_A_PLACE.search(lower):
        return None
    for triggers, message, actions in FEATURE_ANSWERS:
        if not any(t in lower for t in triggers):
            continue
        # Bare feature names ("synergy", "favorites") count; otherwise it has to be phrased as a question
        # or command, so "revenue graph for a cafe in Indiranagar" style analysis requests still reach the AI.
        if len(lower.split()) > 3 and not _FEATURE_QUESTION.match(lower):
            return None
        return {"success": True, "message": message, "structured_actions": list(actions)}
    return None


def _geocode_place(place_name: str) -> Optional[Dict[str, Any]]:
    """Geocode a place name in India using Nominatim with caching."""
    if not place_name:
        return None
        
    cache_key = f"geocode_{place_name.lower().replace(' ', '_')}"
    cached = cache.get(cache_key)
    if cached:
        return cached
        
    try:
        url = "https://nominatim.openstreetmap.org/search"
        headers = {'User-Agent': 'CrowdHeatmapApp/1.0 (Django Business Intelligence Platform)'}
        query_str = place_name if (',' in place_name or 'india' in place_name.lower()) else f"{place_name}, India"
        params = {
            "q": query_str,
            "format": "json",
            "limit": 1,
            "countrycodes": "in"
        }
        resp = requests.get(url, headers=headers, params=params, timeout=8)
        if resp.status_code == 200:
            data = resp.json()
            if data and len(data) > 0:
                result = {
                    "name": data[0].get("display_name", place_name),
                    "lat": float(data[0]["lat"]),
                    "lon": float(data[0]["lon"])
                }
                cache.set(cache_key, result, timeout=86400) # Cache for 24 hours
                return result
    except Exception as e:
        logger.warning(f"Geocoding error for {place_name}: {e}")
        
    return None


def _build_trusted_location_context(
    lat: float,
    lon: float,
    name: str,
    requested_business: Optional[str] = None
) -> Dict[str, Any]:
    """
    Construct a complete, factual location context dictionary by executing
    the platform's spatial queries, ML predictions, and revenue models.
    """
    # Same cached 5 km area data the map uses (one Overpass fetch per place),
    # cut to the 2 km the assistant reports on.
    from business_intelligence import analysis as area_analysis
    from business_intelligence import utils
    from business_intelligence.analysis import recommend_for_area

    fetched = area_analysis.fetch_area_pois(lat, lon, area_analysis.HEATMAP_RADIUS_M)
    if fetched['status'] != 'ok':
        # Pending or failed fetch: an empty area here would read as "0 places, high risk".
        raise RuntimeError(fetched.get('error') or f"OpenStreetMap data {fetched['status']}")
    elements = area_analysis.elements_within(fetched['elements'], lat, lon, 2000)

    # 2. Sector crowd levels (same density rules as the website heatmap)
    grid = area_analysis.classify_sectors(elements, lat, lon, 2000)
    high_count, med_count, low_count = len(grid['high']), len(grid['medium']), len(grid['low'])
    dominant_intensity = grid['dominant']

    # 3. Machine Learning Business Prediction
    predicted_business, _ = recommend_for_area(dominant_intensity, elements, lat, lon)
    target_business = requested_business or predicted_business

    # 4. Count nearby direct competitors
    # Same matching rule as the revenue engine (gyms are leisure=fitness_centre, etc.)
    from business_intelligence.prediction_engine.huff_layer import is_competitor, poi_type_of
    norm_target = target_business.lower().replace(' ', '_')
    competitor_count = sum(1 for el in elements if is_competitor(poi_type_of(el.get('tags')), norm_target))

    # 5. Spatial Revenue Engine & POI Enrichment
    targets = area_analysis.sample_places_across_sectors(elements, lat, lon, 2000, limit=12)
    enriched_places, total_area_rev = utils.enrich_places_with_revenue(elements, targets=targets)
    crowd_score = utils.calculate_crowd_score(elements)

    # Revenue for the target business (engine catchment applied, as on the website)
    rev = utils.calculate_smart_revenue(elements, business_type=target_business.lower().replace(' ', '_'), lat=lat, lon=lon)
    res_dict = {'potential_score': rev['potential_score'], 'daily_revenue': rev['daily_revenue'],
                'monthly_revenue': rev['monthly_revenue'], 'annual_revenue': rev['annual_revenue'],
                'confidence_score': rev['confidence_score'], 'revenue_range': rev['revenue_range'],
                'risk_level': rev['risk_level'], 'confidence': rev['confidence'], 'range_text': rev['range_text'],
                'disclaimer': rev['disclaimer'], 'customers_per_day': rev['customers_per_day'],
                'why': (rev.get('estimate') or {}).get('why')}

    return {
        "location": {
            "name": name,
            "latitude": round(lat, 5),
            "longitude": round(lon, 5)
        },
        "radius_km": 2.0,
        "crowd_analysis": {
            "dominant_intensity": dominant_intensity,
            "high_sectors": high_count,
            "medium_sectors": med_count,
            "low_sectors": low_count
        },
        "poi_count": len(elements),
        "potential_score": res_dict["potential_score"],
        "crowd_score": crowd_score,
        "business_prediction": target_business,
        "ml_recommended_business": predicted_business,
        "revenue_prediction": {
            "daily_revenue": res_dict["daily_revenue"],
            "monthly_estimate": res_dict["monthly_revenue"],
            "annual_revenue": res_dict["annual_revenue"],
            "monthly_range_text": res_dict["range_text"],
            "confidence": res_dict["confidence"],              # 'medium' | 'low' (never 'high')
            "confidence_score": res_dict["confidence_score"],  # deprecated: old engine data-density score
            "revenue_range": res_dict["revenue_range"],
            "customers_per_day": res_dict["customers_per_day"],
            "why": res_dict["why"],
            "disclaimer": res_dict["disclaimer"],
            "risk_level": res_dict["risk_level"]
        },
        "competition": {
            "target_business": target_business,
            "nearby_competitors": competitor_count
        },
        "popular_places": [
            {
                "name": p.get("tags", {}).get("name", "Local Business"),
                "type": p.get("tags", {}).get("amenity") or p.get("tags", {}).get("shop") or "Business",
                "monthly_revenue": p.get("revenue_data", {}).get("estimated_monthly_revenue", 0)
            }
            for p in enriched_places[:6]
        ],
        "total_area_monthly_revenue": total_area_rev
    }


def process_user_query(
    user_query: str,
    client_location_context: Optional[Dict[str, Any]] = None,
    session_history: Optional[Any] = None
) -> Dict[str, Any]:
    """
    Main entrypoint for the Dual-AI Intelligence Orchestrator.
    Handles intent classification, location context resolution, Gemini & Grok invocations, and response merging.
    """
    sanitized_query = sanitize_input(user_query, 1000)
    
    if not sanitized_query:
        return {
            "success": False,
            "message": "Please enter a message or location to analyze.",
            "structured_actions": []
        }

    # Step 0: Report requests go to the shared report generator (report_generator app),
    # never to a default or stale location.
    from report_generator.intent import is_report_request, chat_response as report_chat_response
    if is_report_request(sanitized_query):
        reply = report_chat_response(client_location_context)
        reply['structured_actions'] = [a for a in (validate_structured_action(x) for x in reply['structured_actions']) if a]
        return reply

    # Step 1: Handle Friendly Conversational Chat, Greetings & Identity (Instant responses like Gemini/ChatGPT)
    lower = sanitized_query.lower().strip()
    clean_lower = re.sub(r'[^\w\s]', '', lower)

    # 1a. Name & Identity
    if any(p in clean_lower for p in ['what is your name', 'whats your name', 'what is ur name', 'whats ur name', 'your name', 'ur name', 'who are you', 'who r u']):
        return {
            "success": True,
            "message": "Hey there! 😊 I'm **AI Assistant**, your smart location intelligence co-pilot and business partner! You can chat with me just like a friend. I can help you evaluate crowd density, scout locations, check feasibility, or navigate anywhere on the platform. What's on your mind today?",
            "structured_actions": [
                {"intent": "view_heatmap", "label": "🔥 View Heatmap"},
                {"intent": "open_dashboard", "label": "📈 Open Dashboard"},
            ]
        }

    # 1b. Greetings
    if lower in ['hi', 'hello', 'hey', 'heya', 'hola', 'yo', 'sup', 'howdy', 'good morning', 'good afternoon', 'good evening'] or re.search(r'^(hi|hello|hey|yo)\b', lower):
        return {
            "success": True,
            "message": "Hey! 👋 Great to chat with you! How's your day going? Feel free to ask me anything about the platform, locations, or tell me what business ideas you're exploring!",
            "structured_actions": [
                {"intent": "view_heatmap", "label": "🔥 View Heatmap"},
                {"intent": "open_dashboard", "label": "📈 Open Dashboard"},
            ]
        }

    # 1c. How are you / Friendly check-in
    if any(p in clean_lower for p in ['how are you', 'how r u', 'how are you doing', 'hows it going', 'whats up', 'how do you do']):
        return {
            "success": True,
            "message": "I'm doing fantastic, thanks for asking! 😊 Always excited to help you scout great locations and explore business feasibility. How are you doing today?",
            "structured_actions": [
                {"intent": "view_heatmap", "label": "🔥 View Heatmap"},
                {"intent": "open_dashboard", "label": "📈 Open Dashboard"},
            ]
        }

    # 1d. Friends / Companionship
    if any(p in clean_lower for p in ['can we be friends', 'be my friend', 'are we friends', 'lets be friends']):
        return {
            "success": True,
            "message": "Of course we can! 🤝 I'd love to be your friend and business brainstorming buddy. Tell me, what kind of venture or ideas are you passionate about?",
            "structured_actions": []
        }

    # 1e. Jokes & Humor
    if any(p in clean_lower for p in ['tell me a joke', 'joke', 'make me laugh', 'say something funny']):
        return {
            "success": True,
            "message": "Why did the coffee shop open next to the gym? Because they knew the customers loved an extra shot of energy! ☕💪 What kind of business would you love to start?",
            "structured_actions": []
        }

    # 1f. Gratitude
    if any(p in clean_lower for p in ['thank you', 'thanks', 'thx', 'thank u', 'appreciate it']):
        return {
            "success": True,
            "message": "You're very welcome! Always happy to help a friend. 😊 Let me know anytime you want to check another spot or view the heatmap!",
            "structured_actions": []
        }

    # 1g. Affirmations
    if lower in ['cool', 'awesome', 'nice', 'great', 'good', 'super', 'amazing', 'ok', 'okay', 'got it']:
        return {
            "success": True,
            "message": "Awesome! 👍 Whenever you're ready, ask me about any area, or let me know if you want to jump to the map, analytics, or reports!",
            "structured_actions": [
                {"intent": "view_heatmap", "label": "🔥 View Heatmap"},
                {"intent": "open_dashboard", "label": "📈 Open Dashboard"},
            ]
        }

    # 1h. General capabilities / Help
    if clean_lower.strip() in ['help', 'what can you do', 'commands', 'what do you do', 'how does this work',
                               'how do i use this', 'what can i do here', 'features', 'what are the features']:
        return {
            "success": True,
            "message": """I'm your **AI Assistant** and business partner! 🚀 Here is what we can do together:
• **Chat & brainstorm**: Ask me questions like a friend about business ideas and locations
• **Check Feasibility**: Ask *"Is a cafe feasible in Koramangala?"*
• **Analyze Footfall**: Ask *"Show crowd density in Indiranagar"*
• **Search the map**: *"Search for HSR Layout"* or *"Where is MG Road?"*
• **Discover places**: *"Popular places in Indiranagar"*, *"Find cafes near me"*, *"Hospitals near Whitefield"*
• **Control the map**: *"Zoom in"*, *"Recenter"*, *"Clear pins"*, *"Find my location"*
• **Projected revenue 3D graph**: Live, daily, weekly and monthly revenue by business category
• **Business Recommendations**: Top 5 businesses for the area you analysed
• **Synergy analysis**: How nearby businesses lift your revenue, with a score out of 100
• **Startup Form**: Submit your business idea for a feasibility check and a map redirect
• **Favorites**: Save places with the ❤️ and compare them in one PDF report
• **PDF report**: Say *"Generate a report"* for an 11-section report with the key points highlighted
• **Guided Tour**: Say *"Start the tour"* for a step-by-step walkthrough
• **Navigate Anywhere**: Say *"Take me to map"*, *"Show analytics"*, *"Open my favorites"* or *"Contact us"*

What are you thinking of launching?""",
            "structured_actions": [
                {"intent": "view_heatmap", "label": "🔥 View Heatmap"},
                {"intent": "view_revenue_graph", "label": "📊 Revenue Graph"},
                {"intent": "open_recommendations", "label": "💡 Recommendations"},
                {"intent": "view_synergy", "label": "🔗 Synergy Analysis"},
                {"intent": "open_favorites", "label": "❤️ Favorites"},
                {"intent": "start_tour", "label": "🧭 Guided Tour"},
            ]
        }

    # 1i. Questions about the platform's features
    feature_reply = _feature_answer(sanitized_query)
    if feature_reply:
        return feature_reply

    # Step 2: Validate Query Relevance (Strict Domain Scope for specialized queries)
    if not is_platform_relevant(sanitized_query):
        return {
            "success": True,
            "message": OUT_OF_SCOPE_RESPONSE,
            "structured_actions": [
                {"intent": "view_heatmap", "label": "🔥 View Heatmap"},
                {"intent": "open_dashboard", "label": "📈 Open Dashboard"},
            ]
        }

    # Step 3: Extract Location & Resolve Coordinates
    query_place, query_biz = _extract_location_and_business_from_query(sanitized_query)
    
    lat = None
    lon = None
    place_name = None

    if query_place:
        geocoded = _geocode_place(query_place)
        if geocoded:
            lat = geocoded["lat"]
            lon = geocoded["lon"]
            place_name = geocoded["name"]

    # Fallback to client location context if not extracted from text
    if lat is None or lon is None:
        if client_location_context and isinstance(client_location_context, dict):
            c_lat = client_location_context.get("lat") or client_location_context.get("latitude")
            c_lon = client_location_context.get("lng") or client_location_context.get("lon") or client_location_context.get("longitude")
            if c_lat and c_lon:
                try:
                    lat = float(c_lat)
                    lon = float(c_lon)
                    place_name = client_location_context.get("name") or client_location_context.get("label") or "Current Selected Area"
                except (ValueError, TypeError):
                    pass

    # Default location if no coordinates resolved
    if lat is None or lon is None:
        lat = DEFAULT_CENTER["lat"]
        lon = DEFAULT_CENTER["lon"]
        place_name = DEFAULT_CENTER["name"]

    # Step 4: Build Ground-Truth Location Context
    try:
        trusted_context = _build_trusted_location_context(
            lat, lon, place_name, requested_business=query_biz
        )
    except Exception as exc:
        # No live data: say so. Never answer with made-up scores or revenue.
        logger.error(f"Error building location context: {exc}", exc_info=True)
        return {
            "success": True,
            "message": (f"⚠️ I couldn't load the live map data for **{place_name}** right now "
                        "(OpenStreetMap may be busy). Please try again in a moment, or open the map and "
                        "search the place there."),
            "structured_actions": [
                {"intent": "view_heatmap", "label": "🔥 Open the Map"},
            ],
            "location_context": {"location": {"name": place_name, "latitude": lat, "longitude": lon}},
            "providers_used": [],
        }

    # Step 5: Gemini Primary Analysis
    gemini_res = gemini_analyze(
        context=trusted_context,
        user_query=sanitized_query,
        session_history=session_history
    )

    # Step 6: Grok Secondary Review
    grok_res = grok_review(
        context=trusted_context,
        gemini_analysis=gemini_res.get("analysis"),
        user_query=sanitized_query
    )

    # Step 7: Merge and Synthesize
    final_output = merge_ai_results(
        location_context=trusted_context,
        gemini_result=gemini_res,
        grok_result=grok_res,
        user_query=sanitized_query
    )

    return final_output
