# Merchants

The public list of Indian merchants that hisabh knows before it has learned anything about you. Parakh's
layer L3 looks a statement line up here, first by UPI handle, then by name. Everything runs on your laptop:
the files come with the code (`hisabh update`), and no lookup ever calls a server.

## Files

| File | What is in it |
|---|---|
| `food.json`, `bills.json`, ... | one file per category group, one merchant per line |
| `gateways.json` | Razorpay, PayU, BillDesk... They stand in front of the real merchant and are never filed as one |
| `schema.json` | the format; CI checks every file against it |
| `SOURCES.md` | where the entries came from |

## One entry

```json
{"id": "zepto", "name": "Zepto", "aliases": ["ZEPTO"], "handles": ["zepto"], "shop_type": "quick commerce app",
 "category": "groceries.quick_commerce", "status": "confirmed", "source": "finee", "added": "2026-11-28"}
```

- `aliases` are names as banks print them, in capitals. Spaces don't matter: `BIG BASKET` also finds
  `BIGBASKET`. Leave it empty when the name is too short or too common to trust ("JIO", "OLA"): the merchant
  is then found by its UPI handle only.
- `handles` are the part of the UPI handle before the `@` (`zepto` for `zepto@ybl`).
- `category` is a key from `src/pfos/parakh/taxonomy.py` (`health.pharmacy`), not a display name, so it still
  works when you rename your categories.
- `status`: only `confirmed` entries are saved on their own; `suggested` ones are shown for review.

## Adding a shop

Open a pull request that adds one line to the right file. CI checks that:

- the file matches `schema.json`, the `id` is new and the `category` is a real key;
- no alias belongs to two merchants, and no alias is a common word or a person's first name.

Never add: a person, a UPI handle of a person, anything copied from your own statement that is not a
business's public name, or a payment gateway as a merchant.
