import pandas as pd
import re

def parse_kpi(kpi_str):
    # Example: Sharpe (net): 0.00 | MaxDD: 0.0% | Vol: 0.0% | Turnover: 0.000
    match = re.search(r'Sharpe \(net\): ([\-\d\.]+)', kpi_str)
    if match:
        return float(match.group(1))
    return -999.0

def main():
    df = pd.read_csv('data/runs/NVDA_test_01/summary_grid.csv')
    
    # Filter out placebos
    df = df[df['placebo'] == 'none']
    
    # Extract Sharpe
    df['sharpe'] = df['kpi'].apply(parse_kpi)
    
    # Sort by Sharpe descending
    df_sorted = df.sort_values('sharpe', ascending=False)
    
    best_row = df_sorted.iloc[0]
    best_path = best_row['path']
    print(f"Writing best path to best_path.txt: {best_path[:50]}...")
    with open('best_path.txt', 'w') as f:
        f.write(best_path)

if __name__ == "__main__":
    main()
