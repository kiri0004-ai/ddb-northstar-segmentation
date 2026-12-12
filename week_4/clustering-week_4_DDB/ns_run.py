"""NorthStar Week 4 - Part 2: Ward dendrogram, k-means, segment profiles, outputs.
Run:  python3 ns_run.py   (needs ns_prep.py next to it)"""
import os, json
import numpy as np, pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.cluster.hierarchy import linkage, fcluster, dendrogram
from sklearn.preprocessing import StandardScaler
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score, silhouette_score
import ns_prep as p

OUT = os.environ.get("NS_OUT", "week4_output")
os.makedirs(OUT, exist_ok=True)
pd.set_option("display.width", 250, "display.max_columns", 50)

# ---------------- Task 1: checks + RFM ----------------
raw, t, dups = p.load_and_clean()
cust = p.build_customers(t)
assert cust.CustomerID.is_unique
p.note(
    f"Customer table: {len(cust)} rows, CustomerID unique. Intended coverage is 450 customers; extract strings gave 458 "
    f"IDs, the difference is fully explained by 6 whitespace variants + 2 typo IDs.")
# reconciliation
chk_inv = t.loc[~t.IsReturnInv, "Invoice"].nunique()
p.note(
    f"Reconciliation: customers {cust.CustomerID.nunique()} = {t.CustomerID.nunique()} in checked lines; purchase invoices "
    f"{cust.Frequency.sum()} = {chk_inv}; net revenue {cust.Monetary.sum():,.2f} = {t.NetRevenue.sum():,.2f} GBP.")
assert cust.Frequency.sum() == chk_inv and abs(cust.Monetary.sum() - t.NetRevenue.sum()) < 0.01

