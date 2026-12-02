import base64
import hashlib
import json
import os
import re
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import altair as alt
import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components

try:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    REPORTLAB_AVAILABLE = True
except ImportError:
    REPORTLAB_AVAILABLE = False

# =====================================================================
# CONFIGURAZIONE INIZIALE & GITHUB SYNC
# =====================================================================
st.set_page_config(
    page_title="ScoutAI · USO Nuvolento 2011",
    page_icon="⚽",
    layout="wide",
    initial_sidebar_state="expanded",
)

DB_FILE = "scoutai_database.json"
FOTO_DIR = "foto_giocatori"

GITHUB_DEFAULT_OWNER = "mirkocare81"
GITHUB_DEFAULT_REPO = "soccer_scout"
GITHUB_DEFAULT_BRANCH = "main"
GITHUB_DEFAULT_PATH = "scoutai_database.json"

TUTTE_LE_SCHEDE_APP = [
    "🏠 Home",
    "⚙️ Setup Partite & Formazioni",
    "🗺️ Lavagna Tattica",
    "⚡ Inserimento Parametri & Voti",
    "🎥 Video Analisi",
    "🎬 Altri Video",
    "📈 Riepilogo Squadra",
    "⚖️ Confronto Giocatori",
    "📊 Grafici & Analisi Visiva",
    "🏅 MVP",
    "🟨 Fair Play",
    "🎯 Aree di miglioramento",
    "👤 Gestione Rosa",
    "🎨 Editor Grafica",
    "🛡️ Pannello Admin",
]

SEZIONI_RAGAZZI_DEFAULT = [
    "🏠 Home",
    "🗺️ Lavagna Tattica",
    "🎥 Video Analisi",
    "🎬 Altri Video",
    "📈 Riepilogo Squadra",
    "⚖️ Confronto Giocatori",
    "📊 Grafici & Analisi Visiva",
    "🏅 MVP",
    "🟨 Fair Play",
    "🎯 Aree di miglioramento",
    "👤 Gestione Rosa",
]

PRESET_TEMI = {
    "Emerald Dark (Default)": {
        "bg_main": "#0e1117",
        "bg_card": "#161b22",
        "bg_sidebar": "#11161d",
        "accent": "#00c853",
        "text_color": "#f1f5f9",
        "border_color": "#263040",
        "border_radius": 14,
        "font_size": 15,
        "shadow_intensity": 28,
        "glow_intensity": 28,
        "glow_width": 14,
        "custom_css": "",
    },
    "Aquila Red & Slate": {
        "bg_main": "#0f1116",
        "bg_card": "#181c24",
        "bg_sidebar": "#12151b",
        "accent": "#ef4444",
        "text_color": "#f8fafc",
        "border_color": "#2b3240",
        "border_radius": 14,
        "font_size": 15,
        "shadow_intensity": 30,
        "glow_intensity": 30,
        "glow_width": 15,
        "custom_css": "",
    },
    "Blue Tactical Pro": {
        "bg_main": "#0b1220",
        "bg_card": "#111c33",
        "bg_sidebar": "#0d1629",
        "accent": "#38bdf8",
        "text_color": "#f1f5f9",
        "border_color": "#1e2f4d",
        "border_radius": 14,
        "font_size": 15,
        "shadow_intensity": 25,
        "glow_intensity": 26,
        "glow_width": 14,
        "custom_css": "",
    },
    "Clean Light": {
        "bg_main": "#f4f6f9",
        "bg_card": "#ffffff",
        "bg_sidebar": "#eef2f6",
        "accent": "#059669",
        "text_color": "#0f172a",
        "border_color": "#cbd5e1",
        "border_radius": 14,
        "font_size": 15,
        "shadow_intensity": 15,
        "glow_intensity": 18,
        "glow_width": 10,
        "custom_css": "",
    },
}

OPZIONI_IMPATTO_PARTITA = [
    "Decisivo / Dominante",
    "Molto positivo",
    "Positivo / Ordinato",
    "Sottotono / Opaco",
    "In difficoltà",
]
SCALA_IMPATTO_PARTITA = {
    "Decisivo / Dominante": 8.00,
    "Molto positivo": 7.00,
    "Positivo / Ordinato": 6.25,
    "Sottotono / Opaco": 5.50,
    "In difficoltà": 4.75,
}

OPZIONI_GESTIONE_PALLA = [
    "Pulito & Lucido",
    "Affidabile",
    "Nella norma",
    "Impreciso",
    "Sotto pressione",
]
SCALA_GESTIONE_PALLA = {
    "Pulito & Lucido": 0.50,
    "Affidabile": 0.25,
    "Nella norma": 0.00,
    "Impreciso": -0.35,
    "Sotto pressione": -0.60,
}

OPZIONI_SICUREZZA_PORTIERE = [
    "Saracinesca / Sicurissimo",
    "Affidabile & Reattivo",
    "Ordinato",
    "Qualche esitazione",
    "Insicuro",
]
SCALA_SICUREZZA_PORTIERE = {
    "Saracinesca / Sicurissimo": 7.50,
    "Affidabile & Reattivo": 6.75,
    "Ordinato": 6.00,
    "Qualche esitazione": 5.25,
    "Insicuro": 4.50,
}

TUTTI_RUOLI_MOVIMENTO = ["DC", "TS", "TD", "CC", "EST", "ATT"]
STILI_TATTICI_OPZIONI = [
    "Pressing Alto & Ritmo",
    "Costruzione dal Basso",
    "Transizioni Dirette",
    "Blocco Medio & Ripartenza",
]


def _hash_pin(pin: str) -> str:
    return hashlib.sha256(pin.strip().encode("utf-8")).hexdigest()


def fmt_dec2(val: Optional[float]) -> str:
    if val is None:
        return "N.D."
    return f"{float(val):.2f}"


def hex_to_rgba(hex_color: str, alpha: float) -> str:
    c = (hex_color or "#00c853").lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    try:
        r = int(c[0:2], 16)
        g = int(c[2:4], 16)
        b = int(c[4:6], 16)
    except ValueError:
        r, g, b = 0, 200, 83
    a = max(0.0, min(1.0, float(alpha)))
    return f"rgba({r}, {g}, {b}, {a:.3f})"


def parse_data_partita(data_str: str) -> datetime:
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime((data_str or "").strip(), fmt)
        except ValueError:
            continue
    return datetime(2026, 1, 1)


def estrai_youtube_id(url: str) -> Optional[str]:
    if not url:
        return None
    u = url.strip()
    patterns = [
        r"(?:v=|/v/|/embed/|/shorts/|/live/)([A-Za-z0-9_-]{11})",
        r"youtu\.be/([A-Za-z0-9_-]{11})",
    ]
    for pat in patterns:
        m = re.search(pat, u)
        if m:
            return m.group(1)
    return None


def ruolo_default_da_rosa(ruolo_rosa: str) -> str:
    r = (ruolo_rosa or "").upper()
    if "POR" in r or "PORTIERE" in r:
        return "POR"
    if "DC" in r or "DIFENSORE" in r:
        return "DC"
    if "TS" in r:
        return "TS"
    if "TD" in r:
        return "TD"
    if "TERZINO" in r:
        return "TD"
    if "EST" in r or "ESTERNO" in r:
        return "EST"
    if "ATT" in r or "ATTACCANTE" in r:
        return "ATT"
    return "CC"


def get_etichetta_area(ruolo_campo: str) -> str:
    r = (ruolo_campo or "").upper()
    if r == "POR":
        return "Porta"
    if r in ("DC", "TS", "TD"):
        return "Difesa"
    if r in ("CC", "EST"):
        return "Centrocampo"
    return "Attacco"


def estrai_fairplay_compat(d: Dict[str, Any]) -> Dict[str, bool]:
    if not isinstance(d, dict):
        return {"ammonito": False, "espulso": False}
    amm = bool(d.get("ammonito", False))
    esp = bool(d.get("espulso", False))
    cart = str(d.get("cartellino", "") or "").lower()
    if "rosso" in cart or "esp" in cart:
        esp = True
    elif "giallo" in cart or "amm" in cart:
        amm = True
    return {"ammonito": amm, "espulso": esp}


