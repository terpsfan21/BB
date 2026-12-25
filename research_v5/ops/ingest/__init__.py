"""Basketball ingestion: sealed real-clock bundles and V3 states before any opening total.  See README.md."""
from .lookup import load_states, match, schedule

__all__ = ["load_states", "match", "schedule", "retrospective_states", "final_totals"]


def retrospective_states(date):
    """States for a PAST slate of this season with synthetic receipts (simulation=True).  For fitting only, never as a forecast record."""
    from .retrospective import retrospective_states as f
    return f(date)


def final_totals():
    """{game_id: final total} of finished D1 games.  Outcomes: only the end-of-season evaluator may call this."""
    from .retrospective import final_totals as f
    return f()
