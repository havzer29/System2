#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
Bloc 4 — Report Builder
- Parcourt un dossier de validation (sous-dossiers/runs)
- Lit les kpi_*.txt + equity_*.csv + bt_*.csv
- Construit un rapport Markdown (overview + meilleurs runs par fenêtre)
- Produit 3 CSV agrégés: KPIs, Equity (concat), Attribution simple (somme PnL)
"""

import os
import re
from pathlib import Path
import argparse
import pandas as pd

pd.options.mode.copy_on_write = True

def find_runs(root: str):
    for p in Path(root).glob("*"):
        if p.is_dir():
            kpis = list(p.glob("kpi_*.txt"))
            if kpis:
                yield p

def parse_kpi_file(path: Path):
    d = {"run_dir": str(path.parent)}
    with open(path, "r", encoding="utf-8") as f:
        txt = f.read()
    m = re.search(r"Sharpe \(net\):\s*([-\d\.]+)", txt);            d["Sharpe"] = float(m.group(1)) if m else None
    m = re.search(r"MaxDD:\s*([-\d\.]+)%", txt);                    d["MaxDD"] = float(m.group(1))/100 if m else None
    m = re.search(r"Vol \(ann\.\):\s*([-\d\.]+)%", txt);            d["Vol"]    = float(m.group(1))/100 if m else None
    m = re.search(r"Turnover \(avg\):\s*([-\d\.]+)", txt);          d["Turnover"]= float(m.group(1)) if m else None
    # extraire prefix (ticker_hedge_tag_dates)
    fn = path.name.replace("kpi_","").replace(".txt","")
    d["prefix"] = fn
    return d

def main():
    ap = argparse.ArgumentParser("Bloc 4 — Report Builder")
    ap.add_argument("--root", default="data/validation")
    ap.add_argument("--out",  default="data/validation_report.md")
    args = ap.parse_args()

    rows = []
    for rd in find_runs(args.root):
        for k in rd.glob("kpi_*.txt"):
            rows.append(parse_kpi_file(k))
    if not rows:
        print("⚠️ Aucun run détecté.")
        return

    dfk = pd.DataFrame(rows)
    dfk = dfk.sort_values(["Sharpe"], ascending=False)
    kpi_csv = os.path.join(args.root, "KPIs_all.csv")
    dfk.to_csv(kpi_csv, index=False)
    print(f"✓ KPIs agrégés: {kpi_csv}")

    # Equity concat
    eq_rows = []
    for rd in find_runs(args.root):
        for e in rd.glob("equity_*.csv"):
            pref = e.name.replace("equity_","").replace(".csv","")
            dfe = pd.read_csv(e)
            dfe.columns = [c.lower() for c in dfe.columns]
            if "equity" not in dfe.columns:
                continue
            dfe["run"] = pref
            eq_rows.append(dfe)
    if eq_rows:
        dfeq = pd.concat(eq_rows, ignore_index=True)
        eq_csv = os.path.join(args.root, "Equity_all.csv")
        dfeq.to_csv(eq_csv, index=False)
        print(f"✓ Equity agrégées: {eq_csv}")

    # PnL attribution simple (somme pondérée) si présent
    bt_rows = []
    for rd in find_runs(args.root):
        for b in rd.glob("bt_*.csv"):
            pref = b.name.replace("bt_","").replace(".csv","")
            dfb = pd.read_csv(b)
            dfb.columns = [c.lower() for c in dfb.columns]
            if not {"w_asset","w_hedge","r_asset","r_hedge"}.issubset(set(dfb.columns)):
                continue
            dfb["pnl_asset"] = dfb["w_asset"] * dfb["r_asset"]
            dfb["pnl_hedge"] = dfb["w_hedge"] * dfb["r_hedge"]
            dfb["run"] = pref
            bt_rows.append(dfb[["date","run","pnl_asset","pnl_hedge"]])
    if bt_rows:
        dfbt = pd.concat(bt_rows, ignore_index=True)
        bt_csv = os.path.join(args.root, "Attribution_all.csv")
        dfbt.to_csv(bt_csv, index=False)
        print(f"✓ Attribution agrégée: {bt_csv}")

    # Rapport Markdown
    with open(args.out, "w", encoding="utf-8") as f:
        f.write("# Bloc 4 — Rapport de validation\n\n")
        f.write(f"- Racine: `{args.root}`\n")
        f.write(f"- KPIs agrégés: `{kpi_csv}`\n")
        if eq_rows: f.write(f"- Equity agrégées: `{eq_csv}`\n")
        if bt_rows: f.write(f"- Attribution agrégée: `{bt_csv}`\n")
        f.write("\n## Top 15 (Sharpe)\n\n")
        f.write(dfk.head(15).to_markdown(index=False))
        f.write("\n")

    print(f"✓ Rapport écrit: {args.out}")

if __name__ == "__main__":
    main()