def estrai_dati_portiere_compat(d: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(d, dict):
        return {
            "sicurezza_portiere": "Ordinato",
            "parate_decisive": 0,
            "gol_subiti": 0,
            "errori_gravi": 0,
        }
    sic = d.get("sicurezza_portiere")
    if sic not in OPZIONI_SICUREZZA_PORTIERE:
        sic = "Ordinato"
    par_dec = d.get("parate_decisive", d.get("parate", 0))
    gol_sub = d.get("gol_subiti", 0)
    err_g = d.get("errori_gravi", 0)
    return {
        "sicurezza_portiere": sic,
        "parate_decisive": int(par_dec or 0),
        "gol_subiti": int(gol_sub or 0),
        "errori_gravi": int(err_g or 0),
    }


def estrai_dati_movimento_compat(d: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(d, dict):
        return {
            "impatto_partita": "Positivo / Ordinato",
            "gestione_palla": "Nella norma",
            "gol_fatti": 0,
            "assist": 0,
            "errori_gravi": 0,
        }
    imp = d.get("impatto_partita")
    if imp not in OPZIONI_IMPATTO_PARTITA:
        imp = "Positivo / Ordinato"
    ges = d.get("gestione_palla")
    if ges not in OPZIONI_GESTIONE_PALLA:
        ges = "Nella norma"
    return {
        "impatto_partita": imp,
        "gestione_palla": ges,
        "gol_fatti": int(d.get("gol_fatti", 0) or 0),
        "assist": int(d.get("assist", 0) or 0),
        "errori_gravi": int(d.get("errori_gravi", 0) or 0),
    }


def _peso_area_ruolo(ruolo_campo: str) -> Tuple[float, float]:
    """Restituisce (peso_gol, peso_assist) bilanciato in base al ruolo."""
    area = get_etichetta_area(ruolo_campo)
    if area == "Attacco":
        return 0.70, 0.45
    if area == "Centrocampo":
        return 0.80, 0.55
    return 0.90, 0.50


def calcola_bonus_malus_2dec(d: Dict[str, Any], is_portiere: bool = False) -> Dict[str, float]:
    """Bilanciamento trasparente a 2 decimali tra gestione palla, gol, assist, errori e disciplina."""
    if not isinstance(d, dict):
        return {"gestione": 0.00, "contributo": 0.00, "malus": 0.00, "totale": 0.00}

    fp = estrai_fairplay_compat(d)
    malus_fp = (-0.25 if fp["ammonito"] else 0.00) + (-1.00 if fp["espulso"] else 0.00)

    if is_portiere:
        dp = estrai_dati_portiere_compat(d)
        gestione = round(min(1.00, dp["parate_decisive"] * 0.25), 2)
        contributo = 0.00
        malus = round(-(dp["gol_subiti"] * 0.25) - (dp["errori_gravi"] * 0.50) + malus_fp, 2)
    else:
        dm = estrai_dati_movimento_compat(d)
        ruolo_c = d.get("ruolo_campo", "CC")
        p_gol, p_ass = _peso_area_ruolo(ruolo_c)
        gestione = round(SCALA_GESTIONE_PALLA.get(dm["gestione_palla"], 0.00), 2)
        contributo = round(min(2.20, dm["gol_fatti"] * p_gol + dm["assist"] * p_ass), 2)
        malus = round(-(dm["errori_gravi"] * 0.45) + malus_fp, 2)

    totale = round(max(-3.00, min(3.00, gestione + contributo + malus)), 2)
    return {
        "gestione": gestione,
        "contributo": contributo,
        "malus": malus,
        "totale": totale,
    }


def calcola_voto(d: Dict[str, Any], is_portiere: bool = False) -> Optional[float]:
    if not isinstance(d, dict):
        return None
    minuti = int(d.get("minuti", 0) or 0)
    if minuti <= 0:
        return None

    bm = calcola_bonus_malus_2dec(d, is_portiere=is_portiere)["totale"]
    if is_portiere:
        dp = estrai_dati_portiere_compat(d)
        base = SCALA_SICUREZZA_PORTIERE.get(dp["sicurezza_portiere"], 6.00)
    else:
        dm = estrai_dati_movimento_compat(d)
        base = SCALA_IMPATTO_PARTITA.get(dm["impatto_partita"], 6.25)

    fattore_min = 1.00 if minuti >= 25 else (0.85 if minuti >= 10 else 0.70)
    voto_grezzo = base + (bm * fattore_min)
    return round(max(3.50, min(10.00, voto_grezzo)), 2)


def calcola_media_giudizio(valori: List[str], opzioni: List[str], scala: Dict[str, float]) -> str:
    if not valori:
        return "N.D."
    num_vals = [scala.get(v) for v in valori if v in scala]
    if not num_vals:
        return valori[-1]
    media_num = sum(num_vals) / len(num_vals)
    migliore = min(opzioni, key=lambda op: abs(scala.get(op, 6.0) - media_num))
    return f"{migliore} ({media_num:.2f})"


def calcola_trend_giocatore(storico_voti: List[float]) -> str:
    if len(storico_voti) < 2:
        return "➖ Stabile (pochi dati)"
    diff = round(storico_voti[-1] - storico_voti[-2], 2)
    if diff >= 0.35:
        return f"📈 In crescita ({diff:+.2f})"
    if diff <= -0.35:
        return f"📉 In calo ({diff:+.2f})"
    return f"➖ Stabile ({diff:+.2f})"


def calcola_top3_mvp_partita(
    p_val: Dict[str, Any],
    db_partite: Dict[str, Any],
    db_giocatori: Dict[str, Any],
) -> List[Dict[str, Any]]:
    candidati = []
    for n, nome in p_val.get("formazione", {}).items():
        if not nome:
            continue
        is_portiere = str(n) in ["1", "12"]
        d_p = p_val.get("dati_prestazione", {}).get(nome, {})
        min_p = int(d_p.get("minuti", 0) or 0)
        if not d_p or min_p <= 0:
            continue
        voto = calcola_voto(d_p, is_portiere)
        if voto is None:
            continue

        bm_tot = calcola_bonus_malus_2dec(d_p, is_portiere=is_portiere)["totale"]
        if is_portiere:
            dp = estrai_dati_portiere_compat(d_p)
            contributo = round(dp["parate_decisive"] * 0.5 - dp["gol_subiti"] * 0.25 - dp["errori_gravi"] * 0.5, 2)
            ruolo_lbl = "POR"
        else:
            dm = estrai_dati_movimento_compat(d_p)
            contributo = round(dm["gol_fatti"] * 1.0 + dm["assist"] * 0.65 - dm["errori_gravi"] * 0.5, 2)
            ruolo_lbl = d_p.get("ruolo_campo") or ruolo_default_da_rosa(db_giocatori.get(nome, {}).get("ruolo", ""))

        candidati.append({
            "nome": nome,
            "maglia": str(n),
            "ruolo": ruolo_lbl,
            "min_partita": min_p,
            "voto": voto,
            "bm_totale": bm_tot,
            "punteggio_contributo": contributo,
        })

    candidati.sort(
        key=lambda x: (-x["voto"], -x["punteggio_contributo"], -x["bm_totale"], -x["min_partita"], x["nome"])
    )
    podio = []
    for idx, item in enumerate(candidati[:3], start=1):
        copy_item = dict(item)
        copy_item["posizione"] = idx
        podio.append(copy_item)
    return podio


def calcola_mvp_stagione(
    db_partite: Dict[str, Any],
    db_giocatori: Dict[str, Any],
) -> List[Dict[str, Any]]:
    aggregato: Dict[str, Dict[str, Any]] = {}
    for p_val in db_partite.values():
        for n, nome in p_val.get("formazione", {}).items():
            if not nome:
                continue
            is_portiere = str(n) in ["1", "12"]
            d_p = p_val.get("dati_prestazione", {}).get(nome, {})
            min_p = int(d_p.get("minuti", 0) or 0)
            if not d_p or min_p <= 0:
                continue
            voto = calcola_voto(d_p, is_portiere)
            if voto is None:
                continue

            bm_tot = calcola_bonus_malus_2dec(d_p, is_portiere=is_portiere)["totale"]
            if is_portiere:
                dm = estrai_dati_movimento_compat(d_p)
                dp = estrai_dati_portiere_compat(d_p)
                contrib = round(dp["parate_decisive"] * 0.4 - dp["gol_subiti"] * 0.25 - dp["errori_gravi"] * 0.5, 2)
                ruolo_lbl = "POR"
            else:
                dm = estrai_dati_movimento_compat(d_p)
                contrib = round(dm["gol_fatti"] * 1.0 + dm["assist"] * 0.65 - dm["errori_gravi"] * 0.5, 2)
                ruolo_lbl = d_p.get("ruolo_campo") or ruolo_default_da_rosa(db_giocatori.get(nome, {}).get("ruolo", ""))

            if nome not in aggregato:
                aggregato[nome] = {
                    "nome": nome,
                    "ruolo": ruolo_lbl,
                    "voti": [],
                    "bm_totale": 0.00,
                    "punteggio_contributo": 0.00,
                    "min_stagione": 0,
                }
            aggregato[nome]["voti"].append(voto)
            aggregato[nome]["bm_totale"] = round(aggregato[nome]["bm_totale"] + bm_tot, 2)
            aggregato[nome]["punteggio_contributo"] = round(aggregato[nome]["punteggio_contributo"] + contrib, 2)
            aggregato[nome]["min_stagione"] += min_p

    if not aggregato:
        return []

    classifica = []
    for rec in aggregato.values():
        media_v = round(sum(rec["voti"]) / len(rec["voti"]), 2)
        classifica.append({
            "nome": rec["nome"],
            "ruolo": rec["ruolo"],
            "media_voto": media_v,
            "bm_totale": rec["bm_totale"],
            "punteggio_contributo": rec["punteggio_contributo"],
            "min_stagione": rec["min_stagione"],
        })

    classifica.sort(
        key=lambda x: (-x["media_voto"], -x["punteggio_contributo"], -x["bm_totale"], -x["min_stagione"], x["nome"])
    )
    best = classifica[0]
    return [
        c for c in classifica
        if c["media_voto"] == best["media_voto"] and c["punteggio_contributo"] == best["punteggio_contributo"]
    ]


def calcola_statistiche_stagionali_giocatore(
    nome_giocatore: str,
    db_partite: Dict[str, Any],
    db_giocatori: Dict[str, Any],
) -> Dict[str, Any]:
    partite_ordinate = sorted(
        db_partite.items(),
        key=lambda item: parse_data_partita(item[1].get("data", "01/01/2026")),
    )

    ruolo_rosa = db_giocatori.get(nome_giocatore, {}).get("ruolo", "Centrocampista (CC)")
    voti: List[float] = []
    tot_bm = 0.00
    minuti_tot = 0
    presenze = 0
    titolari = 0
    subentri = 0
    gol = 0
    assist = 0
    errori = 0
    parate = 0
    gol_subiti = 0
    ammonizioni = 0
    espulsioni = 0
    impatti: List[str] = []
    gestioni: List[str] = []
    sicurezze: List[str] = []
    ruoli_campo: List[str] = []
    serie_match: List[Dict[str, Any]] = []
    is_portiere_flag = ruolo_default_da_rosa(ruolo_rosa) == "POR"

    for idx_ord, (p_nome, p_val) in enumerate(partite_ordinate, start=1):
        for n, nome in p_val.get("formazione", {}).items():
            if nome != nome_giocatore:
                continue
            d_p = p_val.get("dati_prestazione", {}).get(nome_giocatore, {})
            if not d_p:
                continue
            min_m = int(d_p.get("minuti", 0) or 0)
            num_m = int(n) if str(n).isdigit() else 0
            is_por = str(n) in ["1", "12"] or "sicurezza_portiere" in d_p or "parate_decisive" in d_p
            if is_por:
                is_portiere_flag = True

            fp = estrai_fairplay_compat(d_p)
            if fp["ammonito"]:
                ammonizioni += 1
            if fp["espulso"]:
                espulsioni += 1

            if min_m > 0:
                presenze += 1
                minuti_tot += min_m
                if 1 <= num_m <= 11:
                    titolari += 1
                elif 12 <= num_m <= 20:
                    subentri += 1

                v_m = calcola_voto(d_p, is_por)
                bm_m = calcola_bonus_malus_2dec(d_p, is_por)["totale"]
                tot_bm = round(tot_bm + bm_m, 2)
                if v_m is not None:
                    voti.append(v_m)
                    serie_match.append({
                        "Ordine": idx_ord,
                        "Partita": p_nome,
                        "Minuti": min_m,
                        "Voto": v_m,
                    })

            if is_por:
                dp = estrai_dati_portiere_compat(d_p)
                if min_m > 0:
                    sicurezze.append(dp["sicurezza_portiere"])
                parate += dp["parate_decisive"]
                gol_subiti += dp["gol_subiti"]
                errori += dp["errori_gravi"]
                ruoli_campo.append("POR")
            else:
                dm = estrai_dati_movimento_compat(d_p)
                if min_m > 0:
                    impatti.append(dm["impatto_partita"])
                    gestioni.append(dm["gestione_palla"])
                gol += dm["gol_fatti"]
                assist += dm["assist"]
                errori += dm["errori_gravi"]
                rc = d_p.get("ruolo_campo") or ruolo_default_da_rosa(ruolo_rosa)
                ruoli_campo.append(rc)

    ruolo_prevalente = max(set(ruoli_campo), key=ruoli_campo.count) if ruoli_campo else ruolo_default_da_rosa(ruolo_rosa)
    media_voto = round(sum(voti) / len(voti), 2) if voti else None
    best_voto = max(voti) if voti else None

    return {
        "nome": nome_giocatore,
        "ruolo_rosa": ruolo_rosa,
        "ruolo_prevalente": ruolo_prevalente,
        "is_portiere": is_portiere_flag,
        "presenze": presenze,
        "titolari": titolari,
        "subentri": subentri,
        "minuti": minuti_tot,
        "media_voto": media_voto,
        "best_voto": best_voto,
        "totale_bm": tot_bm,
        "trend": calcola_trend_giocatore(voti),
        "impatto_medio": calcola_media_giudizio(impatti, OPZIONI_IMPATTO_PARTITA, SCALA_IMPATTO_PARTITA),
        "gestione_media": calcola_media_giudizio(gestioni, OPZIONI_GESTIONE_PALLA, SCALA_GESTIONE_PALLA),
        "sicurezza_media": calcola_media_giudizio(sicurezze, OPZIONI_SICUREZZA_PORTIERE, SCALA_SICUREZZA_PORTIERE),
        "gol": gol,
        "assist": assist,
        "errori": errori,
        "parate": parate,
        "gol_subiti": gol_subiti,
        "ammonizioni": ammonizioni,
        "espulsioni": espulsioni,
        "serie_match": serie_match,
    }


def analizza_aree_miglioramento_squadra(
    db_partite: Dict[str, Any],
    db_giocatori: Dict[str, Any],
    partita_filtrata: Optional[str] = None,
) -> Dict[str, Any]:
    """Bilanciamento oggettivo tra reparto, qualità di gestione palla, finalizzazione, errori e disciplina."""
    voti_globali: List[float] = []
    voti_reparto: Dict[str, List[float]] = {"Difesa": [], "Centrocampo": [], "Attacco": [], "Porta": []}
    tot_gol = 0
    tot_ass = 0
    tot_err = 0
    tot_amm = 0
    tot_esp = 0
    gestioni_neg = 0
    gestioni_tot = 0
    partite_analizzate = 0

    items = (
        [(partita_filtrata, db_partite[partita_filtrata])]
        if (partita_filtrata and partita_filtrata in db_partite)
        else list(db_partite.items())
    )

    for _, p_val in items:
        partite_analizzate += 1
        for n, nome in p_val.get("formazione", {}).items():
            if not nome:
                continue
            d_p = p_val.get("dati_prestazione", {}).get(nome, {})
            if not d_p:
                continue
            min_m = int(d_p.get("minuti", 0) or 0)
            is_por = str(n) in ["1", "12"] or "sicurezza_portiere" in d_p or "parate_decisive" in d_p

            fp = estrai_fairplay_compat(d_p)
            if fp["ammonito"]:
                tot_amm += 1
            if fp["espulso"]:
                tot_esp += 1

            if is_por:
                dp = estrai_dati_portiere_compat(d_p)
                tot_err += dp["errori_gravi"]
                if min_m > 0:
                    v = calcola_voto(d_p, True)
                    if v is not None:
                        voti_globali.append(v)
                        voti_reparto["Porta"].append(v)
            else:
                dm = estrai_dati_movimento_compat(d_p)
                tot_gol += dm["gol_fatti"]
                tot_ass += dm["assist"]
                tot_err += dm["errori_gravi"]
                if min_m > 0:
                    gestioni_tot += 1
                    if dm["gestione_palla"] in ("Impreciso", "Sotto pressione"):
                        gestioni_neg += 1
                    v = calcola_voto(d_p, False)
                    if v is not None:
                        voti_globali.append(v)
                        rc = d_p.get("ruolo_campo") or ruolo_default_da_rosa(db_giocatori.get(nome, {}).get("ruolo", ""))
                        voti_reparto[get_etichetta_area(rc)].append(v)

    media_globale = round(sum(voti_globali) / len(voti_globali), 2) if voti_globali else None

    def _avg_or_none(arr: List[float]) -> Optional[float]:
        return round(sum(arr) / len(arr), 2) if arr else None

    m_dif = _avg_or_none(voti_reparto["Difesa"])
    m_cen = _avg_or_none(voti_reparto["Centrocampo"])
    m_att = _avg_or_none(voti_reparto["Attacco"])

    aree: List[Dict[str, Any]] = []

    # 1. Fase difensiva & gestione palla
    perc_ges_neg = (gestioni_neg / gestioni_tot) if gestioni_tot > 0 else 0.0
    score_dif = min(100.0, max(15.0, (6.50 - (m_dif or 6.20)) * 26.0 + tot_err * 9.0 + perc_ges_neg * 30.0))
    stato_dif = "Critico" if score_dif >= 62 else ("Da affinare" if score_dif >= 38 else "Solido")
    aree.append({
        "area": "Fase Difensiva, Palle Perse & Errori",
        "priorita_score": score_dif,
        "stato": stato_dif,
        "indicatore": f"Difesa {fmt_dec2(m_dif)}/10 · {tot_err} errori · {gestioni_neg}/{max(1, gestioni_tot)} gestioni difficili",
        "suggerimento": "Lavorare su uscite pulite dal basso, coperture preventive sulle palle perse e distanze tra reparti.",
    })

    # 2. Costruzione & qualità in mezzo al campo
    score_cen = min(100.0, max(15.0, (6.50 - (m_cen or 6.20)) * 28.0 + perc_ges_neg * 35.0))
    stato_cen = "Critico" if score_cen >= 62 else ("Da affinare" if score_cen >= 38 else "Solido")
    aree.append({
        "area": "Costruzione, Catene & Gestione Palla",
        "priorita_score": score_cen,
        "stato": stato_cen,
        "indicatore": f"Centrocampo {fmt_dec2(m_cen)}/10 · {tot_ass} assist",
        "suggerimento": "Esercitazioni a tempi e rondo orientati per alzare la pulizia del primo controllo e la continuità tra linee.",
    })

    # 3. Finalizzazione & pericolosità offensiva
    media_gol_gara = tot_gol / max(1, partite_analizzate)
    deficit_gol = max(0.0, 1.5 - media_gol_gara)
    score_att = min(100.0, max(15.0, (6.50 - (m_att or 6.20)) * 24.0 + deficit_gol * 24.0))
    stato_att = "Critico" if score_att >= 62 else ("Da affinare" if score_att >= 38 else "Solido")
    aree.append({
        "area": "Finalizzazione & Attacco degli Spazi",
        "priorita_score": score_att,
        "stato": stato_att,
        "indicatore": f"Attacco {fmt_dec2(m_att)}/10 · {tot_gol} gol ({media_gol_gara:.2f}/gara)",
        "suggerimento": "Curare attacco del secondo palo, tempi d'inserimento senza palla e scelte nell'ultimo terzo di campo.",
    })

    # 4. Disciplina & lucidità sotto pressione
    score_disc = min(100.0, max(10.0, tot_amm * 10.0 + tot_esp * 30.0))
    stato_disc = "Critico" if score_disc >= 55 else ("Da affinare" if score_disc >= 25 else "Solido")
    aree.append({
        "area": "Disciplina & Gestione Emotiva",
        "priorita_score": score_disc,
        "stato": stato_disc,
        "indicatore": f"{tot_amm} ammonizioni · {tot_esp} espulsioni",
        "suggerimento": "Migliorare il tempismo negli interventi e la gestione dei momenti caldi per evitare inferiorità numerica.",
    })

    aree.sort(key=lambda x: -x["priorita_score"])

    return {
        "media_globale": media_globale,
        "gol_fatti": tot_gol,
        "assist": tot_ass,
        "errori": tot_err,
        "ammonizioni": tot_amm,
        "espulsioni": tot_esp,
        "aree": aree,
    }


def analizza_giocatore_per_ruolo(
    nome_giocatore: str,
    db_partite: Dict[str, Any],
    db_giocatori: Dict[str, Any],
    partita_filtrata: Optional[str] = None,
) -> Dict[str, Any]:
    """Focus individuale bilanciato sul ruolo in cui il giocatore ha effettivamente agito."""
    sub_partite = (
        {partita_filtrata: db_partite[partita_filtrata]}
        if (partita_filtrata and partita_filtrata in db_partite)
        else db_partite
    )
    st = calcola_statistiche_stagionali_giocatore(nome_giocatore, sub_partite, db_giocatori)
    ruolo_p = st["ruolo_prevalente"]
    area_p = get_etichetta_area(ruolo_p)

    punti_forza: List[str] = []
    if st["media_voto"] is not None and st["media_voto"] >= 6.75:
        punti_forza.append(f"Media {fmt_dec2(st['media_voto'])}")
    if not st["is_portiere"]:
        if st["gol"] >= 2 or (partita_filtrata and st["gol"] >= 1):
            punti_forza.append(f"Gol ({st['gol']})")
        if st["assist"] >= 2 or (partita_filtrata and st["assist"] >= 1):
            punti_forza.append(f"Assist ({st['assist']})")
        if "Pulito" in st["gestione_media"] or "Affidabile" in st["gestione_media"]:
            punti_forza.append("Gestione palla")
    else:
        if st["parate"] >= 2 or (partita_filtrata and st["parate"] >= 1):
            punti_forza.append(f"Parate ({st['parate']})")

    suggerimenti_ruolo = {
        "POR": ("Uscite & Comunicazione", "Chiamata della linea difensiva e pulizia nella prima distribuzione con i piedi."),
        "DC": ("Lettura Preventiva & Duelli", "Anticipo sull'attaccante, gestione della linea e uscita palla senza forzare."),
        "TS": ("Ampiezza & Sovrapposizioni", "Catena sinistra, tempi della sovrapposizione e copertura quando il lato opposto spinge."),
        "TD": ("Ampiezza & Sovrapposizioni", "Catena destra, cross/appoggio rasoterra in corsa e chiusura sul secondo palo."),
        "CC": ("Ritmo, Orientamento & Raccordi", "Ricezione orientata tra le linee, gestione dei tempi di gioco e recupero corto."),
        "EST": ("1v1 & Rientro Difensivo", "Dribbling nell'uno-contro-uno in zona offensiva e transizione negativa sul terzino."),
        "ATT": ("Attacco Profondità & Finalizzazione", "Movimenti a smarcarsi in area, protezione palla spalle alla porta e freddezza al tiro."),
    }
    focus_tit, focus_cons = suggerimenti_ruolo.get(
        ruolo_p, ("Continuità & Lettura di Gioco", "Mantenere intensità, attenzione senza palla e qualità nelle scelte.")
    )

    punti: List[Dict[str, str]] = [
        {
            "focus": focus_tit,
            "dettaglio": f"Ruolo {ruolo_p} ({area_p}) · Minuti {st['minuti']}'",
            "consiglio": focus_cons,
        }
    ]

    if st["errori"] > 0 or st["ammonizioni"] > 0 or st["espulsioni"] > 0:
        punti.append({
            "focus": "Riduzione Rischi & Disciplina",
            "dettaglio": f"{st['errori']} errori gravi · {st['ammonizioni']} amm. · {st['espulsioni']} esp.",
            "consiglio": "Scegliere soluzioni più semplici quando si è pressati e curare il posizionamento del corpo nei contrasti.",
        })
    elif not st["is_portiere"] and ("Impreciso" in st["gestione_media"] or "Sotto pressione" in st["gestione_media"]):
        punti.append({
            "focus": "Qualità Sotto Pressione",
            "dettaglio": f"Gestione media: {st['gestione_media']}",
            "consiglio": "Alzare la qualità del primo tocco e giocare sul terzo uomo quando arriva la pressione avversaria.",
        })
    else:
        punti.append({
            "focus": "Costanza su Tutti i Minuti",
            "dettaglio": f"Trend: {st['trend']}",
            "consiglio": "Mantenere la stessa concentrazione tattica anche nelle fasi finali o quando la squadra è stanca.",
        })

    return {
        "ruolo_principale": ruolo_p,
        "area_principale": area_p,
        "media_voto": st["media_voto"],
        "minuti": st["minuti"],
        "punti_forza": punti_forza,
        "punti_miglioramento": punti,
    }


# =====================================================================
# GESTIONE FILE FOTO GIOCATORI
# =====================================================================
def salva_foto_giocatore(nome_giocatore: str, uploaded_file: Any) -> Optional[str]:
    if uploaded_file is None:
        return None
    os.makedirs(FOTO_DIR, exist_ok=True)
    ext = os.path.splitext(uploaded_file.name or "foto.png")[1].lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        ext = ".png"
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", nome_giocatore.strip().lower()) or "giocatore"
    path = os.path.join(FOTO_DIR, f"{safe_name}{ext}")
    with open(path, "wb") as f:
        f.write(uploaded_file.getvalue())
    return path


def ottieni_foto_valida(nome_giocatore: str, db_giocatori: Dict[str, Any]) -> Optional[str]:
    info = db_giocatori.get(nome_giocatore, {})
    p = info.get("foto_path")
    if p and os.path.exists(p):
        return p
    return None


# =====================================================================
# SERIALIZZAZIONE & SINCRONIZZAZIONE AUTOMATICA SU GITHUB
# =====================================================================
def costruisci_payload_database() -> Dict[str, Any]:
    return {
        "giocatori": st.session_state.get("database_giocatori", {}),
        "partite": st.session_state.get("database_partite", {}),
        "partita_attiva": st.session_state.get("partita_attiva"),
        "ui_theme": st.session_state.get("ui_theme", PRESET_TEMI["Emerald Dark (Default)"].copy()),
        "auth_config": st.session_state.get("auth_config", {}),
        "profili_home": st.session_state.get("profili_home", ["Mirko", "Lorenzo", "Mattia"]),
        "profilo_home_attivo": st.session_state.get("profilo_home_attivo", "Mirko"),
        "statistiche_accessi": st.session_state.get("statistiche_accessi", {}),
        "categorie_video": st.session_state.get("categorie_video", ["Allenamenti", "Clip Tattiche", "Motivazione"]),
        "altri_video": st.session_state.get("altri_video", []),
        "ultimo_aggiornamento": datetime.now().isoformat(),
    }


def applica_payload_database(payload: Dict[str, Any]) -> Tuple[bool, str]:
    if not isinstance(payload, dict):
        return False, "Formato JSON non valido."

    giocatori_imp = payload.get("giocatori")
    partite_imp = payload.get("partite")
    if not isinstance(giocatori_imp, dict) or not isinstance(partite_imp, dict):
        return False, "Il file JSON deve contenere le chiavi 'giocatori' e 'partite'."

    st.session_state["database_giocatori"] = giocatori_imp
    st.session_state["database_partite"] = partite_imp

    if isinstance(payload.get("ui_theme"), dict):
        merged_theme = PRESET_TEMI["Emerald Dark (Default)"].copy()
        merged_theme.update(payload["ui_theme"])
        st.session_state["ui_theme"] = merged_theme

    if isinstance(payload.get("auth_config"), dict):
        cfg_def = {
            "admin_pin_hash": _hash_pin("2011"),
            "read_only_boys": True,
            "sezioni_ragazzi": SEZIONI_RAGAZZI_DEFAULT.copy(),
            "schede_attive": TUTTE_LE_SCHEDE_APP.copy(),
            "applica_nascoste_ad_admin": False,
        }
        cfg_def.update(payload["auth_config"])
        if "🎯 Aree di miglioramento" not in cfg_def["sezioni_ragazzi"]:
            cfg_def["sezioni_ragazzi"].append("🎯 Aree di miglioramento")
        if "🎯 Aree di miglioramento" not in cfg_def["schede_attive"]:
            cfg_def["schede_attive"].append("🎯 Aree di miglioramento")
        st.session_state["auth_config"] = cfg_def

    if isinstance(payload.get("profili_home"), list) and payload["profili_home"]:
        st.session_state["profili_home"] = [str(x) for x in payload["profili_home"] if str(x).strip()]
    if payload.get("profilo_home_attivo"):
        st.session_state["profilo_home_attivo"] = str(payload["profilo_home_attivo"])
    if isinstance(payload.get("statistiche_accessi"), dict):
        st.session_state["statistiche_accessi"] = payload["statistiche_accessi"]
    if isinstance(payload.get("categorie_video"), list) and payload["categorie_video"]:
        st.session_state["categorie_video"] = [str(x) for x in payload["categorie_video"] if str(x).strip()]
    if isinstance(payload.get("altri_video"), list):
        st.session_state["altri_video"] = payload["altri_video"]

    partita_att = payload.get("partita_attiva")
    if partita_att in partite_imp:
        st.session_state["partita_attiva"] = partita_att
    elif partite_imp:
        st.session_state["partita_attiva"] = list(partite_imp.keys())[0]
    else:
        st.session_state["partita_attiva"] = None

    return True, "Database caricato con successo."


def _get_github_settings() -> Dict[str, str]:
    token = ""
    repo = f"{GITHUB_DEFAULT_OWNER}/{GITHUB_DEFAULT_REPO}"
    branch = GITHUB_DEFAULT_BRANCH
    path = GITHUB_DEFAULT_PATH

    try:
        if "GITHUB_TOKEN" in st.secrets:
            token = str(st.secrets["GITHUB_TOKEN"] or "").strip()
        if "GITHUB_REPO" in st.secrets and str(st.secrets["GITHUB_REPO"]).strip():
            repo = str(st.secrets["GITHUB_REPO"]).strip()
        if "GITHUB_BRANCH" in st.secrets and str(st.secrets["GITHUB_BRANCH"]).strip():
            branch = str(st.secrets["GITHUB_BRANCH"]).strip()
        if "GITHUB_DB_PATH" in st.secrets and str(st.secrets["GITHUB_DB_PATH"]).strip():
            path = str(st.secrets["GITHUB_DB_PATH"]).strip().lstrip("/")
        if "github" in st.secrets and isinstance(st.secrets["github"], dict):
            g_sec = st.secrets["github"]
            token = str(g_sec.get("token", token) or "").strip()
            repo = str(g_sec.get("repo", repo) or repo).strip()
            branch = str(g_sec.get("branch", branch) or branch).strip()
            path = str(g_sec.get("path", path) or path).strip().lstrip("/")
    except Exception:
        pass

    if not token:
        token = os.environ.get("GITHUB_TOKEN", "").strip()

    return {"token": token, "repo": repo, "branch": branch, "path": path}


def push_json_a_github(json_text: str) -> Tuple[bool, str]:
    """Aggiorna scoutai_database.json sul repo GitHub tramite Contents API."""
    cfg = _get_github_settings()
    token = cfg["token"]
    repo = cfg["repo"]
    branch = cfg["branch"]
    path = cfg["path"]

    if not token:
        return False, "Token GitHub non configurato (imposta GITHUB_TOKEN in st.secrets)"

    api_url = f"https://api.github.com/repos/{repo}/contents/{path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    sha_attuale: Optional[str] = None
    try:
        r_get = requests.get(api_url, headers=headers, params={"ref": branch}, timeout=15)
        if r_get.status_code == 200:
            sha_attuale = r_get.json().get("sha")
        elif r_get.status_code not in (200, 404):
            return False, f"Lettura SHA fallita (HTTP {r_get.status_code})"
    except Exception as e:
        return False, f"Errore rete lettura SHA: {e}"

    encoded_content = base64.b64encode(json_text.encode("utf-8")).decode("ascii")
    body: Dict[str, Any] = {
        "message": f"Auto-update {path} ({datetime.now().strftime('%Y-%m-%d %H:%M:%S')})",
        "content": encoded_content,
        "branch": branch,
    }
    if sha_attuale:
        body["sha"] = sha_attuale

    try:
        r_put = requests.put(api_url, headers=headers, json=body, timeout=20)
        if r_put.status_code in (200, 201):
            commit_short = (r_put.json().get("commit", {}).get("sha") or "")[:7]
            return True, f"GitHub OK ({commit_short or branch})"
        return False, f"Push GitHub fallito (HTTP {r_put.status_code})"
    except Exception as e:
        return False, f"Errore rete push GitHub: {e}"


def salva_dati_su_disco() -> None:
    """Salva scoutai_database.json in locale e sincronizza automaticamente su GitHub."""
    payload = costruisci_payload_database()
    json_str = json.dumps(payload, ensure_ascii=False, indent=2)

    try:
        with open(DB_FILE, "w", encoding="utf-8") as f:
            f.write(json_str)
    except Exception as e:
        st.session_state["github_sync_status"] = f"⚠️ Errore file locale: {e}"
        return

    ok_gh, msg_gh = push_json_a_github(json_str)
    st.session_state["github_sync_status"] = f"✅ {msg_gh}" if ok_gh else f"⚠️ Locale OK · {msg_gh}"


def carica_dati_da_disco() -> bool:
    if not os.path.exists(DB_FILE):
        return False
    try:
        with open(DB_FILE, "r", encoding="utf-8") as f:
            payload = json.load(f)
        ok, _ = applica_payload_database(payload)
        return ok
    except Exception:
        return False


def inizializza_stato() -> None:
    if "stato_inizializzato" in st.session_state:
        return

    st.session_state["is_admin"] = False
    st.session_state["ui_theme"] = PRESET_TEMI["Emerald Dark (Default)"].copy()
    st.session_state["auth_config"] = {
        "admin_pin_hash": _hash_pin("2011"),
        "read_only_boys": True,
        "sezioni_ragazzi": SEZIONI_RAGAZZI_DEFAULT.copy(),
        "schede_attive": TUTTE_LE_SCHEDE_APP.copy(),
        "applica_nascoste_ad_admin": False,
    }
    st.session_state["profili_home"] = ["Mirko", "Lorenzo", "Mattia"]
    st.session_state["profilo_home_attivo"] = "Mirko"
    st.session_state["statistiche_accessi"] = {}
    st.session_state["categorie_video"] = ["Allenamenti", "Clip Tattiche", "Motivazione"]
    st.session_state["altri_video"] = []
    st.session_state["github_sync_status"] = "⏳ In attesa di salvataggio"

    if not carica_dati_da_disco():
        st.session_state["database_giocatori"] = {
            "Lorenzo": {"ruolo": "Portiere (POR)", "partite": {}, "foto_path": None},
            "Mattia": {"ruolo": "Difensore Centrale (DC)", "partite": {}, "foto_path": None},
            "Filippo": {"ruolo": "Centrocampista (CC)", "partite": {}, "foto_path": None},
            "Davide": {"ruolo": "Attaccante (ATT)", "partite": {}, "foto_path": None},
            "Simone": {"ruolo": "Terzino (TS/TD)", "partite": {}, "foto_path": None},
            "Federico": {"ruolo": "Centrocampista (CC)", "partite": {}, "foto_path": None},
            "Alessandro": {"ruolo": "Attaccante (ATT)", "partite": {}, "foto_path": None},
            "Luca": {"ruolo": "Difensore Centrale (DC)", "partite": {}, "foto_path": None},
            "Marco": {"ruolo": "Esterno (EST)", "partite": {}, "foto_path": None},
            "Giovanni": {"ruolo": "Centrocampista (CC)", "partite": {}, "foto_path": None},
            "Tommaso": {"ruolo": "Attaccante (ATT)", "partite": {}, "foto_path": None},
            "Pietro": {"ruolo": "Portiere (POR)", "partite": {}, "foto_path": None},
            "Riccardo": {"ruolo": "Riserva / Jolly", "partite": {}, "foto_path": None},
            "Edoardo": {"ruolo": "Riserva / Jolly", "partite": {}, "foto_path": None},
        }
        nomi_def = list(st.session_state["database_giocatori"].keys())
        st.session_state["database_partite"] = {
            "Virtus (15/03/2026)": {
                "avversario": "Virtus",
                "data": "15/03/2026",
                "modulo": "4-4-2",
                "risultato": "N.D.",
                "casa_trasferta": "Casa",
                "youtube_link": "",
                "formazione": {str(i): (nomi_def[i - 1] if i <= len(nomi_def) else "") for i in range(1, 21)},
                "dati_prestazione": {},
                "note_tattiche": "",
                "stile_tattico": STILI_TATTICI_OPZIONI[0],
            }
        }
        st.session_state["partita_attiva"] = "Virtus (15/03/2026)"

    st.session_state["stato_inizializzato"] = True


inizializza_stato()

db_giocatori: Dict[str, Any] = st.session_state["database_giocatori"]
db_partite: Dict[str, Any] = st.session_state["database_partite"]
tema: Dict[str, Any] = st.session_state["ui_theme"]
auth_cfg: Dict[str, Any] = st.session_state["auth_config"]

accent_hex = tema.get("accent", "#00c853")
radius_px = int(tema.get("border_radius", 14))
font_px = int(tema.get("font_size", 15))
glow_intensita_alfa = float(tema.get("glow_intensity", 28)) / 100.0
glow_larghezza_px = int(tema.get("glow_width", 14))
ombra_alfa = float(tema.get("shadow_intensity", 28)) / 100.0
glow_border_rgba = hex_to_rgba(accent_hex, max(0.25, min(0.85, glow_intensita_alfa * 1.4)))
box_shadow_glow = f"0 0 {glow_larghezza_px}px {hex_to_rgba(accent_hex, glow_intensita_alfa)}, 0 6px 18px rgba(0, 0, 0, {ombra_alfa:.2f})"
box_shadow_soft = f"0 4px 14px rgba(0, 0, 0, {ombra_alfa:.2f})"

st.markdown(f"""
<style>
    .stApp {{
        background-color: {tema['bg_main']};
        color: {tema['text_color']};
        font-size: {font_px}px;
    }}
    [data-testid="stSidebar"] {{
        background-color: {tema['bg_sidebar']};
        border-right: 1px solid {tema['border_color']};
    }}
    .scoutai-box {{
        background-color: {tema['bg_card']};
        border: 1px solid {glow_border_rgba};
        border-radius: {radius_px}px;
        padding: 16px 18px;
        box-shadow: {box_shadow_glow};
    }}
    .scoutai-voto-box {{
        background-color: {tema['bg_card']};
        border: 1px solid {glow_border_rgba};
        border-radius: {max(8, radius_px - 4)}px;
        padding: 6px 10px;
        text-align: center;
        box-shadow: {box_shadow_soft};
    }}
    .scoutai-area-badge {{
        display: inline-block;
        margin-left: 8px;
        padding: 2px 8px;
        border-radius: 999px;
        font-size: 11px;
        font-weight: 700;
        color: {accent_hex} !important;
        border: 1px solid {glow_border_rgba};
        background-color: {hex_to_rgba(accent_hex, 0.12)};
    }}
    .scoutai-fp-dot {{
        display: inline-block;
        width: 12px;
        height: 12px;
        border-radius: 50%;
        margin-top: 10px;
    }}
    .scoutai-video-empty {{
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        background-color: {tema['bg_card']};
        border: 1px dashed {glow_border_rgba};
        border-radius: {radius_px}px;
        box-shadow: {box_shadow_soft};
    }}
    {tema.get('custom_css', '')}
</style>
""", unsafe_allow_html=True)


# =====================================================================
# FUNZIONI DI SUPPORTO UI, TATTICA & PDF
# =====================================================================
def is_sola_lettura() -> bool:
    if st.session_state.get("is_admin", False):
        return False
    return bool(st.session_state.get("auth_config", {}).get("read_only_boys", True))


def ottieni_profilo_home_attivo() -> str:
    return str(st.session_state.get("profilo_home_attivo", "Mirko"))


def selettore_partita_persistente(label: str, key_prefix: str) -> str:
    chiavi_partite = list(db_partite.keys())
    attiva = st.session_state.get("partita_attiva")
    idx_def = chiavi_partite.index(attiva) if attiva in chiavi_partite else 0
    scelta = st.selectbox(label, chiavi_partite, index=idx_def, key=f"{key_prefix}_box")
    if scelta != st.session_state.get("partita_attiva"):
        st.session_state["partita_attiva"] = scelta
    return scelta


def ripristina_parametri_partita(partita_nome: str, p_dati: Dict[str, Any], rosa: Dict[str, Any]) -> None:
    p_dati["dati_prestazione"] = {}
    for maglia_k, nome_g in p_dati.get("formazione", {}).items():
        if not nome_g:
            continue
        is_por = str(maglia_k) in ["1", "12"]
        min_def = 80 if (str(maglia_k).isdigit() and 1 <= int(maglia_k) <= 11) else 0
        if is_por:
            p_dati["dati_prestazione"][nome_g] = {
                "minuti": min_def,
                "sicurezza_portiere": "Ordinato",
                "parate_decisive": 0,
                "gol_subiti": 0,
                "errori_gravi": 0,
                "ammonito": False,
                "espulso": False,
            }
        else:
            rc = ruolo_default_da_rosa(rosa.get(nome_g, {}).get("ruolo", ""))
            if rc == "POR":
                rc = "CC"
            p_dati["dati_prestazione"][nome_g] = {
                "ruolo_campo": rc,
                "minuti": min_def,
                "impatto_partita": "Positivo / Ordinato",
                "gestione_palla": "Nella norma",
                "gol_fatti": 0,
                "assist": 0,
                "errori_gravi": 0,
                "ammonito": False,
                "espulso": False,
            }
    salva_dati_su_disco()


def mostra_notifica_tema(messaggio: str, icona: str = "✨") -> None:
    st.markdown(f"""
    <div style="
        background-color: {tema['bg_card']};
        border: 1px solid {accent_hex};
        border-radius: {radius_px}px;
        padding: 12px 16px;
        margin-bottom: 12px;
        box-shadow: {box_shadow_glow};
        font-weight: 600;
    ">{icona} {messaggio}</div>
    """, unsafe_allow_html=True)


def render_controllo_schede_ui(key_prefix: str) -> Tuple[List[str], bool]:
    st.subheader("🧩 Visibilità Schede dell'App")
    cfg = st.session_state["auth_config"]
    attuali = [s for s in cfg.get("schede_attive", TUTTE_LE_SCHEDE_APP) if s in TUTTE_LE_SCHEDE_APP]
    if "🏠 Home" not in attuali:
        attuali = ["🏠 Home"] + attuali
    if "🎯 Aree di miglioramento" not in attuali:
        attuali.append("🎯 Aree di miglioramento")

    selezionate = st.multiselect(
        "Schede attive nella navigazione",
        options=TUTTE_LE_SCHEDE_APP,
        default=attuali,
        key=f"{key_prefix}_schede_ms",
    )
    if "🏠 Home" not in selezionate:
        selezionate = ["🏠 Home"] + selezionate

    appl_admin = st.checkbox(
        "Applica nascondimento schede anche all'Admin",
        value=bool(cfg.get("applica_nascoste_ad_admin", False)),
        key=f"{key_prefix}_appl_admin",
    )
    return selezionate, appl_admin


def coordinate_modulo(modulo: str) -> List[Dict[str, Any]]:
    """Restituisce 11 coordinate (x, y in percentuale su campo verticale) per moduli diffusi."""
    m = (modulo or "4-4-2").strip()
    if m == "4-3-3":
        return [
            {"x": 50, "y": 90, "ruolo": "POR"},
            {"x": 16, "y": 72, "ruolo": "TS"},
            {"x": 38, "y": 75, "ruolo": "DC"},
            {"x": 62, "y": 75, "ruolo": "DC"},
            {"x": 84, "y": 72, "ruolo": "TD"},
            {"x": 28, "y": 52, "ruolo": "CC"},
            {"x": 50, "y": 56, "ruolo": "CC"},
            {"x": 72, "y": 52, "ruolo": "CC"},
            {"x": 20, "y": 26, "ruolo": "EST"},
            {"x": 50, "y": 20, "ruolo": "ATT"},
            {"x": 80, "y": 26, "ruolo": "EST"},
        ]
    if m == "3-5-2":
        return [
            {"x": 50, "y": 90, "ruolo": "POR"},
            {"x": 25, "y": 74, "ruolo": "DC"},
            {"x": 50, "y": 76, "ruolo": "DC"},
            {"x": 75, "y": 74, "ruolo": "DC"},
            {"x": 14, "y": 48, "ruolo": "EST"},
            {"x": 33, "y": 54, "ruolo": "CC"},
            {"x": 50, "y": 58, "ruolo": "CC"},
            {"x": 67, "y": 54, "ruolo": "CC"},
            {"x": 86, "y": 48, "ruolo": "EST"},
            {"x": 36, "y": 23, "ruolo": "ATT"},
            {"x": 64, "y": 23, "ruolo": "ATT"},
        ]
    # Default 4-4-2
    return [
        {"x": 50, "y": 90, "ruolo": "POR"},
        {"x": 16, "y": 72, "ruolo": "TS"},
        {"x": 38, "y": 75, "ruolo": "DC"},
        {"x": 62, "y": 75, "ruolo": "DC"},
        {"x": 84, "y": 72, "ruolo": "TD"},
        {"x": 18, "y": 48, "ruolo": "EST"},
        {"x": 40, "y": 52, "ruolo": "CC"},
        {"x": 60, "y": 52, "ruolo": "CC"},
        {"x": 82, "y": 48, "ruolo": "EST"},
        {"x": 36, "y": 23, "ruolo": "ATT"},
        {"x": 64, "y": 23, "ruolo": "ATT"},
    ]


def genera_svg_lavagna_tattica(modulo: str, nodi: List[Dict[str, Any]], accent: str, bg_card: str) -> str:
    nodi_svg = []
    for n in nodi:
        cx = (n["x"] / 100.0) * 520.0
        cy = (n["y"] / 100.0) * 740.0
        voto_str = f" · {fmt_dec2(n['voto'])}" if n.get("voto") is not None else ""
        label = f"#{n['maglia']} {n['nome'][:12]}{voto_str}"
        nodi_svg.append(f"""
            <g transform="translate({cx:.1f},{cy:.1f})">
                <circle r="22" fill="#0f172a" stroke="{accent}" stroke-width="3"/>
                <text y="4" text-anchor="middle" fill="#ffffff" font-size="12" font-weight="bold">{n['maglia']}</text>
                <rect x="-56" y="25" width="112" height="20" rx="6" fill="rgba(15,23,42,0.88)" stroke="{accent}" stroke-width="1"/>
                <text y="39" text-anchor="middle" fill="#f8fafc" font-size="10.5" font-weight="600">{label}</text>
            </g>
        """)

    return f"""
    <div style="background:{bg_card};padding:12px;border-radius:14px;border:1px solid {accent};text-align:center;">
        <svg viewBox="0 0 520 780" width="100%" style="max-width:540px;height:auto;border-radius:10px;background:#14532d;">
            <rect x="20" y="20" width="480" height="740" fill="none" stroke="#dcfce7" stroke-width="3"/>
            <line x1="20" y1="390" x2="500" y2="390" stroke="#dcfce7" stroke-width="2.5"/>
            <circle cx="260" cy="390" r="68" fill="none" stroke="#dcfce7" stroke-width="2.5"/>
            <rect x="130" y="20" width="260" height="115" fill="none" stroke="#dcfce7" stroke-width="2.5"/>
            <rect x="130" y="645" width="260" height="115" fill="none" stroke="#dcfce7" stroke-width="2.5"/>
            <text x="260" y="14" text-anchor="middle" fill="#bbf7d0" font-size="12" font-weight="bold">MODULO {modulo}</text>
            {''.join(nodi_svg)}
        </svg>
    </div>
    """


def genera_pdf_partita(
    partita_nome: str,
    p_dati: Dict[str, Any],
    rosa: Dict[str, Any],
    accent: str,
) -> Optional[str]:
    if not REPORTLAB_AVAILABLE:
        return None
    safe_file = re.sub(r"[^A-Za-z0-9_-]+", "_", partita_nome) + ".pdf"
    styles = getSampleStyleSheet()
    story = [
        Paragraph(f"Report Partita: {partita_nome}", styles["Title"]),
        Spacer(1, 8),
        Paragraph(
            f"Data: {p_dati.get('data', 'N.D.')} | Risultato: {p_dati.get('risultato', 'N.D.')} | Modulo: {p_dati.get('modulo', 'N.D.')}",
            styles["Normal"],
        ),
        Spacer(1, 14),
    ]
    righe = [["N°", "Giocatore", "Min", "Gol", "Ass", "Err", "B/M", "Voto"]]
    for n, nome in p_dati.get("formazione", {}).items():
        if not nome:
            continue
        is_por = str(n) in ["1", "12"]
        dp_g = p_dati.get("dati_prestazione", {}).get(nome, {})
        voto = calcola_voto(dp_g, is_por)
        bm = calcola_bonus_malus_2dec(dp_g, is_por)["totale"]
        if is_por:
            dp = estrai_dati_portiere_compat(dp_g)
            righe.append([str(n), nome, str(dp_g.get("minuti", 0)), "-", "-", str(dp["errori_gravi"]), f"{bm:+.2f}", fmt_dec2(voto)])
        else:
            dm = estrai_dati_movimento_compat(dp_g)
            righe.append([str(n), nome, str(dp_g.get("minuti", 0)), str(dm["gol_fatti"]), str(dm["assist"]), str(dm["errori_gravi"]), f"{bm:+.2f}", fmt_dec2(voto)])

    tab = Table(righe, repeatRows=1)
    tab.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("ALIGN", (2, 1), (-1, -1), "CENTER"),
    ]))
    story.append(tab)
    doc = SimpleDocTemplate(safe_file, pagesize=A4)
    doc.build(story)
    return safe_file


