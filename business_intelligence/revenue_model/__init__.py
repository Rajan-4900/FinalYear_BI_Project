"""
Public-data revenue estimate shared by every screen (cards, 3D graph, Top 5, synergy, favorites,
chatbot, PDF reports). See estimator.py for the calculation and assumptions.py for every input.
"""
from . import assumptions
from .admin_area import resolve_admin_area, revenue_inputs_tag
from .assumptions import CATEGORIES, DISCLAIMER
from .estimator import (
    MODEL_VERSION,
    category_for_business,
    category_for_tags,
    estimate_place,
    estimate_site,
    inr_text,
    range_text,
)
from .population import AdminArea, PopulationEstimate, lookup_population

__all__ = ['AdminArea', 'CATEGORIES', 'DISCLAIMER', 'MODEL_VERSION', 'PopulationEstimate', 'assumptions',
           'category_for_business', 'category_for_tags', 'estimate_place', 'estimate_site', 'inr_text',
           'lookup_population', 'range_text', 'resolve_admin_area', 'revenue_inputs_tag']
