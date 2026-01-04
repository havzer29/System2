# -*- coding: utf-8 -*-
"""
Backtest simple long/short (ticker vs hedge) piloté par un signal journalier issu d'un CSV "impact".
Patches inclus :
- Parsing robuste des dates/colonnes de l'impact (détecte 'published'/'date'/autres)
- Uniformisation TZ (helper as_utc) et filtres avec timestamps tz-aware UTC
- Fix StringIO (io.StringIO) pour Stooq
- smooth_and_threshold retourne toujours une Series indexée
- write_outputs utilise utils_io.ensure_outdir_and_write pour la robustesse
- Explications/KPI écrits même si DataFrame vides
"""

from __future__ import annotations
import argparse
import io
import os
from pathlib import Path
import textwrap
import math
import numpy as np
import pandas as pd
from utils_io import ensure_outdir_and_write
from typing import Dict, Any, List
from database import market_db

# Optionnel: yfinance si dispo (sinon seul Stooq est utilisé)
try:
    import yfinance as yf
except Exception:
    yf = None


# --- TZ helpers ---------------------------------------------------------------
def as_utc(ts):
    """Retourne un Timestamp tz-aware UTC pour toute entrée (str/Timestamp)."""
    if ts is None:
        return None
    t = pd.Timestamp(ts)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
# ------------------------------------------------------------------------------