# =====================================================================
# BARRA LATERALE: LOGIN ADMIN, NAVIGAZIONE & HOME
# =====================================================================
with st.sidebar:
    st.markdown(f"<h2 style='margin-bottom:4px;color:{accent_hex};'>⚽ ScoutAI</h2>", unsafe_allow_html=True)
    st.caption("USO Nuvolento 2011 · Gestione & Analisi")

    if st.session_state["is_admin"]:
        st.success("🔓 Modalità ADMIN attiva")
        if st.button("🔒 Esci da Admin", use_container_width=True, key="btn_logout_admin"):
            st.session_state["is_admin"] = False
            st.rerun()
    else:
        st.info("👀 Modalità RAGAZZI" + (" (Sola Lettura)" if auth_cfg.get("read_only_boys", True) else ""))
        with st.expander("🔑 Accesso Admin"):
            pin_input = st.text_input("PIN Admin", type="password", key="login_pin_input")
            if st.button("Entra come Admin", use_container_width=True, key="btn_login_admin"):
                if _hash_pin(pin_input) == auth_cfg.get("admin_pin_hash"):
                    st.session_state["is_admin"] = True
                    st.rerun()
                else:
                    st.error("PIN non valido.")

    st.divider()

    schede_attive = [s for s in auth_cfg.get("schede_attive", TUTTE_LE_SCHEDE_APP) if s in TUTTE_LE_SCHEDE_APP]
    if "🏠 Home" not in schede_attive:
        schede_attive = ["🏠 Home"] + schede_attive
    if "🎯 Aree di miglioramento" not in schede_attive:
        schede_attive.append("🎯 Aree di miglioramento")

    if st.session_state["is_admin"]:
        if auth_cfg.get("applica_nascoste_ad_admin", False):
            opzioni_menu = [s for s in schede_attive if s != "🛡️ Pannello Admin"] + ["🛡️ Pannello Admin"]
        else:
            opzioni_menu = TUTTE_LE_SCHEDE_APP.copy()
    else:
        ammessi_rag = auth_cfg.get("sezioni_ragazzi", SEZIONI_RAGAZZI_DEFAULT)
        if "🎯 Aree di miglioramento" not in ammessi_rag:
            ammessi_rag = list(ammessi_rag) + ["🎯 Aree di miglioramento"]
        opzioni_menu = [s for s in schede_attive if s in ammessi_rag]
        if not opzioni_menu:
            opzioni_menu = ["🏠 Home"]

    if "nav_menu_scelta" not in st.session_state or st.session_state["nav_menu_scelta"] not in opzioni_menu:
        st.session_state["nav_menu_scelta"] = opzioni_menu[0]

    menu = st.radio("Navigazione", opzioni_menu, key="nav_menu_scelta")

    st.divider()
    st.caption(f"Profilo attivo: **{ottieni_profilo_home_attivo()}**")
    if menu != "🏠 Home":
        if st.button("🏠 Schermata Home", use_container_width=True, key="btn_go_home"):
            st.session_state["nav_menu_scelta"] = "🏠 Home"
            st.rerun()

    st.divider()
    st.caption(f"☁️ GitHub JSON: {st.session_state.get('github_sync_status', 'N.D.')}")


