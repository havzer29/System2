import argparse
import logging
import sys
import datetime as dt
import pandas as pd
from pathlib import Path
from portfolio_tracker import PortfolioTracker

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
log = logging.getLogger(__name__)

def main():
    parser = argparse.ArgumentParser(description="Portfolio Performance Runner")
    parser.add_argument("--init", action="store_true", help="Initialize DB and Meta")
    parser.add_argument("--plan-today", action="store_true", help="Plan orders based on latest leaderboard")
    parser.add_argument("--fill-and-nav", action="store_true", help="Fill pending orders and compute NAV")
    parser.add_argument("--date", type=str, help="Date for fill/nav (YYYY-MM-DD)", default=None)
    parser.add_argument("--backfill", action="store_true", help="Backfill NAV from start to end")
    parser.add_argument("--start", type=str, help="Start date for backfill")
    parser.add_argument("--end", type=str, help="End date for backfill")

    args = parser.parse_args()
    
    pt = PortfolioTracker()
    
    # 1. Init
    if args.init:
        log.info("Initializing Portfolio DB...")
        pt.init_schema()
        # Force defaults
        with pt._get_conn() as conn:
            conn.execute("INSERT OR REPLACE INTO portfolio_meta (key, value) VALUES ('initial_nav', '100000.0')")
            conn.execute("INSERT OR REPLACE INTO portfolio_meta (key, value) VALUES ('target_gross_usd', '20000.0')")
            conn.execute("INSERT OR REPLACE INTO portfolio_meta (key, value) VALUES ('cost_bps', '10.0')")
            conn.execute("INSERT OR REPLACE INTO portfolio_meta (key, value) VALUES ('exec_rule', 'NEXT_OPEN')")
            conn.commit()
        log.info("DB Initialized. NAV=100k, Target=20k.")

    # 2. Plan Today
    if args.plan_today:
        log.info("Planning orders from Dashboard Leaderboard...")
        lb_path = Path("data/dashboard/leaderboard.csv")
        if not lb_path.exists():
            log.error(f"Leaderboard not found at {lb_path}")
            return
            
        df = pd.read_csv(lb_path)
        if df.empty:
            log.warning("Leaderboard is empty.")
            return

        # Load Meta
        target_gross = float(pt.get_meta("target_gross_usd", 20000.0))
        
        allocations = {}
        today_str = dt.datetime.utcnow().strftime('%Y-%m-%d')
        
        # Check if leaderboard has 'weight' column
        if "weight" not in df.columns:
            log.error("Leaderboard missing 'weight' column.")
            return

        for _, row in df.iterrows():
            ticker = row["ticker"]
            w = row.get("weight", 0.0)
            if pd.isna(w): w = 0.0
            
            notional = w * target_gross
            # Only plan if non-zero (e.g. > $10)
            if abs(notional) > 10:
                allocations[ticker] = notional
        
        if allocations:
            pt.plan_rebalance(today_str, allocations)
            log.info(f"Planned {len(allocations)} orders for {today_str}.")
        else:
            log.info("No significant allocations to plan.")

    # 3. Fill and NAV
    if args.fill_and_nav:
        date_str = args.date or dt.datetime.utcnow().strftime('%Y-%m-%d')
        log.info(f"Running Fill & NAV for {date_str}...")
        
        # Fill
        pt.fill_planned_orders(date_str)
        
        # NAV
        pt.compute_daily_nav(date_str)
        log.info("Done.")

    # 4. Backfill
    if args.backfill:
        if not args.start or not args.end:
            log.error("Must provide --start and --end for backfill.")
            return
            
        start = pd.to_datetime(args.start)
        end = pd.to_datetime(args.end)
        
        days = pd.date_range(start, end)
        log.info(f"Backfilling {len(days)} days from {args.start} to {args.end}...")
        
        for d in days:
            date_s = d.strftime('%Y-%m-%d')
            # Check if weekday? yfinance handles missing data gracefully usually
            # But better to skip weekends to avoid log spam if desired.
            # However `compute_daily_nav` will just see no price and copy prev NAV.
            log.info(f"Processing {date_s}...")
            pt.fill_planned_orders(date_s)
            pt.compute_daily_nav(date_s)

if __name__ == "__main__":
    main()
