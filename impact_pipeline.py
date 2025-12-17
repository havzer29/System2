#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
impact_pipeline.py
Scoring d'impact "IA/DC" d'articles pour une entreprise donnée (ex: NVIDIA).
- Lit un CSV d'ETL news (Bloc 1)
- Enrichit source/région à partir de l'URL (sans dupliquer les colonnes)
- Score d'impact (positif / neutre / négatif) via règles + (optionnel) transformers
- Écrit un CSV propre (colonnes ordonnées, en-têtes uniques)

Usage:
  python impact_pipeline.py --company "NVIDIA" --aliases "NVIDIA,Nvidia,NVIDIA Corporation" \
    --input data/silver/news_NVIDIA.csv --out data/impact/impact_NVIDIA.csv
"""

import argparse
import re
from urllib.parse import urlparse

import numpy as np
import pandas as pd

# -------------------------
# Utils robustes
# -------------------------

def safe_str(x) -> str:
    """Convertit en str, gère NaN/None, strip."""
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return ""
    s = str(x)
    return s.strip()

def to_float_or_zero(x):
    try:
        if x is None:
            return 0.0
        if isinstance(x, str):
            x = x.replace(",", ".")
        v = float(x)
        if np.isnan(v):
            return 0.0
        return v
    except Exception:
        return 0.0

# -------------------------
# Détection source + région depuis l'URL
# -------------------------

_DOMAIN_REGION_MAP = {
    # Global / tech
    "nvidia.com": ("Nvidia.com", "Global"),
    "blogs.nvidia.com": ("Nvidia Blog", "Global"),
    "theverge.com": ("The Verge", "NA"),
    "techcrunch.com": ("TechCrunch", "NA"),
    "semianalysis.com": ("SemiAnalysis", "NA"),
    "barrons.com": ("Barron's", "NA"),
    "bloomberg.com": ("Bloomberg", "Global"),
    "reuters.com": ("Reuters", "Global"),
    "ft.com": ("Financial Times", "EU"),
    "economictimes.indiatimes.com": ("The Economic Times", "APAC"),
    "biztoc.com": ("Biztoc", "Global"),
    "addevent.com": ("Addevent", "Global"),
    "wpxi.com": ("WPXI Pittsburgh", "NA"),
    "kiro7.com": ("KIRO Seattle", "NA"),
    "newser.com": ("Newser", "NA"),
    "notebookcheck.net": ("Notebookcheck.net", "EU"),
    "cna.com.tw": ("CNA", "APAC"),
    "abc.net.au": ("ABC News (AU)", "APAC"),
    "frandroid.com": ("Frandroid", "EU"),
    "datacenterdynamics.com": ("DataCenterDynamics", "Global"),
    "medium.com": ("Medium", "Global"),
    # Ajoutez/ajustez selon vos flux
}

def infer_source_and_region_row(url: str) -> tuple[str, str]:
    """Retourne (source_name, region) à partir du hostname."""
    u = safe_str(url)
    try:
        host = urlparse(u).netloc.lower()
    except Exception:
        host = ""
    # Normalisation simple: enlever 'www.'
    host = host.replace("www.", "").strip()
    # Chercher correspondance exacte
    if host in _DOMAIN_REGION_MAP:
        return _DOMAIN_REGION_MAP[host]
    # Chercher par suffixe de domaine connu
    for dom, (name, region) in _DOMAIN_REGION_MAP.items():
        if host.endswith(dom):
            return name, region
    # Fallback
    return (host or "unknown", "Global")

# -------------------------
# Modèles optionnels (transformers)
# -------------------------

def load_optional_models():
    """
    Tente de charger des modèles transformers; si indisponible, renvoie None (fallback règles).
    """
    try:
        from transformers import AutoTokenizer, AutoModelForSequenceClassification, pipeline
        # Placeholders : petits modèles génériques ; remplacez par vos checkpoints si besoin
        stance_ckpt = "cardiffnlp/twitter-roberta-base-sentiment-latest"
        finbert_ckpt = "ProsusAI/finbert"
        tok1 = AutoTokenizer.from_pretrained(stance_ckpt)
        mdl1 = AutoModelForSequenceClassification.from_pretrained(stance_ckpt)
        pl1 = pipeline("sentiment-analysis", model=mdl1, tokenizer=tok1, device=-1)

        tok2 = AutoTokenizer.from_pretrained(finbert_ckpt)
        mdl2 = AutoModelForSequenceClassification.from_pretrained(finbert_ckpt)
        pl2 = pipeline("sentiment-analysis", model=mdl2, tokenizer=tok2, device=-1)

        return {"stance": pl1, "finbert": pl2}
    except Exception:
        print("⚠️ Transformers indisponible — bascule en mode règles (fallback).")
        return None

# -------------------------
# Règles de scoring IA/DC
# -------------------------

POS_PATTERNS = re.compile(
    r"(record\s+order|partnership|wins\s+deal|beats\s+estimate|guidance\s+raise|"
    r"expands|launch(es)?|surge|growth|award|wins|adds\s+capacity|"
    r"datacenter\s+deal|GPU\s+order|accelerat(e|ion))",
    re.IGNORECASE
)
NEG_PATTERNS = re.compile(
    r"(delay|regulation|ban|sanction|export\s+control|probe|lawsuit|"
    r"recall|cut\s+guidance|miss(es)?\s+estimate|downgrade|capacity\s+issue|"
    r"shortage|security\s+breach|halt)",
    re.IGNORECASE
)

def rule_based_score(text: str) -> float:
    """
    Retourne un score dans [-1, 1] basé sur des occurrences de patterns.
    >0 = positif, <0 = négatif.
    """
    t = safe_str(text)
    if not t:
        return 0.0
    pos = 1 if POS_PATTERNS.search(t) else 0
    neg = 1 if NEG_PATTERNS.search(t) else 0
    return float(pos - neg)

def fuse_scores(rule_score: float, stance_res: dict | None, finbert_res: dict | None) -> tuple[str, float, float, str, float, str, float]:
    """
    Fusionne les signaux: règles + (optionnel) stance + finbert.
    Retourne: (impact_label, impact_score, confidence, stance_raw, stance_p, finbert_raw, finbert_p)
    """
    # Valeurs par défaut neutres
    stance_raw, stance_p = "neutral", 0.2
    fin_raw, fin_p = "neutral", 0.16

    tot = rule_score
    conf = 0.55  # base

    if stance_res:
        try:
            lab = stance_res[0]["label"].lower()
            sc = float(stance_res[0]["score"])
            stance_raw = lab
            stance_p = sc
            if "pos" in lab:
                tot += +0.5 * sc
            elif "neg" in lab:
                tot += -0.5 * sc
            conf = max(conf, 0.55 + 0.4 * sc)
        except Exception:
            pass

    if finbert_res:
        try:
            lab = finbert_res[0]["label"].lower()
            sc = float(finbert_res[0]["score"])
            fin_raw = lab
            fin_p = sc
            if "positive" in lab:
                tot += +0.6 * sc
            elif "negative" in lab:
                tot += -0.6 * sc
            conf = max(conf, 0.55 + 0.45 * sc)
        except Exception:
            pass

    # Bornage dans [-1, 1]
    tot = max(-1.0, min(1.0, tot))

    if tot > 0.05:
        label = "positif"
    elif tot < -0.05:
        label = "négatif"
    else:
        label = "neutre"

    return (label, float(tot), float(conf), stance_raw, float(stance_p), fin_raw, float(fin_p))

# -------------------------
# Classification principale
# -------------------------

def classify_impact_for_company(df_in: pd.DataFrame, company: str, aliases_csv: str | None,
                                models: dict | None) -> pd.DataFrame:
    """
    df_in attend au minimum: ['id','title','description','url','published']
    Retourne un df avec colonnes ordonnées et en-têtes sans doublons.
    """

    # 1) Normaliser / dédupliquer les colonnes en entrée
    df_in = df_in.copy()
    df_in.columns = [str(c).strip() for c in df_in.columns]
    df_in = df_in.loc[:, ~df_in.columns.duplicated(keep="first")]

    # Colonnes minimales
    for c in ["id", "title", "description", "url", "published"]:
        if c not in df_in.columns:
            df_in[c] = ""

    # Dates
    df_in["published"] = pd.to_datetime(df_in["published"], errors="coerce", utc=True)

    # 2) Écraser proprement source_name / region, puis reconstituer
    for c in ("source_name", "region"):
        if c in df_in.columns:
            df_in = df_in.drop(columns=[c])

    df_in[["source_name", "region"]] = df_in["url"].apply(
        lambda u: pd.Series(infer_source_and_region_row(str(u)))
    )

    # 3) Aliases/compétiteurs (non utilisé directement ici, mais conservé pour extensions)
    aliases = [a.strip() for a in (aliases_csv or "").split(",") if a.strip()]
    comp_re = re.compile("|".join(map(re.escape, aliases)), re.IGNORECASE) if aliases else None

    # 4) Boucle de scoring
    out_rows = []
    for _, row in df_in.iterrows():
        rid = safe_str(row.get("id"))
        title = safe_str(row.get("title"))
        desc = safe_str(row.get("description"))
        url = safe_str(row.get("url"))
        pub = row.get("published")

        text = f"{title}. {desc}".strip(". ")

        # Règles
        r_score = rule_based_score(text)

        # Transformers (optionnel)
        stance_res = None
        finbert_res = None
        if models is not None and text:
            try:
                stance_res = models["stance"](text[:512])
            except Exception:
                stance_res = None
            try:
                finbert_res = models["finbert"](text[:512])
            except Exception:
                finbert_res = None

        label, impact_score, conf, stance_raw, stance_p, fin_raw, fin_p = fuse_scores(
            r_score, stance_res, finbert_res
        )

        out_rows.append({
            "id": rid,
            "company": company,
            "title": title,
            "url": url,
            "published": pub,
            "impact_label": label,
            "impact_score": impact_score,
            "confidence": conf,
            "stance_raw": stance_raw,
            "stance_p": stance_p,
            "finbert_raw": fin_raw,
            "finbert_p": fin_p,
            "event": "",          # réservé (extraction d'événements)
            "rationale": "",      # réservé (explications)
            "model_version": "impact_b2_v1.2",
            "source_name": safe_str(row.get("source_name")),
            "region": safe_str(row.get("region")),
        })

    df = pd.DataFrame(out_rows)

    # 5) En-têtes uniques + colonnes ordonnées
    df.columns = [str(c).strip() for c in df.columns]
    df = df.loc[:, ~df.columns.duplicated(keep="first")]

    ordered_cols = [
        "id", "company", "title", "url", "published",
        "impact_label", "impact_score", "confidence",
        "stance_raw", "stance_p", "finbert_raw", "finbert_p",
        "event", "rationale", "model_version",
        "source_name", "region",
    ]
    cols_finales = [c for c in ordered_cols if c in df.columns]
    df = df[cols_finales].copy()

    # Types finaux
    df["impact_score"] = df["impact_score"].apply(to_float_or_zero)
    df["confidence"] = df["confidence"].apply(to_float_or_zero)
    df["stance_p"] = df["stance_p"].apply(to_float_or_zero)
    df["finbert_p"] = df["finbert_p"].apply(to_float_or_zero)

    return df

# -------------------------
# CLI
# -------------------------

def parse_args():
    ap = argparse.ArgumentParser(description="Bloc 2 — Scoring d'impact IA/DC")
    ap.add_argument("--company", required=True, help="Nom de l'entreprise cible (ex: NVIDIA)")
    ap.add_argument("--aliases", default="", help="Alias séparés par des virgules")
    ap.add_argument("--input", required=True, help="Chemin du CSV news (Bloc 1)")
    ap.add_argument("--out", required=True, help="Chemin du CSV de sortie (impact)")
    ap.add_argument("--no_transformers", action="store_true", help="Forcer le mode règles (pas de transformers)")
    return ap.parse_args()

def main():
    args = parse_args()

    # Lecture CSV d'entrée
    df_in = pd.read_csv(
        args.input,
        parse_dates=["published"],
        dayfirst=False,
        encoding="utf-8",
        keep_default_na=True,
        na_values=["", "NA", "NaN", None],
    )

    # Chargement éventuel des modèles
    models = None if args.no_transformers else load_optional_models()

    # Scoring
    df = classify_impact_for_company(df_in, args.company, args.aliases, models)

    # Écriture CSV propre (en-têtes uniques)
    df.columns = [str(c).strip() for c in df.columns]
    df = df.loc[:, ~df.columns.duplicated(keep="first")]
    df.to_csv(args.out, index=False, encoding="utf-8")

    # Stats console
    nonzero = int((df["impact_score"] != 0).sum())
    distr = df["impact_label"].value_counts().to_dict()
    print(f"✓ Écrit: {args.out}")
    print(f"ℹ️ Lignes avec impact≠0: {nonzero} | Répartition labels: {distr}")

if __name__ == "__main__":
    main()
