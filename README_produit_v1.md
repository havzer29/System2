# AI/DC Radar – Prototype v1 Produit Perso

**Radar probabiliste sur un univers d'actions AI/Data Centers**, basé sur l'analyse de news et de prix historiques, avec signaux **LONG/SHORT/NEUTRAL** et indicateurs de performance (KPI).

---

## 📋 Prérequis

| Élément | Détail |
|---------|--------|
| **OS** | Windows 10/11 (scripts `.bat` fournis) |
| **Python** | 3.10 ou supérieur |
| **Internet** | Requis pour NewsAPI et téléchargement des prix |
| **NewsAPI Key** | Clé gratuite sur [newsapi.org](https://newsapi.org) |

---

## 🚀 Installation

### 1. Télécharger le projet

Dézipper le projet dans un dossier, par exemple :
```
C:\AI_DC_Radar\
```

### 2. Installer l'environnement

Ouvrir un terminal (PowerShell ou CMD) dans le dossier du projet et exécuter :
```batch
scripts\install_env.bat
```

Ce script :
- Crée un environnement virtuel `.venv-trading`
- Installe toutes les dépendances Python

### 3. Configurer la clé NewsAPI

**Option A - Fichier `.env`** (recommandé) :
Créer un fichier `.env` à la racine du projet :
```
NEWSAPI_KEY=votre_cle_api_ici
```

**Option B - Variable d'environnement** :
```powershell
$env:NEWSAPI_KEY = "votre_cle_api_ici"
```

> 💡 Une clé gratuite permet ~100 requêtes/jour et 1 mois d'historique.

---

## 📊 Utilisation

### Initialisation des données (première fois)

```batch
scripts\populate_all.bat
```

Cette commande :
- ✅ Récupère les news depuis NewsAPI
- ✅ Construit les scores d'impact
- ✅ Crée les datasets d'entraînement
- ✅ Entraîne les modèles de prédiction
- ✅ Génère les premiers signaux et KPI

**Durée** : ~5-10 minutes selon la connexion.

---

### Mise à jour quotidienne

```batch
scripts\daily_update.bat
```

Lance le pipeline de mise à jour :
- Nouvelles news
- Mise à jour des prix
- Recalcul des signaux et KPI

> 🔄 **Robustesse** : En cas d'erreur sur un ticker, les autres continuent. Un résumé final indique les succès/échecs.

---

### Lancement du Dashboard

```batch
scripts\run_dashboard.bat
```

Ouvrir dans le navigateur :
```
http://localhost:3000
```

**Sections de l'interface** :
| Section | Description |
|---------|-------------|
| **Market Watch** | Vue d'ensemble des tickers avec signaux et poids |
| **Fiche Entreprise** | Détail par ticker : prob_up, signal, confidence, KPI |
| **Data Quality** | Statut des données (news, prix) par ticker |
| **Leaderboard** | Classement des tickers par performance |

---

## 🧪 Tests (optionnel)

Lancer les tests automatiques :
```batch
call .venv-trading\Scripts\activate
python run_tests.py
```

**Résultat attendu** : 16 tests passent, couvrant :
- Stockage des news (SQLite)
- Construction des scores d'impact
- Mini-pipeline d'intégration

---

## ⚙️ Structure du Projet

```
📁 AI_DC_Radar/
├── 📁 scripts/           # Scripts batch Windows
│   ├── install_env.bat
│   ├── populate_all.bat
│   ├── daily_update.bat
│   └── run_dashboard.bat
├── 📁 data/              # Données (news, prix, signaux)
├── 📁 models/            # Modèles entraînés par ticker
├── 📁 tests/             # Tests unitaires pytest
├── populate_data.py      # Script d'initialisation
├── daily_update.py       # Script de mise à jour quotidienne
├── unified_system.py     # Serveur web + API
├── requirements.txt      # Dépendances Python
├── watchlist.yaml        # Liste des tickers suivis
└── .env                  # Clé API (à créer)
```

---

## ⚠️ Limitations & Disclaimers

> **Ce système est un prototype / outil d'analyse personnelle.**

- 📰 **Sources de données** : NewsAPI (tier gratuit) + prix gratuits (Stooq)
- 📉 **Limitations** : Historique limité à ~1 mois pour les news gratuites
- 🚫 **Non recommandation** : Ce n'est PAS une recommandation d'investissement personnalisée
- ⚡ **Performances passées ≠ performances futures**
- 🔬 **Usage** : Recherche et expérimentation uniquement

---

## 📝 Changelog

| Version | Date | Description |
|---------|------|-------------|
| v1.0 | 2024-12 | Version initiale produit perso |

---

*Développé avec ❤️ pour l'analyse AI/DC*
