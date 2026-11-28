"""The tour: one stop per view, shown once during onboarding and any time later from Settings.

Pictures are screenshots of the invented sample person (tools/demo), kept in static/tour/.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Stop:
    key: str
    title: str
    question: str
    points: tuple[str, ...]


STOPS: tuple[Stop, ...] = (
    Stop(
        "today",
        "Today",
        "How is this month going?",
        (
            "Your total across every account, and how many questions are waiting for you.",
            "Where this month's income went: spent, invested and kept, by category.",
            "Each account's balance, and what is due on each card.",
        ),
    ),
    Stop(
        "inbox",
        "Inbox",
        "What does the app need from me?",
        (
            "Rows it could not place by itself, one question at a time.",
            "A friend paying you back is matched to the bill you paid, so you only confirm.",
            "Each answer becomes a rule, so the same payee is not asked again. J and K move, Y accepts.",
        ),
    ),
    Stop(
        "money",
        "Money",
        "Where is every rupee?",
        (
            "Every bank account, card and investment, with its balance.",
            "Each line in the statement's own words, next to where it went.",
            "Filter money in, money out, and moves between your own accounts.",
        ),
    ),
    Stop(
        "people",
        "People",
        "Who owes whom?",
        (
            "Family, friends and anyone you lend to or split bills with.",
            "Loans you gave and the repayments, matched from your statements.",
            "One running total per person, with the history behind it.",
        ),
    ),
    Stop(
        "investments",
        "Investments",
        "How much have I put in?",
        (
            "Total invested, per platform: mutual funds, stocks, PPF, crypto, bonds.",
            "Month by month: what went in and what came out.",
            "It counts the money you put in, not today's market value.",
        ),
    ),
    Stop(
        "plan",
        "Plan",
        "Am I on track?",
        (
            "Monthly budgets per category; spending with no budget is listed so nothing hides.",
            "Goals with a target and a date; the accounts you link count as saved.",
            "How much to set aside each month to reach each goal.",
        ),
    ),
    Stop(
        "reports",
        "Reports",
        "How does this month compare?",
        (
            "Income, expenses and savings, by month or by financial year.",
            "Each category against the month before, and your largest expenses.",
            "Net worth at every month end. Export every transaction as CSV.",
        ),
    ),
    Stop(
        "imports",
        "Import statements",
        "How does new data get in?",
        (
            "Each month, add the new statement for each account: PDF, CSV or Excel.",
            "Overlapping months are fine; lines already read are skipped.",
            "A grid shows which months are in and which are missing.",
        ),
    ),
)
