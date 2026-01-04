import os
import yaml
from typing import List

# Constants
CONFIG_DIR = "config"
CONFIG_FILE = "watchlist.yaml"
ROOT_FILE = "watchlist.yaml"

def get_watchlist_path() -> str:
    """
    Retourne le chemin du fichier watchlist à utiliser.
    Priorité: config/watchlist.yaml, sinon fallback watchlist.yaml
    """
    config_path = os.path.join(CONFIG_DIR, CONFIG_FILE)
    # On retourne config si existe, sinon root
    if os.path.exists(config_path):
        return config_path
    if os.path.exists(ROOT_FILE):
        return ROOT_FILE
    return config_path # Default to config even if missing (will be created)

def get_watchlist() -> List[str]:
    """
    Lit la watchlist, normalise, valide, et écrit une copie canonique si nécessaire.
    Retourne la liste des tickers.
    """
    path = get_watchlist_path()
    
    content = _read_yaml(path)
    tickers = content.get("tickers", [])
    
    # Si la config est vide (ou liste vide), tentative de fallback sur root
    if (not tickers) and path.endswith(os.path.join(CONFIG_DIR, CONFIG_FILE)):
        if os.path.exists(ROOT_FILE):
             print(f"WARN: {path} est vide ou sans tickers. Fallback sur {ROOT_FILE}")
             path = ROOT_FILE
             content = _read_yaml(path)
             tickers = content.get("tickers", [])
    
    # Validation finale
    if not tickers:
        # Si toujours vide, erreur ou auto-écriture si on n'a rien trouvé
        # Mais le user dit "échouer proprement"
        raise ValueError("Watchlist vide ou introuvable. Veuillez remplir watchlist.yaml.")

    # Normalisation
    unique_tickers = []
    seen = set()
    for t in tickers:
        if not isinstance(t, str):
            continue
        tn = t.strip().upper()
        if not tn:
            continue
        # Validation basic
        # On accepte lettres, chiffres, point, tiret
        if not all(c.isalnum() or c in '.-' for c in tn):
             print(f"WARN: Ticker ignoré (caractères invalides) : {tn}")
             continue
             
        if tn not in seen:
            seen.add(tn)
            unique_tickers.append(tn)
            
    # Écriture copie canonique
    _write_canonical(unique_tickers, content)
    
    print(f"WATCHLIST loaded: {len(unique_tickers)} tickers -> {unique_tickers}")
    return unique_tickers

def _read_yaml(path: str) -> dict:
    if not os.path.exists(path):
        return {}
    with open(path, 'r', encoding='utf-8') as f:
        try:
            return yaml.safe_load(f) or {}
        except yaml.YAMLError as e:
            print(f"ERROR reading YAML {path}: {e}")
            return {}

def _write_canonical(tickers: List[str], original_content: dict):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    target_path = os.path.join(CONFIG_DIR, CONFIG_FILE)
    
    # On préserve les autres clés si on vient de lire un fichier (root ou config)
    # Si on a lu de root, on copie tout dans config
    data = original_content.copy()
    data['tickers'] = tickers
    
    try:
        with open(target_path, 'w', encoding='utf-8') as f:
            yaml.dump(data, f, sort_keys=False)
    except Exception as e:
        print(f"ERROR writing canonical watchlist to {target_path}: {e}")
