"""Bank SMS in the wordings Indian banks, cards and wallets use, for checking the reader. Every number, name,
account and reference here is invented. Each case: (sender, text, expected), where expected is
(amount in rupees, "out"/"in", last digits) for a completed payment, or None for a message that isn't one."""

PAYMENTS = [
    # --- HDFC Bank
    (
        "AD-HDFCBK",
        "Sent Rs.250.00\nFrom HDFC Bank A/C *4521\nTo RAJU TEA STALL\nOn 05/12/26\nRef 634512398765\nNot You?\nCall 18002586161/SMS BLOCK UPI to 7308080808",
        (250.00, "out", "4521"),
    ),
    (
        "VM-HDFCBK",
        "Rs.1500.00 credited to HDFC Bank A/c XX4521 on 04-12-26 by a/c linked to VPA asha.verma@okaxis (UPI Ref No 634512391234).",
        (1500.00, "in", "4521"),
    ),
    (
        "JD-HDFCBK",
        "Spent Rs.849 On HDFC Bank Card 7788 At AMAZON PAY INDIA On 2026-12-03:14:22:10.Not You? To Block+Reissue Call 18002323232/SMS BLOCK CC 7788 to 7308080808",
        (849.00, "out", "7788"),
    ),
    (
        "AX-HDFCBK",
        "Update! INR 25,000.00 deposited in HDFC Bank A/c XX4521 on 01-DEC-26 for NEFT Cr-ICIC0000104-ACME TECH PVT LTD-ASHA VERMA-ICICN12345678.Avl bal INR 1,02,345.67. Cheque deposits in A/C are subject to clearing",
        (25000.00, "in", "4521"),
    ),
    (
        "VK-HDFCBK",
        "Money Transferred - Rs.5000.00 from HDFC Bank A/c **4521 to ASHA VERMA A/c **9912 on 02-12-26. IMPS Ref No. 634512345678. Not you? Call 18002586161",
        (5000.00, "out", "4521"),
    ),
    (
        "AD-HDFCBK",
        "Txn Rs.120.00\nOn HDFC Bank Card 7788\nAt UBER INDIA SYSTEMS\non 2026-12-06:09:10:11\nBal Rs.45,880\nNot You?\nCall 18002586161",
        (120.00, "out", "7788"),
    ),
    (
        "VM-HDFCBK",
        "Withdrawn Rs.2000\nFrom HDFC Bank Card x7788\nAt +HSR LAYOUT ATM\nOn 2026-12-02:19:01:22\nBal Rs.12000\nNot you?Call 18002586161",
        (2000.00, "out", "7788"),
    ),
    (
        "AD-HDFCBK",
        "Dear Customer, Rs.399.00 has been debited from account **4521 to VPA netflix@ybl NETFLIX on 07-12-26. Your UPI transaction reference number is 634500011122.",
        (399.00, "out", "4521"),
    ),
    (
        "AD-HDFCBK",
        "Refund of Rs.849.00 for txn on HDFC Bank Card x7788 at AMAZON PAY INDIA has been credited on 07-12-26",
        (849.00, "in", "7788"),
    ),
    # --- ICICI Bank
    (
        "AD-ICICIB",
        "ICICI Bank Acct XX812 debited for Rs 450.00 on 05-Dec-26; SWIGGY credited. UPI:634599988877. Call 18002662 for dispute. SMS BLOCK 812 to 9215676766.",
        (450.00, "out", "812"),
    ),
    (
        "VM-ICICIB",
        "Dear Customer, Acct XX812 is credited with Rs 10000.00 on 01-Dec-26 from RAJESH KUMAR. UPI:634599911122-ICICI Bank.",
        (10000.00, "in", "812"),
    ),
    (
        "JM-ICICIB",
        "INR 1,299.00 spent using ICICI Bank Card XX3344 on 04-Dec-26 on MYNTRA DESIGNS. Avl Limit: INR 1,48,701.00. If not you, call 1800 2662/SMS BLOCK 3344 to 9215676766",
        (1299.00, "out", "3344"),
    ),
    (
        "AD-ICICIB",
        "We have received payment of Rs.12,450.00 on 03-Dec-26 towards your ICICI Bank Credit Card XX3344. Thank you.",
        (12450.00, "in", "3344"),
    ),
    (
        "VK-ICICIB",
        "ICICI Bank Acc XX812 debited with INR 30,000.00 on 02-Dec-26 & Acc XX991 credited. IMPS: 634511122233. Call 18002662 if not done by you.",
        (30000.00, "out", "812"),
    ),
    (
        "AD-ICICIB",
        "Rs 5,000.00 withdrawn from ICICI Bank Acct XX812 at ATM on 06-Dec-26. Avl Bal Rs 22,180.50",
        (5000.00, "out", "812"),
    ),
    # --- SBI
    (
        "AD-SBIUPI",
        "Dear UPI user A/C X6789 debited by 250.0 on date 05Dec26 trf to RAJU TEA STALL Refno 634577788899. If not u? call 1800111109. -SBI",
        (250.00, "out", "6789"),
    ),
    (
        "VM-SBIUPI",
        "Dear SBI UPI User, ur A/cX6789 credited by Rs1500 on 04Dec26 by (Ref no 634577711122)",
        (1500.00, "in", "6789"),
    ),
    (
        "AD-SBIINB",
        "Your a/c no. XXXXXXXX6789 is debited for Rs.2,000.00 on 02-12-2026 and a/c XXXXXXX1234 credited (IMPS Ref no 634577733344).",
        (2000.00, "out", "6789"),
    ),
    (
        "AD-SBIBNK",
        "Dear Customer, Your A/C XXXXX6789 has a debit by transfer of Rs 1,250.00 on 03/12/26. Avl Bal Rs 18,430.20.-SBI",
        (1250.00, "out", "6789"),
    ),
    (
        "VM-SBIBNK",
        "Your A/C XXXXX6789 Credited INR 45,000.00 on 01/12/26 -Deposit by transfer from ACME TECH PVT LTD. Avl Bal INR 63,430.20-SBI",
        (45000.00, "in", "6789"),
    ),
    (
        "AD-SBICRD",
        "Rs.799.00 spent on your SBI Credit Card ending 5566 at FLIPKART on 04/12/26. Trxn. not done by you? Report at https://sbicard.example",
        (799.00, "out", "5566"),
    ),
    (
        "AD-SBIBNK",
        "Dear Customer, Rs.500 withdrawn at SBI ATM S1NB000123 from A/cX6789 on 05Dec26 Transaction Number 1234. Available Balance Rs.17930.20.",
        (500.00, "out", "6789"),
    ),
    # --- Axis Bank
    (
        "AD-AXISBK",
        "INR 650.00 debited\nA/c no. XX9012\n05-12-26, 13:22:10\nUPI/P2M/634566655544/ZOMATO LTD\nNot you? SMS BLOCKUPI Cust ID to 919951860002\nAxis Bank",
        (650.00, "out", "9012"),
    ),
    (
        "VM-AXISBK",
        "INR 2,000.00 credited\nA/c no. XX9012\n03-12-26, 10:01:45 IST\nUPI/P2A/634566611122/ASHA VERMA\n- Axis Bank",
        (2000.00, "in", "9012"),
    ),
    (
        "AD-AXISBK",
        "Spent\nCard no. XX4433\nINR 1,850\n04-12-26 20:11:05\nRELIANCE SMART\nAvl Lmt INR 98,150\nSMS BLOCK 4433 to 919951860002, if not you - Axis Bank",
        (1850.00, "out", "4433"),
    ),
    (
        "AD-AXISBK",
        "Payment of INR 15,000.00 has been received towards your Axis Bank Credit Card XX4433 on 03-12-26.",
        (15000.00, "in", "4433"),
    ),
    # --- Kotak
    (
        "AD-KOTAKB",
        "Sent Rs.300.00 from Kotak Bank AC X0994 to dmart@ybl on 05-12-26.UPI Ref 634588877766. Not you, https://kotak.example/fraud",
        (300.00, "out", "0994"),
    ),
    (
        "VM-KOTAKB",
        "Received Rs.750.00 in your Kotak Bank AC X0994 from asha.v@okicici on 04-12-26.UPI Ref:634588811122.",
        (750.00, "in", "0994"),
    ),
    (
        "AD-KOTAKB",
        "Rs.2500.00 is debited from your Kotak Bank a/c XX0994 towards NACH-ACME MUTUAL FUND on 05-12-2026.",
        (2500.00, "out", "0994"),
    ),
    # --- IDFC First
    (
        "AD-IDFCFB",
        "Your A/C XXXXXXX7068 has been debited by INR 200.00 on 01/12/26 for UPI txn to VIVEK P. Avl Bal: INR 4,379.07. RRN: 634599911188 - IDFC FIRST Bank",
        (200.00, "out", "7068"),
    ),
    (
        "VM-IDFCFB",
        "Your A/C XXXXXXX7068 has been credited with INR 6.00 on 30/11/26. Interest credit. Avl Bal: INR 6.00 - IDFC FIRST Bank",
        (6.00, "in", "7068"),
    ),
    (
        "AD-IDFCFB",
        "INR 255.00 spent on your IDFC FIRST Bank Credit Card ending XX2211 at ZEPTO on 01-DEC-2026 at 08:54 PM. Avl Limit: INR 54,745",
        (255.00, "out", "2211"),
    ),
    # --- SBM cards (novio / ZET)
    (
        "AD-SBMBNK",
        "Your SBM Credit Card ending 4045 has been used for INR 1,499.00 at SWIGGY INSTAMART on 03-12-2026. Avl limit INR 8,501.00",
        (1499.00, "out", "4045"),
    ),
    (
        "AD-SBMBNK",
        "INR 2,000.00 received towards your SBM Credit Card ending 7221 on 02-12-2026. Thank you.",
        (2000.00, "in", "7221"),
    ),
    # --- Yes / IndusInd / AU / Federal / RBL / BOB / PNB / Canara
    (
        "AD-YESBNK",
        "INR 540.00 has been debited from your YES BANK Card XX6655 at BIGBASKET on 05-12-2026. Avl Limit INR 45,460.00",
        (540.00, "out", "6655"),
    ),
    (
        "AD-INDUSB",
        "Your IndusInd Account 2001XXXX3456 debited with INR 1,000.00 on 04-12-2026 towards UPI/634511133344/ASHA VERMA. Avl Bal INR 9,000.00",
        (1000.00, "out", "3456"),
    ),
    (
        "AD-AUBANK",
        "Rs 3,200.00 debited from A/c XX1122 on 03-12-26 for UPI to ELECTRICITY BOARD. Ref 634522233344. Bal Rs 12,000.00 -AU SFB",
        (3200.00, "out", "1122"),
    ),
    (
        "AD-FEDBNK",
        "Rs 600.00 debited from your A/c XX7788 to VPA cafe@okhdfcbank on 05-12-2026. UPI Ref 634533344455. Bal Rs 8,400.00 -Federal Bank",
        (600.00, "out", "7788"),
    ),
    (
        "AD-RBLBNK",
        "Rs.899 spent on your RBL Bank credit card ending 9988 at DECATHLON on 04-12-2026. Avl Lmt Rs.1,24,101",
        (899.00, "out", "9988"),
    ),
    (
        "AD-BOBTXN",
        "Rs.450.00 Dr. from A/C XXXXXX2233 and Cr. to raju@paytm. Ref:634544455566. AvlBal:Rs9550.00(2026:12:05 18:22:10) - Bank of Baroda",
        (450.00, "out", "2233"),
    ),
    (
        "AD-PNBSMS",
        "A/c XX4455 debited INR 1,200.00 Dt 05-12-26 thru UPI:634555566677. Bal INR 6,800.00 CR - PNB",
        (1200.00, "out", "4455"),
    ),
    (
        "AD-CANBNK",
        "An amount of INR 350.00 has been DEBITED to your account XXX778 on 05-12-2026 towards UPI. Total Avail.bal INR 4,650.00 - Canara Bank",
        (350.00, "out", "778"),
    ),
    # --- cards / fintech
    (
        "AD-ONECRD",
        "Rs 2,349 spent at CROMA on your OneCard ending 1122 on 04 Dec 2026. Avl limit Rs 47,651",
        (2349.00, "out", "1122"),
    ),
    (
        "AD-AMEXIN",
        "Alert: You've spent INR 3,500.00 on your AMEX card ** 41005 at TAJ HOTELS on 03 December 2026 at 09:15 PM IST.",
        (3500.00, "out", "1005"),
    ),
    (
        "AD-JUPITR",
        "Rs.199 paid to SPOTIFY from your Federal Bank A/c XX7788 via Jupiter on 05-12-26. UPI Ref 634566677788",
        (199.00, "out", "7788"),
    ),
    # --- ATM / cash, NACH / autopay done, salary, interest, reversal
    (
        "AD-HDFCBK",
        "Rs.1,999.00 debited from a/c **4521 on 05-12-26 for autopay ACME INSURANCE. Ref 634577788812",
        (1999.00, "out", "4521"),
    ),
    (
        "AD-ICICIB",
        "Dear Customer, your Acct XX812 has been credited with INR 85,000.00 on 30-Nov-26. Info: SALARY NOV 2026 ACME TECH. Avl Bal: INR 1,05,230.50",
        (85000.00, "in", "812"),
    ),
    (
        "AD-HDFCBK",
        "Rs.450.00 reversed to your A/c XX4521 on 06-12-26 for failed UPI txn Ref 634500077766",
        (450.00, "in", "4521"),
    ),
]

