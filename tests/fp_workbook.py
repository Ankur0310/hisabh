"""An adviser's planning workbook in the common template's layout, for tests. Every person and number here
is invented."""

import io
from datetime import datetime


def workbook() -> bytes:
    import openpyxl

    wb = openpyxl.Workbook()
    cp = wb.active
    cp.title = "Client Profile"
    cp["A1"] = "CLIENT PROFILE"
    cp["A4"], cp["B4"], cp["C4"] = "Name", "Relationship with Dependent", "DOB"
    cp["A6"], cp["B6"], cp["C6"] = "Riya Kapoor", "Self", datetime(1994, 1, 1)
    cp["G6"], cp["J6"] = "Preferred Retirement Age", 50
    cp["A10"] = "GOAL ANALYSIS"
    cp["A11"], cp["B11"], cp["C11"], cp["E11"], cp["F11"] = "Goals", "Frequency", "Year", "Current Value", "Inflation"
    goals = [
        ("Child's college", "One time", 2045, 2_000_000, 0.08),
        ("Car", "One time", 2030, 800_000, 0.06),
        ("Holiday", "Every 2 year", 2027, 100_000, 0.06),
        ("Retirement", "One time", None, None, 0.06),
    ]
    for i, (name, freq, year, cost, inf) in enumerate(goals, start=12):
        cp[f"A{i}"], cp[f"B{i}"], cp[f"C{i}"], cp[f"E{i}"], cp[f"F{i}"] = name, freq, year, cost, inf
    cp["A23"] = "CURRENT FINANCIAL ASSETS"
    cp["A24"], cp["E24"], cp["F24"] = "INSTRUMENT", "Current value", "Monthly Contribution"
    assets = [
        ("Cash-Cash/Bank Balance", 300_000, None),
        ("Expected Corpus", 0, None),
        ("EPF", 400_000, 3_600),
        ("Equity MF", 900_000, 30_000),
        ("Direct Equity Shares", 200_000, 0),
        ("Digital Gold / SGB", 100_000, 5_000),
        ("Crypto", 20_000, 0),
    ]
    for i, (name, value, sip) in enumerate(assets, start=25):
        cp[f"A{i}"], cp[f"E{i}"], cp[f"F{i}"] = name, value, sip
    cp["A32"], cp["E32"] = "Total", 1_920_000
    cp["A43"] = "CURRENT PHYSICAL ASSETS & OBLIGATIONS"
    cp["A51"] = "INSURANCE DETAILS"
    cp["A52"], cp["H52"] = "Name", "Sum Assured"
    cp["A53"], cp["H53"] = "Health Insurnace Company", 1_000_000
    cp["A54"], cp["H54"] = "Life Insurnace Self Taken", 10_000_000
    cp["A55"], cp["H55"] = "TOTAL", 11_000_000
    cp["A64"], cp["G64"] = "CASH INFLOWS", "CASH OUTFLOWS"
    head = ["Particulars", "Frequency", "Self", "Spouse", "Annual Growth", "Annual Value"]
    for c, v in enumerate(head, start=1):
        cp.cell(row=65, column=c, value=v)
    for c, v in enumerate(["Particulars", "Frequency", "Nature", "Self", "Spouse", "Inflation", "Annual Value"], 7):
        cp.cell(row=65, column=c, value=v)
    cp["A66"], cp["B66"], cp["C66"], cp["E66"], cp["F66"] = "In Hand Salary", "Monthly", 150_000, 0.07, 1_800_000
    cp["A67"], cp["B67"], cp["C67"], cp["E67"], cp["F67"] = "Bonus", "Yearly", 200_000, 0.05, 200_000
    outs = [("House Hold Expenses", 40_000, 0.06), ("Personal Expenses", 15_000, 0.06), ("Rent", 25_000, 0.05)]
    for i, (name, monthly, inf) in enumerate(outs, start=66):
        cp.cell(row=i, column=7, value=name)
        cp.cell(row=i, column=8, value="Monthly")
        cp.cell(row=i, column=10, value=monthly)
        cp.cell(row=i, column=12, value=inf)
        cp.cell(row=i, column=13, value=monthly * 12)
    cp["A68"], cp["G69"] = "Total", "Total"

    pre = wb.create_sheet("Pre Retirement Cashflows")
    labels = {1: "Year ", 16: "Systematic Investment Plan (SIP)", 18: "Additional Direct Equity Investment",
              19: "Gold/Silver", 20: "Crypto"}  # fmt: skip
    for c, v in labels.items():
        pre.cell(row=7, column=c, value=v)
    for i, year in enumerate(range(2026, 2030)):
        pre.cell(row=8 + i, column=1, value=year)
        pre.cell(row=8 + i, column=16, value=30_000 * 12 * 1.08**i)  # SIP stepped up 8% a year
        pre.cell(row=8 + i, column=18, value=10_000 * 12)
        pre.cell(row=8 + i, column=19, value=5_000 * 12 * 1.05**i)
    for name, rate in (("Equity Mutual Fund Growth Chart", 0.11), ("Gold Growth Chart", 0.07)):
        ws = wb.create_sheet(name)
        ws["A1"], ws["E3"] = name.upper(), rate
    post = wb.create_sheet("Post Retirement Cashflows")
    post["A3"], post["D3"], post["E3"] = "Growth/ Inflation", 0.075, 0.06
    hlv = wb.create_sheet("HLV")
    hlv["F4"] = "No of Years (90 - Age)"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
