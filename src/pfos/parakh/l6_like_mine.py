"""L6 — Like my past answers: a shop with no rule that reads like shops I already answered gets that answer
as a suggestion. Spending only, two close past answers must agree. Runs in the background job with L7
(pfos.tagging.engine.run_job); the matching is pfos.tagging.similar.
"""

from pfos.tagging.similar import Index, answers, embed_model  # noqa: F401  (the layer's parts, by name)
