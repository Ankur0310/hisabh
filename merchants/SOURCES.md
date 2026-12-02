# Sources

- `source: "finee"` (68 merchants, with their UPI handles): the finee dataset of synthetic Indian
  transactions, Apache License 2.0, https://huggingface.co/datasets/Ranjit0034/finee-dataset. The hisabh
  category for each was chosen by hand.
- `source: "curated"`: well-known Indian brands and public bodies, added by hand from their public names
  (no UPI handles, which are only added when seen on a real payment request or in an open dataset).
- `source: "shared"`: shops hisabh users chose to share (planned, see the design doc, section 13).
