pip install pandas numpy scipy scikit-learn matplotlib

Run order (Python 3, needs pandas numpy scipy scikit-learn matplotlib):
  1. Put NorthStar_Transactions_v2.csv next to the scripts (or set NS_CSV=<path>).
  2. python ns_run.py      -> writes everything to week4_output/ (set NS_OUT=<folder> to change)
  3. python ns_charts.py   -> writes fig2_segment_shares.png (needs results from step 2)
ns_prep.py is imported by ns_run.py and must stay in the same folder.