# spot check one customer by hand
cid = cust.sort_values("Frequency").iloc[len(cust) // 2].CustomerID
s = t[t.CustomerID == cid]
sp = dict(customer=cid, last_purchase=str(s[~s.IsReturnInv].Date.max().date()),
          R=int((p.REF_DATE - s[~s.IsReturnInv].Date.max()).days), F=int(s[~s.IsReturnInv].Invoice.nunique()),
          M=round(float(s.NetRevenue.sum()), 2))
row = cust[cust.CustomerID == cid].iloc[0]
assert (sp["R"], sp["F"], sp["M"]) == (row.Recency, row.Frequency, row.Monetary)
p.note(
    f"Spot check customer {cid}: R={sp['R']}, F={sp['F']}, M={sp['M']} recomputed from {len(s)} lines = customer table.")

no_date = cust[cust.LastPurchaseDate.isna()]
p.note(f"Set aside (no purchase date, only a return): {len(no_date)} customer(s) {no_date.CustomerID.tolist()}.")
elig = cust[cust.LastPurchaseDate.notna()].copy().reset_index(drop=True)
p.note(
    f"Customers entering clustering: {len(elig)}. Of these {int(elig.FlagZeroNegM.sum())} have M <= 0 (kept, flagged "
    f"FlagZeroNegM): {elig[elig.FlagZeroNegM].CustomerID.tolist()}.")

# ---------------- Task 2: z-scores ----------------
rfm = ["Recency", "Frequency", "Monetary"]
elig[["zR", "zF", "zM"]] = StandardScaler().fit_transform(elig[rfm])
zc = ["zR", "zF", "zM"]
zchk = pd.DataFrame({"mean": elig[zc].mean(), "std(ddof=0)": elig[zc].std(ddof=0)}).round(6)
p.note("z-score check (StandardScaler, population SD): " + "; ".join(
    f"{i}: mean {r['mean']}, sd {r['std(ddof=0)']}" for i, r in zchk.iterrows()))
Z = elig[zc].to_numpy()

# ---------------- Task 3: Ward + k-means ----------------
L = linkage(Z, "ward", metric="euclidean")
h = L[:, 2]
gaps = {k: float(h[-(k - 1)] - h[-k]) if k > 2 else float(h[-1] - h[-2]) for k in range(2, 9)}
# gap for cut into k clusters = height(merge that goes k->k-1) - height(merge that goes k+1->k)
gap = {k: float(h[len(h) - k + 1] - h[len(h) - k]) if k >= 2 else np.nan for k in range(2, 9)}
gap = {k: float(h[len(h) - (k - 1)] - h[len(h) - k]) if k > 2 else float(h[-1] - h[-2]) for k in range(2, 9)}
cut_tab = []
K1, K2 = 3, 4
for name, k in [("First cut", K1), ("Second cut", K2)]:
    lab = fcluster(L, k, "maxclust")
    cut_tab.append(dict(Cut=name, k=k, Sizes=sorted(np.bincount(lab)[1:].tolist(), reverse=True),
                        Height=round(float((h[len(h) - k] + h[len(h) - k + 1]) / 2), 2),
                        GapAbove=round(gap[k], 2)))
cut_tab = pd.DataFrame(cut_tab)
print(cut_tab)
gap_tab = pd.DataFrame({"k": list(gap), "vertical_gap": [round(v, 2) for v in gap.values()]})
print(gap_tab.T)

fig, ax = plt.subplots(figsize=(11, 5))
dendrogram(L, truncate_mode="lastp", p=30, ax=ax, no_labels=False, color_threshold=0, above_threshold_color="#555",
           show_contracted=True, leaf_font_size=8)
for k, col in [(K1, "#d1495b"), (K2, "#2e86ab")]:
    y = (h[len(h) - k] + h[len(h) - k + 1]) / 2
    ax.axhline(y, color=col, ls="--", lw=1.5, label=f"cut k={k} (height {y:.1f})")
ax.set_title("Ward dendrogram on standardised RFM (449 customers, condensed to last 30 merges)")
ax.set_xlabel("Branch (number of customers in brackets)")
ax.set_ylabel("Ward distance")
ax.legend()
plt.tight_layout();
plt.savefig(f"{OUT}/fig1_dendrogram.png", dpi=160);
plt.close()


# k-means with many starts, repeated over seeds
def run_km(k, seeds=range(20), n_init=1):
    res = [KMeans(k, n_init=n_init, init="k-means++", random_state=s).fit(Z) for s in seeds]
    best = min(res, key=lambda m: m.inertia_)
    ari = [adjusted_rand_score(best.labels_, m.labels_) for m in res]
    return best, res, ari


stab = []
for k in (K1, K2):
    best, res, ari = run_km(k)
    sizes = sorted(np.bincount(best.labels_).tolist(), reverse=True)
    stab.append(dict(k=k, runs=len(res), inertia_min=round(best.inertia_, 1),
                     inertia_max=round(max(m.inertia_ for m in res), 1),
                     runs_at_best=int(sum(abs(m.inertia_ - best.inertia_) < 0.5 for m in res)),
                     min_ARI_vs_best=round(min(ari), 3), silhouette=round(silhouette_score(Z, best.labels_), 3),
                     sizes=sizes))
stab = pd.DataFrame(stab)
print(stab)
p.note("k-means stability (20 single-start runs, k-means++, seeds 0-19):\n" + stab.to_string(index=False))

km, _, _ = run_km(K1, seeds=range(50), n_init=10)
elig["raw_label"] = km.labels_
# deterministic cluster IDs: order by median recency descending is arbitrary -> order by mean M ascending
order = elig.groupby("raw_label").Monetary.mean().sort_values().index.tolist()
elig["ClusterID"] = elig.raw_label.map({o: i + 1 for i, o in enumerate(order)})
ward3 = fcluster(L, K1, "maxclust")
p.note(
    f"Final k-means (k={K1}, best of 50 seeds x 10 starts): sizes {elig.ClusterID.value_counts().sort_index().tolist()}; "
    f"ARI vs Ward k={K1} cut = {adjusted_rand_score(elig.ClusterID, ward3):.3f}.")
elig[["CustomerID", "ClusterID"]].to_csv(f"{OUT}/customer_clusters.csv", index=False)

# ---------------- Task 4: profiles ----------------
seg = elig.groupby("ClusterID").agg(Customers=("CustomerID", "size"),
                                    MedianRecency=("Recency", "median"),
                                    MeanF=("Frequency", "mean"),
                                    MeanM=("Monetary", "mean"),
                                    MedianM=("Monetary", "median"))
seg["Pct"] = seg.Customers / seg.Customers.sum() * 100
print(seg.round(1))
assert seg.Customers.sum() == len(elig)

# join to lines
lines = t.merge(elig[["CustomerID", "ClusterID"]], on="CustomerID", how="inner")
lines_all_elig = t[t.CustomerID.isin(elig.CustomerID)]
assert len(lines) == len(lines_all_elig) and abs(lines.NetRevenue.sum() - lines_all_elig.NetRevenue.sum()) < 0.01
p.note(f"Line join: {len(lines):,} lines and {lines.NetRevenue.sum():,.2f} GBP net revenue after join = before join "
       f"({len(lines_all_elig):,}; {lines_all_elig.NetRevenue.sum():,.2f}). Excluded customer lines: {len(t) - len(lines)}.")

# loyalty
tier_order = ["Platinum", "Gold", "Silver", "Bronze", "No tier"]
loy = pd.crosstab(elig.ClusterID, elig.LoyaltyTier).reindex(columns=tier_order, fill_value=0)
loy_pct = loy.div(loy.sum(1), axis=0) * 100
print(loy_pct.round(1))
all_loy = elig.LoyaltyTier.value_counts(normalize=True).reindex(tier_order) * 100

# extra comparison variables (behaviour only, per Week-2-style limits: no name/e-mail/DOB/age/gender/postcode used)
pur = lines[~lines.IsReturnInv]
ret = lines[lines.IsReturnInv]
inv = pur.groupby(["ClusterID", "CustomerID", "Invoice"]).agg(Channel=("SalesChannel", "first"),
                                                              Delivery=("InvoiceDeliveryCost", "first"),
                                                              Camp=("CampaignID", "first"),
                                                              NetInv=("NetRevenue", "sum")).reset_index()
ext = pd.DataFrame(index=seg.index)
ext["ReturnInvPer100Purch"] = ret.groupby("ClusterID").Invoice.nunique() / inv.groupby(
    "ClusterID").Invoice.nunique() * 100
ext["ReturnedValuePctOfPurchRev"] = -ret.groupby("ClusterID").NetRevenue.sum() / pur.groupby(
    "ClusterID").NetRevenue.sum() * 100
ch = pd.crosstab(inv.ClusterID, inv.Channel, normalize="index") * 100
ext = ext.join(ch.add_prefix("Inv% "))
ext["InvWithCampaign%"] = inv.assign(c=inv.Camp.notna()).groupby("ClusterID").c.mean() * 100
ext["MeanDiscount%"] = pur.groupby("ClusterID").apply(
    lambda d: (d.GrossRevenue - d.NetRevenue).sum() / d.GrossRevenue.sum() * 100)
ext["GrossMargin% (purch lines)"] = pur.groupby("ClusterID").apply(
    lambda d: d.GrossProfit.sum() / d.NetRevenue.sum() * 100)
ext["Net avg invoice GBP"] = inv.groupby("ClusterID").NetInv.mean()
ext["Delivery cost per invoice GBP"] = inv.groupby("ClusterID").Delivery.mean()  # once per invoice
cat = pd.crosstab(pur.ClusterID, pur.ProductCategory, values=pur.NetRevenue, aggfunc="sum", normalize="index") * 100
ext = ext.join(cat.add_prefix("Cat% "))
ext["MarketingConsent Yes%"] = elig.groupby("ClusterID").MarketingConsent.apply(lambda s: (s == "Yes").mean() * 100)
ext["Loyalty member%"] = elig.groupby("ClusterID").LoyaltyTier.apply(lambda s: (s != "No tier").mean() * 100)
ext["Pref. channel top"] = elig.groupby("ClusterID").PreferredChannel.agg(lambda s: s.value_counts().index[0])
ext["UK%"] = elig.groupby("ClusterID").Country.apply(lambda s: (s == "United Kingdom").mean() * 100)
ext["Days since first purchase (median)"] = (p.REF_DATE - elig.merge(cust[["CustomerID"]], on="CustomerID").assign(
    d=lambda d: d.CustomerID.map(cust.set_index("CustomerID").FirstPurchaseDate)).d).dt.days.groupby(
    elig.ClusterID).median()
# overall (eligible) comparison column
ov_inv = inv
overall = {
    "ReturnInvPer100Purch": ret.Invoice.nunique() / inv.Invoice.nunique() * 100,
    "ReturnedValuePctOfPurchRev": -ret.NetRevenue.sum() / pur.NetRevenue.sum() * 100,
    "InvWithCampaign%": inv.Camp.notna().mean() * 100,
    "MeanDiscount%": (pur.GrossRevenue - pur.NetRevenue).sum() / pur.GrossRevenue.sum() * 100,
    "GrossMargin% (purch lines)": pur.GrossProfit.sum() / pur.NetRevenue.sum() * 100,
    "Net avg invoice GBP": inv.NetInv.mean(), "Delivery cost per invoice GBP": inv.Delivery.mean(),
    "MarketingConsent Yes%": (elig.MarketingConsent == "Yes").mean() * 100,
    "Loyalty member%": (elig.LoyaltyTier != "No tier").mean() * 100,
}
for c_, v in (pd.crosstab(inv.Invoice, inv.Channel, normalize="index") * 0 + 0).items(): pass
for chn in ch.columns: overall[f"Inv% {chn}"] = (inv.Channel == chn).mean() * 100
for c_ in cat.columns: overall[f"Cat% {c_}"] = pur.loc[
                                                   pur.ProductCategory == c_, "NetRevenue"].sum() / pur.NetRevenue.sum() * 100
ext_t = ext.T
ext_t["All eligible"] = pd.Series(overall)
print(ext_t.round(1).to_string())

# revenue share per segment (fair comparison)
rev_share = elig.groupby("ClusterID").Monetary.sum() / elig.Monetary.sum() * 100
print("revenue share %", rev_share.round(1).to_dict())

# small-group rule
small = seg[seg.Customers < 10]
p.note(f"Segments below 10 customers: {len(small)} (none -> all profiles may appear in management report).")

# persist everything
elig.drop(columns=["raw_label"]).to_csv(f"{OUT}/customer_table_with_rfm_clusters.csv", index=False)
lines.to_csv(f"{OUT}/transactions_checked_with_cluster.csv", index=False)
seg.round(2).to_csv(f"{OUT}/segment_profiles.csv")
ext_t.round(2).to_csv(f"{OUT}/segment_extra_profile.csv")
loy.to_csv(f"{OUT}/loyalty_counts.csv");
loy_pct.round(1).to_csv(f"{OUT}/loyalty_pct.csv")
cut_tab.to_csv(f"{OUT}/ward_cuts.csv", index=False);
gap_tab.to_csv(f"{OUT}/ward_gaps.csv", index=False)
stab.to_csv(f"{OUT}/kmeans_stability.csv", index=False)
with open(f"{OUT}/treatment_log.txt", "w") as f:
    f.write("\n\n".join(p.log))
t.drop(columns=["Date", "IsReturnInv"]).to_csv(f"{OUT}/transactions_checked.csv", index=False)
dups.to_csv(f"{OUT}/removed_duplicate_lines.csv", index=False)

import pickle

pickle.dump(dict(seg=seg, loy=loy, loy_pct=loy_pct, all_loy=all_loy, ext_t=ext_t, elig=elig, rev_share=rev_share,
                 cut_tab=cut_tab,
                 gap_tab=gap_tab, stab=stab, zchk=zchk, sp=sp, lines=lines, inv=inv), open(f"{OUT}/results.pkl", "wb"))
