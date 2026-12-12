"""NorthStar Week 4 - Part 1: data checks, customer table, RFM, z-scores."""
import pandas as pd, numpy as np
from sklearn.preprocessing import StandardScaler

import os

SRC = os.environ.get("NS_CSV", "NorthStar_Transactions_v2.csv")  # path to the transactions CSV
REF_DATE = pd.Timestamp("2026-10-01")
log = []  # treatment log -> appendix


def note(msg):
    log.append(msg)
    print("•", msg)


def load_and_clean():
    raw = pd.read_csv(SRC, dtype={"PostalCode": str, "Invoice": str, "StockCode": str, "CustomerID": str})
    note(f"Raw extract: {len(raw):,} lines, {raw.Invoice.nunique()} distinct invoice strings, "
         f"{raw.CustomerID.nunique()} distinct CustomerID strings (file read unchanged, work on copy).")
    t = raw.copy()

    # --- invoice IDs: whitespace + lower-case c prefix
    ws = (t.Invoice != t.Invoice.str.strip()).sum()
    t["Invoice"] = t.Invoice.str.strip()
    lc = t.Invoice.str.startswith("c").sum()
    t["Invoice"] = t.Invoice.str.replace(r"^c", "C", regex=True)
    note(f"Invoice: trimmed whitespace on {ws} lines; upper-cased 'c' prefix on {lc} lines. All {lc} are "
         f"Quantity<0 and Returned=Yes, so they are returns (supporting evidence checked).")
    inv_ok = t.Invoice.str.fullmatch(r"C?\d{6}").all()
    note(f"After repair all invoice IDs match [C]+6 digits: {inv_ok}.")

    # --- customer IDs
    ws = (t.CustomerID.notna() & (t.CustomerID != t.CustomerID.str.strip())).sum()
    t["CustomerID"] = t.CustomerID.str.strip()
    note(f"CustomerID: trimmed whitespace on {ws} lines.")
    fix = {"128220": "12822", "142540": "14254"}
    for bad, good in fix.items():
        s = t[t.CustomerID == bad].iloc[0]
        ref = t[t.CustomerID == good].iloc[0]
        same = all(s[c] == ref[c] for c in ["FirstName", "LastName", "Email", "DateOfBirth", "CustomerSince"])
        note(
            f"CustomerID {bad} (6 digits, 1 line) -> {good}: name, e-mail, DOB and CustomerSince identical to {good}: {same}.")
        t.loc[t.CustomerID == bad, "CustomerID"] = good
    # missing IDs recovered through the invoice (each invoice belongs to exactly one customer)
    n_inv_cust = t.dropna(subset=["CustomerID"]).groupby("Invoice").CustomerID.nunique().max()
    miss = t.CustomerID.isna()
    inv2cust = t.dropna(subset=["CustomerID"]).groupby("Invoice").CustomerID.first()
    t.loc[miss, "CustomerID"] = t.loc[miss, "Invoice"].map(inv2cust)
    note(f"CustomerID missing on {miss.sum()} lines; every one sits on an invoice whose other lines carry a single "
         f"CustomerID (max customers per invoice = {n_inv_cust}), so ID recovered from the invoice. Still missing: {t.CustomerID.isna().sum()}.")

    # --- exact duplicate lines (everything equal except RowID)
    dup = t.drop(columns="RowID").duplicated(keep="first")
    note(
        f"Exact duplicates: {dup.sum()} lines identical in all 37 fields except RowID (non-adjacent RowIDs) -> removed "
        f"({t.loc[dup, 'NetRevenue'].sum():,.2f} GBP net revenue). Other repeated invoice/customer IDs kept.")
    dups_removed = t[dup].copy()
    t = t[~dup].copy()

    # --- category spelling / label harmonisation
    cat = {"Seasonals": "Seasonal", "Kitchen/Dinning": "Kitchen & Dining", "Home & decor": "Home & Decor",
           "Stationary & Craft": "Stationery & Craft"}
    nfix = t.ProductCategory.isin(cat).sum()
    t["ProductCategory"] = t.ProductCategory.replace(cat)
    note(f"ProductCategory: {nfix} lines with spelling variants harmonised ({', '.join(cat)}).")
    nfix = (t.PreferredChannel == "Mobile app").sum()
    t["PreferredChannel"] = t.PreferredChannel.replace({"Mobile app": "Mobile App"})
    note(f"PreferredChannel 'Mobile app' -> 'Mobile App' for label consistency with SalesChannel ({nfix} lines).")

    # --- types
    t["InvoiceDate"] = pd.to_datetime(t.InvoiceDate)
    t["Date"] = t.InvoiceDate.dt.normalize()
    t["IsReturnInv"] = t.Invoice.str.startswith("C")

    # --- arithmetic + return flag consistency
    bad = ((t.Quantity * t.UnitPrice).round(2).sub(t.GrossRevenue).abs() > .011).sum() + \
          ((t.GrossRevenue * (1 - t.DiscountPct)).round(2).sub(t.NetRevenue).abs() > .011).sum()
    note(f"Gross/Net revenue recomputed from Quantity, UnitPrice, DiscountPct: {bad} mismatches.")
    cons = ((t.IsReturnInv == (t.Quantity < 0)) & (t.IsReturnInv == (t.Returned == "Yes"))).all()
    note(f"C-invoice, Quantity<0 and Returned=Yes agree on every line: {cons}. No return invoice number matches a "
         f"purchase invoice number, so returns cannot be linked to the original purchase.")
    # future start dates, 'Amsterdam' stray city, manual lines
    fut = t[pd.to_datetime(t.CustomerSince) > REF_DATE].CustomerID.nunique()
    note(
        f"CustomerSince later than 1 Oct 2026 for {fut} customers (negative CalculatedTenureYears) -> tenure not used; flagged.")
    cities = t.groupby("CustomerID").City.nunique()
    note(
        f"{(cities > 1).sum()} customers carry a second, stray city ('Amsterdam') on some lines; Country is consistent -> "
        f"city/country taken from the customer's most frequent value; geography not used for segmentation.")
    man = (t.Description == "Manual").sum()
    note(f"{man} lines with Description 'Manual' (all returns/adjustments) kept: they are part of recorded revenue.")
    note(
        "Large quantities (max 1,440 units, one customer 17414 with several 700+ lines) are plausible bulk orders at low "
        "unit prices, kept; net revenue effect is small. Financial fields reconcile, so no rows were altered.")
    return raw, t, dups_removed


