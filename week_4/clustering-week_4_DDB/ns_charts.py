import pickle, numpy as np, pandas as pd, matplotlib

matplotlib.use("Agg");
import matplotlib.pyplot as plt

r = pickle.load(open('week4_output/results.pkl', 'rb'));
seg = r['seg'];
L = r['lines'];
pur = L[~L.IsReturnInv]
names = {1: '1 Lapsed low spenders', 2: '2 Active core', 3: '3 Frequent high spenders'}
disc = (pur.GrossRevenue - pur.NetRevenue).groupby(pur.ClusterID).sum();
disc = disc / disc.sum() * 100
rev = r['rev_share'];
cu = seg.Pct
df = pd.DataFrame({'Customers': cu, 'Net revenue': rev, 'Loyalty discount value': disc});
print(df.round(1))
df.round(1).to_csv('week4_output/chart_data_shares.csv')
fig, ax = plt.subplots(figsize=(9, 5));
w = .26;
x = np.arange(3);
cols = ['#9aa5b1', '#2e86ab', '#d1495b']
for i, (c, col) in enumerate(zip(df.columns, cols)):
    b = ax.bar(x + (i - 1) * w, df[c], w, label=c, color=col)
    for rect, v in zip(b, df[c]): ax.text(rect.get_x() + rect.get_width() / 2, v + .8, f'{v:.0f}%', ha='center',
                                          fontsize=9)
ax.set_xticks(x);
ax.set_xticklabels([f"{names[k]}\n(n={seg.Customers[k]})" for k in df.index]);
ax.set_ylabel('Share of all 449 clustered customers / totals (%)')
ax.set_ylim(0, 62);
ax.legend(frameon=False);
ax.spines[['top', 'right']].set_visible(False)
ax.set_title('Segment 3: 10% of customers, 30% of net revenue, 48% of discount value', fontsize=11)
plt.tight_layout();
plt.savefig('week4_output/fig2_segment_shares.png', dpi=160)
