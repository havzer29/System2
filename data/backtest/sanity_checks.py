import sys
from pathlib import Path
import pandas as pd
import numpy as np

bt = Path("data/backtest")
base = sys.argv[1] if len(sys.argv) > 1 else "NVDA_QQQ"

bt_csv  = bt / f"bt_{base}.csv"
dbg_csv = bt / f"debug_{base}.csv"
kp_txt  = bt / f"kpi_{base}.txt"
ex_csv  = bt / f"explain_{base}.csv"

for p in [bt_csv, dbg_csv, kp_txt, ex_csv]:
    assert p.exists(), f"Manque {p}"

bt_df  = pd.read_csv(bt_csv)
dbg_df = pd.read_csv(dbg_csv)
ex_df  = pd.read_csv(ex_csv)

# A) Robustesse
assert not bt_df.isna().any().any(), "NaN dans bt_df"
assert (bt_df["w_asset"].abs() <= 1.0001).all(), "w_asset dépasse borne"
net = (bt_df["w_asset"] + bt_df["w_hedge"]).abs().max()
print(f"[A] Neutralité max |w_a + w_h| = {net:.3f}")

# B) Costs vs turnover
if bt_df["turnover"].mean() > 0:
    assert ex_df["costs"].sum() > 0, "Coûts nuls anormaux"

# C) Explain colonnes clés
for col in ["score","score_ema","w_asset","w_hedge","beta","pnl","equity","equity_usd","pnl_usd","costs"]:
    assert col in ex_df.columns, f"Colonne manquante dans explain: {col}"
print("[C] Explain columns OK")

# D) No-leakage approximatif
mask = bt_df["pnl"].notna()
assert bt_df.loc[mask, "w_asset"].notna().all(), "Poids manquants quand pnl existe"

print("✅ Sanity checks PASS")
