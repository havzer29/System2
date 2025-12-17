import sys, csv, math
import matplotlib.pyplot as plt

path = sys.argv[1] if len(sys.argv) > 1 else r"data\backtest\equity_NVDA_QQQ.csv"

y = []
with open(path, newline="", encoding="utf-8") as f:
    r = csv.reader(f)
    header = next(r, None)  # ['equity'] attendu
    for row in r:
        if not row: 
            continue
        try:
            y.append(float(row[0]))
        except Exception:
            # essaie virgule décimale
            try:
                y.append(float(row[0].replace(",", ".")))
            except Exception:
                pass

if not y:
    print("Aucune donnée lisible dans", path)
    raise SystemExit(1)

plt.figure(figsize=(10,4))
plt.plot(y)
plt.title("Évolution du portefeuille (base=1)")
plt.xlabel("Jours (index)")
plt.ylabel("Equity")
plt.tight_layout()
plt.savefig("data/backtest/equity_plot.png", dpi=200)
print("→ Sauvegardé: data/backtest/equity_plot.png")
