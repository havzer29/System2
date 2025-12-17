#!/usr/bin/env python
# -*- coding: utf-8 -*-

import argparse
import os
import glob
import pandas as pd


def parse_kpi_line(line: str):
    """
    Ex: "Sharpe (net): -0.46 | MaxDD: -0.1% | Vol: 0.2% | Turnover: 0.001"
    Retourne dict.
    """
    out = {}
    parts = [p.strip() for p in line.split("|")]
    for p in parts:
        if p.lower().startswith("sharpe"):
            out["sharpe"] = float(p.split(":")[1].strip())
        elif p.lower().startswith("maxdd"):
            val = p.split(":")[1].strip().replace("%", "")
            out["maxdd"] = float(val) / 100.0
        elif p.lower().startswith("vol"):
            val = p.split(":")[1].strip().replace("%", "")
            out["vol"] = float(val) / 100.0
        elif p.lower().startswith("turnover"):
            out["turnover"] = float(p.split(":")[1].strip())
    return out


def collect_kpis(root: str) -> pd.DataFrame:
    rows = []
    for path in glob.glob(os.path.join(root, "**", "kpi_*.txt"), recursive=True):
        base = os.path.basename(path)
        run = base.replace("kpi_", "").replace(".txt", "")
        with open(path, "r", encoding="utf-8") as f:
            line = f.read().strip().splitlines()[0]
        k = parse_kpi_line(line)
        k["run"] = run
        k["folder"] = os.path.dirname(path)
        rows.append(k)
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    cols = ["run", "sharpe", "maxdd", "vol", "turnover", "folder"]
    for c in cols:
        if c not in df.columns:
            df[c] = None
    return df[cols].sort_values("sharpe", ascending=False)


def main():
    ap = argparse.ArgumentParser(description="Rapport rapide sur les KPIs écrits par les backtests.")
    ap.add_argument("--root", default="data", help="Dossier racine (ex: data/backtest ou data/validation)")
    ap.add_argument("--top", type=int, default=10, help="Top N par Sharpe")
    args = ap.parse_args()

    df = collect_kpis(args.root)
    if df.empty:
        print("Aucun KPI trouvé.")
        return

    top = df.head(args.top)
    print(top.to_string(index=False))


if __name__ == "__main__":
    main()
