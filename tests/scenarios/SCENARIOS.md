# Money-flow scenarios

One made-up person, Asha, through December 2026. Every flow below is a test in
`test_month.py`; the code checks exactly these numbers. Plus (+) and minus (−) are ledger
postings: every event's lines add up to zero.

| # | What happens | Ledger lines | What Asha sees |
| --- | --- | --- | --- |
| 1 | Salary ₹1,00,000 arrives | SBI +1,00,000 · Salary −1,00,000 | Bank up, income ₹1,00,000 |
| 2 | I pay rent ₹21,000, shared with Rahul and Priya | SBI −21,000 · Rent +7,000 · Rahul owes +7,000 · Priya owes +7,000 | My rent ₹7,000; each owes ₹7,000 |
| 3 | I pay the cook ₹2,000, shared with Rahul | SBI −2,000 · Cook +1,000 · Rahul owes +1,000 | My cook ₹1,000; Rahul owes ₹8,000 in total |
| 4 | Rahul sends ₹8,000 once; Priya sends ₹4,000, later ₹3,000 | SBI + · each person's "owes" − | Rahul's rent cleared first, then cook; Priya part paid, then clear |
| 5 | Swiggy ₹450 on ZET card, then the ₹450 bill paid from SBI | Food +450 · ZET −450; then ZET +450 · SBI −450 | Spend ₹450 once; card back to zero |
| 6 | Abhay spends ₹17,000 on my SBI card, pays me ₹16,000, ₹1,000 cashback arrives | Abhay owes +17,000 · Card −17,000; SBI +16,000 · Abhay owes −16,000; Card +1,000 · Abhay owes −1,000 | Never my spend; Abhay owes ₹1,000 until the cashback clears it; card still ₹16,000 to pay |
| 7 | ₹10,000 to INDmoney, ₹9,990 credited | Stocks +9,990 · Platform fee +10 · SBI −10,000 | Fee ₹10 shown, ready for tax time |
| 8 | ₹10,000 to US stocks becomes $115 (market ₹86.50); month-end rate ₹87.50 | US +9,947.50 ($115 @ 86.50) · Conversion cost +52.50 · SBI −10,000; later US +115 · FX gain −115 | Conversion cost ₹52.50; FX gain ₹115, kept apart from share gains |
| 9 | IPO ₹15,000 allotted, lists higher, later sold for ₹18,000 | Stocks +15,000 · SBI −15,000; on sale SBI +18,000 · Stocks −15,000 · Short-term gain −3,000 | Listing rise not booked; ₹3,000 booked on sale |
| 10 | Abhay pays from `abhay.g@okaxis`, later shows as "ABHA" | — | Same UPI id links on its own; "ABHA" asked once, then remembered |
| 11 | Dinner ₹3,000 split 3 ways, restaurant refunds ₹300 | SBI +300 · Dining −100 · Rahul owes −100 · Priya owes −100 | My dining ₹900; each owes ₹900 |
| 12 | Rahul owes ₹1,000, sends ₹1,200 | SBI +1,000 · Rahul owes −1,000; SBI +200 · I owe Rahul −200 | Rahul clear; I owe him ₹200 |
| 13 | Priya never pays her ₹1,000 | Gifts +1,000 · Priya owes −1,000 | Written off with the reason kept |

## The whole month (all of the above together, opening balance ₹50,000)

| Check | Result |
| --- | --- |
| SBI balance | ₹1,39,650 |
| Indian stocks (at cost) | ₹9,990 |
| US stocks | ₹10,062.50 ($115) |
| SBI card to pay | ₹16,000 · ZET ₹0 |
| Rahul, Priya, Abhay owe | ₹0 each |
| My spending | ₹9,412.50 (rent 7,000 · cook 1,000 · delivery 450 · dining 900 · fee 10 · conversion 52.50) |
| My income | ₹1,03,115 (salary 1,00,000 · short-term gain 3,000 · FX gain 115) |
| Net worth | ₹1,43,702.50 = opening 50,000 + income − spending |