# =====================================================================
# 0. HOME
# =====================================================================
if menu == "🏠 Home":
    st.title("🏠 Home · ScoutAI USO Nuvolento 2011")
    st.caption("Seleziona il profilo utente, consulta la sintesi stagionale e accedi rapidamente alle sezioni.")

    profili = st.session_state.get("profili_home", ["Mirko", "Lorenzo", "Mattia"])
    attivo = ottieni_profilo_home_attivo()
    idx_p = profili.index(attivo) if attivo in profili else 0

    c_prof, c_btn_ent = st.columns([2.2, 1.0])
    with c_prof:
        prof_scelto = st.selectbox("Seleziona Profilo", profili, index=idx_p, key="home_sel_profilo")
    with c_btn_ent:
        st.markdown("<div style='height: 26px;'></div>", unsafe_allow_html=True)
        if st.button("🚀 Conferma Accesso Profilo", use_container_width=True, key="home_btn_acc"):
            st.session_state["profilo_home_attivo"] = prof_scelto
            stats_acc = st.session_state.get("statistiche_accessi", {})
            rec_u = stats_acc.get(prof_scelto, {"count": 0, "ultimo_accesso": "Mai"})
            rec_u["count"] = int(rec_u.get("count", 0)) + 1
            rec_u["ultimo_accesso"] = datetime.now().strftime("%d/%m/%Y %H:%M")
            stats_acc[prof_scelto] = rec_u
            st.session_state["statistiche_accessi"] = stats_acc
            salva_dati_su_disco()
            st.success(f"Accesso registrato per {prof_scelto}!")
            st.rerun()

    with st.expander("➕ Aggiungi Nuovo Profilo"):
        nuovo_prof = st.text_input("Nome Profilo", key="home_nuovo_prof_txt").strip()
        if st.button("Salva Profilo", key="home_btn_save_prof") and nuovo_prof:
            if nuovo_prof not in profili:
                profili.append(nuovo_prof)
                st.session_state["profili_home"] = profili
                st.session_state["profilo_home_attivo"] = nuovo_prof
                salva_dati_su_disco()
                st.rerun()

    st.divider()
    m1, m2, m3 = st.columns(3)
    m1.metric("Giocatori in Rosa", len(db_giocatori))
    m2.metric("Partite Registrate", len(db_partite))
    mvp_s = calcola_mvp_stagione(db_partite, db_giocatori)
    m3.metric("MVP Stagione", ", ".join(x["nome"] for x in mvp_s) if mvp_s else "N.D.")


