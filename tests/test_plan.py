"""D76: My plan page — budgets/investing vs actual from a stored plan."""

import json
from datetime import date

from sqlalchemy import select
from tests.test_m4_learning import SEP, env, imp, statement  # noqa: F401

from pfos import settings_store
from pfos.db.models import Category
from pfos.db.session import session_scope


def test_plan_page(env):
    c, ids, cats = env
    assert "No plan saved yet" in c.get("/plan").text
    rows = [
        (date.today().strftime("%d/%m/%Y"), "UPI/DR/9/VENGALA/YESB/paytm.s1e8/UPI", 21000.0, 0),
        (date.today().strftime("%d/%m/%Y"), "UPI/DR/8/INDmoney/HDFC/indmoneymf/UPI", 10000.0, 0),
    ]
    imp(c, "initial", ids["SBI savings"], "a.csv", statement(rows)[0])
    with session_scope() as s:
        rent = s.scalar(select(Category).where(Category.name == "Rent & Housing")).id
    settings_store.set(
        "financial_plan",
        json.dumps(
            {
                "source": "Test plan",
                "dob": "2003-10-03",
                "retire_age": 45,
                "retire_corpus": 226059861,
                "budgets": [{"name": "Household", "monthly": 3500000, "categories": [rent]}],
                "invest": [
                    {"name": "Mutual funds + stocks", "monthly": 11500000, "match": ["indmoneymf", "indstocks"]}
                ],
                "corpus_path": [[23, 1626723], [24, 3124615]],
                "actions": [{"text": "Stop liquid SIP", "done": False}],
            }
        ),
    )
    page = c.get("/plan").text
    assert "This month" in page and "Household" in page and "Investing vs plan" in page
    c.post("/plan/edit", data={"b_0": "40000", "i_0": "115000", "a_0": "1"})
    p = json.loads(settings_store.get("financial_plan"))
    assert p["budgets"][0]["monthly"] == 4000000 and p["invest"][0]["monthly"] == 11500000
