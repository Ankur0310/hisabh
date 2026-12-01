"""L7 — Local AI: the shops no earlier layer placed go to the local model (Ollama), 15 payees a call, as
suggestions for the owner to tick. People never go here. The prompt and call are pfos.tagging.ai; the batch
job that runs L6 then L7 and keeps answers in memory until the owner saves is pfos.tagging.engine.
"""

from pfos.tagging.ai import classify, model, status  # noqa: F401  (the layer's parts, by name)