# --- Lecture IMPACT -----------------------------------------------------------
def _find_datetime_col(df: pd.DataFrame) -> str:
    candidates = ["published", "date", "timestamp", "time", "datetime"]
    for c in df.columns:
        lc = str(c).strip().lower()
        if lc in candidates:
            return c
    # fallback : heuristique si une colonne ressemble à de la date
    for c in df.columns:
        try:
            parsed = pd.to_datetime(df[c], errors="coerce", utc=True)
            if parsed.notna().sum() >= max(3, len(df) // 10):
                return c
        except Exception:
            pass
    raise ValueError("Aucune colonne de date/datetime reconnue dans le CSV impact.")


def read_impact_csv(path: str | Path) -> pd.DataFrame:
    """Lit le CSV, détecte la colonne de date, parse en UTC, construit un score."""
    df = pd.read_csv(path)
    if df.empty:
        # Retourne un index vide tz-aware pour éviter les surprises en aval
        return pd.DataFrame(index=pd.DatetimeIndex([], tz="UTC"))

    dcol = _find_datetime_col(df)

    # Certains champs arrivent avec microsecondes + TZ textuelle -> tronquons avant parsing si hétérogène
    try:
        parsed = pd.to_datetime(df[dcol], errors="coerce", utc=True)
    except Exception:
        parsed = pd.to_datetime(df[dcol].astype(str).str.slice(0, 19), errors="coerce", utc=True)

    if parsed.isna().all():
        raise ValueError(f"Impossible de parser la date depuis '{dcol}' dans {path}")

    df = df.loc[parsed.notna()].copy()
    df.index = parsed[parsed.notna()].rename("Date")

    # Construire un score "impact" robuste :
    # Priorité aux colonnes usuelles sinon fallback à stance/finbert
    score = None
    if "impact_score" in df.columns:
        score = pd.to_numeric(df["impact_score"], errors="coerce")
    elif "score" in df.columns:
        score = pd.to_numeric(df["score"], errors="coerce")
    else:
        # mapping texte -> numérique
        map_txt = {"positif": 1.0, "positive": 1.0, "negatif": -1.0, "négatif": -1.0, "negative": -1.0, "neutre": 0.0, "neutral": 0.0}
        if "impact_label" in df.columns:
            score = df["impact_label"].astype(str).str.lower().map(map_txt)
        if (score is None or score.isna().all()) and "stance_raw" in df.columns:
            score = df["stance_raw"].astype(str).str.lower().map(map_txt)
        # Très dernier recours : zeros
        if score is None:
            score = pd.Series(0.0, index=df.index)

    # Optionnel : pondérer par 'confidence' si dispo
    if "confidence" in df.columns:
        conf = pd.to_numeric(df["confidence"], errors="coerce").fillna(0.0).clip(0.0, 1.0)
        score = score.fillna(0.0) * conf

    df["score"] = score.fillna(0.0)
    # On ne garde que l'essentiel (score) mais on laisse la table complète si besoin debug
    return df.sort_index()


# --- Prix ---------------------------------------------------------------------
def _stooq_symbol_guess(ticker: str) -> str:
    t = ticker.lower()
    if "." in t:
        return t
    # Les US sur Stooq: ".us"
    return f"{t}.us"


def _stooq_fetch(ticker: str, start_str: str) -> pd.DataFrame:
    import requests
    symbol = _stooq_symbol_guess(ticker)
    url = f"https://stooq.com/q/d/l/?s={symbol}&i=d"
    r = requests.get(url, timeout=15)
    r.raise_for_status()
    csv = r.text
    df = pd.read_csv(io.StringIO(csv))
    # stooq => Date, Open, High, Low, Close, Volume
    if "Date" not in df.columns or "Close" not in df.columns:
        raise ValueError(f"Stooq: colonnes inattendues pour {ticker}")
    df["Date"] = pd.to_datetime(df["Date"], utc=True)
    df = df.set_index("Date").sort_index()
    df = df[df.index >= as_utc(start_str)]
    out = pd.DataFrame(index=df.index)
    out["adj_close"] = pd.to_numeric(df["Close"], errors="coerce")
    out = out.dropna()
    return out


def fetch_prices_online(ticker: str, since: str | None, source: str = "stooq") -> pd.DataFrame:
    """Télécharge les prix ajustés quotidiens (index tz-aware UTC) depuis une source externe."""
    if source.lower() == "stooq":
        try:
            df = _stooq_fetch(ticker, since or "1900-01-01")
        except Exception:
            # si stooq échoue, tentons yfinance si dispo
            if yf is None:
                raise
            df = yf.download(ticker, start=since or "1900-01-01", progress=False, auto_adjust=True, interval="1d")
            if df.empty:
                raise ValueError(f"Pas de données prix pour {ticker}")
             # Handle yfinance multi-index columns if present
            if isinstance(df.columns, pd.MultiIndex):
                # Flatten or select 'Adj Close' / 'Close'
                 # Simple heuristic: if 'Adj Close' exists, use it, else 'Close'
                if 'Adj Close' in df.columns.get_level_values(0):
                    df = df['Adj Close']
                elif 'Close' in df.columns.get_level_values(0):
                    df = df['Close']
                # If it's a DataFrame after selection (multi-ticker download?), pick first col
                if isinstance(df, pd.DataFrame) and df.shape[1] > 0:
                    df = df.iloc[:, 0].to_frame('adj_close')
                else: 
                     df = df.to_frame('adj_close')
            
            df.index = pd.to_datetime(df.index, utc=True)
            # rename if needed, though yfinance usually gives Close/Adj Close
            if "adj_close" not in df.columns:
                 # Check if we have standard columns
                if "Adj Close" in df.columns:
                    df = df.rename(columns={"Adj Close": "adj_close"})
                elif "Close" in df.columns:
                    df["adj_close"] = df["Close"]
            
            df = df[["adj_close"]].dropna()
    else:
        # yfinance par défaut
        if yf is None:
            raise RuntimeError("yfinance indisponible et source≠stooq")
        df = yf.download(ticker, start=since or "1900-01-01", progress=False, auto_adjust=True, interval="1d")
        if df.empty:
            raise ValueError(f"Pas de données prix pour {ticker}")
            
        # Handle yfinance multi-index columns
        if isinstance(df.columns, pd.MultiIndex):
            if 'Adj Close' in df.columns.get_level_values(0):
                df = df['Adj Close']
            elif 'Close' in df.columns.get_level_values(0):
                df = df['Close']
            if isinstance(df, pd.DataFrame) and df.shape[1] > 0:
                df = df.iloc[:, 0].to_frame('adj_close')
            else:
                 df = df.to_frame('adj_close')

        df.index = pd.to_datetime(df.index, utc=True)
        if "adj_close" not in df.columns:
             if "Adj Close" in df.columns:
                df = df.rename(columns={"Adj Close": "adj_close"})
             elif "Close" in df.columns:
                df["adj_close"] = df["Close"]
        
        df = df[["adj_close"]].dropna()

    if since is not None:
        df = df[df.index >= as_utc(since)]
    return df

def load_prices(ticker: str, since: str | None, source: str = "local") -> pd.DataFrame:
    """
    Charge les prix. 
    Source 'local' (défaut) = SQLite (market_db).
    Source 'stooq'/'yahoo' = Online fetch (utilise fetch_prices_online).
    """
    if source == "local":
        # Load from SQLite
        df = market_db.load_prices(ticker, start_date=since)
        if df.empty:
             log.warning(f"No local prices found for {ticker}")
             return df
        
        # Adapt column names for backtest compatibility
        # SQLite has Open, High, Low, Close, Volume. Backtest needs 'adj_close' (or uses Close)
        # We'll use Close as adj_close for now as market_db saves whatever was passed.
        # Wait, saved stooq data has actual prices. SQLite stores them as 'close', etc.
        # We need to map 'close' to 'adj_close' if not present.
        if "Close" in df.columns:
             df["adj_close"] = df["Close"]
        elif "close" in df.columns:
             df["adj_close"] = df["close"]
             
        # Ensure UTC index
        df.index = pd.to_datetime(df.index, utc=True)
        return df[["adj_close"]].sort_index()
    else:
        return fetch_prices_online(ticker, since, source)


# --- Signal -------------------------------------------------------------------
def smooth_and_threshold(sig_like, ema_n: int, eps: float, hold_days: int, agg_window: int) -> pd.Series:
    """Lisse le score, applique un seuil ±eps -> {-1,0,1}, applique hold_days et agrégation."""
    if isinstance(sig_like, (pd.Series, pd.DataFrame)):
        sig = pd.Series(sig_like.squeeze(), copy=False)
        idx = sig.index
    else:
        # numpy array -> besoin d'un index fictif si on n'en a pas (sera réaligné ensuite)
        sig = pd.Series(sig_like)
        idx = sig.index
    sig = sig.astype(float)
    if len(sig) == 0:
        return sig

    sm = sig.ewm(span=max(1, int(ema_n)), adjust=False, min_periods=1).mean()
    raw = pd.Series(0.0, index=sm.index)
    raw = raw.mask(sm > eps, 1.0)
    raw = raw.mask(sm < -eps, -1.0)

    # hold N jours : propage le dernier signal non nul pendant hold_days
    if hold_days > 1:
        # technique: remplace 0 par NaN puis ffill, puis ne conserve que les "séquences" limitées
        run = raw.replace(0, np.nan)
        run = run.ffill(limit=hold_days - 1).fillna(0.0)
        raw = run

    # agrégation fenêtre (majorité des signes sur la fenêtre glissante)
    if agg_window > 1:
        roll = raw.rolling(agg_window, min_periods=1).sum()
        raw = roll.clip(lower=-1.0, upper=1.0).apply(lambda x: -1.0 if x < 0 else (1.0 if x > 0 else 0.0))

    return raw.astype(float)


# --- Backtest -----------------------------------------------------------------
def backtest(signal: pd.Series,
             px_a: pd.DataFrame, px_b: pd.DataFrame | None,
             fees_bps: float = 0.0, slip_bps: float = 0.0,
             wmax: float = 1.0, rebalance: str = "daily",
             vol_target: float | None = None, neutral_tol: float = 0.0,
             hedge_volnorm: bool = False, capital: float = 10000.0,
             circuit_breaker: dict | None = None):
    """
    signal in {-1,0,1} (index quotidien, tz-aware). On trade A vs (optionnel) hedge B.
    Retourne (bt_df, equity_df, kpi_text, debug_df, explain_df)
    """

    # Rééchantillonnage si weekly
    if rebalance.lower() == "weekly":
        # prendre le signal du lundi (ou premier jour ouvré de la semaine)
        sig = signal.resample("W-MON").last().reindex(signal.index, method="ffill")
    else:
        sig = signal.copy()

    # Alignement prix
    idx = px_a.index.union(px_b.index if px_b is not None else px_a.index).union(sig.index).unique().sort_values()
    px_a = px_a.reindex(idx).ffill()
    if px_b is not None:
        px_b = px_b.reindex(idx).ffill()
    sig = sig.reindex(idx).fillna(0.0)

    # Neutral window
    sig = sig.where(sig.abs() > neutral_tol, 0.0)

    # Rendements
    ra = px_a["adj_close"].pct_change().fillna(0.0)
    if px_b is not None:
        rb = px_b["adj_close"].pct_change().fillna(0.0)
        if hedge_volnorm:
            vol_a = ra.rolling(20, min_periods=5).std()
            vol_b = rb.rolling(20, min_periods=5).std().replace(0.0, np.nan)
            hedge_w = (vol_a / vol_b).clip(lower=0.0, upper=10.0).fillna(1.0)
        else:
            hedge_w = pd.Series(1.0, index=idx)
    else:
        rb = pd.Series(0.0, index=idx)
        hedge_w = pd.Series(0.0, index=idx)

    # Poids
    w = sig.clip(-wmax, wmax)
    # Vol targeting simple (optionnel) sur le couple (A - hedge_w*B)
    if vol_target is not None and vol_target > 0:
        port_r_rough = w * (ra - hedge_w * rb)
        realized = port_r_rough.rolling(20, min_periods=5).std()
        scale = (vol_target / realized).clip(upper=5.0).fillna(1.0)
        w = (w * scale).clip(-wmax, wmax)

    # Frais & slippage (sur variation de poids)
    dw = w.diff().fillna(w.iloc[0]).abs()
    fees = (fees_bps + slip_bps) / 1e4
    # Rdt net
    port_r = w * ra - (w * hedge_w) * rb - dw * fees

    # Circuit breaker (MDD/ES)
    if circuit_breaker:
        mdd_th = float(circuit_breaker.get("mdd", 0.0))
        es_th = float(circuit_breaker.get("es", 0.0))
        win = int(circuit_breaker.get("window", 60))
        eq = (1.0 + port_r).cumprod()
        peak = eq.rolling(win, min_periods=1).max()
        dd = eq / peak - 1.0
        mdd_trip = dd <= -abs(mdd_th)
        # ES approx: moyenne des pires 5 jours glissants
        es_roll = port_r.rolling(win, min_periods=5).apply(lambda x: np.nanmean(np.sort(x)[: max(1, int(0.05 * len(x))) ]), raw=False)
        es_trip = es_roll <= -abs(es_th)
        trip = (mdd_trip | es_trip).astype(bool)
        # On coupe le lendemain
        trip = trip.astype("boolean")                # dtype nullable Boolean
        cut  = trip.shift(1).fillna(False)           # toujours BooleanDtype
        cut  = cut.astype(bool) 
        port_r = port_r.mask(cut, 0.0)
        w = w.mask(cut, 0.0)

    equity = (1.0 + port_r).cumprod() * float(capital)
    equity = equity.to_frame("equity")

    # KPI
    if port_r.std(ddof=0) > 0:
        sharpe = (port_r.mean() / port_r.std(ddof=0)) * np.sqrt(252.0)
    else:
        sharpe = 0.0
    eq_peak = equity["equity"].cummax()
    maxdd = (equity["equity"] / eq_peak - 1.0).min()
    vol = port_r.std(ddof=0) * np.sqrt(252.0)
    turnover = dw.mean()

    kpi_text = f"Sharpe (net): {sharpe:.2f} | MaxDD: {maxdd:.1%} | Vol: {vol:.1%} | Turnover: {turnover:.3f}"

    # Debug/explain
    dbg = pd.DataFrame({
        "w": w,
        "ra": ra,
        "rb": rb,
        "hedge_w": hedge_w,
        "port_r": port_r,
    })
    explain = pd.DataFrame({
        "signal": sig,
        "weight": w,
    })

    bt = port_r.to_frame("ret")

    return bt, equity, kpi_text, dbg, explain


# --- KPI per Ticker -----------------------------------------------------------
def compute_per_ticker_kpi(
    ticker: str,
    equity: pd.DataFrame,
    out_path: str | Path = "data/backtest/per_ticker_kpi.csv",
) -> Path:
    """
    Met à jour le fichier CSV global des KPI par ticker avec les résultats de ce ticker.
    """
    out_path = Path(out_path)
    
    # Calcul des KPI
    if "equity" not in equity.columns:
        return out_path
        
    eq_series = equity["equity"]
    rets = eq_series.pct_change().dropna()
    
    mu = rets.mean()
    sigma = rets.std()
    
    if sigma > 0:
        sharpe = float(mu / sigma * math.sqrt(252))
        vol_annualized = float(sigma * math.sqrt(252))
    else:
        sharpe = None
        vol_annualized = None
        
    cum_max = eq_series.cummax()
    drawdowns = eq_series / cum_max - 1.0
    max_drawdown = float(drawdowns.min())
    
    new_row = {
        "ticker": ticker,
        "sharpe": sharpe,
        "vol_annualized": vol_annualized,
        "max_drawdown": max_drawdown
    }
    
    # Chargement ou création du DataFrame existant
    if out_path.exists():
        try:
            df = pd.read_csv(out_path)
        except Exception:
            df = pd.DataFrame(columns=["ticker", "sharpe", "vol_annualized", "max_drawdown"])
    else:
        df = pd.DataFrame(columns=["ticker", "sharpe", "vol_annualized", "max_drawdown"])
        
    # Mise à jour
    # On supprime l'ancienne entrée pour ce ticker s'il y en a une
    df = df[df["ticker"] != ticker]
    # On ajoute la nouvelle
    df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)
    
    ensure_outdir_and_write(out_path, df.to_csv, index=False)
    return out_path