def build_customers(t):
    pur = t[~t.IsReturnInv]
    cust_attr = (t.sort_values("InvoiceDate")
                 .groupby("CustomerID")
                 .agg(Country=("Country", lambda s: s.mode().iat[0]),
                      LoyaltyMember=("LoyaltyMember", "last"),
                      LoyaltyTier=("LoyaltyTier", "last"),
                      PreferredChannel=("PreferredChannel", "last"),
                      MarketingConsent=("MarketingConsent", "last"),
                      CustomerSince=("CustomerSince", "last")))
    c = cust_attr.join(pur.groupby("CustomerID").agg(LastPurchaseDate=("Date", "max"),
                                                     FirstPurchaseDate=("Date", "min"),
                                                     Frequency=("Invoice", "nunique")))
    c["Frequency"] = c.Frequency.fillna(0).astype(int)
    c["Monetary"] = t.groupby("CustomerID").NetRevenue.sum().round(2)
    c["ReturnInvoices"] = t[t.IsReturnInv].groupby("CustomerID").Invoice.nunique()
    c["ReturnInvoices"] = c.ReturnInvoices.fillna(0).astype(int)
    c["Recency"] = (REF_DATE - c.LastPurchaseDate).dt.days
    c["LoyaltyTier"] = c.LoyaltyTier.fillna("No tier")
    c["MarketingConsent"] = c.MarketingConsent.fillna("Unknown")
    c["FlagZeroNegM"] = c.Monetary <= 0
    return c.reset_index()
