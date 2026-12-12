"""Deterministic travel-budget parsing and calculation.

Never parse arbitrary numbers from an LLM paragraph as expenses.
Only explicit, labelled, single INR amounts are accepted.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

ZERO = Decimal("0.00")
CATEGORY_ALIASES = {
    "flight": "Flights",
    "flights": "Flights",
    "airfare": "Flights",
    "hotel": "Hotel",
    "hotels": "Hotel",
    "accommodation": "Hotel",
    "stay": "Hotel",
    "food": "Food",
    "meals": "Food",
    "restaurant": "Food",
    "restaurants": "Food",
    "transport": "Local transport",
    "local transport": "Local transport",
    "taxi": "Local transport",
    "cab": "Local transport",
    "activities": "Activities",
    "sightseeing": "Activities",
    "tickets": "Activities",
    "other": "Other",
    "misc": "Other",
    "miscellaneous": "Other",
}
CANONICAL_CATEGORIES = (
    "Flights", "Hotel", "Food", "Local transport", "Activities", "Other"
)


def _decimal(value: Any) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValueError("Expense must be a non-negative number.")
    try:
        amount = Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, AttributeError):
        raise ValueError(f"Invalid expense amount: {value!r}")
    if not amount.is_finite() or amount < 0:
        raise ValueError("Expense must be finite and non-negative.")
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def parse_budget_from_query(query: str) -> Decimal | None:
    """Parse only an explicitly labelled total budget."""
    patterns = [
        r"\bbudget\b\s*(?:is|of|:|=)?\s*(?:INR\s*|Rs\.?\s*|₹\s*)"
        r"([0-9][0-9,]*(?:\.\d{1,2})?)",
        r"\bbudget\b\s*(?:is|of|:|=)?\s*([0-9][0-9,]*(?:\.\d{1,2})?)\s*"
        r"(?:INR|rupees?)\b",
        r"\bbudget\b\s*(?:is|of|:|=)\s*([0-9][0-9,]*(?:\.\d{1,2})?)\b",
    ]
    for pattern in patterns:
        match = re.search(pattern, query or "", re.IGNORECASE)
        if match:
            return _decimal(match.group(1))
    return None


def parse_travelers(query: str, default: int = 1) -> int:
    # Prefer "2 people" over matching the later "people 3 nights" sequence.
    patterns = [
        r"\b(\d+)\s*(?:travellers?|travelers?|passengers?|people|persons|pax)\b",
        r"\b(?:travellers?|travelers?|passengers?|people|persons|pax)\s*[:=]\s*(\d+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, query or "", re.IGNORECASE)
        if match:
            count = int(match.group(1))
            if not 1 <= count <= 20:
                raise ValueError("Traveller count must be between 1 and 20.")
            return count
    return default


def parse_duration(query: str) -> dict[str, int | None]:
    """Return nights and calendar days without guessing when absent."""
    text = query or ""
    nights_match = re.search(r"\b(\d+)\s*[- ]?nights?\b", text, re.I)
    days_match = re.search(r"\b(\d+)\s*[- ]?days?\b", text, re.I)
    nights = int(nights_match.group(1)) if nights_match else None
    days = int(days_match.group(1)) if days_match else None
    if nights is not None and days is None:
        days = nights + 1
    if days is not None and nights is None:
        nights = max(0, days - 1)
    if days is not None and not 1 <= days <= 60:
        raise ValueError("Trip duration must be between 1 and 60 days.")
    return {"nights": nights, "days": days}


def parse_trip_request(query: str) -> dict[str, Any]:
    """Extract basic trip fields. Missing values remain None."""
    text = query or ""
    route_match = re.search(
        r"\bfrom\s+(.+?)\s+to\s+(.+?)"
        r"(?=\s+(?:on|for|within|budget|travellers?|travelers?|"
        r"passengers?|include|including|departure|trip|duration)\b|[.,;\n]|$)",
        text, re.I
    )
    date_match = re.search(
        r"\b(?:departure(?: date)?|travel date|starting|start date)\s*[:=]?\s*"
        r"(\d{4}-\d{2}-\d{2})",
        text, re.I
    )
    departure_date = date_match.group(1) if date_match else None
    duration = parse_duration(text)
    return {
        "origin": route_match.group(1).strip(" .,:;") if route_match else None,
        "destination": route_match.group(2).strip(" .,:;") if route_match else None,
        "departure_date": departure_date,
        "nights": duration["nights"],
        "days": duration["days"],
        "travelers": parse_travelers(text),
        "budget_inr": float(parse_budget_from_query(text)) if parse_budget_from_query(text) is not None else None,
        "currency": "INR",
    }


def extract_expenses_from_text(text: str) -> dict[str, float]:
    """Backwards-compatible safe parser.

    Accepts only labelled table rows or 'Hotel: INR 12000' lines containing
    exactly one currency amount. It intentionally rejects ranges and prose.
    """
    found: dict[str, float] = {}
    if not text:
        return found

    amount_re = re.compile(r"(?:₹|INR\s*|Rs\.?\s*)([0-9][0-9,]*(?:\.\d{1,2})?)", re.I)
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        # Ignore ranges; they are not a single payable expense.
        if re.search(r"\d\s*(?:-|–|—|to)\s*(?:₹|INR|Rs\.?)?\s*\d", line, re.I):
            continue
        matches = list(amount_re.finditer(line))
        if len(matches) != 1:
            continue
        label_match = re.search(
            r"^\s*\|?\s*(Flights?|Airfare|Hotels?|Accommodation|Stay|Food|Meals|"
            r"Restaurants?|Local transport|Transport|Taxi|Cab|Activities|"
            r"Sightseeing|Tickets|Other|Miscellaneous?)\b",
            line, re.I
        )
        if not label_match:
            continue
        label = re.sub(r"\s+", " ", label_match.group(1).lower())
        category = CATEGORY_ALIASES.get(label)
        if not category:
            continue
        try:
            found[category] = float(_decimal(matches[0].group(1)))
        except ValueError:
            continue
    return found


def calculate_budget(
    expenses: dict[str, Any],
    requested_budget: Any = None,
    travelers: int = 1,
    missing_categories: list[str] | None = None,
) -> dict[str, Any]:
    """Calculate only supplied numeric expenses; unknowns remain unknown."""
    if not 1 <= int(travelers) <= 20:
        raise ValueError("Traveller count must be between 1 and 20.")

    normalized: dict[str, float] = {}
    for category, value in (expenses or {}).items():
        if value is None:
            continue
        canonical = CATEGORY_ALIASES.get(str(category).strip().lower(), str(category))
        if canonical not in CANONICAL_CATEGORIES:
            continue
        normalized[canonical] = float(_decimal(value))

    total = sum((_decimal(v) for v in normalized.values()), ZERO)
    budget = _decimal(requested_budget) if requested_budget is not None else None
    complete = not missing_categories
    within_budget = (
        False if budget is not None and total > budget
        else None if budget is not None and not complete
        else True if budget is not None
        else None
    )
    budget_exceeded = (
        float(total - budget)
        if budget is not None and total > budget
        else None
    )

    return {
        "travelers": int(travelers),
        "budget": float(budget) if budget is not None else None,
        "expenses": normalized,
        "known_subtotal": float(total),
        "total_expenses": float(total) if complete else None,
        "per_person_known_subtotal": float((total / Decimal(travelers)).quantize(Decimal("0.01"))),
        "per_person_cost": float((total / Decimal(travelers)).quantize(Decimal("0.01"))) if complete else None,
        "missing_categories": list(missing_categories or []),
        "complete": bool(complete),
        "within_budget": within_budget if complete else None,
        "remaining_budget": float(budget - total) if budget is not None and complete and total <= budget else None,
        "budget_exceeded": budget_exceeded,
        "status": (
            "BUDGET NOT PROVIDED" if budget is None else
            "KNOWN SUBTOTAL ALREADY OVER BUDGET" if total > budget and not complete else
            "INCOMPLETE — some prices are unavailable" if not complete else
            "WITHIN BUDGET" if total <= budget else "OVER BUDGET"
        ),
    }


def format_budget_report(report: dict[str, Any]) -> str:
    lines = [
        "## Budget assessment (Python-calculated)",
        f"- Travellers: {report['travelers']}",
        f"- Requested budget: " + (
            f"INR {report['budget']:,.2f}" if report["budget"] is not None else "Not provided"
        ),
        "",
        "| Category | Source-backed amount (INR) |",
        "|---|---:|",
    ]
    for category in CANONICAL_CATEGORIES:
        amount = report["expenses"].get(category)
        lines.append(f"| {category} | {f'{amount:,.2f}' if amount is not None else 'Not available'} |")
    lines.extend([
        f"| **Known subtotal** | **{report['known_subtotal']:,.2f}** |",
        "",
        f"- Status: **{report['status']}**",
    ])
    if report["complete"]:
        lines.append(f"- Total estimated expenses: INR {report['total_expenses']:,.2f}")
        lines.append(f"- Cost per person: INR {report['per_person_cost']:,.2f}")
    else:
        lines.append("- A complete trip total cannot be calculated because some categories have no source-backed price.")
        if report["missing_categories"]:
            lines.append("- Missing prices: " + ", ".join(report["missing_categories"]))
    if report["budget_exceeded"] is not None:
        qualifier = "At least, based on known expenses" if not report["complete"] else ""
        lines.append(f"- {qualifier} amount over budget: INR {report['budget_exceeded']:,.2f}".replace("-  amount", "- Amount"))
    if report["remaining_budget"] is not None:
        lines.append(f"- Remaining budget: INR {report['remaining_budget']:,.2f}")
    lines.append("")
    lines.append("*Amounts are not booking quotes. Unknown prices are not treated as zero.*")
    return "\n".join(lines)