# --- v1.9: Portfolio Backtest -------------------------------------------------
def run_portfolio_backtest(
    prices_path: str | Path = "data/prices",
    signals_path: str | Path = "data/signals/signals_history.csv",
    out_dir: str | Path = "data/backtest",
    costs_bps: float = 5.0,
) -> Dict[str, Any]:
    """
    Construit une courbe d'équity globale et par ticker à partir des prix et des signaux.
    """
    signals_path = Path(signals_path)
    if not signals_path.exists():
        print("No signals file found.")
        return {}
        
    df_sig = pd.read_csv(signals_path, parse_dates=["date"])
    if df_sig.empty:
        return {}
        
    tickers = df_sig["ticker"].unique()
    
    equity_per_ticker = {}
    returns_per_ticker = {}
    
    # Pour chaque ticker, on calcule le PnL
    for t in tickers:
        # Load prices
        try:
            px = load_prices(t, since=None, source="local")
        except:
            continue
            
        if px.empty:
            continue
            
        # Filter signals for this ticker
        sig_t = df_sig[df_sig["ticker"] == t].copy()
        sig_t = sig_t.set_index("date").sort_index()
        
        # Align
        common_idx = px.index.union(sig_t.index).sort_values()
        px = px.reindex(common_idx).ffill()
        sig_t = sig_t.reindex(common_idx).ffill().fillna(0)
        
        # Returns
        rets = px["adj_close"].pct_change().fillna(0.0)
        
        # PnL = weight * returns - costs
        # Weight comes from 'weight_raw' * 'position'
        # On suppose que weight_raw est positif et position est -1, 0, 1
        w = sig_t["weight_raw"] * sig_t["position"]
        
        # Costs
        dw = w.diff().fillna(w.iloc[0]).abs()
        costs = dw * costs_bps / 10000
        
        pnl = w * rets - costs
        
        # Equity
        eq = (1 + pnl).cumprod()
        equity_per_ticker[t] = eq
        returns_per_ticker[t] = pnl
        
        # Save per ticker KPI
        # On triche un peu en recréant un DataFrame "equity" pour réutiliser compute_per_ticker_kpi
        # ou on le fait directement ici.
        # Utilisons compute_per_ticker_kpi qui attend un DF avec colonne "equity"
        df_eq_wrapper = pd.DataFrame({"equity": eq})
        compute_per_ticker_kpi(t, df_eq_wrapper, Path(out_dir) / "per_ticker_kpi.csv")

    # Portfolio Global
    # On fait une moyenne équipondérée des retours des tickers actifs
    # Ou somme des PnL si on considère capital divisé.
    # Simplification: Moyenne des returns des tickers présents ce jour-là
    
    all_rets = pd.DataFrame(returns_per_ticker)
    port_rets = all_rets.mean(axis=1).fillna(0.0)
    
    port_equity = (1 + port_rets).cumprod()
    
    # Save Portfolio Equity
    ensure_outdir_and_write(Path(out_dir) / "portfolio_equity.csv", port_equity.to_csv, header=["equity"])
    
    # Portfolio KPI
    mu = port_rets.mean()
    sigma = port_rets.std()
    sharpe = (mu / sigma * np.sqrt(252)) if sigma > 0 else 0.0
    
    cum_max = port_equity.cummax()
    dd = port_equity / cum_max - 1.0
    max_dd = dd.min()
    
    kpi = {
        "sharpe": float(sharpe),
        "vol_annualized": float(sigma * np.sqrt(252)),
        "max_drawdown": float(max_dd)
    }
    
    ensure_outdir_and_write(Path(out_dir) / "portfolio_kpi.json", lambda p, d: pd.Series(d).to_json(p), kpi)
    
    return {
        "equity_portfolio": port_equity,
        "kpi_portfolio": kpi
    }


