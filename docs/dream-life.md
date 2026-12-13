# Dream life (hisabh Plus)

Each month your real numbers move an illustrated story toward your FIRE goal. Everything runs on your laptop.

## What it shows
- **Your dream.** Templates: a hill station (a Maggi café in Kasol), at home with your parents, settled abroad, or
  your own. You set the place, the kind of home (café, house, apartment), its name and who lives with you.
- **Stages, from code.** FIRE progress (what you have ÷ your FIRE number in today's money) is shown as it is.
  Build points from good months (sooner +2, on plan +1, a month that costs time −1): 0 an empty plot, 3 the
  foundation, 7 walls and a roof, 12 your people are here. Full freedom (lights on) only at 100% of FIRE.
- **A bad month** takes a build point (the plot stays as it is) and always comes with one concrete step for next
  month (the spending that rose most against your own recent months, else the gap to the plan). Never shaming.
- **You in the scene** at the age you'd be free at, so a good month makes you younger and a bad one older.

## Who decides what
Code works out every number and the level (`services/fplan_dream.py`, `fplan_game.py`). The local AI only writes
the narration from those summary numbers. Any number in its text that isn't one of them, and our own words are used
instead. It never sees a transaction.

## Privacy
- No network call beyond 127.0.0.1 (Ollama). The story script for a video tool has no statement amounts, names or
  accounts.
- Narrations are cached per set of numbers, so the AI isn't asked again for the same month.

## Images, next steps
Now: drawn scenes for every template and level (also the fallback for machines that can't run image models).

Later, on a capable machine (an M-series Mac with 16 GB+ or a good GPU), opt-in:
- ComfyUI with SDXL or Flux Schnell; Draw Things on a Mac.
- The same face every month: IP-Adapter FaceID or InstantID (SDXL), PuLID (Flux), from 4–5 of your photos. Photos are
  kept locally, deletable, and only used with clear consent.
- Generated images cached per level, not made again every month.

## Before shipping image generation: licences
Check each model's licence for commercial use. Flux Schnell is Apache 2.0. Flux Dev and the InsightFace models
that InstantID uses are non-commercial.
