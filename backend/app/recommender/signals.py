"""Preference signal definitions and weight configuration."""

# Signal weights as defined in the design spec section 6.1
SIGNAL_WEIGHTS = {
    "like": 1.0,
    "bookmark": 0.8,
    "dislike": -0.5,
    "set_interest": 0.6,
    "view": 0.4,         # duration >= 30s
    "click_pdf": 0.5,
    "search": 0.3,       # keyword match
    "export": 0.6,
    "scroll_visible": 0.1,  # >= 3s visible
}

# Half-life in days for time decay
SIGNAL_HALF_LIFE_DAYS = {
    "like": None,        # no decay
    "bookmark": None,    # no decay
    "dislike": None,     # no decay
    "set_interest": None,  # no decay
    "view": 7,
    "click_pdf": 14,
    "search": 30,
    "export": None,
    "scroll_visible": 7,
}


def compute_weight(event_type: str, raw_value: float, event_age_days: float) -> float:
    """
    Compute final signal weight with time decay.

    weight = SIGNAL_WEIGHTS[event_type] * raw_value * decay_factor
    decay_factor = 0.5 ^ (age_days / half_life_days)  if half_life exists
                 = 1.0                                 if no decay
    """
    base = SIGNAL_WEIGHTS.get(event_type, 0.0)
    half_life = SIGNAL_HALF_LIFE_DAYS.get(event_type)
    if half_life is not None and event_age_days > 0:
        decay = 0.5 ** (event_age_days / half_life)
    else:
        decay = 1.0
    return base * raw_value * decay
