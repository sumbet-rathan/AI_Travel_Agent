"""Flexible budget suggestions. This module never fabricates new prices."""
from __future__ import annotations

def suggest_savings(report: dict, nights: int | None = None) -> list[str]:
    suggestions: list[str] = []
    expenses = report.get("expenses", {})
    budget = report.get("budget")
    subtotal = report.get("known_subtotal", 0)

    if budget is not None and subtotal > budget:
        qualifier = "The known subtotal is already at least " if not report.get("complete") else "The current estimate is "
        suggestions.append(
            f"{qualifier}INR {subtotal - budget:,.0f} above your target. "
            "Treat the budget as flexible and compare lower-cost options before booking; "
            "the final overrun may be higher because some prices are still unknown."
        )
    if "Hotel" in expenses:
        suggestions.append(
            "Compare refundable and non-refundable hotel rates, guesthouses and homestays; "
            "verify the final total for all nights, taxes and fees."
        )
    else:
        suggestions.append(
            "Hotel pricing is not verified yet. Obtain a dated quote for the full stay before "
            "deciding whether the trip fits the budget."
        )
    if "Flights" not in expenses:
        suggestions.append(
            "Airfare is unavailable from the current flight source. Compare airline and "
            "booking-provider fares for nearby departure times and dates."
        )
    suggestions.append(
        "Prioritize free or low-cost attractions and group nearby sights on the same day "
        "to reduce local transport costs."
    )
    suggestions.append(
        "Do not treat missing prices as zero; update the budget after collecting actual quotes."
    )
    return suggestions
