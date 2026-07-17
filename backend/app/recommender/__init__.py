"""PaperAgent recommendation engine."""

from .signals import SIGNAL_WEIGHTS, SIGNAL_HALF_LIFE_DAYS, compute_weight
from .profile import ProfileBuilder
from .engine import RecommendationEngine

__all__ = [
    "SIGNAL_WEIGHTS",
    "SIGNAL_HALF_LIFE_DAYS",
    "compute_weight",
    "ProfileBuilder",
    "RecommendationEngine",
]
