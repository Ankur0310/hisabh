"""Default categories (V0 Business Requirements, Appendix A). Owner can add/rename/hide."""

DEFAULT_CATEGORIES = [
    # (kind, name, sub-categories)
    ("income", "Salary", []),
    ("income", "Interest", []),
    ("income", "Dividends", []),
    ("income", "Cashback & Rewards", []),
    ("income", "Other Income", []),
    ("expense", "Food & Dining", ["Restaurants", "Food Delivery", "Cafés & Snacks"]),
    ("expense", "Groceries & Quick Commerce", []),
    ("expense", "Shopping", ["Clothing", "Electronics", "Online Shopping"]),
    ("expense", "Transport", ["Fuel", "Cabs", "Public Transport"]),
    ("expense", "Bills & Utilities", ["Mobile & Internet", "Electricity", "Subscriptions"]),
    ("expense", "Rent & Housing", []),
    ("expense", "Health & Fitness", []),
    ("expense", "Personal Care", []),
    ("expense", "Entertainment", []),
    ("expense", "Travel", []),
    ("expense", "Education", []),
    ("expense", "Gifts & Donations", []),
    ("expense", "Fees & Charges", ["Bank Charges", "Card Fees & Interest", "Surcharges", "GST"]),
    ("expense", "UPI Payment", []),
    ("expense", "Small daily spends", []),
    ("expense", "Miscellaneous", []),
]
