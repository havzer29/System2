# AI/DC Trading System (v2.3)

Système de trading algorithmique multi-tickers basé sur l'analyse de sentiment (NewsAPI) et des modèles de classification probabilistes calibrés.

## 🚀 Routine d'utilisation

### 1. Initialisation
À faire lors de la première installation ou si vous voulez repartir de zéro (clean start).
```bash
python populate_data.py
```
*Note : Cette étape télécharge les news, construit les datasets, entraîne les modèles et génère les premiers signaux. Assurez-vous d'avoir une clé `NEWSAPI_KEY` valide dans votre `.env` ou `newsapi_fetch.py`.*

### 2. Mise à jour Quotidienne
À lancer chaque jour (avant ouverture du marché ou en clôture) pour mettre à jour les prix, les news, et les prédictions.
```bash
python daily_update.py --price_source stooq
```
*Alternative : Bouton "RETRAIN MODELS" dans le dashboard.*

### 3. Lancer le Dashboard
Pour visualiser les signaux et le leaderboard.
```bash
python unified_system.py --mode server --port 3000
```
Ouvrir [http://localhost:3000](http://localhost:3000) dans votre navigateur.

---

## 📂 Structure des Données

- **News (SQLite)** : `data/news/news.db` (Tous les articles bruts)
- **Impact Scores** : `data/impact/` (CSVs d'impact par ticker)
- **Signaux Historiques** : `data/signals/signals_history.csv` (Probabilités calibrées et poids)
- **KPI Backtest** : `data/backtest/per_ticker_kpi.csv` (Sharpe, MaxDD, Volatilité)
- **Monitoring** : `data/monitoring/history.jsonl` (Snapshots journaliers pour le drift)
- **Modèles** : `models/{ticker}/` (`model.pkl`, `calibration.pkl`, `metadata.json`)

## 🛠️ Composants Clés

- **`unified_system.py`** : Serveur Web + API + Dashboard (Frontend embarqué).
- **`news_storage.py`** : Gestion de la DB SQLite.
- **`signal_generator.py`** : Logique d'inférence (utilise les probabilités calibrées).
- **`daily_update.py`** : Orchestrateur de la mise à jour quotidienne (robuste aux échecs partiels).
- **`populate_data.py`** : Orchestrateur d'initialisation (avec stats résumées).

## ⚠️ Gestion des Erreurs
Le système est conçu pour être résilient :
- Si NewsAPI échoue, il utilise les données existantes.
- Si un ticker manque de données, il est ignoré ou affiché en "N/A" sur le dashboard, sans faire planter le système.
