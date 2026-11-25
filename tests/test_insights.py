"""D75: Insights dashboard renders from transactions."""

from tests.test_m4_learning import SEP, env, imp, statement  # noqa: F401


def test_insights_page(env):
    c, ids, cats = env
    assert "Import a statement" in c.get("/insights").text
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    page = c.get("/insights").text
    for part in (
        "Your money story",
        "Net worth over time",
        "Money in vs money out",
        "Where the money goes",
        "What you've built",
        "Highlights",
        "c-flow",
        "Show as table",
    ):
        assert part in page, part