# =====================================================================
# 1. SETUP PARTITE & FORMAZIONI
# =====================================================================
elif menu == "⚙️ Setup Partite & Formazioni":
    st.title("⚙️ Setup Partite & Formazioni")
    lettura_only = is_sola_lettura()
    nomi_giocatori = list(db_giocatori.keys())

    if not lettura_only:
        with st.expander("➕ Crea Nuova Partita", expanded=len(db_partite) == 0):
            with st.form("form_nuova_partita"):
                c1, c2 = st.columns(2)
                with c1:
                    avversario = st.text_input("Avversario", placeholder="Es. Real Brescia").strip()
                    data_p = st.text_input("Data (GG/MM/AAAA)", value=datetime.now().strftime("%d/%m/%Y")).strip()
                    modulo_p = st.selectbox("Modulo", ["4-4-2", "4-3-3", "3-5-2"], index=0)
                with c2:
                    risultato_p = st.text_input("Risultato", value="N.D.").strip()
                    luogo_p = st.selectbox("Luogo", ["Casa", "Trasferta"], index=0)
                    stile_p = st.selectbox("Stile Tattico", STILI_TATTICI_OPZIONI, index=0)

                if st.form_submit_button("💾 Crea Partita", use_container_width=True):
                    if not avversario:
                        st.error("Inserisci il nome dell'avversario.")
                    else:
                        chiave_p = f"{avversario} ({data_p})"
                        if chiave_p in db_partite:
                            st.warning("Esiste già una partita con questo nome e data.")
                        else:
                            formazione_init = {
                                str(i): (nomi_giocatori[i - 1] if i <= len(nomi_giocatori) else "")
                                for i in range(1, 21)
                            }
                            db_partite[chiave_p] = {
                                "avversario": avversario,
                                "data": data_p,
                                "modulo": modulo_p,
                                "risultato": risultato_p,
                                "casa_trasferta": luogo_p,
                                "youtube_link": "",
                                "formazione": formazione_init,
                                "dati_prestazione": {},
                                "note_tattiche": "",
                                "stile_tattico": stile_p,
                            }
                            st.session_state["partita_attiva"] = chiave_p
                            salva_dati_su_disco()
                            st.success(f"Partita '{chiave_p}' creata!")
                            st.rerun()

    if not db_partite:
        st.info("Nessuna partita presente.")
        st.stop()

    partita_sel = selettore_partita_persistente("Seleziona Partita", "setup_partita")
    p_info = db_partite[partita_sel]

    if lettura_only:
        st.subheader(f"📋 Dettaglio Partita: {partita_sel}")
        st.write(
            f"**Data:** {p_info.get('data', 'N.D.')} · **Risultato:** {p_info.get('risultato', 'N.D.')} · "
            f"**Luogo:** {p_info.get('casa_trasferta', 'Casa')} · **Modulo:** {p_info.get('modulo', '4-4-2')}"
        )
        righe_f = [
            {"Maglia": str(i), "Giocatore": p_info.get("formazione", {}).get(str(i), "-")}
            for i in range(1, 21)
        ]
        st.table(pd.DataFrame(righe_f))
    else:
        with st.form("form_modifica_partita"):
            c1, c2, c3 = st.columns(3)
            with c1:
                avv_m = st.text_input("Avversario", value=p_info.get("avversario", ""))
                data_m = st.text_input("Data", value=p_info.get("data", ""))
            with c2:
                ris_m = st.text_input("Risultato", value=p_info.get("risultato", "N.D."))
                luogo_m = st.selectbox("Luogo", ["Casa", "Trasferta"], index=0 if p_info.get("casa_trasferta", "Casa") == "Casa" else 1)
            with c3:
                mods = ["4-4-2", "4-3-3", "3-5-2"]
                idx_m = mods.index(p_info.get("modulo", "4-4-2")) if p_info.get("modulo", "4-4-2") in mods else 0
                mod_m = st.selectbox("Modulo", mods, index=idx_m)
                stili = STILI_TATTICI_OPZIONI
                idx_st = stili.index(p_info.get("stile_tattico", stili[0])) if p_info.get("stile_tattico") in stili else 0
                stile_m = st.selectbox("Stile Tattico", stili, index=idx_st)

            st.markdown("#### Convocati & Maglie (1-11 Titolari · 12-20 Panchina)")
            opzioni_gioc = [""] + nomi_giocatori
            nuova_formazione: Dict[str, str] = {}
            cols_f = st.columns(2)
            for idx_mag in range(1, 21):
                col_curr = cols_f[0] if idx_mag <= 11 else cols_f[1]
                with col_curr:
                    attuale_g = p_info.get("formazione", {}).get(str(idx_mag), p_info.get("formazione", {}).get(idx_mag, ""))
                    idx_g = opzioni_gioc.index(attuale_g) if attuale_g in opzioni_gioc else 0
                    lbl_m = f"N° {idx_mag} {'(POR)' if idx_mag in (1, 12) else ''}"
                    scelto_g = st.selectbox(lbl_m, opzioni_gioc, index=idx_g, key=f"form_mag_{partita_sel}_{idx_mag}")
                    nuova_formazione[str(idx_mag)] = scelto_g

            if st.form_submit_button("💾 Salva Partita & Formazione", use_container_width=True):
                p_info["avversario"] = avv_m.strip()
                p_info["data"] = data_m.strip()
                p_info["risultato"] = ris_m.strip()
                p_info["casa_trasferta"] = luogo_m
                p_info["modulo"] = mod_m
                p_info["stile_tattico"] = stile_m
                p_info["formazione"] = nuova_formazione
                st.session_state["partita_attiva"] = partita_sel
                salva_dati_su_disco()
                st.success("Partita e formazione salvate!")
                st.rerun()


# =====================================================================
# 2. LAVAGNA TATTICA
# =====================================================================
elif menu == "🗺️ Lavagna Tattica":
    st.title("🗺️ Lavagna Tattica & Catene")
    lettura_only = is_sola_lettura()

    if not db_partite:
        st.warning("⚠️ Crea prima una partita nella sezione 'Setup Partite & Formazioni'.")
        st.stop()

    partita_sel = selettore_partita_persistente("Seleziona Partita", "lavagna_partita")
    p_info = db_partite[partita_sel]
    formazione_p = p_info.setdefault("formazione", {})
    dati_prest_p = p_info.setdefault("dati_prestazione", {})

    col_ctrl, col_campo = st.columns([1.05, 1.35])

    with col_ctrl:
        moduli_disp = ["4-4-2", "4-3-3", "3-5-2"]
        mod_att = p_info.get("modulo", "4-4-2")
        idx_mod = moduli_disp.index(mod_att) if mod_att in moduli_disp else 0

        if lettura_only:
            modulo_scelto = mod_att
            stile_scelto = p_info.get("stile_tattico", STILI_TATTICI_OPZIONI[0])
            st.info(f"**Modulo:** {modulo_scelto} · **Stile:** {stile_scelto}")
        else:
            modulo_scelto = st.selectbox("Modulo Tattico", moduli_disp, index=idx_mod, key=f"mod_lav_{partita_sel}")
            idx_st = STILI_TATTICI_OPZIONI.index(p_info.get("stile_tattico", STILI_TATTICI_OPZIONI[0])) if p_info.get("stile_tattico") in STILI_TATTICI_OPZIONI else 0
            stile_scelto = st.selectbox("Principio di Gioco", STILI_TATTICI_OPZIONI, index=idx_st, key=f"stile_lav_{partita_sel}")

        coords = coordinate_modulo(modulo_scelto)
        nodi_campo: List[Dict[str, Any]] = []
        for idx_c in range(11):
            maglia_num = str(idx_c + 1)
            nome_g = formazione_p.get(maglia_num, formazione_p.get(idx_c + 1, "")) or "-"
            pos_cfg = coords[idx_c]
            is_por = idx_c == 0
            d_g = dati_prest_p.get(nome_g, {}) if nome_g != "-" else {}
            ruolo_eff = "POR" if is_por else (d_g.get("ruolo_campo") or pos_cfg["ruolo"])
            voto_g = calcola_voto(d_g, is_portiere=is_por) if (d_g and int(d_g.get("minuti", 0) or 0) > 0) else None

            nodi_campo.append({
                "maglia": maglia_num,
                "nome": nome_g,
                "ruolo": ruolo_eff,
                "voto": voto_g,
                "x": pos_cfg["x"],
                "y": pos_cfg["y"],
            })

        if not lettura_only:
            st.markdown("#### 🔄 Scambio Rapido Posizioni (Titolari 1-11)")
            opzioni_scambio = [f"N° {n['maglia']} — {n['nome']} ({n['ruolo']})" for n in nodi_campo]
            c_sc1, c_sc2 = st.columns(2)
            with c_sc1:
                sel_a = st.selectbox("Giocatore 1", opzioni_scambio, index=0, key=f"swap_a_{partita_sel}")
            with c_sc2:
                sel_b = st.selectbox("Giocatore 2", opzioni_scambio, index=min(1, len(opzioni_scambio) - 1), key=f"swap_b_{partita_sel}")

            if st.button("🔁 Inverti i due giocatori sul campo", use_container_width=True, key=f"btn_swap_{partita_sel}"):
                m_a = sel_a.split("—")[0].replace("N°", "").strip()
                m_b = sel_b.split("—")[0].replace("N°", "").strip()
                if m_a != m_b:
                    g_a = formazione_p.get(m_a, "")
                    g_b = formazione_p.get(m_b, "")
                    formazione_p[m_a] = g_b
                    formazione_p[m_b] = g_a
                    salva_dati_su_disco()
                    st.success(f"Invertiti N° {m_a} e N° {m_b}!")
                    st.rerun()
                else:
                    st.warning("Seleziona due maglie diverse per invertirle.")

        st.divider()
        st.markdown("#### 🔗 Catene Laterali & Panchina")
        fascia_sx = [f"N°{n['maglia']} {n['nome']} ({n['ruolo']})" for n in nodi_campo if n["x"] <= 32 and n["nome"] != "-"]
        fascia_dx = [f"N°{n['maglia']} {n['nome']} ({n['ruolo']})" for n in nodi_campo if n["x"] >= 68 and n["nome"] != "-"]
        asse_cen = [f"N°{n['maglia']} {n['nome']} ({n['ruolo']})" for n in nodi_campo if 32 < n["x"] < 68 and n["nome"] != "-"]

        st.markdown(f"**⬅️ Catena Sinistra:** {', '.join(fascia_sx) if fascia_sx else 'Nessun giocatore assegnato'}")
        st.markdown(f"**🎯 Asse Centrale:** {', '.join(asse_cen) if asse_cen else 'Nessun giocatore assegnato'}")
        st.markdown(f"**➡️ Catena Destra:** {', '.join(fascia_dx) if fascia_dx else 'Nessun giocatore assegnato'}")

        panchina_list = []
        for m_res in range(12, 21):
            g_res = formazione_p.get(str(m_res), formazione_p.get(m_res, ""))
            if g_res:
                panchina_list.append(f"N°{m_res} {g_res}")
        st.markdown(f"**🔵 Panchina ({len(panchina_list)}):** {', '.join(panchina_list) if panchina_list else 'Vuota'}")

        st.divider()
        st.markdown("#### 📝 Note Tattiche & Piano Gara")
        note_attuali = p_info.get("note_tattiche", "")
        if lettura_only:
            if note_attuali:
                st.info(note_attuali)
            else:
                st.caption("Nessuna nota tattica inserita per questa gara.")
        else:
            nuove_note = st.text_area(
                "Appunti su pressing, uscite palla, calci piazzati o indicazioni per i ragazzi",
                value=note_attuali,
                height=135,
                key=f"note_tattiche_{partita_sel}",
            )
            if st.button("💾 Salva Lavagna & Note Tattiche", use_container_width=True, key=f"btn_save_lavagna_{partita_sel}"):
                p_info["modulo"] = modulo_scelto
                p_info["stile_tattico"] = stile_scelto
                p_info["note_tattiche"] = nuove_note.strip()
                st.session_state["partita_attiva"] = partita_sel
                salva_dati_su_disco()
                st.success("Lavagna tattica e note salvate!")
                st.rerun()

    with col_campo:
        svg_html = genera_svg_lavagna_tattica(modulo_scelto, nodi_campo, accent_hex, tema["bg_card"])
        components.html(svg_html, height=820, scrolling=False)