# --- IO helpers ---------------------------------------------------------------
def write_outputs(bt, equity, kpi_text, debug, explain, outdir: Path, prefix: str):
    """
    Writes backtest outputs to the specified directory using robust I/O.
    """
    ensure_outdir_and_write(outdir / f"bt_{prefix}.csv", bt.to_csv, index_label="date")
    ensure_outdir_and_write(outdir / f"equity_{prefix}.csv", equity.to_csv, index_label="date")
    ensure_outdir_and_write(outdir / f"debug_{prefix}.csv", debug.to_csv, index_label="date")
    ensure_outdir_and_write(outdir / f"explain_{prefix}.csv", explain.to_csv, index_label="date")
    
    def write_text(path, text):
        with open(path, "w", encoding="utf-8") as f:
            f.write(text + "\n")
            
    ensure_outdir_and_write(outdir / f"kpi_{prefix}.txt", write_text, kpi_text)


# --- Main ---------------------------------------------------------------------
def build_daily_signal(impact_csv: str | Path,
                       ema_n: int, eps: float, hold_days: int, agg_window: int,
                       since: str | None) -> pd.Series:
    imp = read_impact_csv(impact_csv)
    # agrège par jour si plusieurs items
    daily = imp["score"].groupby(pd.Grouper(freq="D")).mean()
    daily.index = pd.to_datetime(daily.index, utc=True)

    sig = smooth_and_threshold(daily, ema_n, eps, hold_days, agg_window)

    # Tronquer avec since
    if since is not None:
        t0 = as_utc(since)
        sig = sig[sig.index >= t0]

    # Logging court
    non_zero = int((sig != 0).sum())
    if non_zero > 0:
        window_msg = f"{sig.index[sig != 0].min().date()} -> {sig.index[sig != 0].max().date()}"
    else:
        window_msg = "n/a"
    print(f"Signal days non-zero: {non_zero} | Window: {window_msg}")
    return sig


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--impact", required=True)
    p.add_argument("--ticker", required=True)
    p.add_argument("--hedge", default=None)
    p.add_argument("--since", default=None)
    p.add_argument("--rebalance", default="daily", choices=["daily", "weekly"])
    p.add_argument("--ema", type=int, default=3)
    p.add_argument("--agg_window", type=int, default=3)
    p.add_argument("--hold_days", type=int, default=3)
    p.add_argument("--eps", type=float, default=0.02)
    p.add_argument("--wmax", type=float, default=0.9)
    p.add_argument("--fees_bps", type=float, default=0.0)
    p.add_argument("--slip_bps", type=float, default=0.0)
    p.add_argument("--vol_target", type=float, default=None)
    p.add_argument("--price_source", default="stooq", choices=["stooq", "yahoo"])
    p.add_argument("--capital", type=float, default=10_000.0)
    p.add_argument("--cb_enable", action="store_true")
    p.add_argument("--cb_mdd", type=float, default=0.15)
    p.add_argument("--cb_es", type=float, default=0.02)
    p.add_argument("--cb_window", type=int, default=60)
    p.add_argument("--neutral_tol", type=float, default=0.0)
    p.add_argument("--hedge_volnorm", action="store_true")
    p.add_argument("--placebo_shuffle", action="store_true")
    p.add_argument("--placebo_flip", action="store_true")
    p.add_argument("--outdir", required=True)
    return p.parse_args()


