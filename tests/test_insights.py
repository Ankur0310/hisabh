"""D75: Insights dashboard renders from transactions."""

from tests.test_m4_learning import SEP, env, imp, statement  # noqa: F401


def test_insights(env):
    c, ids, cats = env
    assert c.get("/api/v1/insights").json() == {"empty": True}
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    d = c.get("/api/v1/insights").json()
    assert not d["empty"] and d["rows"][0]["label"] == "Sep 26" and d["period"]
