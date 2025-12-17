# -*- coding: utf-8 -*-
"""
Validation grille + walk-forward avec quick report optionnel.

Patches:
- SUPPRIME l'ancien import inexistant `run_backtest`
- Walk-forward: correctif off-by-one (range) + garde si mois insuffisants
- Gestion tz: PeriodIndex naïf → bornes reconverties UTC via as_utc(...)
- Création des sous-dossiers avant écriture (y compris placebos)
- Auto-calibration du signe robuste (gère NaN/variances nulles)
- Quick report (--quick_report) : summary_grid.csv + summary_grid.md au root
"""

from __future__ import annotations
import argparse
import hashlib
import itertools
from pathlib import Path

import numpy as np
import pandas as pd

from portfolio_backtest import (
    as_utc,
    read_impact_csv,
    load_prices,
    smooth_and_threshold,
    backtest,
    write_outputs,
)
from utils_io import ensure_outdir_and_write


def walk_forward_splits(idx: pd.DatetimeIndex, n_train_months: int, n_test_months: int):
    """
    Retourne une liste de tuples (tr_start, tr_end, te_start, te_end) tz-aware UTC.

    Correctifs:
    - Off-by-one sur la borne supérieure du range
    - Garde: nécessite au moins n_train + n_test + 1 mois distincts
    """
    if len(idx) == 0:
        return []

    # PeriodIndex exige des timestamps naïfs ; on reconvertira en UTC aux bornes
    months_naive = (
        idx.tz_localize(None)
        .to_period("M")
        .to_timestamp(how="start")
        .unique()
        .sort_values()
    )

    need = n_train_months + n_test_months + 1
    if len(months_naive) < need:
        # Pas assez de mois pour un split walk-forward
        return []

    out = []
    # ⬇️ sans le +1 (corrige l'IndexError quand i + n_train + n_test == len(months))
    for i in range(0, len(months_naive) - (n_train_months + n_test_months)):
        tr_start = months_naive[i]
        tr_end   = months_naive[i + n_train_months] - pd.offsets.Day(1)
        te_start = months_naive[i + n_train_months]
        te_end   = months_naive[i + n_train_months + n_test_months] - pd.offsets.Day(1)
        out.append((as_utc(tr_start), as_utc(tr_end), as_utc(te_start), as_utc(te_end)))
    return out


def auto_calibrate_sign(sig_daily: pd.Series, px_a: pd.DataFrame) -> int:
    """Calibre le signe via corr(signal_{t-1}, r_t)."""
    s = sig_daily.shift(1)
    r = px_a["adj_close"].pct_change()
    df = pd.concat([s, r], axis=1).dropna()
    if df.empty or df.iloc[:, 0].std(ddof=0) == 0 or df.iloc[:, 1].std(ddof=0) == 0:
        return 1
    rho = df.iloc[:, 0].corr(df.iloc[:, 1])
    if not np.isfinite(rho):
        print("ℹ️ Calibration du signe: rho=nan → polarity=-1")
        return -1
    return 1 if rho >= 0 else -1


def grid_values(s: str, cast):
    return [cast(x.strip()) for x in s.split(",") if x.strip()]


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--impact", required=True)
    p.add_argument("--ticker", required=True)
    p.add_argument("--hedge", default=None)
    p.add_argument("--since", default=None)
    p.add_argument("--price_source", default="stooq", choices=["stooq", "yahoo"])

    p.add_argument("--ema_grid", required=True, help="ex: 2,3,4")
    p.add_argument("--eps_grid", required=True, help="ex: 0.008,0.01,0.02")
    p.add_argument("--hold_days_grid", required=True, help="ex: 2,3,4,5")
    p.add_argument("--agg_window_grid", required=True, help="ex: 2,3,4")
    p.add_argument("--rebalance_grid", required=True, help="ex: daily,weekly")

    p.add_argument("--wmax", type=float, default=0.9)
    p.add_argument("--fees_bps", type=float, default=5)
    p.add_argument("--slip_bps", type=float, default=2)
    p.add_argument("--neutral_tol", type=float, default=0.01)
    p.add_argument("--hedge_volnorm", action="store_true")
    p.add_argument("--vol_target", type=float, default=None)
    p.add_argument("--capital", type=float, default=2000.0)

    p.add_argument("--auto_calibrate_sign", action="store_true")

    p.add_argument("--cb_enable", action="store_true")
    p.add_argument("--cb_mdd", type=float, default=0.15)
    p.add_argument("--cb_es", type=float, default=0.02)
    p.add_argument("--cb_window", type=int, default=60)

    p.add_argument("--wf_train_months", type=int, default=3)
    p.add_argument("--wf_test_months", type=int, default=1)

    p.add_argument("--do_placebos", action="store_true")
    p.add_argument("--quick_report", action="store_true", help="Écrit summary_grid.csv et summary_grid.md")
    p.add_argument("--outdir", required=True)
    return p.parse_args()


