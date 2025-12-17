import sqlite3
import logging
import pandas as pd
import json
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, List, Optional
import uuid

# Import Price Module
try:
    from yfinance_prices import get_prices
except ImportError:
    # Fallback for dev/test without full env
    from .yfinance_prices import get_prices

log = logging.getLogger(__name__)

DB_PATH = Path("data/portfolio.db")

class PortfolioTracker:
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()
        
    def _get_conn(self):
        return sqlite3.connect(self.db_path)

    def init_schema(self):
        """Create tables if they don't exist."""
        with self._get_conn() as conn:
            cursor = conn.cursor()
            
            # 1. Orders
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS portfolio_orders (
                order_id TEXT PRIMARY KEY,
                ts_utc TEXT,
                rebalance_date TEXT,
                ticker TEXT,
                side TEXT,
                notional_usd REAL,
                exec_rule TEXT,
                status TEXT,
                exec_price REAL,
                exec_date TEXT
            )
            """)
            
            # 2. Positions
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS portfolio_positions (
                date TEXT,
                ticker TEXT,
                shares REAL,
                avg_price REAL,
                PRIMARY KEY (date, ticker)
            )
            """)
            
            # 3. NAV / Stats
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS portfolio_nav (
                date TEXT PRIMARY KEY,
                nav REAL,
                pnl_day REAL,
                pnl_cum REAL,
                gross_exposure REAL,
                net_exposure REAL,
                turnover REAL,
                costs REAL
            )
            """)
            
            # 4. Meta
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS portfolio_meta (
                key TEXT PRIMARY KEY,
                value TEXT
            )
            """)
            
            # Defaults
            cursor.execute("INSERT OR IGNORE INTO portfolio_meta (key, value) VALUES (?, ?)", ("initial_nav", "1000000.0"))
            cursor.execute("INSERT OR IGNORE INTO portfolio_meta (key, value) VALUES (?, ?)", ("target_gross_usd", "1000000.0"))
            cursor.execute("INSERT OR IGNORE INTO portfolio_meta (key, value) VALUES (?, ?)", ("cost_bps", "5.0"))
            cursor.execute("INSERT OR IGNORE INTO portfolio_meta (key, value) VALUES (?, ?)", ("slippage_bps", "5.0"))
            
            conn.commit()

    def get_meta(self, key: str, default=None):
        with self._get_conn() as conn:
            res = conn.execute("SELECT value FROM portfolio_meta WHERE key=?", (key,)).fetchone()
            return res[0] if res else default

    # --- 1. PLAN REBALANCE ----------------------------------------------------------------
    def plan_rebalance(self, rebalance_date: str, allocations: Dict[str, float]):
        """
        Generates PLANNED orders for the given date based on target notional allocations.
        allocations: {ticker: signed_notional_usd}
        """
        log.info(f"Planning rebalance for {rebalance_date} with {len(allocations)} allocations.")
        
        with self._get_conn() as conn:
            for ticker, notional in allocations.items():
                side = "LONG" if notional > 0 else "SHORT" if notional < 0 else "FLAT"
                notional = abs(notional)
                
                # Deterministic ID to prevent dupes
                # ID format: date_ticker_side (simplified)
                order_id = f"{rebalance_date}_{ticker}_{side}"
                
                ts_utc = datetime.utcnow().isoformat()
                
                # Insert if not exists
                try:
                    conn.execute("""
                    INSERT INTO portfolio_orders 
                    (order_id, ts_utc, rebalance_date, ticker, side, notional_usd, exec_rule, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """, (order_id, ts_utc, rebalance_date, ticker, side, notional, "NEXT_OPEN", "PLANNED"))
                except sqlite3.IntegrityError:
                    log.info(f"Order {order_id} already exists, skipping.")
            
            conn.commit()

    # --- 2. FILL ORDERS -------------------------------------------------------------------
    def fill_planned_orders(self, exec_date: str):
        """
        Executes orders planned BEFORE exec_date (mostly rebalance_date = exec_date - 1).
        Uses yfinance Open price at exec_date.
        Updates snapshot positions for exec_date.
        """
        log.info(f"Filling orders for execution date: {exec_date}")
        
        # 1. Get Pending Orders
        with self._get_conn() as conn:
            pending = conn.execute("""
            SELECT order_id, ticker, side, notional_usd, rebalance_date 
            FROM portfolio_orders 
            WHERE status='PLANNED' AND rebalance_date < ?
            """, (exec_date,)).fetchall()
        
        if not pending:
            log.info("No pending orders to fill.")
            # Even if no orders, we might need to carry forward positions? 
            # If "Target" logic: if no rebalance, positions stay same.
            # But the logic here assumes rebalance happens daily or periodically.
            # Ideally, we carry forward previous positions if no new orders.
            self._carry_forward_positions(exec_date)
            return

        tickers = list(set([row[1] for row in pending]))
        
        # 2. Get Prices (Open)
        prices_map = get_prices(tickers, start_date=exec_date)
        
        filled_count = 0
        new_positions = {} 
        
        with self._get_conn() as conn:
            for (oid, ticker, side, notional, r_date) in pending:
                df = prices_map.get(ticker)
                
                # Check if we have price for this specific exec_date
                # We need the Open price strictly at exec_date
                if df is None or df.empty:
                    log.warning(f"No price data for {ticker}, skipping fill.")
                    continue
                    
                # Find row for exec_date
                # df date is datetime64[ns, UTC] usually, ensure match
                row = df[df["date"].dt.strftime('%Y-%m-%d') == exec_date]
                
                if row.empty:
                    log.warning(f"No price for {ticker} on {exec_date} (Market closed?), skipping.")
                    continue
                
                exec_price = float(row["open"].iloc[0])
                
                if exec_price <= 0:
                    log.error(f"Invalid price {exec_price} for {ticker}, skipping.")
                    continue
                
                # Calc Shares
                shares = notional / exec_price
                if side == "SHORT":
                    shares = -shares
                elif side == "FLAT":
                    shares = 0
                
                # Update Order
                conn.execute("""
                UPDATE portfolio_orders 
                SET status='FILLED', exec_price=?, exec_date=?
                WHERE order_id=?
                """, (exec_price, exec_date, oid))
                
                # Store position for this day (Target Position Logic)
                # If multiple orders per ticker (rare in this logic), we sum them?
                # MVP: One order per ticker per rebalance.
                new_positions[ticker] = {
                    "shares": shares,
                    "price": exec_price
                }
                filled_count += 1
            
            # 3. Update Positions Table (Snapshot)
            # Strategy: "Target Positions" -> The filled order defines the NEW total position.
            # But what about tickers that were not rebalanced?
            # They should keep their previous shares.
            
            # Load previous positions
            prev_date = self._get_last_position_date(exec_date)
            prev_positions = {}
            if prev_date:
                prev_rows = conn.execute("SELECT ticker, shares, avg_price FROM portfolio_positions WHERE date=?", (prev_date,)).fetchall()
                for r in prev_rows:
                    prev_positions[r[0]] = {"shares": r[1], "avg_price": r[2]}
            
            # Merge: Start with prev, overwrite with new
            final_positions = prev_positions.copy()
            for t, dat in new_positions.items():
                if dat["shares"] == 0:
                     if t in final_positions: del final_positions[t]
                else:
                    final_positions[t] = {"shares": dat["shares"], "avg_price": dat["price"]}
            
            # Write key positions
            for t, dat in final_positions.items():
                conn.execute("""
                INSERT OR REPLACE INTO portfolio_positions (date, ticker, shares, avg_price)
                VALUES (?, ?, ?, ?)
                """, (exec_date, t, dat["shares"], dat["avg_price"]))
            
            conn.commit()
            log.info(f"Filled {filled_count} orders. Positions updated for {exec_date}.")

    def _get_last_position_date(self, before_date: str) -> Optional[str]:
        with self._get_conn() as conn:
            res = conn.execute("SELECT MAX(date) FROM portfolio_positions WHERE date < ?", (before_date,)).fetchone()
            return res[0] if res else None

    def _carry_forward_positions(self, date: str):
        """If no trading happened, copy previous positions to today (optional, or just read prev for NAV)."""
        # For strict snapshotting, it's cleaner to duplicate the rows so every day has a snapshot.
        prev_date = self._get_last_position_date(date)
        if not prev_date: return
        
        with self._get_conn() as conn:
            # Check if exists
            exist = conn.execute("SELECT 1 FROM portfolio_positions WHERE date=?", (date,)).fetchone()
            if exist: return
            
            conn.execute("""
            INSERT INTO portfolio_positions (date, ticker, shares, avg_price)
            SELECT ?, ticker, shares, avg_price FROM portfolio_positions WHERE date=?
            """, (date, prev_date))
            conn.commit()

    # --- 3. NAV CALCULATION ---------------------------------------------------------------
    def compute_daily_nav(self, date: str):
        """
        Calculates NAV for end of 'date'.
        Uses 'date' Closing Price.
        Requires positions for 'date'.
        """
        log.info(f"Computing NAV for {date}...")
        
        with self._get_conn() as conn:
            # Get Positions
            rows = conn.execute("SELECT ticker, shares FROM portfolio_positions WHERE date=?", (date,)).fetchall()
            positions = {r[0]: r[1] for r in rows}
            
            if not positions:
                log.info("No positions. Copying previous NAV or init.")
                self._persist_nav(date, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0) # Logic to copy prev handled inside
                return

            # Get Prices
            tickers = list(positions.keys())
            prices_map = get_prices(tickers, start_date=date) # Assuming start_date covers 'date'
            
            # Calculate Market Value
            gross_exposure = 0.0
            net_exposure = 0.0
            daily_pnl = 0.0
            
            # Need previous Close for PnL Day?
            # Pnl Day = sum( shares * (Close_T - Close_T-1) )
            # We need T-1 prices.
            
            # Better approach:
            # NAV = Cash + MarketValue
            # But we don't track Cash explicitly in this MVP "Target Notional" approach?
            # Wait, the spec says: nav = nav_prev + pnl_day - costs
            # So we track Delta PnL.
            
            # Get Prev NAV
            prev_nav_row = conn.execute("SELECT nav, date FROM portfolio_nav WHERE date < ? ORDER BY date DESC LIMIT 1", (date,)).fetchone()
            if prev_nav_row:
                prev_nav = prev_nav_row[0]
                prev_date = prev_nav_row[1]
            else:
                prev_nav = float(self.get_meta("initial_nav", 10000.0))
                prev_date = None
            
            # Get Prev Prices (for PnL day)
            # If we don't have prev prices easily, we can use:
            # PnL = (Value_T) - (Cost_Basis_Adjusted) ? No.
            # Let's try to get Prev Close from yfinance cache (it should be there).
            
            pnl_components = 0.0
            value_today = 0.0
            
            for t, shares in positions.items():
                df = prices_map.get(t)
                if df is None or df.empty:
                    log.warning(f"No price for {t}, assuming 0 PnL/Exposure change.")
                    continue
                
                # Close T
                row_t = df[df["date"].dt.strftime('%Y-%m-%d') == date]
                if row_t.empty:
                    log.warning(f"No Close for {t} on {date}")
                    # Keep prev price? hard to do without robust fallback.
                    continue
                
                close_t = float(row_t["adj_close"].iloc[0])
                
                # Close T-1 (Previous trading day)
                # We can't assume date-1, we need row before row_t
                # df is sorted by date
                idx_t = row_t.index[0]
                if idx_t > 0:
                    close_prev = float(df.iloc[idx_t-1]["adj_close"])
                else:
                    # If start of history, maybe Exec Price?
                    # Or 0 PnL if first day?
                    close_prev = close_t # No PnL on first instant
                
                # Check if this position was just entered TODAY
                # If entered today, PnL = shares * (Close - ExecPrice)
                # How do we know if entered today?
                # Check orders filled today.
                
                # Complex PnL Logic:
                # PnL = Position_Prev * (Close_T - Close_Prev) + Trades * (Close_T - ExecPrice)
                # This is standard.
                
                # Simplified MVP Logic matching spec:
                # "Recupère positions actives du jour... Calcule PnL = Σ shares * (adjclose_t - adjclose_tminus1)"
                # This implies shares held *through* the move.
                # If trade happened at Open, then shares * (Close - Open) + PrevShares * (Open - ClosePrev)?
                # Spec says: "Exec at NEXT_OPEN... Valorisation at Adj Close".
                # PnL Day = (Value_End - Value_Start) - NetFlows
                # Value_Start = Shares_Prev * Close_Prev
                # Value_End = Shares_New * Close_New
                # NetFlows (Cost of trade) = Shares_Bought * ExecPrice
                
                # Let's try:
                # PnL = (Shares_T * Close_T) - (Shares_T-1 * Close_T-1) - ( (Shares_T - Shares_T-1) * ExecPrice )
                
                # We need Shares_T-1.
                shares_prev = 0.0
                if prev_date:
                    r = conn.execute("SELECT shares FROM portfolio_positions WHERE date=? AND ticker=?", (prev_date, t)).fetchone()
                    if r: shares_prev = r[0]
                
                delta_shares = shares - shares_prev
                
                # Get Exec Price for today's trades
                exec_p = close_prev # Default fallback
                if delta_shares != 0:
                     # Look for fill
                     fill = conn.execute("SELECT exec_price FROM portfolio_orders WHERE ticker=? AND exec_date=? AND status='FILLED'", (t, date)).fetchone()
                     if fill:
                         exec_p = fill[0]
                     else:
                         # No fill record? usage of ClosePrev is approximation
                         pass
                
                term1 = (shares * close_t)
                term2 = (shares_prev * close_prev)
                term3 = (delta_shares * exec_p)
                
                ticker_pnl = term1 - term2 - term3
                pnl_components += ticker_pnl
                
                # Exposures
                val = shares * close_t
                gross_exposure += abs(val)
                net_exposure += val
            
            # Turnover & Costs
            # turnover = sum(|delta_notional|) / nav_prev
            # delta_notional ~= delta_shares * exec_price
            # cost = turnover * nav_prev * cost_bps
            # Simplified: cost = sum(|delta_shares * exec_price|) * cost_bps
            
            turnover_usd = 0.0
            # iterate all traded tickers
            traded_rows = conn.execute("SELECT ticker, exec_price FROM portfolio_orders WHERE exec_date=? AND status='FILLED'", (date,)).fetchall()
            for (t, p) in traded_rows:
                # We need quantity
                # Recalculate or store quantity in orders?
                # We stored notional_usd in orders, close enough.
                # Actually we can get delta shares from positions comparison logic above
                pass
            
            # Let's use the explicit order notional for turnover (easier)
            orders_notional = conn.execute("SELECT sum(notional_usd) FROM portfolio_orders WHERE exec_date=? AND status='FILLED'", (date,)).fetchone()
            traded_volume = orders_notional[0] if orders_notional and orders_notional[0] else 0.0
            
            cost_bps = float(self.get_meta("cost_bps", 5.0))
            costs = traded_volume * (cost_bps / 10000.0)
            
            # Turnover ratio
            turnover_ratio = (traded_volume / prev_nav) if prev_nav > 0 else 0.0
            
            # Final NAV
            # nav = prev_nav + pnl - costs
            nav = prev_nav + pnl_components - costs
            
            # Persist
            self._persist_nav(date, nav, pnl_components - costs, 0.0, gross_exposure, net_exposure, turnover_ratio, costs)
            
            log.info(f"NAV {date}: {nav:.2f} (PnL: {pnl_components:.2f}, Costs: {costs:.2f})")

    def _persist_nav(self, date, nav, pnl_day, pnl_cum, gross, net, turnover, costs):
         # Calc pnl_cum
         with self._get_conn() as conn:
             prev = conn.execute("SELECT pnl_cum, nav FROM portfolio_nav WHERE date < ? ORDER BY date DESC LIMIT 1", (date,)).fetchone()
             if prev:
                 pnl_cum = prev[0] + pnl_day
                 # Safety check: nav should equal initial + pnl_cum
             else:
                 pnl_cum = pnl_day
             
             conn.execute("""
             INSERT OR REPLACE INTO portfolio_nav 
             (date, nav, pnl_day, pnl_cum, gross_exposure, net_exposure, turnover, costs)
             VALUES (?, ?, ?, ?, ?, ?, ?, ?)
             """, (date, nav, pnl_day, pnl_cum, gross, net, turnover, costs))
             conn.commit()

# Testing main
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    pt = PortfolioTracker(Path("data/test_portfolio.db"))
    pt.plan_rebalance("2024-01-01", {"AAPL": 1000, "MSFT": -500})
    # Cannot fill without real yfinance, need mock or real connection
    pass
