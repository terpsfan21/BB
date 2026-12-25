"""A timestamped pre-market state and a small, market-time evaluator."""
from .pricing import score_state


def prepare_states(folder, asof, *, simulation=False):
    """Build every game in a sealed single-date basketball bundle."""
    from .build import build
    return build(folder, asof, simulation=simulation)