def main():
    args = parse_args()

    # --- Données prix
    px_a = load_prices(args.ticker, args.since, args.price_source)
    px_b = load_prices(args.hedge, args.since, args.price_source) if args.hedge else None

    # --- Impact & score daily aligné sur px_a
    imp = read_impact_csv(args.impact)
    score_daily = (
        imp["score"]
        .groupby(pd.Grouper(freq="D"))
        .mean()
        .reindex(px_a.index, fill_value=0.0)
    )

    ema_grid = grid_values(args.ema_grid, int)
    eps_grid = grid_values(args.eps_grid, float)
    hold_grid = grid_values(args.hold_days_grid, int)
    agg_grid  = grid_values(args.agg_window_grid, int)
    reb_grid  = [x.strip() for x in args.rebalance_grid.split(",") if x.strip()]

    splits = walk_forward_splits(px_a.index, args.wf_train_months, args.wf_test_months)

    setup = f"{args.ticker}_{args.hedge or 'CASH'}_{args.since}_{args.price_source}"
    setup_id = hashlib.md5(setup.encode("utf-8")).hexdigest()[:8]

    out_root = Path(args.outdir)
    # Robust I/O for root dir
    try:
        out_root.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass

    cb = None
    if args.cb_enable:
        cb = {"mdd": args.cb_mdd, "es": args.cb_es, "window": args.cb_window}

    # Accumulateur pour le quick report
    report_rows = []

    for ema, eps, hold, agg, reb in itertools.product(ema_grid, eps_grid, hold_grid, agg_grid, reb_grid):
        combo_name = f"{setup_id}_ema{ema}_eps{eps}_hold{hold}_agg{agg}_{reb}"
        if not splits:
            # Aucun split walk-forward : on loggue un run "single test" sur tout l'intervalle dispo
            dir_name = f"{combo_name}_wf_NONE"
            subdir = out_root / dir_name
            # Robust I/O handled by write_outputs, but mkdir here for safety
            try:
                subdir.mkdir(parents=True, exist_ok=True)
            except Exception:
                pass
                
            sig = smooth_and_threshold(score_daily, ema, eps, hold, agg)
            if args.auto_calibrate_sign:
                pol = auto_calibrate_sign(sig, px_a)
                sig = sig * (1 if pol >= 0 else -1)

            bt, eq, kpi, dbg, exp = backtest(
                sig,
                px_a,
                px_b if px_b is not None else None,
                fees_bps=args.fees_bps, slip_bps=args.slip_bps,
                wmax=args.wmax, rebalance=reb, vol_target=args.vol_target,
                neutral_tol=args.neutral_tol, hedge_volnorm=args.hedge_volnorm, capital=args.capital,
                circuit_breaker=cb
            )
            pref = f"{args.ticker}_{args.hedge or 'CASH'}_wf_NONE"
            write_outputs(bt, eq, kpi, dbg, exp, subdir, pref)

            if args.quick_report:
                report_rows.append({
                    "ticker": args.ticker, "hedge": args.hedge or "CASH", "rebalance": reb,
                    "ema": ema, "eps": eps, "hold_days": hold, "agg_window": agg,
                    "train_span": "NONE", "test_span": "FULL",
                    "kpi": kpi, "path": str(subdir / f"kpi_{pref}.txt"),
                    "placebo": "none",
                })

            if args.do_placebos:
                # shuffle
                vals = sig.values.copy()
                rng = np.random.default_rng(123)
                rng.shuffle(vals)
                placebo_shuf = pd.Series(vals, index=sig.index)

                bt_s, eq_s, kpi_s, dbg_s, exp_s = backtest(
                    placebo_shuf,
                    px_a,
                    px_b if px_b is not None else None,
                    fees_bps=args.fees_bps, slip_bps=args.slip_bps,
                    wmax=args.wmax, rebalance=reb, vol_target=args.vol_target,
                    neutral_tol=args.neutral_tol, hedge_volnorm=args.hedge_volnorm, capital=args.capital,
                    circuit_breaker=cb
                )
                write_outputs(bt_s, eq_s, f"[placebo:shuffle] {kpi_s}", dbg_s, exp_s, subdir, pref + "_shuf")

                if args.quick_report:
                    report_rows.append({
                        "ticker": args.ticker, "hedge": args.hedge or "CASH", "rebalance": reb,
                        "ema": ema, "eps": eps, "hold_days": hold, "agg_window": agg,
                        "train_span": "NONE", "test_span": "FULL",
                        "kpi": kpi_s, "path": str(subdir / f"kpi_{pref}_shuf.txt"),
                        "placebo": "shuffle",
                    })

                # flip
                placebo_flip = -sig
                bt_f, eq_f, kpi_f, dbg_f, exp_f = backtest(
                    placebo_flip,
                    px_a,
                    px_b if px_b is not None else None,
                    fees_bps=args.fees_bps, slip_bps=args.slip_bps,
                    wmax=args.wmax, rebalance=reb, vol_target=args.vol_target,
                    neutral_tol=args.neutral_tol, hedge_volnorm=args.hedge_volnorm, capital=args.capital,
                    circuit_breaker=cb
                )
                write_outputs(bt_f, eq_f, f"[placebo:flip] {kpi_f}", dbg_f, exp_f, subdir, pref + "_flip")

                if args.quick_report:
                    report_rows.append({
                        "ticker": args.ticker, "hedge": args.hedge or "CASH", "rebalance": reb,
                        "ema": ema, "eps": eps, "hold_days": hold, "agg_window": agg,
                        "train_span": "NONE", "test_span": "FULL",
                        "kpi": kpi_f, "path": str(subdir / f"kpi_{pref}_flip.txt"),
                        "placebo": "flip",
                    })

            # on passe au combo suivant
            continue

        # Cas normal : boucles sur splits
        for (tr_start, tr_end, te_start, te_end) in splits:
            tr_span = f"{tr_start.date()}_{tr_end.date()}"
            te_span = f"{te_start.date()}_{te_end.date()}"
            dir_name = f"{combo_name}_wf_{tr_span}_{te_span}"
            subdir = out_root / dir_name
            try:
                subdir.mkdir(parents=True, exist_ok=True)
            except Exception:
                pass
                
            # Signal train → calibration signe (si demandé)
            sig_train = smooth_and_threshold(
                score_daily.loc[tr_start:tr_end], ema, eps, hold, agg
            )
            polarity = auto_calibrate_sign(sig_train, px_a.loc[tr_start:tr_end]) if args.auto_calibrate_sign else 1
            polarity = 1 if polarity >= 0 else -1

            # Signal test (applique la polarité)
            sig_test = smooth_and_threshold(
                score_daily.loc[te_start:te_end], ema, eps, hold, agg
            ) * polarity

            # Backtest réel
            bt, eq, kpi, dbg, exp = backtest(
                sig_test,
                px_a.loc[te_start:te_end],
                px_b.loc[te_start:te_end] if px_b is not None else None,
                fees_bps=args.fees_bps, slip_bps=args.slip_bps,
                wmax=args.wmax, rebalance=reb, vol_target=args.vol_target,
                neutral_tol=args.neutral_tol, hedge_volnorm=args.hedge_volnorm, capital=args.capital,
                circuit_breaker=cb
            )
            pref = f"{args.ticker}_{args.hedge or 'CASH'}_wf_{tr_span}_{te_span}"
            write_outputs(bt, eq, kpi, dbg, exp, subdir, pref)

            if args.quick_report:
                report_rows.append({
                    "ticker": args.ticker,
                    "hedge": args.hedge or "CASH",
                    "rebalance": reb,
                    "ema": ema,
                    "eps": eps,
                    "hold_days": hold,
                    "agg_window": agg,
                    "train_span": tr_span,
                    "test_span": te_span,
                    "kpi": kpi,
                    "path": str(subdir / f"kpi_{pref}.txt"),
                    "placebo": "none",
                })

            # Placebos
            if args.do_placebos:
                # shuffle
                vals = sig_test.values.copy()
                rng = np.random.default_rng(123)
                rng.shuffle(vals)
                placebo_shuf = pd.Series(vals, index=sig_test.index)

                bt_s, eq_s, kpi_s, dbg_s, exp_s = backtest(
                    placebo_shuf,
                    px_a.loc[te_start:te_end],
                    px_b.loc[te_start:te_end] if px_b is not None else None,
                    fees_bps=args.fees_bps, slip_bps=args.slip_bps,
                    wmax=args.wmax, rebalance=reb, vol_target=args.vol_target,
                    neutral_tol=args.neutral_tol, hedge_volnorm=args.hedge_volnorm, capital=args.capital,
                    circuit_breaker=cb
                )
                write_outputs(bt_s, eq_s, f"[placebo:shuffle] {kpi_s}", dbg_s, exp_s, subdir, pref + "_shuf")

                if args.quick_report:
                    report_rows.append({
                        "ticker": args.ticker, "hedge": args.hedge or "CASH", "rebalance": reb,
                        "ema": ema, "eps": eps, "hold_days": hold, "agg_window": agg,
                        "train_span": tr_span, "test_span": te_span,
                        "kpi": kpi_s, "path": str(subdir / f"kpi_{pref}_shuf.txt"),
                        "placebo": "shuffle",
                    })

                # flip
                placebo_flip = -sig_test
                bt_f, eq_f, kpi_f, dbg_f, exp_f = backtest(
                    placebo_flip,
                    px_a.loc[te_start:te_end],
                    px_b.loc[te_start:te_end] if px_b is not None else None,
                    fees_bps=args.fees_bps, slip_bps=args.slip_bps,
                    wmax=args.wmax, rebalance=reb, vol_target=args.vol_target,
                    neutral_tol=args.neutral_tol, hedge_volnorm=args.hedge_volnorm, capital=args.capital,
                    circuit_breaker=cb
                )
                write_outputs(bt_f, eq_f, f"[placebo:flip] {kpi_f}", dbg_f, exp_f, subdir, pref + "_flip")

                if args.quick_report:
                    report_rows.append({
                        "ticker": args.ticker, "hedge": args.hedge or "CASH", "rebalance": reb,
                        "ema": ema, "eps": eps, "hold_days": hold, "agg_window": agg,
                        "train_span": tr_span, "test_span": te_span,
                        "kpi": kpi_f, "path": str(subdir / f"kpi_{pref}_flip.txt"),
                        "placebo": "flip",
                    })

    # Quick report (au root)
    if args.quick_report and report_rows:
        rep_df = pd.DataFrame(report_rows)
        rep_csv = out_root / "summary_grid.csv"
        rep_md  = out_root / "summary_grid.md"
        
        ensure_outdir_and_write(rep_csv, rep_df.to_csv, index=False)

        def write_md(path, rows):
            with open(path, "w", encoding="utf-8") as f:
                f.write("| ticker | hedge | rebalance | ema | eps | hold | agg | train_span | test_span | placebo | KPI | path |\n")
                f.write("|---|---|---|---:|---:|---:|---:|---|---|---|---|---|\n")
                for r in rows:
                    f.write(
                        f"| {r['ticker']} | {r['hedge']} | {r['rebalance']} | {int(r['ema'])} | {r['eps']} | {int(r['hold_days'])} | {int(r['agg_window'])} | "
                        f"{r['train_span']} | {r['test_span']} | {r['placebo']} | {r['kpi']} | {r['path']} |\n"
                    )
        
        ensure_outdir_and_write(rep_md, write_md, report_rows)
        print(f"✓ Quick report écrit: {rep_csv} ; {rep_md}")


if __name__ == "__main__":
    main()