def main():
    args = parse_args()

    px_a = load_prices(args.ticker, args.since, args.price_source)
    px_b = load_prices(args.hedge, args.since, args.price_source) if args.hedge else None

    sig = build_daily_signal(
        args.impact, args.ema, args.eps, args.hold_days, args.agg_window, args.since
    )

    cb = None
    if args.cb_enable:
        cb = {"mdd": args.cb_mdd, "es": args.cb_es, "window": args.cb_window}

    # réel
    bt, eq, kpi, dbg, exp = backtest(
        sig, px_a, px_b,
        fees_bps=args.fees_bps, slip_bps=args.slip_bps,
        wmax=args.wmax, rebalance=args.rebalance, vol_target=args.vol_target,
        neutral_tol=args.neutral_tol, hedge_volnorm=args.hedge_volnorm, capital=args.capital,
        circuit_breaker=cb
    )
    outdir = Path(args.outdir)
    prefix = f"{args.ticker}_{args.hedge or 'CASH'}"
    write_outputs(bt, eq, kpi, dbg, exp, outdir, prefix)
    print(f"→ Écrits: {outdir / f'bt_{prefix}.csv'}, {outdir / f'equity_{prefix}.csv'}, {outdir / f'kpi_{prefix}.txt'}, {outdir / f'debug_{prefix}.csv'}, {outdir / f'explain_{prefix}.csv'}")
    print(kpi)
    
    # Calcul et sauvegarde des KPI par ticker
    compute_per_ticker_kpi(args.ticker, eq, outdir / "per_ticker_kpi.csv")

    # placebos (optionnels)
    if args.placebo_shuffle or args.placebo_flip:
        print(f"ℹ️ Placebo activé: shuffle={args.placebo_shuffle}, flip={args.placebo_flip}")
        placebo = sig.copy()
        if args.placebo_shuffle:
            rng = np.random.default_rng(42)
            placebo = pd.Series(placebo.values.copy(), index=placebo.index)
            rng.shuffle(placebo.values)
        if args.placebo_flip:
            placebo = -placebo

        bt_s, eq_s, kpi_s, dbg_s, exp_s = backtest(
            placebo, px_a, px_b,
            fees_bps=args.fees_bps, slip_bps=args.slip_bps,
            wmax=args.wmax, rebalance=args.rebalance, vol_target=args.vol_target,
            neutral_tol=args.neutral_tol, hedge_volnorm=args.hedge_volnorm, capital=args.capital,
            circuit_breaker=cb
        )
        # suffix pour éviter collision fichiers
        suf = "shuf" if args.placebo_shuffle else "flip"
        write_outputs(bt_s, eq_s, f"[placebo:{suf}] {kpi_s}", dbg_s, exp_s, outdir, f"{prefix}_{suf}")
        print(kpi_s)


if __name__ == "__main__":
    main()
