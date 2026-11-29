"""The Inbox opens while the local AI picks a model the owner already has (it saves that choice):
the choice is made before the Inbox's own database work, so the two never block each other."""

from tests.test_local_ai import ollama, tags  # noqa: F401

from pfos.tagging import ai


def test_inbox_when_a_model_is_chosen_on_the_way(logged_in, ollama):  # noqa: F811
    ollama["tags"] = tags(("llama3.1:8b", 4.9e9, "llama"))
    r = logged_in.get("/inbox")
    assert r.status_code == 200 and ai.model() == "llama3.1:8b"
    assert logged_in.get("/welcome/read").status_code in (200, 303)
    assert logged_in.get("/ai").status_code == 200
