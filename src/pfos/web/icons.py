"""An icon for each category, by name: the default categories, and the categories people make, by a word in
the name ("Cafés" -> coffee). Emoji, so they look like the phone's own icons on Android and need no files."""

from __future__ import annotations

import re

# (words in the category name, lower case) -> icon; the first match wins, so the specific comes before the broad
_BY_WORD: list[tuple[tuple[str, ...], str]] = [
    (("café", "cafe", "coffee", "tea", "snack", "small daily"), "☕"),
    (("food delivery", "swiggy", "zomato"), "🛵"),
    (("restaurant", "dining", "food", "eat"), "🍽️"),
    (("grocer", "quick commerce", "kirana", "vegetable"), "🛒"),
    (("clothing", "clothes", "fashion", "apparel"), "👕"),
    (("electronic", "gadget", "mobile phone"), "💻"),
    (("online shopping", "shopping"), "🛍️"),
    (("fuel", "petrol", "diesel"), "⛽"),
    (("cab", "taxi", "auto"), "🚕"),
    (("public transport", "metro", "bus", "train"), "🚇"),
    (("transport", "commute", "parking", "toll"), "🚗"),
    (("mobile & internet", "internet", "broadband", "recharge"), "📶"),
    (("electricity", "power", "utility", "utilities", "water", "gas"), "💡"),
    (("subscription", "netflix", "ott", "music"), "🔁"),
    (("bill",), "🧾"),
    (("rent", "housing", "home", "maintenance"), "🏠"),
    (("health", "fitness", "gym", "medical", "medicine", "doctor", "pharma"), "💊"),
    (("personal care", "salon", "grooming", "beauty"), "💇"),
    (("entertainment", "movie", "game", "fun"), "🎬"),
    (("travel", "trip", "flight", "hotel", "holiday"), "✈️"),
    (("education", "course", "book", "school", "tuition"), "📚"),
    (("gift", "donation", "charity"), "🎁"),
    (("family",), "👨‍👩‍👧"),
    (("household help", "maid", "cook", "driver", "help"), "🧹"),
    (("insurance",), "🛡️"),
    (("tax", "gst"), "🏛️"),
    (("card fees", "interest charge", "late fee"), "💳"),
    (("bank charge", "fees", "charge", "surcharge"), "🧾"),
    (("upi payment",), "📲"),
    (("pet",), "🐾"),
    (("salary", "pay", "wage"), "💼"),
    (("dividend",), "📈"),
    (("interest",), "🏦"),
    (("cashback", "reward", "refund"), "🎉"),
    (("other income", "income", "freelance"), "💰"),
    (("invest", "sip", "mutual fund", "stock"), "📈"),
    (("loan", "emi"), "🏦"),
    (("transfer", "own account", "move"), "🔄"),
    (("lent", "borrow", "friend", "split", "share"), "🤝"),
    (("miscellaneous", "other"), "📦"),
]
DEFAULT_ICON = "🏷️"


def category_icon(name: str | None) -> str:
    """The icon for a category name, or for the first part of "Parent › Child" / "Type · Category" labels."""
    if not name:
        return DEFAULT_ICON
    parts = [p.strip() for p in re.split(r"›|·|>|:", str(name)) if p.strip()]
    for part in reversed(parts):  # the most specific part first: "Food & Dining › Cafés & Snacks" -> coffee
        low = part.lower()
        for words, icon in _BY_WORD:
            if any(w in low for w in words):
                return icon
    return DEFAULT_ICON