# =====================================================================
# 3. INSERIMENTO PARAMETRI & VOTI (2 DECIMALI + FAIR PLAY)
# =====================================================================
elif menu == "⚡ Inserimento Parametri & Voti":
    st.title("⚡ Valutazione Snella Post-Partita & Voti (2 Decimali)")
    lettura_only = is_sola_lettura()

    if not db_partite:
        st.warning("⚠️ Crea prima una partita nella sezione 'Setup Partite & Formazioni'.")
        st.stop()

    partita_sel = selettore_partita_persistente("Seleziona Partita da Analizzare", "analizza_partita")
    p_dati = db_partite[partita_sel]
    p_dati.setdefault("dati_prestazione", {})

    col_tit_sez, col_btn_reset = st.columns([3.5, 1])
    with col_tit_sez:
        st.subheader(f"Analisi Match: {partita_sel} (Risultato: {p_dati.get('risultato', 'N.D.')} | {p_dati.get('casa_trasferta', 'Casa')})")
    with col_btn_reset:
        if not lettura_only:
            st.markdown("<div style='height: 18px;'></div>", unsafe_allow_html=True)
            if st.button("🔄 Ripristina valori", use_container_width=True, key=f"btn_ripristina_valori_{partita_sel}"):
                ripristina_parametri_partita(partita_sel, p_dati, db_giocatori)
                st.success("Valori ripristinati ai dati base!")
                st.rerun()

    st.caption(
        "Modello bilanciato a **2 decimali**: scegli **Impatto partita** e **Gestione palla / duelli**, "
        "segna **Gol**, **Assist**, **Errori gravi** e le spunte **Amm.** / **Esp.** (**-1.00** espulsione, **-0.25** ammonizione)."
    )

    if lettura_only:
        righe_lettura = []
        for n, nome in p_dati.get("formazione", {}).items():
            if not nome:
                continue
            is_portiere = str(n) in ["1", "12"]
            p_g = p_dati.get("dati_prestazione", {}).get(nome, {})
            min_g = int(p_g.get("minuti", 0) or 0) if p_g else 0
            voto_g = calcola_voto(p_g, is_portiere) if (p_g and min_g > 0) else None
            bm_g = calcola_bonus_malus_2dec(p_g, is_portiere=is_portiere) if (p_g and min_g > 0) else {"totale": 0.00}
            fp = estrai_fairplay_compat(p_g)
            fp_label = []
            if fp["ammonito"]:
                fp_label.append("🟡 Amm.")
            if fp["espulso"]:
                fp_label.append("🔴 Esp. (-1.00)")

            if is_portiere:
                dp = estrai_dati_portiere_compat(p_g)
                righe_lettura.append({
                    "N°": str(n),
                    "Giocatore": nome,
                    "Fair Play": " · ".join(fp_label) if fp_label else "-",
                    "Ruolo / Area": "POR (Porta)",
                    "Minuti": f"{min_g}'",
                    "Sicurezza / Impatto": dp["sicurezza_portiere"],
                    "Parate / Palla": f"{dp['parate_decisive']} parate dec.",
                    "Gol / Gol Sub.": f"{dp['gol_subiti']} subiti",
                    "Assist": "-",
                    "Errori Gravi": dp["errori_gravi"],
                    "B/M": f"{bm_g['totale']:+.2f}" if min_g > 0 else "0.00",
                    "Voto": f"{fmt_dec2(voto_g)} / 10" if voto_g is not None else "N.D.",
                })
            else:
                ruolo_c = p_g.get("ruolo_campo") or ruolo_default_da_rosa(db_giocatori.get(nome, {}).get("ruolo", ""))
                dm = estrai_dati_movimento_compat(p_g)
                righe_lettura.append({
                    "N°": str(n),
                    "Giocatore": nome,
                    "Fair Play": " · ".join(fp_label) if fp_label else "-",
                    "Ruolo / Area": f"{ruolo_c} ({get_etichetta_area(ruolo_c)})",
                    "Minuti": f"{min_g}'",
                    "Sicurezza / Impatto": dm["impatto_partita"],
                    "Parate / Palla": dm["gestione_palla"],
                    "Gol / Gol Sub.": dm["gol_fatti"],
                    "Assist": dm["assist"],
                    "Errori Gravi": dm["errori_gravi"],
                    "B/M": f"{bm_g['totale']:+.2f}" if min_g > 0 else "0.00",
                    "Voto": f"{fmt_dec2(voto_g)} / 10" if voto_g is not None else "N.D.",
                })
        if righe_lettura:
            st.table(pd.DataFrame(righe_lettura))
        else:
            st.info("Nessun parametro disponibile per questa partita.")
    else:
        with st.form("form_inserimento_parametri"):
            st.markdown("### 🔴 TITOLARI (Maglie 1 - 11)")
            for i in range(1, 12):
                nome_g = p_dati["formazione"].get(str(i), p_dati["formazione"].get(i, ""))
                if not nome_g:
                    continue

                is_portiere = i == 1
                default_ruolo_g = ruolo_default_da_rosa(db_giocatori.get(nome_g, {}).get("ruolo", ""))
                if default_ruolo_g == "POR":
                    default_ruolo_g = "CC"
                current_vals = p_dati["dati_prestazione"].get(nome_g, {})
                fp_curr = estrai_fairplay_compat(current_vals)

                if is_portiere:
                    dp_curr = estrai_dati_portiere_compat(current_vals)
                    c_gioc, c_amm_chk, c_amm_dot, c_esp_chk, c_esp_dot = st.columns([2.2, 0.8, 0.25, 0.8, 0.25])
                    with c_gioc:
                        st.markdown(
                            f"<div style='padding-top:6px;'><strong>N° {i} — {nome_g}</strong>"
                            f"<span class='scoutai-area-badge'>Porta</span></div>",
                            unsafe_allow_html=True,
                        )
                    with c_amm_chk:
                        amm_val = st.checkbox("Amm.", value=fp_curr["ammonito"], key=f"amm_{partita_sel}_{i}")
                    with c_amm_dot:
                        col_dot_a = "#eab308" if amm_val else "rgba(148,163,184,0.22)"
                        glow_dot_a = "box-shadow:0 0 8px #eab308;" if amm_val else ""
                        st.markdown(f"<span class='scoutai-fp-dot' style='background:{col_dot_a};{glow_dot_a}'></span>", unsafe_allow_html=True)
                    with c_esp_chk:
                        esp_val = st.checkbox("Esp.", value=fp_curr["espulso"], key=f"esp_{partita_sel}_{i}")
                    with c_esp_dot:
                        col_dot_e = "#ef4444" if esp_val else "rgba(148,163,184,0.22)"
                        glow_dot_e = "box-shadow:0 0 8px #ef4444;" if esp_val else ""
                        st.markdown(f"<span class='scoutai-fp-dot' style='background:{col_dot_e};{glow_dot_e}'></span>", unsafe_allow_html=True)

                    c1, c2, c3, c4, c5, c_voto = st.columns([0.9, 1.4, 1.0, 1.0, 1.0, 1.15])
                    with c1:
                        minuti = st.number_input("Minuti", 0, 80, int(current_vals.get("minuti", 80) or 0), key=f"min_{partita_sel}_{i}")
                    with c2:
                        idx_sic = OPZIONI_SICUREZZA_PORTIERE.index(dp_curr["sicurezza_portiere"])
                        sicurezza_p = st.selectbox("Sicurezza & Uscite", OPZIONI_SICUREZZA_PORTIERE, index=idx_sic, key=f"sic_{partita_sel}_{i}")
                    with c3:
                        parate_dec = st.number_input("Parate dec.", 0, 15, int(dp_curr["parate_decisive"]), key=f"par_{partita_sel}_{i}")
                    with c4:
                        gol_sub = st.number_input("Gol subiti", 0, 15, int(dp_curr["gol_subiti"]), key=f"gsub_{partita_sel}_{i}")
                    with c5:
                        errori_p = st.number_input("Errori gravi", 0, 10, int(dp_curr["errori_gravi"]), key=f"errp_{partita_sel}_{i}")

                    temp_dict = {
                        "minuti": minuti,
                        "sicurezza_portiere": sicurezza_p,
                        "parate_decisive": parate_dec,
                        "gol_subiti": gol_sub,
                        "errori_gravi": errori_p,
                        "ammonito": bool(amm_val),
                        "espulso": bool(esp_val),
                    }
                    voto_live = calcola_voto(temp_dict, is_portiere=True)
                    bm_live = calcola_bonus_malus_2dec(temp_dict, is_portiere=True)["totale"]
                    voto_live_txt = fmt_dec2(voto_live) if voto_live is not None else "N.D."

                    with c_voto:
                        st.markdown(
                            f"<div class='scoutai-voto-box'>"
                            f"<span style='font-size: 11px; display: block; color: #a0aec0;'>VOTO LIVE (B/M {bm_live:+.2f})</span>"
                            f"<span style='font-size: 19px; font-weight: bold; color: {accent_hex};'>{voto_live_txt}</span>"
                            f"</div>",
                            unsafe_allow_html=True,
                        )
                    p_dati["dati_prestazione"][nome_g] = temp_dict
                else:
                    dm_curr = estrai_dati_movimento_compat(current_vals)
                    val_ruolo = current_vals.get("ruolo_campo", default_ruolo_g)
                    if val_ruolo not in TUTTI_RUOLI_MOVIMENTO:
                        val_ruolo = "CC"
                    area_gioco_label = get_etichetta_area(val_ruolo)

                    c_gioc, c_amm_chk, c_amm_dot, c_esp_chk, c_esp_dot, c_ruolo = st.columns([2.2, 0.75, 0.25, 0.75, 0.25, 1.0])
                    with c_gioc:
                        st.markdown(
                            f"<div style='padding-top: 6px;'><strong>N° {i} — {nome_g}</strong>"
                            f"<span class='scoutai-area-badge'>{area_gioco_label}</span></div>",
                            unsafe_allow_html=True,
                        )
                    with c_amm_chk:
                        amm_val = st.checkbox("Amm.", value=fp_curr["ammonito"], key=f"amm_{partita_sel}_{i}")
                    with c_amm_dot:
                        col_dot_a = "#eab308" if amm_val else "rgba(148,163,184,0.22)"
                        glow_dot_a = "box-shadow:0 0 8px #eab308;" if amm_val else ""
                        st.markdown(f"<span class='scoutai-fp-dot' style='background:{col_dot_a};{glow_dot_a}'></span>", unsafe_allow_html=True)
                    with c_esp_chk:
                        esp_val = st.checkbox("Esp.", value=fp_curr["espulso"], key=f"esp_{partita_sel}_{i}")
                    with c_esp_dot:
                        col_dot_e = "#ef4444" if esp_val else "rgba(148,163,184,0.22)"
                        glow_dot_e = "box-shadow:0 0 8px #ef4444;" if esp_val else ""
                        st.markdown(f"<span class='scoutai-fp-dot' style='background:{col_dot_e};{glow_dot_e}'></span>", unsafe_allow_html=True)
                    with c_ruolo:
                        idx_ruolo = TUTTI_RUOLI_MOVIMENTO.index(val_ruolo)
                        ruolo_campo = st.selectbox("Ruolo", TUTTI_RUOLI_MOVIMENTO, index=idx_ruolo, key=f"ruolo_{partita_sel}_{i}", label_visibility="collapsed")

                    c1, c2, c3, c4, c5, c6, c_voto = st.columns([0.85, 1.35, 1.35, 0.8, 0.85, 0.9, 1.15])
                    with c1:
                        minuti = st.number_input("Minuti", 0, 80, int(current_vals.get("minuti", 80) or 0), key=f"min_{partita_sel}_{i}")
                    with c2:
                        idx_imp = OPZIONI_IMPATTO_PARTITA.index(dm_curr["impatto_partita"])
                        impatto_partita = st.selectbox("Impatto partita", OPZIONI_IMPATTO_PARTITA, index=idx_imp, key=f"imp_{partita_sel}_{i}")
                    with c3:
                        idx_ges = OPZIONI_GESTIONE_PALLA.index(dm_curr["gestione_palla"])
                        gestione_palla = st.selectbox("Palla & duelli", OPZIONI_GESTIONE_PALLA, index=idx_ges, key=f"ges_{partita_sel}_{i}")
                    with c4:
                        gol_fatti = st.number_input("Gol", 0, 10, int(dm_curr["gol_fatti"]), key=f"gol_{partita_sel}_{i}")
                    with c5:
                        assist = st.number_input("Assist", 0, 10, int(dm_curr["assist"]), key=f"ass_{partita_sel}_{i}")
                    with c6:
                        errori_gravi = st.number_input("Errori gravi", 0, 10, int(dm_curr["errori_gravi"]), key=f"err_{partita_sel}_{i}")

                    temp_dict = {
                        "ruolo_campo": ruolo_campo,
                        "minuti": minuti,
                        "impatto_partita": impatto_partita,
                        "gestione_palla": gestione_palla,
                        "gol_fatti": gol_fatti,
                        "assist": assist,
                        "errori_gravi": errori_gravi,
                        "ammonito": bool(amm_val),
                        "espulso": bool(esp_val),
                    }
                    voto_live = calcola_voto(temp_dict, is_portiere=False)
                    bm_live = calcola_bonus_malus_2dec(temp_dict, is_portiere=False)["totale"]
                    voto_live_txt = fmt_dec2(voto_live) if voto_live is not None else "N.D."

                    with c_voto:
                        st.markdown(
                            f"<div class='scoutai-voto-box'>"
                            f"<span style='font-size: 11px; display: block; color: #a0aec0;'>VOTO LIVE (B/M {bm_live:+.2f})</span>"
                            f"<span style='font-size: 19px; font-weight: bold; color: {accent_hex};'>{voto_live_txt}</span>"
                            f"</div>",
                            unsafe_allow_html=True,
                        )
                    p_dati["dati_prestazione"][nome_g] = temp_dict

                st.markdown("---")

            st.markdown("### 🔵 RISERVE / PANCHINA (Maglie 12 - 20)")
            for i in range(12, 21):
                nome_g = p_dati["formazione"].get(str(i), p_dati["formazione"].get(i, ""))
                if not nome_g:
                    continue

                is_portiere = i == 12
                default_ruolo_g = ruolo_default_da_rosa(db_giocatori.get(nome_g, {}).get("ruolo", ""))
                if default_ruolo_g == "POR":
                    default_ruolo_g = "CC"
                current_vals = p_dati["dati_prestazione"].get(nome_g, {})
                fp_curr = estrai_fairplay_compat(current_vals)

                if is_portiere:
                    dp_curr = estrai_dati_portiere_compat(current_vals)
                    c_gioc, c_amm_chk, c_amm_dot, c_esp_chk, c_esp_dot = st.columns([2.2, 0.8, 0.25, 0.8, 0.25])
                    with c_gioc:
                        st.markdown(
                            f"<div style='padding-top:6px;'><strong>N° {i} — {nome_g} (Riserva)</strong>"
                            f"<span class='scoutai-area-badge'>Porta</span></div>",
                            unsafe_allow_html=True,
                        )
                    with c_amm_chk:
                        amm_val = st.checkbox("Amm.", value=fp_curr["ammonito"], key=f"amm_res_{partita_sel}_{i}")
                    with c_amm_dot:
                        col_dot_a = "#eab308" if amm_val else "rgba(148,163,184,0.22)"
                        glow_dot_a = "box-shadow:0 0 8px #eab308;" if amm_val else ""
                        st.markdown(f"<span class='scoutai-fp-dot' style='background:{col_dot_a};{glow_dot_a}'></span>", unsafe_allow_html=True)
                    with c_esp_chk:
                        esp_val = st.checkbox("Esp.", value=fp_curr["espulso"], key=f"esp_res_{partita_sel}_{i}")
                    with c_esp_dot:
                        col_dot_e = "#ef4444" if esp_val else "rgba(148,163,184,0.22)"
                        glow_dot_e = "box-shadow:0 0 8px #ef4444;" if esp_val else ""
                        st.markdown(f"<span class='scoutai-fp-dot' style='background:{col_dot_e};{glow_dot_e}'></span>", unsafe_allow_html=True)

                    c1, c2, c3, c4, c5, c_voto = st.columns([0.9, 1.4, 1.0, 1.0, 1.0, 1.15])
                    with c1:
                        minuti = st.number_input("Min sub", 0, 80, int(current_vals.get("minuti", 0) or 0), key=f"min_res_{partita_sel}_{i}")
                    with c2:
                        idx_sic = OPZIONI_SICUREZZA_PORTIERE.index(dp_curr["sicurezza_portiere"])
                        sicurezza_p = st.selectbox("Sicurezza & Uscite", OPZIONI_SICUREZZA_PORTIERE, index=idx_sic, key=f"sic_res_{partita_sel}_{i}")
                    with c3:
                        parate_dec = st.number_input("Parate dec.", 0, 15, int(dp_curr["parate_decisive"]), key=f"par_res_{partita_sel}_{i}")
                    with c4:
                        gol_sub = st.number_input("Gol subiti", 0, 15, int(dp_curr["gol_subiti"]), key=f"gsub_res_{partita_sel}_{i}")
                    with c5:
                        errori_p = st.number_input("Errori gravi", 0, 10, int(dp_curr["errori_gravi"]), key=f"errp_res_{partita_sel}_{i}")

                    temp_dict_res = {
                        "minuti": minuti,
                        "sicurezza_portiere": sicurezza_p,
                        "parate_decisive": parate_dec,
                        "gol_subiti": gol_sub,
                        "errori_gravi": errori_p,
                        "ammonito": bool(amm_val),
                        "espulso": bool(esp_val),
                    }
                    voto_live_res = calcola_voto(temp_dict_res, is_portiere=True)
                    bm_live_res = calcola_bonus_malus_2dec(temp_dict_res, is_portiere=True)["totale"]
                    voto_live_res_txt = fmt_dec2(voto_live_res) if voto_live_res is not None else "N.D."

                    with c_voto:
                        st.markdown(
                            f"<div class='scoutai-voto-box'>"
                            f"<span style='font-size: 11px; display: block; color: #a0aec0;'>VOTO LIVE (B/M {bm_live_res:+.2f})</span>"
                            f"<span style='font-size: 19px; font-weight: bold; color: {accent_hex};'>{voto_live_res_txt}</span>"
                            f"</div>",
                            unsafe_allow_html=True,
                        )
                    p_dati["dati_prestazione"][nome_g] = temp_dict_res
                else:
                    dm_curr = estrai_dati_movimento_compat(current_vals)
                    val_ruolo = current_vals.get("ruolo_campo", default_ruolo_g)
                    if val_ruolo not in TUTTI_RUOLI_MOVIMENTO:
                        val_ruolo = "CC"
                    area_gioco_label = get_etichetta_area(val_ruolo)

                    c_gioc, c_amm_chk, c_amm_dot, c_esp_chk, c_esp_dot, c_ruolo = st.columns([2.2, 0.75, 0.25, 0.75, 0.25, 1.0])
                    with c_gioc:
                        st.markdown(
                            f"<div style='padding-top: 6px;'><strong>N° {i} — {nome_g} (Riserva)</strong>"
                            f"<span class='scoutai-area-badge'>{area_gioco_label}</span></div>",
                            unsafe_allow_html=True,
                        )
                    with c_amm_chk:
                        amm_val = st.checkbox("Amm.", value=fp_curr["ammonito"], key=f"amm_res_{partita_sel}_{i}")
                    with c_amm_dot:
                        col_dot_a = "#eab308" if amm_val else "rgba(148,163,184,0.22)"
                        glow_dot_a = "box-shadow:0 0 8px #eab308;" if amm_val else ""
                        st.markdown(f"<span class='scoutai-fp-dot' style='background:{col_dot_a};{glow_dot_a}'></span>", unsafe_allow_html=True)
                    with c_esp_chk:
                        esp_val = st.checkbox("Esp.", value=fp_curr["espulso"], key=f"esp_res_{partita_sel}_{i}")
                    with c_esp_dot:
                        col_dot_e = "#ef4444" if esp_val else "rgba(148,163,184,0.22)"
                        glow_dot_e = "box-shadow:0 0 8px #ef4444;" if esp_val else ""
                        st.markdown(f"<span class='scoutai-fp-dot' style='background:{col_dot_e};{glow_dot_e}'></span>", unsafe_allow_html=True)
                    with c_ruolo:
                        idx_ruolo = TUTTI_RUOLI_MOVIMENTO.index(val_ruolo)
                        ruolo_campo = st.selectbox("Ruolo", TUTTI_RUOLI_MOVIMENTO, index=idx_ruolo, key=f"ruolo_res_{partita_sel}_{i}", label_visibility="collapsed")

                    c1, c2, c3, c4, c5, c6, c_voto = st.columns([0.85, 1.35, 1.35, 0.8, 0.85, 0.9, 1.15])
                    with c1:
                        minuti = st.number_input("Min sub", 0, 80, int(current_vals.get("minuti", 0) or 0), key=f"min_res_{partita_sel}_{i}")
                    with c2:
                        idx_imp = OPZIONI_IMPATTO_PARTITA.index(dm_curr["impatto_partita"])
                        impatto_partita = st.selectbox("Impatto partita", OPZIONI_IMPATTO_PARTITA, index=idx_imp, key=f"imp_res_{partita_sel}_{i}")
                    with c3:
                        idx_ges = OPZIONI_GESTIONE_PALLA.index(dm_curr["gestione_palla"])
                        gestione_palla = st.selectbox("Palla & duelli", OPZIONI_GESTIONE_PALLA, index=idx_ges, key=f"ges_res_{partita_sel}_{i}")
                    with c4:
                        gol_fatti = st.number_input("Gol", 0, 10, int(dm_curr["gol_fatti"]), key=f"gol_res_{partita_sel}_{i}")
                    with c5:
                        assist = st.number_input("Assist", 0, 10, int(dm_curr["assist"]), key=f"ass_res_{partita_sel}_{i}")
                    with c6:
                        errori_gravi = st.number_input("Errori gravi", 0, 10, int(dm_curr["errori_gravi"]), key=f"err_res_{partita_sel}_{i}")

                    temp_dict_res = {
                        "ruolo_campo": ruolo_campo,
                        "minuti": minuti,
                        "impatto_partita": impatto_partita,
                        "gestione_palla": gestione_palla,
                        "gol_fatti": gol_fatti,
                        "assist": assist,
                        "errori_gravi": errori_gravi,
                        "ammonito": bool(amm_val),
                        "espulso": bool(esp_val),
                    }
                    voto_live_res = calcola_voto(temp_dict_res, is_portiere=False)
                    bm_live_res = calcola_bonus_malus_2dec(temp_dict_res, is_portiere=False)["totale"]
                    voto_live_res_txt = fmt_dec2(voto_live_res) if voto_live_res is not None else "N.D."

                    with c_voto:
                        st.markdown(
                            f"<div class='scoutai-voto-box'>"
                            f"<span style='font-size: 11px; display: block; color: #a0aec0;'>VOTO LIVE (B/M {bm_live_res:+.2f})</span>"
                            f"<span style='font-size: 19px; font-weight: bold; color: {accent_hex};'>{voto_live_res_txt}</span>"
                            f"</div>",
                            unsafe_allow_html=True,
                        )
                    p_dati["dati_prestazione"][nome_g] = temp_dict_res

                st.markdown("---")

            if st.form_submit_button("💾 Salva Valutazioni e Calcola Voti"):
                st.session_state["partita_attiva"] = partita_sel
                salva_dati_su_disco()
                st.success("Valutazioni salvate e voti aggiornati a 2 decimali!")
                st.rerun()

        st.divider()
        st.subheader("📄 Esportazione Report")
        col_pdf, col_csv = st.columns(2)
        with col_pdf:
            if REPORTLAB_AVAILABLE:
                if st.button("📄 Genera Report PDF Partita"):
                    pdf_path = genera_pdf_partita(partita_sel, p_dati, db_giocatori, accent_hex)
                    if pdf_path and os.path.exists(pdf_path):
                        with open(pdf_path, "rb") as f:
                            st.download_button("Scarica PDF Ufficiale", f, file_name=pdf_path, mime="application/pdf")
            else:
                st.info("ℹ️ Modulo PDF disabilitato (ReportLab non installato). Usa l'export CSV.")
        with col_csv:
            righe_csv = []
            for n, nome in p_dati.get("formazione", {}).items():
                if not nome:
                    continue
                is_portiere = str(n) in ["1", "12"]
                p_dati_g = p_dati.get("dati_prestazione", {}).get(nome, {})
                voto = calcola_voto(p_dati_g, is_portiere)
                bm_g = calcola_bonus_malus_2dec(p_dati_g, is_portiere=is_portiere)
                fp = estrai_fairplay_compat(p_dati_g)
                if is_portiere:
                    dp = estrai_dati_portiere_compat(p_dati_g)
                    righe_csv.append({
                        "Numero": n,
                        "Giocatore": nome,
                        "Area": "Porta",
                        "Minuti": p_dati_g.get("minuti", 0),
                        "Sicurezza": dp["sicurezza_portiere"],
                        "Parate Decisive": dp["parate_decisive"],
                        "Gol Subiti": dp["gol_subiti"],
                        "Errori Gravi": dp["errori_gravi"],
                        "Ammonito": "Si" if fp["ammonito"] else "No",
                        "Espulso": "Si" if fp["espulso"] else "No",
                        "Bonus/Malus": fmt_dec2(bm_g["totale"]),
                        "Voto": fmt_dec2(voto) if voto is not None else "N.D.",
                    })
                else:
                    ruolo_c = p_dati_g.get("ruolo_campo") or ruolo_default_da_rosa(db_giocatori.get(nome, {}).get("ruolo", ""))
                    dm = estrai_dati_movimento_compat(p_dati_g)
                    righe_csv.append({
                        "Numero": n,
                        "Giocatore": nome,
                        "Ruolo": ruolo_c,
                        "Area": get_etichetta_area(ruolo_c),
                        "Minuti": p_dati_g.get("minuti", 0),
                        "Impatto Partita": dm["impatto_partita"],
                        "Palla & Duelli": dm["gestione_palla"],
                        "Gol": dm["gol_fatti"],
                        "Assist": dm["assist"],
                        "Errori Gravi": dm["errori_gravi"],
                        "Ammonito": "Si" if fp["ammonito"] else "No",
                        "Espulso": "Si" if fp["espulso"] else "No",
                        "Bonus/Malus": fmt_dec2(bm_g["totale"]),
                        "Voto": fmt_dec2(voto) if voto is not None else "N.D.",
                    })
            df_match = pd.DataFrame(righe_csv)
            if not df_match.empty:
                st.download_button(
                    "📊 Esporta CSV Match",
                    df_match.to_csv(index=False).encode("utf-8"),
                    file_name=f"Match_{partita_sel}.csv",
                    mime="text/csv",
                )