NOT_PAYMENTS = [
    (
        "AD-HDFCBK",
        "123456 is your OTP for txn of Rs.849.00 at AMAZON on HDFC Bank card ending 7788. OTPs are SECRET. DO NOT disclose it to anyone.",
    ),
    (
        "VM-ICICIB",
        "Your ICICI Bank Credit Card XX3344 statement: Total Amt Due Rs 12,450.00. Min Amt Due Rs 625.00 is due by 20-Dec-26.",
    ),
    ("AD-SBIBNK", "Your A/C XXXXX6789 will be debited for Rs.2500 towards SIP on 10-12-26. Ensure sufficient balance."),
    ("AD-AXISBK", "Transaction of INR 650.00 on Axis Bank Card XX4433 at ZOMATO declined due to incorrect PIN."),
    (
        "AD-KOTAKB",
        "ASHA VERMA has requested money from you on Google Pay. On approving, Rs 500 will be debited from your Kotak a/c X0994.",
    ),
    ("AD-HDFCBK", "Pre-approved Personal Loan of Rs.5,00,000 is waiting for you. Apply now: https://hdfc.example"),
    ("AD-SBIBNK", "Dear Customer, the available balance in your A/C XXXXX6789 is Rs 17,930.20 as on 05-12-26."),
    ("AD-IDFCFB", "Reminder: Your EMI of INR 4,500 for loan XX9911 is scheduled on 08-12-2026."),
    (
        "AD-ICICIB",
        "UPI mandate created: Rs 199 will be debited monthly for SPOTIFY from Acct XX812. Next debit on 05-Jan-27.",
    ),
    (
        "AD-HDFCBK",
        "Your UPI transaction of Rs.300 to dmart@ybl could not be processed. Amount if debited will be refunded.",
    ),
    ("AD-SWIGGY", "Get 50% off up to Rs 100 on your next order! Use code FEAST50. Offer valid till Sunday."),
    ("AD-AIRTEL", "Your bill of Rs 499 for Airtel mobile 98XXXXX210 is due on 15-Dec-26. Pay now at airtel.example"),
]