# =====================================================================
# 4. VIDEO ANALISI
# =====================================================================
elif menu == "🎥 Video Analisi":
    st.title("🎥 Video Analisi & Streaming Partita")
    lettura_only = is_sola_lettura()

    if not db_partite:
        st.warning("⚠️ Crea prima una partita nella sezione 'Setup Partite & Formazioni'.")
        st.stop()

    partita_sel = selettore_partita_persistente("Seleziona Partita per la Video Analisi", "video_partita")
    p_info = db_partite[partita_sel]
    p_info.setdefault("youtube_link", "")

    if not lettura_only:
        col_link, col_btn = st.columns([3.5, 1.2])
        with col_link:
            link_inserito = st.text_input(
                "Link YouTube Partita",
                value=p_info.get("youtube_link", ""),
                placeholder="https://www.youtube.com/watch?v=...",
                label_visibility="collapsed",
                key=f"yt_input_{partita_sel}",
            )
        with col_btn:
            if st.button("📥 Carica Video", use_container_width=True, key=f"btn_carica_video_{partita_sel}"):
                link_pulito = (link_inserito or "").strip()
                p_info["youtube_link"] = link_pulito
                st.session_state["partita_attiva"] = partita_sel
                salva_dati_su_disco()
                if estrai_youtube_id(link_pulito):
                    st.success("Video caricato e link salvato!")
                else:
                    st.warning("Link salvato, ma non sembra un URL YouTube valido.")
                st.rerun()

    yt_id = estrai_youtube_id(p_info.get("youtube_link", ""))
    if yt_id:
        embed_url = f"https://www.youtube.com/embed/{yt_id}"
        st.markdown(f"""
            <div style="width:100%;margin:0 auto;border-radius:{radius_px}px;overflow:hidden;border:1px solid {glow_border_rgba};box-shadow:{box_shadow_glow};background-color:{tema['bg_card']};">
                <div style="position:relative;width:100%;aspect-ratio:16/9;">
                    <iframe src="{embed_url}" title="Video Analisi" style="position:absolute;top:0;left:0;width:100%;height:100%;border:0;" allowfullscreen></iframe>
                </div>
            </div>
        """, unsafe_allow_html=True)
    else:
        st.markdown(f"""
            <div class="scoutai-video-empty" style="width:100%;height:260px;">
                <span style="font-size:36px;margin-bottom:8px;">📺</span>
                <p style="color:#a0aec0;margin:0;font-size:15px;">Nessun video caricato o link YouTube non valido.</p>
            </div>
        """, unsafe_allow_html=True)


# =====================================================================
# 4B. ALTRI VIDEO
# =====================================================================
elif menu == "🎬 Altri Video":
    st.title("🎬 Altri Video")
    lettura_only = is_sola_lettura()
    categorie_disp = st.session_state.get("categorie_video") or ["Generale"]
    altri_video_lista = st.session_state.get("altri_video") or []

    if not lettura_only:
        with st.expander("➕ Aggiungi Nuovo Video YouTube", expanded=len(altri_video_lista) == 0):
            with st.form("form_aggiungi_altro_video"):
                c_tit, c_cat = st.columns([1.4, 1.0])
                with c_tit:
                    v_titolo = st.text_input("Titolo Video")
                with c_cat:
                    v_cat = st.selectbox("Categoria", options=categorie_disp, index=0)
                v_url = st.text_input("Link YouTube")
                v_desc = st.text_input("Nota breve (opzionale)")
                if st.form_submit_button("💾 Salva Video", use_container_width=True):
                    yt_id_new = estrai_youtube_id((v_url or "").strip())
                    if not v_titolo.strip() or not yt_id_new:
                        st.error("Inserisci titolo e link YouTube valido.")
                    else:
                        altri_video_lista.append({
                            "id": f"vid_{int(time.time() * 1000)}_{len(altri_video_lista)}",
                            "titolo": v_titolo.strip(),
                            "categoria": v_cat,
                            "url": v_url.strip(),
                            "yt_id": yt_id_new,
                            "nota": (v_desc or "").strip(),
                        })
                        st.session_state["altri_video"] = altri_video_lista
                        salva_dati_su_disco()
                        st.success("Video aggiunto!")
                        st.rerun()

    st.divider()
    filtro_cat = st.selectbox("Filtra per Categoria", options=["Tutte le categorie"] + categorie_disp, key="filtro_cat_altri_video")
    video_filtrati = [v for v in altri_video_lista if filtro_cat == "Tutte le categorie" or v.get("categoria") == filtro_cat]

    if not video_filtrati:
        st.info("Nessun video presente.")
    else:
        cols_grid = st.columns(3)
        for idx_v, vid in enumerate(video_filtrati):
            with cols_grid[idx_v % 3]:
                yt_v = vid.get("yt_id") or estrai_youtube_id(vid.get("url", ""))
                thumb_url = f"https://img.youtube.com/vi/{yt_v}/hqdefault.jpg" if yt_v else ""
                st.markdown(f"""
                <div class="scoutai-box" style="padding:12px;margin-bottom:10px;">
                    <img src="{thumb_url}" alt="{vid.get('titolo', '')}" style="width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:8px;margin-bottom:8px;" />
                    <div style="font-weight:700;font-size:15px;">{vid.get('titolo', 'Video')}</div>
                    <div style="font-size:12px;color:#94a3b8;">{vid.get('categoria', 'Generale')} · {vid.get('nota', '')}</div>
                </div>
                """, unsafe_allow_html=True)
                if yt_v:
                    st.markdown(f"[▶️ Apri su YouTube](https://www.youtube.com/watch?v={yt_v})")


# =====================================================================
# 5. RIEPILOGO SQUADRA & GIOCATORI
# =====================================================================
elif menu == "📈 Riepilogo Squadra":
    st.title("📈 Riepilogo Squadra & Statistiche Stagionali")
    partite_ordinate = sorted(db_partite.items(), key=lambda item: parse_data_partita(item[1].get("data", "01/01/2026")))

    righe_sq = []
    voti_stag = []
    for p_nome, p_val in partite_ordinate:
        voti_m = []
        for n, nome in p_val.get("formazione", {}).items():
            if not nome:
                continue
            d_p = p_val.get("dati_prestazione", {}).get(nome, {})
            if d_p and int(d_p.get("minuti", 0) or 0) > 0:
                v_g = calcola_voto(d_p, str(n) in ["1", "12"])
                if v_g is not None:
                    voti_m.append(v_g)
        media_m = round(sum(voti_m) / len(voti_m), 2) if voti_m else None
        if media_m is not None:
            voti_stag.append(media_m)
        righe_sq.append({
            "Partita": p_nome,
            "Data": p_val.get("data", "N.D."),
            "Risultato": p_val.get("risultato", "N.D."),
            "Media Squadra": f"{fmt_dec2(media_m)} / 10" if media_m is not None else "N.D.",
        })

    c1, c2 = st.columns(2)
    c1.metric("Media Stagionale Squadra", f"{fmt_dec2(round(sum(voti_stag) / len(voti_stag), 2))} / 10" if voti_stag else "N.D.")
    mvp_s = calcola_mvp_stagione(db_partite, db_giocatori)
    c2.metric("MVP Stagione", ", ".join(x["nome"] for x in mvp_s) if mvp_s else "N.D.")

    if righe_sq:
        st.table(pd.DataFrame(righe_sq))

    st.divider()
    st.subheader("👤 Scheda Giocatore")
    nomi_rosa = list(db_giocatori.keys()) or ["Nessun Giocatore"]
    gioc_sel = st.selectbox("Seleziona Giocatore", nomi_rosa, key="riep_sel_gioc")
    st_g = calcola_statistiche_stagionali_giocatore(gioc_sel, db_partite, db_giocatori)

    g1, g2, g3, g4 = st.columns(4)
    g1.metric("Presenze", st_g["presenze"])
    g2.metric("Minuti", f"{st_g['minuti']}'")
    g3.metric("Media Voto", f"{fmt_dec2(st_g['media_voto'])} / 10" if st_g["media_voto"] is not None else "N.D.")
    g4.metric("Bonus/Malus", f"{st_g['totale_bm']:+.2f}")


# =====================================================================
# 6. CONFRONTO GIOCATORI
# =====================================================================
elif menu == "⚖️ Confronto Giocatori":
    st.title("⚖️ Confronto Diretto Tra Due Giocatori")
    nomi_rosa = list(db_giocatori.keys())
    if len(nomi_rosa) < 2:
        st.warning("Servono almeno 2 giocatori in rosa.")
        st.stop()

    c_a, c_b = st.columns(2)
    with c_a:
        ga = st.selectbox("Giocatore A", nomi_rosa, index=0, key="comp_a")
    with c_b:
        gb = st.selectbox("Giocatore B", nomi_rosa, index=1, key="comp_b")

    sa = calcola_statistiche_stagionali_giocatore(ga, db_partite, db_giocatori)
    sb = calcola_statistiche_stagionali_giocatore(gb, db_partite, db_giocatori)

    tab_comp = pd.DataFrame([
        {"Parametro": "Presenze", ga: sa["presenze"], gb: sb["presenze"]},
        {"Parametro": "Minuti", ga: f"{sa['minuti']}'", gb: f"{sb['minuti']}'"},
        {"Parametro": "Media Voto", ga: fmt_dec2(sa["media_voto"]), gb: fmt_dec2(sb["media_voto"])},
        {"Parametro": "Bonus/Malus", ga: f"{sa['totale_bm']:+.2f}", gb: f"{sb['totale_bm']:+.2f}"},
        {"Parametro": "Gol", ga: sa["gol"], gb: sb["gol"]},
        {"Parametro": "Assist", ga: sa["assist"], gb: sb["assist"]},
        {"Parametro": "Errori Gravi", ga: sa["errori"], gb: sb["errori"]},
    ])
    st.table(tab_comp)


# =====================================================================
# 7. GRAFICI & ANALISI VISIVA
# =====================================================================
elif menu == "📊 Grafici & Analisi Visiva":
    st.title("📊 Grafici & Analisi Visiva")
    partite_ordinate = sorted(db_partite.items(), key=lambda item: parse_data_partita(item[1].get("data", "01/01/2026")))
    rows = []
    for idx, (p_nome, p_val) in enumerate(partite_ordinate, start=1):
        voti_m = [
            calcola_voto(p_val.get("dati_prestazione", {}).get(nome, {}), str(n) in ["1", "12"])
            for n, nome in p_val.get("formazione", {}).items()
            if nome and int(p_val.get("dati_prestazione", {}).get(nome, {}).get("minuti", 0) or 0) > 0
        ]
        voti_m = [v for v in voti_m if v is not None]
        if voti_m:
            rows.append({"Ordine": idx, "Partita": p_nome, "Voto Medio": round(sum(voti_m) / len(voti_m), 2)})

    if rows:
        df_c = pd.DataFrame(rows)
        chart = (
            alt.Chart(df_c)
            .mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6, color=accent_hex)
            .encode(
                x=alt.X("Partita:N", sort=alt.EncodingSortField(field="Ordine", order="ascending")),
                y=alt.Y("Voto Medio:Q", scale=alt.Scale(domain=[0, 10])),
                tooltip=["Partita", "Voto Medio"],
            )
            .properties(height=300)
        )
        st.altair_chart(chart, use_container_width=True)
    else:
        st.info("Nessun voto disponibile per il grafico.")


# =====================================================================
# 8. MVP
# =====================================================================
elif menu == "🏅 MVP":
    st.title("🏅 MVP - Most Valuable Player")
    mvp_s = calcola_mvp_stagione(db_partite, db_giocatori)
    st.subheader("👑 MVP Stagionale")
    if mvp_s:
        for m in mvp_s:
            st.markdown(f"<div class='scoutai-box'><strong>{m['nome']}</strong> ({m['ruolo']}) · Media: <strong>{fmt_dec2(m['media_voto'])}/10</strong> · B/M: <strong>{m['bm_totale']:+.2f}</strong></div>", unsafe_allow_html=True)
    else:
        st.info("Nessun MVP stagionale disponibile.")

    if db_partite:
        st.divider()
        st.subheader("🏆 Podio MVP Partita")
        p_mvp = selettore_partita_persistente("Partita", "mvp_p")
        podio = calcola_top3_mvp_partita(db_partite[p_mvp], db_partite, db_giocatori)
        if podio:
            st.table(pd.DataFrame([
                {
                    "Pos.": item["posizione"],
                    "N°": item["maglia"],
                    "Giocatore": item["nome"],
                    "Ruolo": item["ruolo"],
                    "Voto": f"{fmt_dec2(item['voto'])}/10",
                    "B/M": f"{item['bm_totale']:+.2f}",
                }
                for item in podio
            ]))


# =====================================================================
# 8B. FAIR PLAY
# =====================================================================
elif menu == "🟨 Fair Play":
    st.title("🟨 Fair Play · Ammonizioni & Espulsioni")
    righe_fp = []
    for nome_g, info_g in db_giocatori.items():
        st_g = calcola_statistiche_stagionali_giocatore(nome_g, db_partite, db_giocatori)
        righe_fp.append({
            "Giocatore": nome_g,
            "Ruolo": info_g.get("ruolo", "-"),
            "🟡 Ammonizioni": st_g["ammonizioni"],
            "🔴 Espulsioni": st_g["espulsioni"],
        })
    st.table(pd.DataFrame(righe_fp))


# =====================================================================
# 8C. AREE DI MIGLIORAMENTO (BILANCIATA: RAGAZZI + ADMIN)
# =====================================================================
elif menu == "🎯 Aree di miglioramento":
    st.title("🎯 Aree di Miglioramento · Squadra & Ruoli")
    st.caption(
        "Analisi bilanciata che incrocia **priorità collettiva**, **ruolo in campo** e **confronto Stagione / Singola Gara**."
    )

    if not db_partite:
        st.warning("⚠️ Nessuna partita disponibile.")
        st.stop()

    c_amb, c_gara = st.columns([1.0, 1.3])
    with c_amb:
        ambito = st.radio("Ambito di analisi", ["Tutta la Stagione", "Singola Partita"], horizontal=True, key="mig_ambito")
    with c_gara:
        if ambito == "Singola Partita":
            p_mig = selettore_partita_persistente("Partita di riferimento", "mig_partita")
        else:
            p_mig = None
            st.caption("Analisi aggregata su tutte le partite registrate.")

    rep_sq = analizza_aree_miglioramento_squadra(db_partite, db_giocatori, partita_filtrata=p_mig)

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Media Squadra", f"{fmt_dec2(rep_sq['media_globale'])} / 10" if rep_sq["media_globale"] is not None else "N.D.")
    k2.metric("Gol / Assist", f"{rep_sq['gol_fatti']} / {rep_sq['assist']}")
    k3.metric("Errori Gravi", rep_sq["errori"])
    k4.metric("Cartellini (🟡/🔴)", f"{rep_sq['ammonizioni']} / {rep_sq['espulsioni']}")

    st.divider()
    st.subheader("🚦 Priorità di Intervento Collettivo")
    for idx_a, area_item in enumerate(rep_sq["aree"], start=1):
        stato_lbl = area_item["stato"]
        col_badge = "#ef4444" if stato_lbl == "Critico" else ("#f59e0b" if stato_lbl == "Da affinare" else accent_hex)
        st.markdown(f"""
        <div class="scoutai-box" style="border-left:5px solid {col_badge};margin-bottom:12px;">
            <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;">
                <div style="font-size:16px;font-weight:700;">
                    #{idx_a} · {area_item['area']}
                    <span class="scoutai-area-badge" style="color:{col_badge} !important;border-color:{col_badge};">
                        {stato_lbl} · Priorità {area_item['priorita_score']:.0f}/100
                    </span>
                </div>
                <div style="font-size:13px;color:#cbd5e1;"><strong>{area_item['indicatore']}</strong></div>
            </div>
            <div style="margin-top:8px;font-size:14px;">💡 <strong>Focus allenamento:</strong> {area_item['suggerimento']}</div>
        </div>
        """, unsafe_allow_html=True)

    st.divider()
    st.subheader("🧭 Focus Individuale per Ruolo in Campo")
    nomi_rosa = list(db_giocatori.keys())
    if nomi_rosa:
        g_mig = st.selectbox("Seleziona Giocatore", nomi_rosa, key="mig_sel_gioc")
        sch_g = analizza_giocatore_per_ruolo(g_mig, db_partite, db_giocatori, partita_filtrata=p_mig)
        forza_txt = f" · Punti di forza: <strong>{', '.join(sch_g['punti_forza'])}</strong>" if sch_g["punti_forza"] else ""
        st.markdown(f"""
        <div class="scoutai-box" style="margin-bottom:12px;">
            <div style="font-size:17px;font-weight:700;">
                {g_mig} <span class="scoutai-area-badge">{sch_g['ruolo_principale']} · {sch_g['area_principale']}</span>
            </div>
            <div style="font-size:13px;color:#cbd5e1;margin-top:6px;">
                Media: <strong>{fmt_dec2(sch_g['media_voto']) + ' / 10' if sch_g['media_voto'] is not None else 'N.D.'}</strong> ·
                Minuti: <strong>{sch_g['minuti']}'</strong>{forza_txt}
            </div>
        </div>
        """, unsafe_allow_html=True)
        st.table(pd.DataFrame([
            {"Area Focus": pt["focus"], "Rilevazione": pt["dettaglio"], "Indicazione Pratica": pt["consiglio"]}
            for pt in sch_g["punti_miglioramento"]
        ]))


# =====================================================================
# 9. GESTIONE ROSA
# =====================================================================
elif menu == "👤 Gestione Rosa":
    st.title("👤 Gestione Rosa Giocatori")
    lettura_only = is_sola_lettura()

    if lettura_only:
        for nome_g, info_g in db_giocatori.items():
            st.markdown(f"**{nome_g}** — {info_g.get('ruolo', '-')}")
    else:
        with st.form("form_add_rosa"):
            nome_n = st.text_input("Nome Giocatore").strip()
            ruolo_n = st.selectbox("Ruolo", ["Portiere (POR)", "Difensore Centrale (DC)", "Terzino (TS/TD)", "Centrocampista (CC)", "Esterno (EST)", "Attaccante (ATT)", "Riserva / Jolly"])
            if st.form_submit_button("💾 Aggiungi alla Rosa") and nome_n:
                if nome_n not in db_giocatori:
                    db_giocatori[nome_n] = {"ruolo": ruolo_n, "partite": {}, "foto_path": None}
                    salva_dati_su_disco()
                    st.success(f"{nome_n} aggiunto!")
                    st.rerun()


# =====================================================================
# 10. EDITOR GRAFICA
# =====================================================================
elif menu == "🎨 Editor Grafica":
    st.title("🎨 Editor Grafica & Personalizzazione UI")
    if is_sola_lettura():
        st.info("In modalità Ragazzi la grafica è in sola lettura.")
    else:
        cols_p = st.columns(len(PRESET_TEMI))
        for idx, (nome_preset, dati_preset) in enumerate(PRESET_TEMI.items()):
            with cols_p[idx]:
                if st.button(nome_preset, key=f"preset_{idx}"):
                    st.session_state["ui_theme"] = dati_preset.copy()
                    salva_dati_su_disco()
                    st.rerun()


# =====================================================================
# 11. PANNELLO ADMIN
# =====================================================================
elif menu == "🛡️ Pannello Admin":
    if not st.session_state["is_admin"]:
        st.error("⛔ Accesso riservato agli Admin.")
        st.stop()

    st.title("🛡️ Pannello Amministratore")
    read_only_new = st.toggle("Modalità Sola Lettura per i Ragazzi", value=bool(auth_cfg.get("read_only_boys", True)))
    sezioni_rag_new = st.multiselect(
        "Sezioni visibili ai Ragazzi",
        options=TUTTE_LE_SCHEDE_APP,
        default=[s for s in auth_cfg.get("sezioni_ragazzi", SEZIONI_RAGAZZI_DEFAULT) if s in TUTTE_LE_SCHEDE_APP],
    )
    nuove_schede, appl_admin = render_controllo_schede_ui(key_prefix="admin_panel")

    if st.button("💾 Salva Impostazioni Admin", use_container_width=True):
        auth_cfg["read_only_boys"] = bool(read_only_new)
        auth_cfg["sezioni_ragazzi"] = sezioni_rag_new if sezioni_rag_new else ["🏠 Home"]
        auth_cfg["schede_attive"] = nuove_schede
        auth_cfg["applica_nascoste_ad_admin"] = appl_admin
        salva_dati_su_disco()
        st.success("Impostazioni salvate e sincronizzate su GitHub!")
        st.rerun()
