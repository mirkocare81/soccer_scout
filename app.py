import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import altair as alt
import time
import os
import json
import re
import base64
import hashlib
import requests
from datetime import datetime

# Import protetto di ReportLab (se non installato, l'app non va in crash)
try:
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, Spacer, Image as RLImage
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib import colors
    REPORTLAB_AVAILABLE = True
except ImportError:
    REPORTLAB_AVAILABLE = False

try:
    from PIL import Image as PILImage
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

# =====================================================================
# CONFIGURAZIONE PAGINA STREAMLIT
# =====================================================================
st.set_page_config(
    page_title="ScoutAI - Match Analysis & Formations",
    page_icon="⚽",
    layout="wide",
    initial_sidebar_state="expanded"
)

# =====================================================================
# COSTANTI RUOLI, AREE DI GIOCO, PESI xG, PARAMETRI SNELLI & UTENTI HOME
# =====================================================================
RUOLI_DIFENSORI = ["TS", "DC", "TD"]
RUOLI_CENTROCAMPISTI = ["CDC", "CC", "TQ"]
RUOLI_ATTACCANTI = ["AS", "AT", "AD"]
TUTTI_RUOLI_MOVIMENTO = RUOLI_DIFENSORI + RUOLI_CENTROCAMPISTI + RUOLI_ATTACCANTI

PESI_XG_DEFAULT = {
    "area": 0.18,
    "fuori": 0.05,
    "rigori": 0.76,
}

OPZIONI_IMPATTO_PARTITA = ["Decisivo", "Positivo", "Ordinato", "Sottotono", "In difficoltà"]
DELTA_IMPATTO_PARTITA = {
    "Decisivo": 0.90,
    "Positivo": 0.50,
    "Ordinato": 0.10,
    "Sottotono": -0.40,
    "In difficoltà": -0.80,
}
SCALA_IMPATTO_PARTITA = {
    "Decisivo": 2.00,
    "Positivo": 1.00,
    "Ordinato": 0.00,
    "Sottotono": -1.00,
    "In difficoltà": -2.00,
}

OPZIONI_GESTIONE_PALLA = ["Dominante", "Pulita", "Altalenante", "Imprecisa"]
DELTA_GESTIONE_PALLA = {
    "Dominante": 0.60,
    "Pulita": 0.30,
    "Altalenante": -0.10,
    "Imprecisa": -0.50,
}
SCALA_GESTIONE_PALLA = {
    "Dominante": 2.00,
    "Pulita": 1.00,
    "Altalenante": -0.50,
    "Imprecisa": -2.00,
}

OPZIONI_SICUREZZA_PORTIERE = ["Dominante", "Affidabile", "Altalenante", "Insicuro"]
DELTA_SICUREZZA_PORTIERE = {
    "Dominante": 0.70,
    "Affidabile": 0.30,
    "Altalenante": -0.20,
    "Insicuro": -0.70,
}
SCALA_SICUREZZA_PORTIERE = {
    "Dominante": 2.00,
    "Affidabile": 1.00,
    "Altalenante": -0.50,
    "Insicuro": -2.00,
}

# Pesi per area di gioco (Difesa, Centrocampo, Attacco)
PESI_AREA_GIOCO = {
    "DIFENSORE": {
        "etichetta": "Difesa",
        "impatto": 1.40,
        "gestione": 1.50,
        "assist": 0.80,
        "errori": 1.40,
    },
    "CENTROCAMPISTA": {
        "etichetta": "Centrocampo",
        "impatto": 1.30,
        "gestione": 1.40,
        "assist": 1.10,
        "errori": 1.20,
    },
    "ATTACCANTE": {
        "etichetta": "Attacco",
        "impatto": 1.40,
        "gestione": 0.80,
        "assist": 1.30,
        "errori": 0.80,
    },
}

TUTTE_LE_SCHEDE_APP = [
    "📋 Setup Partite & Formazioni",
    "⚡ Inserimento Parametri & Voti",
    "🎯 Expected Goals (xG)",
    "🎥 Video Analisi",
    "🎬 Altri Video",
    "📈 Riepilogo Squadra",
    "⚖️ Confronto Giocatori",
    "📊 Grafici & Analisi Visiva",
    "🏅 MVP",
    "🟨 Fair Play",
    "👤 Gestione Rosa",
    "🎨 Editor Grafica",
]

UTENTI_EXTRA_HOME = ["Mr Fabio", "Mirko", "Mr. Alessandro"]


def fmt_dec2(val):
    """Formatta un valore numerico con esattamente 2 decimali."""
    try:
        return f"{float(val):.2f}"
    except Exception:
        return "0.00"


def normalizza_pesi_xg(pesi_raw=None):
    """Restituisce i pesi xG normalizzati (area, fuori, rigori)."""
    src = pesi_raw if isinstance(pesi_raw, dict) else {}
    try:
        p_area = float(src.get("area", PESI_XG_DEFAULT["area"]))
    except Exception:
        p_area = PESI_XG_DEFAULT["area"]
    try:
        p_fuori = float(src.get("fuori", PESI_XG_DEFAULT["fuori"]))
    except Exception:
        p_fuori = PESI_XG_DEFAULT["fuori"]
    try:
        p_rigori = float(src.get("rigori", PESI_XG_DEFAULT["rigori"]))
    except Exception:
        p_rigori = PESI_XG_DEFAULT["rigori"]

    return {
        "area": round(max(0.0, p_area), 2),
        "fuori": round(max(0.0, p_fuori), 2),
        "rigori": round(max(0.0, p_rigori), 2),
    }


def ottieni_pesi_xg_attivi():
    """Restituisce i pesi xG attualmente salvati nello stato/database."""
    pesi_st = st.session_state.get("pesi_xg")
    if isinstance(pesi_st, dict):
        norm = normalizza_pesi_xg(pesi_st)
        st.session_state["pesi_xg"] = norm
        return norm
    norm_def = PESI_XG_DEFAULT.copy()
    st.session_state["pesi_xg"] = norm_def
    return norm_def


def assicura_struttura_xg(p_info):
    """
    Normalizza in modo retrocompatibile il campo `xg_dati` di una partita.
    Struttura restituita:
      {
        "compilato": bool,
        "nd": bool,
        "tiri_area": int,
        "tiri_fuori": int,
        "rigori": int,
        "gol_fatti": int | None,
      }
    """
    if not isinstance(p_info, dict):
        return {
            "compilato": False,
            "nd": False,
            "tiri_area": 0,
            "tiri_fuori": 0,
            "rigori": 0,
            "gol_fatti": None,
        }

    raw_xg = p_info.get("xg_dati")
    if not isinstance(raw_xg, dict):
        raw_xg = {}

    def _safe_int(val, default=0):
        if val is None or val == "":
            return default
        try:
            return max(0, int(val))
        except Exception:
            return default

    tiri_area = _safe_int(raw_xg.get("tiri_area", raw_xg.get("area", 0)), 0)
    tiri_fuori = _safe_int(raw_xg.get("tiri_fuori", raw_xg.get("fuori", 0)), 0)
    rigori = _safe_int(raw_xg.get("rigori", raw_xg.get("penalties", 0)), 0)

    nd_flag = bool(raw_xg.get("nd", False))
    compilato_flag = bool(raw_xg.get("compilato", False))

    gol_raw = raw_xg.get("gol_fatti", None)
    gol_fatti = None
    if gol_raw is not None and gol_raw != "":
        try:
            gol_fatti = max(0, int(gol_raw))
        except Exception:
            gol_fatti = None

    # Se non c'era flag esplicito ma sono presenti tiri > 0, considera compilato
    if not compilato_flag and not nd_flag and (tiri_area + tiri_fuori + rigori) > 0:
        compilato_flag = True

    normalizzato = {
        "compilato": compilato_flag,
        "nd": nd_flag,
        "tiri_area": tiri_area,
        "tiri_fuori": tiri_fuori,
        "rigori": rigori,
        "gol_fatti": gol_fatti,
    }
    p_info["xg_dati"] = normalizzato
    return normalizzato


def estrai_gol_fatti_partita(p_info):
    """
    Estrae i gol fatti dalla squadra per una partita:
    1) Se `xg_dati.gol_fatti` è impostato esplicitamente, usa quel valore;
    2) Altrimenti prova a leggere il risultato (es. '2-1' o '2 - 1') assumendo la squadra in prima posizione;
    3) In alternativa somma `gol_fatti` dai dati prestazione dei giocatori se presenti.
    Restituisce un int o None se non determinabile.
    """
    xg_d = assicura_struttura_xg(p_info)
    if xg_d.get("gol_fatti") is not None:
        return int(xg_d["gol_fatti"])

    ris = str((p_info or {}).get("risultato", "")).strip()
    if ris and ris.upper() not in ("N.D.", "ND", "-"):
        m = re.match(r"^\s*(\d+)\s*[-–:]\s*(\d+)\s*$", ris)
        if m:
            try:
                return int(m.group(1))
            except Exception:
                pass

    tot_gol_gioc = 0
    trovato_dato = False
    for _, d_p in ((p_info or {}).get("dati_prestazione") or {}).items():
        if isinstance(d_p, dict) and ("gol_fatti" in d_p or int(d_p.get("minuti", 0)) > 0):
            trovato_dato = True
            try:
                tot_gol_gioc += max(0, int(d_p.get("gol_fatti", 0)))
            except Exception:
                pass

    return tot_gol_gioc if trovato_dato else None


def calcola_metriche_xg_partita(p_info, pesi_xg=None):
    """
    Calcola per una partita:
      - compilato: bool
      - nd: bool
      - tiri_area, tiri_fuori, rigori, tiri_totali
      - xg_partita: float (arrotondato a 2 decimali)
      - gol_fatti: int | None
      - diff_gol_xg: float | None (gol_fatti - xg_partita, arrotondato a 2 decimali)
    """
    xg_d = assicura_struttura_xg(p_info)
    pesi = normalizza_pesi_xg(pesi_xg if pesi_xg is not None else ottieni_pesi_xg_attivi())

    t_area = xg_d["tiri_area"]
    t_fuori = xg_d["tiri_fuori"]
    t_rig = xg_d["rigori"]
    t_tot = t_area + t_fuori + t_rig

    xg_val = round(
        (t_area * pesi["area"]) + (t_fuori * pesi["fuori"]) + (t_rig * pesi["rigori"]),
        2
    )
    gol_fatti = estrai_gol_fatti_partita(p_info)
    diff_val = round(float(gol_fatti) - xg_val, 2) if gol_fatti is not None else None

    return {
        "compilato": bool(xg_d["compilato"]),
        "nd": bool(xg_d["nd"]),
        "tiri_area": t_area,
        "tiri_fuori": t_fuori,
        "rigori": t_rig,
        "tiri_totali": t_tot,
        "xg_partita": xg_val,
        "gol_fatti": gol_fatti,
        "diff_gol_xg": diff_val,
    }


def ottieni_opzioni_accesso_home(db_giocatori):
    """Restituisce la lista utenti per la Home includendo Mr Fabio, Mirko, Mr. Alessandro e tutta la rosa."""
    nomi_rosa = list((db_giocatori or {}).keys())
    opzioni = []
    for u in UTENTI_EXTRA_HOME + nomi_rosa:
        u_clean = str(u).strip()
        if u_clean and u_clean not in opzioni:
            opzioni.append(u_clean)
    return opzioni if opzioni else UTENTI_EXTRA_HOME.copy()


def ottieni_profilo_home_attivo():
    """Restituisce il profilo selezionato all'accesso nella Home se disponibile."""
    return (
        st.session_state.get("utente_attivo")
        or st.session_state.get("ultimo_utente_home")
        or st.query_params.get("utente", "")
    )


def sincronizza_client_localstorage(utente_da_salvare=None):
    """Salva su localStorage del client l'utente scelto oppure lo legge e aggiorna ?utente= al primo caricamento."""
    if utente_da_salvare:
        utente_json = json.dumps(utente_da_salvare)
        components.html(
            f"""
            <script>
            try {{
                window.localStorage.setItem("scoutai_uso_nuvolento_utente", {utente_json});
            }} catch (e) {{}}
            </script>
            """,
            height=0,
            width=0,
        )
    else:
        components.html(
            """
            <script>
            try {
                const saved = window.localStorage.getItem("scoutai_uso_nuvolento_utente");
                if (saved) {
                    const url = new URL(window.parent.location.href);
                    if (!url.searchParams.get("utente")) {
                        url.searchParams.set("utente", saved);
                        window.parent.location.replace(url.toString());
                    }
                }
            } catch (e) {}
            </script>
            """,
            height=0,
            width=0,
        )


def normalizza_impatto_partita(valore):
    val = str(valore or "").strip()
    if val in DELTA_IMPATTO_PARTITA:
        return val
    mappa_vecchia = {
        "Ottima": "Decisivo",
        "Buona": "Positivo",
        "Sufficiente": "Ordinato",
        "Insufficiente": "Sottotono",
        "Pessima": "In difficoltà",
    }
    return mappa_vecchia.get(val, "Ordinato")


def normalizza_gestione_palla(valore):
    val = str(valore or "").strip()
    if val in DELTA_GESTIONE_PALLA:
        return val
    mappa_vecchia = {
        "Ottima": "Dominante",
        "Buona": "Pulita",
        "Sufficiente": "Altalenante",
        "Insufficiente": "Imprecisa",
        "Pessima": "Imprecisa",
    }
    return mappa_vecchia.get(val, "Pulita")


def normalizza_sicurezza_portiere(valore):
    val = str(valore or "").strip()
    if val in DELTA_SICUREZZA_PORTIERE:
        return val
    return "Affidabile"


def calcola_media_giudizio(valori, opzioni, scala):
    """Restituisce l'etichetta media su scala ordinata."""
    if not valori:
        return "N.D."
    valori_validi = [scala[v] for v in valori if v in scala]
    if not valori_validi:
        return "N.D."
    media_val = sum(valori_validi) / len(valori_validi)
    return min(opzioni, key=lambda k: abs(scala[k] - media_val))


def estrai_fairplay_compat(d_p):
    """Estrae i flag booleani ammonito ed espulso da una prestazione giocatore."""
    if not isinstance(d_p, dict):
        return {"ammonito": False, "espulso": False}
    amm = bool(d_p.get("ammonito", d_p.get("ammonizione", False)))
    esp = bool(d_p.get("espulso", d_p.get("espulsione", False)))
    return {"ammonito": amm, "espulso": esp}


def get_macro_ruolo(ruolo_specifico):
    if ruolo_specifico in RUOLI_DIFENSORI:
        return "DIFENSORE"
    elif ruolo_specifico in RUOLI_CENTROCAMPISTI:
        return "CENTROCAMPISTA"
    elif ruolo_specifico in RUOLI_ATTACCANTI:
        return "ATTACCANTE"
    return "CENTROCAMPISTA"


def get_etichetta_area(ruolo_specifico):
    return PESI_AREA_GIOCO[get_macro_ruolo(ruolo_specifico)]["etichetta"]


def ruolo_default_da_rosa(ruolo_rosa_str):
    r = (ruolo_rosa_str or "").upper()
    if "POR" in r:
        return "POR"
    if "TERZINO" in r or "TS" in r or "TD" in r:
        return "TD" if "TD" in r else "TS"
    if "DIFENSORE" in r or "DC" in r:
        return "DC"
    if "ATTACCANTE" in r or "EST" in r or "AT" in r:
        return "AT"
    if "CDC" in r:
        return "CDC"
    if "TQ" in r:
        return "TQ"
    return "CC"


def estrai_dati_movimento_compat(d_p):
    """Legge i parametri snelli mantenendo retrocompatibilità con eventuali dati storici."""
    impatto = normalizza_impatto_partita(
        d_p.get("impatto_partita") or d_p.get("efficacia_passaggi") or d_p.get("passaggi") or "Ordinato"
    )
    gestione = normalizza_gestione_palla(
        d_p.get("gestione_palla") or d_p.get("efficacia_passaggi") or "Pulita"
    )
    gol = int(d_p.get("gol_fatti", 0))
    assist = int(d_p.get("assist", 0))
    errori = int(d_p.get("errori_gravi", d_p.get("perse", 0)))
    fp = estrai_fairplay_compat(d_p)
    return {
        "impatto_partita": impatto,
        "gestione_palla": gestione,
        "gol_fatti": gol,
        "assist": assist,
        "errori_gravi": errori,
        "ammonito": fp["ammonito"],
        "espulso": fp["espulso"],
    }


def estrai_dati_portiere_compat(d_p):
    """Legge i parametri snelli del portiere mantenendo retrocompatibilità con dati storici."""
    sicurezza = normalizza_sicurezza_portiere(d_p.get("sicurezza_portiere", "Affidabile"))
    parate = int(d_p.get("parate_decisive", d_p.get("parate", 0)))
    if "gol_subiti" in d_p or "errori_gravi" in d_p:
        gol_sub = int(d_p.get("gol_subiti", 0))
        errori_p = int(d_p.get("errori_gravi", 0))
    else:
        gol_sub, errori_p = parse_frazione(d_p.get("gol_subiti_resp", "0/0"))
    fp = estrai_fairplay_compat(d_p)
    return {
        "sicurezza_portiere": sicurezza,
        "parate_decisive": parate,
        "gol_subiti": gol_sub,
        "errori_gravi": errori_p,
        "ammonito": fp["ammonito"],
        "espulso": fp["espulso"],
    }


def calcola_bonus_malus_2dec(p, is_portiere=False):
    """
    Restituisce un dizionario con i singoli bonus/malus e il totale bonus/malus
    formattati a 2 decimali (round(..., 2)).
    """
    minuti_giocati = int(p.get("minuti", 0))
    if minuti_giocati <= 0:
        return {
            "totale": 0.00,
            "impatto_bm": 0.00,
            "gestione_bm": 0.00,
            "gol_bm": 0.00,
            "assist_bm": 0.00,
            "errori_bm": 0.00,
            "espulsione_bm": 0.00,
            "sicurezza_bm": 0.00,
            "parate_bm": 0.00,
            "gol_subiti_bm": 0.00,
        }

    fattore_tempo = min(1.0, max(0.35, minuti_giocati / 60.0))

    if is_portiere:
        dp = estrai_dati_portiere_compat(p)
        sicurezza_bm = round(DELTA_SICUREZZA_PORTIERE.get(dp["sicurezza_portiere"], 0.00) * fattore_tempo, 2)
        parate_bm = round(dp["parate_decisive"] * 0.50, 2)
        gol_subiti_bm = round(-(dp["gol_subiti"] * 0.30), 2)
        errori_bm = round(-(dp["errori_gravi"] * 1.00), 2)
        espulsione_bm = -1.00 if dp["espulso"] else 0.00
        totale = round(sicurezza_bm + parate_bm + gol_subiti_bm + errori_bm + espulsione_bm, 2)
        return {
            "totale": totale,
            "impatto_bm": 0.00,
            "gestione_bm": 0.00,
            "gol_bm": 0.00,
            "assist_bm": 0.00,
            "errori_bm": errori_bm,
            "espulsione_bm": espulsione_bm,
            "sicurezza_bm": sicurezza_bm,
            "parate_bm": parate_bm,
            "gol_subiti_bm": gol_subiti_bm,
        }

    ruolo_campo = p.get("ruolo_campo", "CC")
    macro_ruolo = get_macro_ruolo(ruolo_campo)
    pesi = PESI_AREA_GIOCO[macro_ruolo]
    dm = estrai_dati_movimento_compat(p)

    impatto_bm = round((DELTA_IMPATTO_PARTITA.get(dm["impatto_partita"], 0.00) * pesi["impatto"]) * fattore_tempo, 2)
    gestione_bm = round((DELTA_GESTIONE_PALLA.get(dm["gestione_palla"], 0.00) * pesi["gestione"]) * fattore_tempo, 2)
    gol_bm = round(dm["gol_fatti"] * 1.00, 2)
    assist_bm = round(dm["assist"] * (0.50 * pesi["assist"]), 2)
    errori_bm = round(-(dm["errori_gravi"] * (0.60 * pesi["errori"])), 2)
    espulsione_bm = -1.00 if dm["espulso"] else 0.00
    totale = round(impatto_bm + gestione_bm + gol_bm + assist_bm + errori_bm + espulsione_bm, 2)

    return {
        "totale": totale,
        "impatto_bm": impatto_bm,
        "gestione_bm": gestione_bm,
        "gol_bm": gol_bm,
        "assist_bm": assist_bm,
        "errori_bm": errori_bm,
        "espulsione_bm": espulsione_bm,
        "sicurezza_bm": 0.00,
        "parate_bm": 0.00,
        "gol_subiti_bm": 0.00,
    }


def valori_base_giocatore(nome_g, is_portiere, is_riserva, db_giocatori):
    """Restituisce i valori iniziali/azzerati per un giocatore nel modello snello e visivo."""
    min_default = 0 if is_riserva else 80
    if is_portiere:
        return {
            "minuti": min_default,
            "sicurezza_portiere": "Affidabile",
            "parate_decisive": 0,
            "gol_subiti": 0,
            "errori_gravi": 0,
            "ammonito": False,
            "espulso": False,
        }
    ruolo_def = ruolo_default_da_rosa(db_giocatori.get(nome_g, {}).get("ruolo", ""))
    if ruolo_def == "POR":
        ruolo_def = "CC"
    return {
        "ruolo_campo": ruolo_def,
        "minuti": min_default,
        "impatto_partita": "Ordinato",
        "gestione_palla": "Pulita",
        "gol_fatti": 0,
        "assist": 0,
        "errori_gravi": 0,
        "ammonito": False,
        "espulso": False,
    }


def ripristina_parametri_partita(partita_sel, p_dati, db_giocatori):
    """Riporta ai valori base i parametri della partita senza modificare il ruolo già impostato."""
    dati_attuali = p_dati.get("dati_prestazione", {})
    nuovi_dati = {}
    formazione = p_dati.get("formazione", {})

    for k_str, nome_g in formazione.items():
        if not nome_g:
            continue

        num_int = int(k_str) if str(k_str).isdigit() else 0
        is_portiere = str(k_str) in ["1", "12"]
        is_riserva = num_int >= 12

        prev_vals = dati_attuali.get(nome_g, {})
        base = valori_base_giocatore(
            nome_g, is_portiere=is_portiere, is_riserva=is_riserva, db_giocatori=db_giocatori
        )

        if not is_portiere:
            chiave_ruolo_widget = f"ruolo_res_{partita_sel}_{num_int}" if is_riserva else f"ruolo_{partita_sel}_{num_int}"
            ruolo_da_mantenere = (
                prev_vals.get("ruolo_campo")
                or st.session_state.get(chiave_ruolo_widget)
                or base["ruolo_campo"]
            )
            base["ruolo_campo"] = ruolo_da_mantenere

        nuovi_dati[nome_g] = base.copy()

        if not is_riserva:
            st.session_state[f"amm_{partita_sel}_{num_int}"] = False
            st.session_state[f"esp_{partita_sel}_{num_int}"] = False
            if is_portiere:
                st.session_state[f"min_{partita_sel}_{num_int}"] = int(base["minuti"])
                st.session_state[f"sic_{partita_sel}_{num_int}"] = str(base["sicurezza_portiere"])
                st.session_state[f"par_{partita_sel}_{num_int}"] = int(base["parate_decisive"])
                st.session_state[f"gsub_{partita_sel}_{num_int}"] = int(base["gol_subiti"])
                st.session_state[f"errp_{partita_sel}_{num_int}"] = int(base["errori_gravi"])
            else:
                st.session_state[f"min_{partita_sel}_{num_int}"] = int(base["minuti"])
                st.session_state[f"imp_{partita_sel}_{num_int}"] = str(base["impatto_partita"])
                st.session_state[f"ges_{partita_sel}_{num_int}"] = str(base["gestione_palla"])
                st.session_state[f"gol_{partita_sel}_{num_int}"] = int(base["gol_fatti"])
                st.session_state[f"ass_{partita_sel}_{num_int}"] = int(base["assist"])
                st.session_state[f"err_{partita_sel}_{num_int}"] = int(base["errori_gravi"])
        else:
            st.session_state[f"amm_res_{partita_sel}_{num_int}"] = False
            st.session_state[f"esp_res_{partita_sel}_{num_int}"] = False
            if is_portiere:
                st.session_state[f"min_res_{partita_sel}_{num_int}"] = int(base["minuti"])
                st.session_state[f"sic_res_{partita_sel}_{num_int}"] = str(base["sicurezza_portiere"])
                st.session_state[f"par_res_{partita_sel}_{num_int}"] = int(base["parate_decisive"])
                st.session_state[f"gsub_res_{partita_sel}_{num_int}"] = int(base["gol_subiti"])
                st.session_state[f"errp_res_{partita_sel}_{num_int}"] = int(base["errori_gravi"])
            else:
                st.session_state[f"min_res_{partita_sel}_{num_int}"] = int(base["minuti"])
                st.session_state[f"imp_res_{partita_sel}_{num_int}"] = str(base["impatto_partita"])
                st.session_state[f"ges_res_{partita_sel}_{num_int}"] = str(base["gestione_palla"])
                st.session_state[f"gol_res_{partita_sel}_{num_int}"] = int(base["gol_fatti"])
                st.session_state[f"ass_res_{partita_sel}_{num_int}"] = int(base["assist"])
                st.session_state[f"err_res_{partita_sel}_{num_int}"] = int(base["errori_gravi"])

    p_dati["dati_prestazione"] = nuovi_dati
    st.session_state["partita_attiva"] = partita_sel
    salva_dati_su_disco()


def parse_frazione(val_str):
    """Restituisce (numeratore, denominatore) da stringhe tipo '5/5' o '0/1'."""
    try:
        parti = str(val_str).strip().split("/")
        if len(parti) == 2:
            return int(parti[0].strip()), int(parti[1].strip())
    except Exception:
        pass
    return 0, 0


def hex_to_rgba(hex_color, alpha):
    """Converte un colore HEX (#rrggbb) in stringa rgba(r, g, b, alpha)."""
    h = (hex_color or "#10b981").lstrip("#")
    if len(h) != 6:
        return f"rgba(16, 185, 129, {alpha:.2f})"
    r = int(h[0:2], 16)
    g = int(h[2:4], 16)
    b = int(h[4:6], 16)
    alpha_clamped = max(0.0, min(1.0, float(alpha)))
    return f"rgba({r}, {g}, {b}, {alpha_clamped:.2f})"


# =====================================================================
# GESTIONE LOGO, IMMAGINE HOME, FOTO GIOCATORI, SICUREZZA & SYNC GITHUB
# =====================================================================
LOGO_PATH = "Channel logo.jpg" if os.path.exists("Channel logo.jpg") else ("logo.png" if os.path.exists("logo.png") else None)
HOME_IMAGE_PATH = "eagle.jpg" if os.path.exists("eagle.jpg") else ("eagle.png" if os.path.exists("eagle.png") else None)
DB_FILE = "scoutai_database.json"
PLAYER_PHOTOS_DIR = "player_photos"


def _hash_pin(pin_str):
    return hashlib.sha256((pin_str or "").encode("utf-8")).hexdigest()


def salva_foto_giocatore(nome_giocatore, uploaded_file):
    """Salva l'immagine caricata in player_photos/ e restituisce il percorso relativo."""
    if not uploaded_file or not nome_giocatore:
        return None
    os.makedirs(PLAYER_PHOTOS_DIR, exist_ok=True)
    ext = os.path.splitext(uploaded_file.name or "")[1].lower()
    if ext not in [".png", ".jpg", ".jpeg", ".webp"]:
        ext = ".png"
    safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", nome_giocatore.strip()).strip("_") or "giocatore"
    file_path = os.path.join(PLAYER_PHOTOS_DIR, f"{safe_slug}{ext}")
    uploaded_file.seek(0)
    with open(file_path, "wb") as f:
        f.write(uploaded_file.getbuffer())
    return file_path


def ottieni_foto_valida(nome_giocatore, db_giocatori):
    """Restituisce il percorso della foto se esiste davvero su disco, altrimenti None."""
    foto_path = db_giocatori.get(nome_giocatore, {}).get("foto_path")
    if foto_path and os.path.exists(foto_path):
        return foto_path
    return None


def costruisci_payload_database():
    """Restituisce il dizionario completo dello stato/database salvabile su disco o in backup JSON."""
    partite_norm = {}
    for k_p, v_p in (st.session_state.get("database_partite") or {}).items():
        if isinstance(v_p, dict):
            assicura_struttura_xg(v_p)
        partite_norm[k_p] = v_p

    return {
        "giocatori": st.session_state.get("database_giocatori", {}),
        "partite": partite_norm,
        "partita_attiva": st.session_state.get("partita_attiva"),
        "pesi_xg": normalizza_pesi_xg(st.session_state.get("pesi_xg", PESI_XG_DEFAULT)),
        "ui_theme": st.session_state.get("ui_theme", {}),
        "fullscreen_mode": st.session_state.get("fullscreen_mode", False),
        "auth_config": st.session_state.get("auth_config", {}),
        "statistiche_accessi": st.session_state.get("statistiche_accessi", {}),
        "ultimo_utente_home": st.session_state.get("ultimo_utente_home", ""),
        "categorie_video": st.session_state.get("categorie_video", ["Allenamenti", "Clip Tattiche", "Motivazione"]),
        "altri_video": st.session_state.get("altri_video", []),
    }


def applica_payload_database(payload):
    """Applica un dizionario di backup/database validato allo session_state e lo salva su disco."""
    if not isinstance(payload, dict):
        return False, "Il file JSON non contiene un oggetto valido."

    giocatori_imp = payload.get("giocatori")
    partite_imp = payload.get("partite")
    if not isinstance(giocatori_imp, dict) or not isinstance(partite_imp, dict):
        return False, "Il JSON deve contenere almeno i campi 'giocatori' e 'partite' (oggetti)."

    for _, p_val in partite_imp.items():
        if isinstance(p_val, dict):
            assicura_struttura_xg(p_val)

    st.session_state["database_giocatori"] = giocatori_imp
    st.session_state["database_partite"] = partite_imp
    st.session_state["partita_attiva"] = payload.get("partita_attiva")
    st.session_state["pesi_xg"] = normalizza_pesi_xg(payload.get("pesi_xg", PESI_XG_DEFAULT))

    if isinstance(payload.get("ui_theme"), dict) and payload["ui_theme"]:
        merged_theme = PRESET_TEMI["Emerald Dark (Default)"].copy()
        merged_theme.update(payload["ui_theme"])
        st.session_state["ui_theme"] = merged_theme

    if "fullscreen_mode" in payload:
        st.session_state["fullscreen_mode"] = bool(payload.get("fullscreen_mode", False))

    if isinstance(payload.get("auth_config"), dict) and payload["auth_config"]:
        cfg_imp = payload["auth_config"].copy()
        cfg_imp.setdefault("admin_pin_hash", _hash_pin("1234"))
        cfg_imp.setdefault("read_only_boys", True)
        cfg_imp.setdefault("sezioni_ragazzi", [
            "🎯 Expected Goals (xG)",
            "🎥 Video Analisi",
            "🎬 Altri Video",
            "📈 Riepilogo Squadra",
            "⚖️ Confronto Giocatori",
            "📊 Grafici & Analisi Visiva",
            "🏅 MVP",
            "🟨 Fair Play",
        ])
        cfg_imp.setdefault("schede_attive", TUTTE_LE_SCHEDE_APP.copy())
        cfg_imp.setdefault("applica_nascoste_ad_admin", False)
        st.session_state["auth_config"] = cfg_imp

    if isinstance(payload.get("statistiche_accessi"), dict):
        st.session_state["statistiche_accessi"] = payload["statistiche_accessi"]

    if "ultimo_utente_home" in payload:
        st.session_state["ultimo_utente_home"] = str(payload.get("ultimo_utente_home") or "")

    if isinstance(payload.get("categorie_video"), list) and payload["categorie_video"]:
        st.session_state["categorie_video"] = [str(c).strip() for c in payload["categorie_video"] if str(c).strip()]
    if isinstance(payload.get("altri_video"), list):
        st.session_state["altri_video"] = payload["altri_video"]

    salva_dati_su_disco()
    return True, f"Backup importato: {len(giocatori_imp)} giocatori e {len(partite_imp)} partite ripristinati."


def _get_github_sync_cfg():
    """Legge la configurazione [github_sync] da st.secrets se presente e completa."""
    try:
        cfg = st.secrets.get("github_sync", {})
    except Exception:
        return None
    if not cfg:
        return None
    token = str(cfg.get("token", "")).strip()
    owner = str(cfg.get("owner", "")).strip()
    repo = str(cfg.get("repo", "")).strip()
    path = str(cfg.get("path", "scoutai_state.json")).strip().lstrip("/")
    branch = str(cfg.get("branch", "main")).strip()
    if not (token and owner and repo and path):
        return None
    return {
        "token": token,
        "owner": owner,
        "repo": repo,
        "path": path,
        "branch": branch,
    }


def _github_headers(token):
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _leggi_json_github(cfg):
    """Restituisce (payload_dict, sha_str) oppure (None, None) se il file non esiste ancora."""
    url = f"https://api.github.com/repos/{cfg['owner']}/{cfg['repo']}/contents/{cfg['path']}"
    resp = requests.get(
        url,
        headers=_github_headers(cfg["token"]),
        params={"ref": cfg["branch"]},
        timeout=15,
    )
    if resp.status_code == 404:
        return None, None
    resp.raise_for_status()

    body = resp.json()
    sha = body.get("sha")
    raw_b64 = (body.get("content") or "").replace("\n", "")
    if not raw_b64:
        return None, sha
    decoded_text = base64.b64decode(raw_b64).decode("utf-8")
    return json.loads(decoded_text), sha


def _scrivi_json_github(cfg, payload_dict, commit_message="Aggiorna stato ScoutAI"):
    """Crea o aggiorna il file JSON su GitHub; in caso di 409/422 rilegge lo SHA più recente e ritenta."""
    url = f"https://api.github.com/repos/{cfg['owner']}/{cfg['repo']}/contents/{cfg['path']}"
    json_bytes = json.dumps(payload_dict, ensure_ascii=False, indent=2).encode("utf-8")
    encoded_content = base64.b64encode(json_bytes).decode("ascii")

    _, sha = _leggi_json_github(cfg)
    data = {
        "message": commit_message,
        "content": encoded_content,
        "branch": cfg["branch"],
    }
    if sha:
        data["sha"] = sha

    resp = requests.put(url, headers=_github_headers(cfg["token"]), json=data, timeout=15)
    if resp.status_code in (409, 422):
        _, sha_aggiornato = _leggi_json_github(cfg)
        if sha_aggiornato:
            data["sha"] = sha_aggiornato
        else:
            data.pop("sha", None)
        resp = requests.put(url, headers=_github_headers(cfg["token"]), json=data, timeout=15)

    resp.raise_for_status()


def salva_dati_su_disco():
    """Salva lo stato in locale (se possibile) e lo sincronizza su GitHub se configurato in st.secrets."""
    data_to_save = costruisci_payload_database()
    try:
        with open(DB_FILE, "w", encoding="utf-8") as f:
            json.dump(data_to_save, f, ensure_ascii=False, indent=4)
    except Exception as e:
        print(f"Errore durante il salvataggio locale: {e}")

    gh_cfg = _get_github_sync_cfg()
    if gh_cfg:
        try:
            _scrivi_json_github(
                gh_cfg,
                data_to_save,
                commit_message=f"Sync stato ScoutAI ({datetime.now().strftime('%Y-%m-%d %H:%M')})",
            )
        except Exception as e:
            print(f"Errore sincronizzazione GitHub: {e}")


def carica_dati_da_disco():
    """Carica il JSON di stato da GitHub se configurato in st.secrets, con fallback al file locale."""
    gh_cfg = _get_github_sync_cfg()
    if gh_cfg:
        try:
            payload_gh, _ = _leggi_json_github(gh_cfg)
            if isinstance(payload_gh, dict):
                return payload_gh
        except Exception as e:
            print(f"Errore lettura GitHub: {e}")

    if os.path.exists(DB_FILE):
        try:
            with open(DB_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return None


def inizializza_sicurezza_ruoli(dati_salvati):
    if "auth_config" not in st.session_state:
        cfg_salvata = (dati_salvati or {}).get("auth_config", {})
        st.session_state["auth_config"] = {
            "admin_pin_hash": cfg_salvata.get("admin_pin_hash") or _hash_pin("1234"),
            "read_only_boys": bool(cfg_salvata.get("read_only_boys", True)),
            "sezioni_ragazzi": cfg_salvata.get("sezioni_ragazzi") or [
                "🎯 Expected Goals (xG)",
                "🎥 Video Analisi",
                "🎬 Altri Video",
                "📈 Riepilogo Squadra",
                "⚖️ Confronto Giocatori",
                "📊 Grafici & Analisi Visiva",
                "🏅 MVP",
                "🟨 Fair Play",
            ],
            "schede_attive": [
                s for s in (cfg_salvata.get("schede_attive") or TUTTE_LE_SCHEDE_APP)
                if s in TUTTE_LE_SCHEDE_APP
            ] or TUTTE_LE_SCHEDE_APP.copy(),
            "applica_nascoste_ad_admin": bool(cfg_salvata.get("applica_nascoste_ad_admin", False)),
        }
    else:
        cfg = st.session_state["auth_config"]
        cfg.setdefault("schede_attive", TUTTE_LE_SCHEDE_APP.copy())
        cfg.setdefault("applica_nascoste_ad_admin", False)
    if "is_admin" not in st.session_state:
        st.session_state["is_admin"] = False


def is_sola_lettura():
    """Restituisce True se l'utente corrente è in modalità lettura limitata (ragazzi)."""
    return (not st.session_state.get("is_admin", False)) and bool(
        st.session_state.get("auth_config", {}).get("read_only_boys", True)
    )


def render_controllo_schede_ui(key_prefix="admin"):
    """Controllo condiviso per attivare/nascondere le schede da Pannello Admin o Editor Grafica."""
    cfg = st.session_state["auth_config"]
    schede_correnti = [
        s for s in cfg.get("schede_attive", TUTTE_LE_SCHEDE_APP)
        if s in TUTTE_LE_SCHEDE_APP
    ] or TUTTE_LE_SCHEDE_APP.copy()

    st.markdown("#### 🗂️ Attiva o Nascondi Schede")
    st.caption("Seleziona le schede da mantenere attive nel menu laterale. Le deselezionate vengono nascoste.")

    nuove_attive = []
    cols_s = st.columns(2)
    for idx, nome_scheda in enumerate(TUTTE_LE_SCHEDE_APP):
        with cols_s[idx % 2]:
            attiva = st.checkbox(
                nome_scheda,
                value=(nome_scheda in schede_correnti),
                key=f"chk_scheda_{key_prefix}_{idx}"
            )
            if attiva:
                nuove_attive.append(nome_scheda)

    applica_admin = st.toggle(
        "Nascondi schede deselezionate anche quando sono in modalità Admin",
        value=bool(cfg.get("applica_nascoste_ad_admin", False)),
        key=f"tgl_nascoste_admin_{key_prefix}"
    )

    if not nuove_attive:
        st.warning("⚠️ Devi lasciare attiva almeno una scheda: se le deselezioni tutte verrà mantenuta '📈 Riepilogo Squadra'.")

    return nuove_attive if nuove_attive else ["📈 Riepilogo Squadra"], bool(applica_admin)


def estrai_youtube_id(url):
    if not url:
        return None
    patterns = [
        r'(?:v=|\/v\/|embed\/|e\/|watch\?v=|watch\?.+&v=)([\w-]{11})',
        r'(?:youtu\.be\/)([\w-]{11})'
    ]
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    if len(url) == 11:
        return url
    return None


def parse_data_partita(data_str):
    """Converte una stringa data in oggetto datetime per ordinamento sicuro."""
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(data_str.strip(), fmt)
        except ValueError:
            continue
    return datetime.min


# =====================================================================
# INIZIALIZZAZIONE STATO TEMA & DATABASE
# =====================================================================
PRESET_TEMI = {
    "Emerald Dark (Default)": {
        "bg_main": "#090a0f", "bg_card": "#141721", "bg_sidebar": "#12141c",
        "accent": "#10b981", "text_color": "#f3f4f6", "border_color": "#1e2230",
        "border_radius": 12, "font_size": 16, "shadow_intensity": 25,
        "glow_intensity": 25, "glow_width": 14, "custom_css": ""
    },
    "Tactical Blue": {
        "bg_main": "#070d19", "bg_card": "#0f172a", "bg_sidebar": "#0b1120",
        "accent": "#3b82f6", "text_color": "#f8fafc", "border_color": "#1e293b",
        "border_radius": 10, "font_size": 16, "shadow_intensity": 30,
        "glow_intensity": 30, "glow_width": 16, "custom_css": ""
    },
    "Matchday Crimson": {
        "bg_main": "#12090b", "bg_card": "#1f1014", "bg_sidebar": "#180c0f",
        "accent": "#ef4444", "text_color": "#fef2f2", "border_color": "#381a21",
        "border_radius": 8, "font_size": 16, "shadow_intensity": 20,
        "glow_intensity": 25, "glow_width": 14, "custom_css": ""
    },
}

dati_salvati = carica_dati_da_disco()
inizializza_sicurezza_ruoli(dati_salvati)

if "pesi_xg" not in st.session_state:
    st.session_state["pesi_xg"] = normalizza_pesi_xg(
        (dati_salvati or {}).get("pesi_xg", PESI_XG_DEFAULT)
    )

if "home_entered" not in st.session_state:
    st.session_state["home_entered"] = False

if "statistiche_accessi" not in st.session_state:
    st.session_state["statistiche_accessi"] = (
        dati_salvati.get("statistiche_accessi", {}) if isinstance(dati_salvati, dict) else {}
    )

if "ultimo_utente_home" not in st.session_state:
    st.session_state["ultimo_utente_home"] = (
        dati_salvati.get("ultimo_utente_home", "") if isinstance(dati_salvati, dict) else ""
    )

if "categorie_video" not in st.session_state:
    cats_init = dati_salvati.get("categorie_video") if isinstance(dati_salvati, dict) else None
    if isinstance(cats_init, list) and cats_init:
        st.session_state["categorie_video"] = [str(c).strip() for c in cats_init if str(c).strip()]
    else:
        st.session_state["categorie_video"] = ["Allenamenti", "Clip Tattiche", "Motivazione"]

if "altri_video" not in st.session_state:
    vids_init = dati_salvati.get("altri_video") if isinstance(dati_salvati, dict) else None
    st.session_state["altri_video"] = vids_init if isinstance(vids_init, list) else []

if "video_in_riproduzione_id" not in st.session_state:
    st.session_state["video_in_riproduzione_id"] = None

if "utente_attivo" not in st.session_state:
    st.session_state["utente_attivo"] = ""

if "ui_theme" not in st.session_state:
    base_theme = PRESET_TEMI["Emerald Dark (Default)"].copy()
    if dati_salvati and isinstance(dati_salvati.get("ui_theme"), dict) and dati_salvati["ui_theme"]:
        base_theme.update(dati_salvati["ui_theme"])
    base_theme.setdefault("glow_intensity", 25)
    base_theme.setdefault("glow_width", 14)
    base_theme.setdefault("shadow_intensity", 25)
    base_theme.setdefault("font_size", 16)
    st.session_state["ui_theme"] = base_theme

if "fullscreen_mode" not in st.session_state:
    st.session_state["fullscreen_mode"] = bool(dati_salvati.get("fullscreen_mode", False)) if dati_salvati else False

if "last_auto_save" not in st.session_state:
    st.session_state["last_auto_save"] = time.time()

if "ui_notice" not in st.session_state:
    st.session_state["ui_notice"] = None

if dati_salvati:
    if "database_giocatori" not in st.session_state:
        st.session_state["database_giocatori"] = dati_salvati.get("giocatori", {})
    if "database_partite" not in st.session_state:
        p_caricate = dati_salvati.get("partite", {})
        if isinstance(p_caricate, dict):
            for _, p_obj in p_caricate.items():
                if isinstance(p_obj, dict):
                    assicura_struttura_xg(p_obj)
        st.session_state["database_partite"] = p_caricate
    if "partita_attiva" not in st.session_state:
        st.session_state["partita_attiva"] = dati_salvati.get("partita_attiva")
else:
    if "database_giocatori" not in st.session_state:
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
            "Edoardo": {"ruolo": "Riserva / Jolly", "partite": {}, "foto_path": None}
        }
    if "database_partite" not in st.session_state:
        st.session_state["database_partite"] = {
            "Virtus (15/03/2026)": {
                "avversario": "Virtus", "data": "15/03/2026", "modulo": "4-4-2",
                "risultato": "N.D.", "casa_trasferta": "Casa", "youtube_link": "",
                "formazione": {str(i): (list(st.session_state["database_giocatori"].keys())[i-1] if i <= len(st.session_state["database_giocatori"]) else "") for i in range(1, 21)},
                "dati_prestazione": {},
                "xg_dati": {
                    "compilato": False,
                    "nd": False,
                    "tiri_area": 0,
                    "tiri_fuori": 0,
                    "rigori": 0,
                    "gol_fatti": None,
                },
            }
        }
    if "partita_attiva" not in st.session_state:
        st.session_state["partita_attiva"] = "Virtus (15/03/2026)"
    salva_dati_su_disco()

# Normalizzazione retroattiva su tutte le partite in session_state
for _, _p_item in (st.session_state.get("database_partite") or {}).items():
    if isinstance(_p_item, dict):
        assicura_struttura_xg(_p_item)

tema = st.session_state["ui_theme"]
is_fullscreen = st.session_state["fullscreen_mode"]

# =====================================================================
# APPLICAZIONE CSS & UI (GLOW + OMBREGGIATURA ESTERNA SU TUTTI I BOX)
# =====================================================================
ombra_alfa = tema.get("shadow_intensity", 25) / 100.0
accent_hex = tema.get("accent", "#10b981")
glow_intensita_alfa = tema.get("glow_intensity", 25) / 100.0
glow_larghezza_px = int(tema.get("glow_width", 14))
font_size_px = int(tema.get("font_size", 16))
radius_px = int(tema.get("border_radius", 12))

glow_rgba = hex_to_rgba(accent_hex, glow_intensita_alfa)
glow_soft_rgba = hex_to_rgba(accent_hex, glow_intensita_alfa * 0.55)
glow_border_rgba = hex_to_rgba(accent_hex, min(0.85, max(0.22, glow_intensita_alfa * 1.4)))

box_shadow_glow = f"0 8px 20px rgba(0, 0, 0, {ombra_alfa:.2f}), 0 0 {glow_larghezza_px}px {glow_rgba}"
box_shadow_soft = f"0 4px 12px rgba(0, 0, 0, {max(0.15, ombra_alfa * 0.75):.2f}), 0 0 {max(4, (glow_larghezza_px * 2) // 3)}px {glow_soft_rgba}"
fullscreen_css = "[data-testid=\"stSidebar\"] {display: none !important;} header {visibility: hidden !important;}" if is_fullscreen else ""

st.markdown(f"""
<style>
    .stApp {{ background-color: {tema['bg_main']}; color: {tema['text_color']}; font-size: {font_size_px}px; }}
    .block-container {{ max-width: 100% !important; padding: 2rem 3rem !important; }}
    h1, h2, h3, h4, h5, h6, p, label, .stMarkdown, span {{ color: {tema['text_color']} !important; }}

    [data-testid="stSidebar"] {{
        background-color: {tema['bg_sidebar']};
        border-right: 1px solid {glow_border_rgba};
        box-shadow: 4px 0 18px rgba(0, 0, 0, {max(0.2, ombra_alfa):.2f}), 0 0 {max(6, glow_larghezza_px)}px {glow_soft_rgba};
    }}

    [data-testid="stForm"] {{
        background-color: {tema['bg_card']} !important;
        border: 1px solid {glow_border_rgba} !important;
        border-radius: {radius_px}px !important;
        padding: 20px !important;
        box-shadow: {box_shadow_glow};
    }}

    [data-testid="stMetric"], div[data-baseweb="notification"], .stAlert, [data-testid="stFileUploader"] > section {{
        background-color: {tema['bg_card']} !important;
        border: 1px solid {glow_border_rgba} !important;
        color: {tema['text_color']} !important;
        padding: 18px;
        border-radius: {radius_px}px;
        box-shadow: {box_shadow_glow};
    }}
    [data-testid="stMetricValue"] {{ color: {accent_hex} !important; }}

    .stButton > button, .stDownloadButton > button {{
        background-color: #1a1d29 !important; color: #ffffff !important;
        border-radius: {radius_px}px !important; border: 1px solid {glow_border_rgba} !important; font-weight: 600 !important;
        padding: 0.6rem 1.2rem !important; width: 100% !important;
        box-shadow: {box_shadow_soft};
        transition: background-color 0.2s ease, border-color 0.2s ease, box-shadow 0.2s ease;
    }}
    .stButton > button:hover, .stDownloadButton > button:hover {{
        background-color: #ef4444 !important; border-color: #ef4444 !important; color: #ffffff !important;
        box-shadow: 0 6px 16px rgba(0, 0, 0, 0.35), 0 0 {glow_larghezza_px}px rgba(239, 68, 68, 0.45);
    }}

    [data-testid="stExpander"] {{
        background-color: {tema['bg_card']} !important;
        border: 1px solid {glow_border_rgba} !important;
        border-radius: {radius_px}px !important;
        box-shadow: {box_shadow_glow};
    }}
    [data-testid="stExpander"] summary {{
        font-size: 20px !important;
        font-weight: bold !important;
        text-align: center !important;
        justify-content: center !important;
        padding: 4px !important;
    }}
    [data-testid="stExpander"] summary p {{
        text-align: center !important;
        width: 100% !important;
    }}

    input, textarea, select, div[data-baseweb="input"] > div, div[data-baseweb="select"] > div {{
        background-color: {tema['bg_card']} !important;
        color: {tema['text_color']} !important;
        border-color: {glow_border_rgba} !important;
        border-radius: {max(4, radius_px - 4)}px !important;
        box-shadow: {box_shadow_soft};
    }}

    table {{
        background-color: {tema['bg_card']};
        border-radius: {radius_px}px;
        overflow: hidden;
        border: 1px solid {glow_border_rgba};
        width: 100% !important;
        box-shadow: {box_shadow_glow};
    }}
    th {{ background-color: {accent_hex} !important; color: #ffffff !important; text-align: center !important; }}
    td {{ color: {tema['text_color']} !important; border-color: {tema['border_color']} !important; }}

    .scoutai-box {{
        background-color: {tema['bg_card']};
        border: 1px solid {glow_border_rgba};
        border-radius: {radius_px}px;
        padding: 20px;
        box-shadow: {box_shadow_glow};
    }}

    .scoutai-voto-box {{
        background-color: #1e2230;
        border: 1px solid {accent_hex};
        box-shadow: {box_shadow_glow};
        padding: 8px;
        border-radius: {max(6, radius_px - 4)}px;
        text-align: center;
        margin-top: 24px;
    }}

    .scoutai-area-badge {{
        display: inline-block;
        font-size: 11px;
        font-weight: 700;
        letter-spacing: 0.6px;
        text-transform: uppercase;
        padding: 2px 8px;
        border-radius: 999px;
        background-color: {hex_to_rgba(accent_hex, 0.16)};
        border: 1px solid {glow_border_rgba};
        color: {accent_hex} !important;
        margin-left: 8px;
    }}

    .scoutai-fp-dot {{
        width: 12px;
        height: 12px;
        border-radius: 50%;
        display: inline-block;
        vertical-align: middle;
        margin-top: 8px;
    }}

    .scoutai-video-empty {{
        background-color: {tema['bg_card']};
        border: 2px dashed {glow_border_rgba};
        border-radius: {radius_px}px;
        height: 260px;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        text-align: center;
        padding: 20px;
        box-shadow: {box_shadow_glow};
    }}

    .scoutai-theme-toast {{
        background-color: {tema['bg_card']};
        border: 1px solid {accent_hex};
        border-left: 5px solid {accent_hex};
        border-radius: {radius_px}px;
        padding: 14px 18px;
        margin: 10px 0 18px 0;
        box-shadow: 0 10px 24px rgba(0, 0, 0, {max(0.25, ombra_alfa):.2f}), 0 0 {max(10, glow_larghezza_px + 4)}px {glow_rgba};
        display: flex;
        align-items: center;
        gap: 12px;
    }}

    @media (max-width: 768px) {{
        .block-container {{
            padding: 1rem 0.9rem !important;
        }}
        .scoutai-box {{
            padding: 14px !important;
        }}
        [data-testid="stMetric"] {{
            padding: 12px !important;
        }}
        .stButton > button, .stDownloadButton > button {{
            min-height: 44px !important;
            padding: 0.65rem 1rem !important;
        }}
    }}
    {fullscreen_css}
</style>
""", unsafe_allow_html=True)


def mostra_notifica_tema(messaggio, icona="✅"):
    st.markdown(f"""
    <div class="scoutai-theme-toast">
        <span style="font-size: 20px; line-height: 1;">{icona}</span>
        <div style="font-weight: 600; color: {tema['text_color']};">{messaggio}</div>
    </div>
    """, unsafe_allow_html=True)


def render_compilazione_rapida_xg(partita_sel, p_info, key_prefix="quick_xg", consent_modifica_pesi=False):
    """
    Componente riutilizzabile per compilazione rapida xG (all'interno di Setup Partite o Inserimento Parametri)
    e/o modifica dei pesi base dei tiri (Tiri in Area, Tiri da Fuori, Rigori).
    """
    xg_d = assicura_struttura_xg(p_info)
    pesi_att = ottieni_pesi_xg_attivi()
    lettura_only = is_sola_lettura()

    st.markdown(f"#### 🎯 Compilazione Rapida xG — {partita_sel}")

    if consent_modifica_pesi and not lettura_only:
        with st.expander("⚖️ Modifica Pesi Base Tiri (Area / Fuori / Rigori)", expanded=False):
            wp1, wp2, wp3, wp4 = st.columns([1.0, 1.0, 1.0, 1.1])
            with wp1:
                p_area_in = st.number_input(
                    "Peso Tiri in Area",
                    min_value=0.00,
                    max_value=2.00,
                    step=0.01,
                    format="%.2f",
                    value=float(pesi_att["area"]),
                    key=f"peso_area_{key_prefix}_{partita_sel}",
                )
            with wp2:
                p_fuori_in = st.number_input(
                    "Peso Tiri da Fuori",
                    min_value=0.00,
                    max_value=2.00,
                    step=0.01,
                    format="%.2f",
                    value=float(pesi_att["fuori"]),
                    key=f"peso_fuori_{key_prefix}_{partita_sel}",
                )
            with wp3:
                p_rig_in = st.number_input(
                    "Peso Rigori",
                    min_value=0.00,
                    max_value=2.00,
                    step=0.01,
                    format="%.2f",
                    value=float(pesi_att["rigori"]),
                    key=f"peso_rig_{key_prefix}_{partita_sel}",
                )
            with wp4:
                st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
                if st.button("💾 Salva Pesi xG", use_container_width=True, key=f"btn_save_pesi_{key_prefix}_{partita_sel}"):
                    st.session_state["pesi_xg"] = normalizza_pesi_xg({
                        "area": p_area_in,
                        "fuori": p_fuori_in,
                        "rigori": p_rig_in,
                    })
                    salva_dati_su_disco()
                    st.success("Pesi xG aggiornati e salvati su disco!")
                    st.rerun()

    st.caption(
        f"Pesi attivi: **Area = {fmt_dec2(pesi_att['area'])}** · "
        f"**Fuori = {fmt_dec2(pesi_att['fuori'])}** · "
        f"**Rigori = {fmt_dec2(pesi_att['rigori'])}**"
    )

    if lettura_only:
        met_r = calcola_metriche_xg_partita(p_info, pesi_att)
        if met_r["nd"] or not met_r["compilato"]:
            st.info("Dati xG per questa partita: **N.D.** / non ancora compilati.")
        else:
            diff_r_txt = f"{met_r['diff_gol_xg']:+.2f}" if met_r["diff_gol_xg"] is not None else "N.D."
            st.markdown(
                f"**xG Partita:** `{fmt_dec2(met_r['xg_partita'])}` · "
                f"**Gol Fatti:** `{met_r['gol_fatti'] if met_r['gol_fatti'] is not None else 'N.D.'}` · "
                f"**Gol - xG:** `{diff_r_txt}` · "
                f"**Tiri Tot.:** `{met_r['tiri_totali']}` (Area: {met_r['tiri_area']}, Fuori: {met_r['tiri_fuori']}, Rigori: {met_r['rigori']})"
            )
        return

    c_ta, c_tf, c_rg, c_gf = st.columns(4)
    with c_ta:
        t_area_q = st.number_input(
            "Tiri in Area",
            min_value=0,
            max_value=80,
            step=1,
            value=int(xg_d["tiri_area"]),
            key=f"qxg_area_{key_prefix}_{partita_sel}",
        )
    with c_tf:
        t_fuori_q = st.number_input(
            "Tiri da Fuori",
            min_value=0,
            max_value=80,
            step=1,
            value=int(xg_d["tiri_fuori"]),
            key=f"qxg_fuori_{key_prefix}_{partita_sel}",
        )
    with c_rg:
        t_rig_q = st.number_input(
            "Rigori",
            min_value=0,
            max_value=15,
            step=1,
            value=int(xg_d["rigori"]),
            key=f"qxg_rig_{key_prefix}_{partita_sel}",
        )
    with c_gf:
        gol_default_q = int(xg_d["gol_fatti"]) if xg_d.get("gol_fatti") is not None else (
            int(estrai_gol_fatti_partita(p_info) or 0)
        )
        gol_fatti_q = st.number_input(
            "Gol Fatti (Squadra)",
            min_value=0,
            max_value=30,
            step=1,
            value=gol_default_q,
            key=f"qxg_gol_{key_prefix}_{partita_sel}",
        )

    xg_anteprima_q = round(
        (t_area_q * pesi_att["area"]) + (t_fuori_q * pesi_att["fuori"]) + (t_rig_q * pesi_att["rigori"]),
        2
    )
    diff_anteprima_q = round(float(gol_fatti_q) - xg_anteprima_q, 2)
    tiri_tot_q = t_area_q + t_fuori_q + t_rig_q

    st.markdown(
        f"Anteprima live: **xG = {fmt_dec2(xg_anteprima_q)}** · "
        f"**Gol Fatti = {gol_fatti_q}** · "
        f"**Gol - xG = {diff_anteprima_q:+.2f}** · "
        f"**Tiri Totali = {tiri_tot_q}**"
    )

    b_q1, b_q2 = st.columns([1.4, 1.0])
    with b_q1:
        if st.button("💾 Salva xG Rapido", use_container_width=True, key=f"btn_save_qxg_{key_prefix}_{partita_sel}"):
            p_info["xg_dati"] = {
                "compilato": True,
                "nd": False,
                "tiri_area": int(t_area_q),
                "tiri_fuori": int(t_fuori_q),
                "rigori": int(t_rig_q),
                "gol_fatti": int(gol_fatti_q),
            }
            st.session_state["partita_attiva"] = partita_sel
            salva_dati_su_disco()
            st.success(f"xG salvato per {partita_sel}: {fmt_dec2(xg_anteprima_q)} (Gol - xG: {diff_anteprima_q:+.2f}).")
            st.rerun()
    with b_q2:
        if st.button("🚫 Segna N.D.", use_container_width=True, key=f"btn_nd_qxg_{key_prefix}_{partita_sel}"):
            p_info["xg_dati"] = {
                "compilato": False,
                "nd": True,
                "tiri_area": 0,
                "tiri_fuori": 0,
                "rigori": 0,
                "gol_fatti": None,
            }
            st.session_state["partita_attiva"] = partita_sel
            salva_dati_su_disco()
            st.info(f"xG impostato su N.D. per {partita_sel}.")
            st.rerun()


# =====================================================================
# SCHERMATA HOME DI ACCESSO
# =====================================================================
if not st.session_state["home_entered"]:
    sincronizza_client_localstorage(utente_da_salvare=None)

    st.markdown(f"""
    <style>
        [data-testid="stSidebar"] {{ display: none !important; }}
        header {{ visibility: hidden !important; }}
        .scoutai-home-banner {{
            max-width: 860px;
            margin: 0.5rem auto 0.75rem auto;
            padding: 14px 18px;
            text-align: center;
            background-color: {tema['bg_card']};
            border: 1px solid {accent_hex};
            border-radius: {radius_px}px;
            box-shadow: {box_shadow_glow};
        }}
        .scoutai-home-kicker {{
            margin: 0 0 4px 0;
            font-size: 11px;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 1.8px;
            color: {accent_hex} !important;
        }}
        .scoutai-home-title {{
            margin: 0;
            font-size: clamp(17px, 2.2vw, 24px);
            font-weight: 800;
            line-height: 1.2;
            color: {tema['text_color']} !important;
        }}
    </style>
    """, unsafe_allow_html=True)

    _, col_home, _ = st.columns([0.16, 0.68, 0.16])
    with col_home:
        st.markdown(
            "<div class='scoutai-home-banner'>"
            "<div class='scoutai-home-kicker'>ScoutAI · Match Analysis</div>"
            "<h1 class='scoutai-home-title'>Benvenuti nell'app ufficiale dell'USO Nuvolento - 2011</h1>"
            "</div>",
            unsafe_allow_html=True,
        )

        opzioni_home = ottieni_opzioni_accesso_home(st.session_state.get("database_giocatori", {}))
        qp_utente = st.query_params.get("utente", "")
        if qp_utente in opzioni_home:
            default_utente = qp_utente
        elif st.session_state.get("utente_attivo") in opzioni_home:
            default_utente = st.session_state["utente_attivo"]
        elif st.session_state.get("ultimo_utente_home") in opzioni_home:
            default_utente = st.session_state["ultimo_utente_home"]
        else:
            default_utente = opzioni_home[0]

        col_sel_u, col_btn_u = st.columns([1.4, 1.0])
        with col_sel_u:
            utente_scelto = st.selectbox(
                "Chi sta accedendo",
                options=opzioni_home,
                index=opzioni_home.index(default_utente),
                key="sel_utente_home",
                label_visibility="collapsed"
            )
        with col_btn_u:
            clic_inizia = st.button("Inizia l'analisi", use_container_width=True, key="btn_inizia_analisi")

        stat_u = st.session_state.get("statistiche_accessi", {}).get(
            utente_scelto, {"count": 0, "ultimo_accesso": "Mai"}
        )
        st.caption(
            f"👤 Utente selezionato: **{utente_scelto}** · Accessi totali: **{stat_u.get('count', 0)}** "
            f"(Ultimo: {stat_u.get('ultimo_accesso', 'Mai')})"
        )

        if clic_inizia:
            stats = st.session_state.setdefault("statistiche_accessi", {})
            rec = stats.get(utente_scelto, {"count": 0, "ultimo_accesso": ""})
            rec["count"] = int(rec.get("count", 0)) + 1
            rec["ultimo_accesso"] = datetime.now().strftime("%d/%m/%Y %H:%M")
            stats[utente_scelto] = rec

            st.session_state["ultimo_utente_home"] = utente_scelto
            st.session_state["utente_attivo"] = utente_scelto
            st.session_state["salva_utente_su_client"] = utente_scelto
            st.session_state["home_entered"] = True
            st.query_params["utente"] = utente_scelto
            salva_dati_su_disco()
            st.rerun()

        st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)

        if HOME_IMAGE_PATH and os.path.exists(HOME_IMAGE_PATH):
            st.image(HOME_IMAGE_PATH, use_container_width=True)
        else:
            st.info("Salva l'immagine come `eagle.jpg` nella cartella dell'app per mostrarla nella schermata Home.")

    st.stop()

# =====================================================================
# PERSISTENZA CLIENT (SALVA UTENTE IN LOCALSTORAGE DOPO IL PRIMO ACCESSO)
# =====================================================================
if st.session_state.get("salva_utente_su_client"):
    sincronizza_client_localstorage(utente_da_salvare=st.session_state["salva_utente_su_client"])
    st.session_state["salva_utente_su_client"] = None

# =====================================================================
# HEADER CON LOGO IN ALTO A SINISTRA
# =====================================================================
col_logo_h, col_title_h = [st.columns([0.08, 0.92])[i] for i in range(2)]
with col_logo_h:
    if LOGO_PATH and os.path.exists(LOGO_PATH):
        st.image(LOGO_PATH, width=65)
    else:
        st.markdown("⚽")
with col_title_h:
    st.markdown("<h2 style='margin-bottom:0; padding-top:8px;'>USO Nuvolento - ScoutAI Match Analysis</h2>", unsafe_allow_html=True)

st.divider()


# =====================================================================
# MOTORE DI CALCOLO VOTO & BONUS/MALUS A 2 DECIMALI
# =====================================================================
def calcola_voto(p, is_portiere=False):
    """Calcola il voto finale a 2 decimali partendo da 6.00 + totale bonus/malus a 2 decimali."""
    try:
        minuti_giocati = int(p.get("minuti", 80))
        if minuti_giocati <= 0:
            return None

        bm = calcola_bonus_malus_2dec(p, is_portiere=is_portiere)
        rating = round(6.00 + bm["totale"], 2)
        return round(max(1.00, min(10.00, rating)), 2)
    except Exception:
        return 6.00


def calcola_trend_giocatore(storico_voti):
    if len(storico_voti) < 2:
        return "Stabile (↔️)"
    diff = round(storico_voti[-1] - (sum(storico_voti[:-1]) / len(storico_voti[:-1])), 2)
    if diff > 0:
        return f"In Crescita 📈 (+{fmt_dec2(diff)})"
    elif diff < 0:
        return f"In Decrescita 📉 ({fmt_dec2(diff)})"
    return "Stabile (↔️)"


def calcola_statistiche_stagionali_giocatore(nome_giocatore, db_partite, db_giocatori):
    """Calcola il profilo completo stagionale e partita per partita di un singolo giocatore."""
    partite_ord = sorted(
        db_partite.items(),
        key=lambda item: parse_data_partita(item[1].get("data", "01/01/2026"))
    )

    storico_voti = []
    serie_match = []
    tot_minuti = 0
    pres_tit = 0
    pres_sub = 0
    tot_gol = 0
    tot_assist = 0
    tot_errori = 0
    tot_parate = 0
    tot_gol_sub = 0
    tot_amm = 0
    tot_esp = 0
    tot_bm = 0.00
    lista_imp = []
    lista_ges = []
    lista_sic = []
    ruoli_usati = {}
    is_por_prevalente = "POR" in (db_giocatori.get(nome_giocatore, {}).get("ruolo", "").upper())

    for idx_ord, (p_nome, p_val) in enumerate(partite_ord, start=1):
        formazione = p_val.get("formazione", {})
        for n, nome in formazione.items():
            if nome != nome_giocatore:
                continue
            d_p = p_val.get("dati_prestazione", {}).get(nome_giocatore, {})
            if not d_p:
                continue

            min_g = int(d_p.get("minuti", 0))
            num_maglia = int(n) if str(n).isdigit() else 0
            is_portiere = (str(n) in ["1", "12"])
            if is_portiere:
                is_por_prevalente = True

            fp = estrai_fairplay_compat(d_p)
            if fp["ammonito"]:
                tot_amm += 1
            if fp["espulso"]:
                tot_esp += 1

            voto_m = calcola_voto(d_p, is_portiere) if min_g > 0 else None
            if min_g > 0 and voto_m is not None:
                bm_g = calcola_bonus_malus_2dec(d_p, is_portiere=is_portiere)
                tot_bm = round(tot_bm + bm_g["totale"], 2)
                storico_voti.append(voto_m)
                tot_minuti += min_g
                if 1 <= num_maglia <= 11:
                    pres_tit += 1
                elif 12 <= num_maglia <= 20:
                    pres_sub += 1
                serie_match.append({
                    "Ordine": idx_ord,
                    "Partita": p_nome,
                    "Data": p_val.get("data", "N.D."),
                    "Minuti": min_g,
                    "Voto": voto_m,
                })

            if is_portiere or "sicurezza_portiere" in d_p or "parate_decisive" in d_p:
                dp = estrai_dati_portiere_compat(d_p)
                if min_g > 0:
                    lista_sic.append(dp["sicurezza_portiere"])
                tot_parate += dp["parate_decisive"]
                tot_gol_sub += dp["gol_subiti"]
                tot_errori += dp["errori_gravi"]
                ruoli_usati["POR"] = ruoli_usati.get("POR", 0) + 1
            else:
                dm = estrai_dati_movimento_compat(d_p)
                if min_g > 0:
                    lista_imp.append(dm["impatto_partita"])
                    lista_ges.append(dm["gestione_palla"])
                tot_gol += dm["gol_fatti"]
                tot_assist += dm["assist"]
                tot_errori += dm["errori_gravi"]
                rc = d_p.get("ruolo_campo") or ruolo_default_da_rosa(db_giocatori.get(nome_giocatore, {}).get("ruolo", ""))
                ruoli_usati[rc] = ruoli_usati.get(rc, 0) + 1

    media_voto = round(sum(storico_voti) / len(storico_voti), 2) if storico_voti else None
    best_voto = round(max(storico_voti), 2) if storico_voti else None
    ruolo_freq = max(ruoli_usati.items(), key=lambda x: x[1])[0] if ruoli_usati else ruolo_default_da_rosa(
        db_giocatori.get(nome_giocatore, {}).get("ruolo", "")
    )

    return {
        "nome": nome_giocatore,
        "ruolo_rosa": db_giocatori.get(nome_giocatore, {}).get("ruolo", "-"),
        "ruolo_prevalente": ruolo_freq,
        "is_portiere": is_por_prevalente,
        "presenze": pres_tit + pres_sub,
        "titolari": pres_tit,
        "subentri": pres_sub,
        "minuti": tot_minuti,
        "media_voto": media_voto,
        "best_voto": best_voto,
        "totale_bm": round(tot_bm, 2),
        "trend": calcola_trend_giocatore(storico_voti),
        "gol": tot_gol,
        "assist": tot_assist,
        "errori": tot_errori,
        "parate": tot_parate,
        "gol_subiti": tot_gol_sub,
        "ammonizioni": tot_amm,
        "espulsioni": tot_esp,
        "impatto_medio": calcola_media_giudizio(lista_imp, OPZIONI_IMPATTO_PARTITA, SCALA_IMPATTO_PARTITA),
        "gestione_media": calcola_media_giudizio(lista_ges, OPZIONI_GESTIONE_PALLA, SCALA_GESTIONE_PALLA),
        "sicurezza_media": calcola_media_giudizio(lista_sic, OPZIONI_SICUREZZA_PORTIERE, SCALA_SICUREZZA_PORTIERE),
        "serie_match": serie_match,
    }


def calcola_top3_mvp_partita(p_val, db_partite, db_giocatori):
    """
    Calcola i migliori 3 giocatori di una singola partita garantendo SEMPRE
    1 solo giocatore al 1° posto, 1 solo al 2° posto e 1 solo al 3° posto
    (nessuna sovrapposizione / ex aequo).
    """
    candidati = []
    for n, nome in p_val.get("formazione", {}).items():
        if not nome:
            continue
        d_p = p_val.get("dati_prestazione", {}).get(nome, {})
        if not d_p:
            continue
        min_partita = int(d_p.get("minuti", 0))
        if min_partita <= 0:
            continue

        is_portiere = (str(n) in ["1", "12"])
        voto = calcola_voto(d_p, is_portiere=is_portiere)
        if voto is None:
            continue

        bm = calcola_bonus_malus_2dec(d_p, is_portiere=is_portiere)
        bm_tot = round(float(bm["totale"]), 2)

        if is_portiere or "sicurezza_portiere" in d_p or "parate_decisive" in d_p:
            dp = estrai_dati_portiere_compat(d_p)
            gol = 0
            assist = int(dp["parate_decisive"])
            errori = int(dp["errori_gravi"] + dp["gol_subiti"])
            ruolo_lbl = "POR"
        else:
            dm = estrai_dati_movimento_compat(d_p)
            gol = int(dm["gol_fatti"])
            assist = int(dm["assist"])
            errori = int(dm["errori_gravi"])
            ruolo_lbl = d_p.get("ruolo_campo") or ruolo_default_da_rosa(db_giocatori.get(nome, {}).get("ruolo", ""))

        punteggio_contributo = round((gol + assist) - errori, 2)
        num_maglia_int = int(n) if str(n).isdigit() else 999

        candidati.append({
            "nome": nome,
            "maglia": str(n),
            "_num_maglia": num_maglia_int,
            "ruolo": ruolo_lbl,
            "voto": round(float(voto), 2),
            "bm_totale": bm_tot,
            "punteggio_contributo": punteggio_contributo,
            "gol": gol,
            "assist": assist,
            "errori": errori,
            "min_partita": min_partita,
        })

    if not candidati:
        return []

    candidati.sort(
        key=lambda c: (
            -c["voto"],
            -c["bm_totale"],
            -c["punteggio_contributo"],
            -c["gol"],
            -c["assist"],
            c["errori"],
            -c["min_partita"],
            c["_num_maglia"],
            c["nome"].lower(),
        )
    )

    top3 = []
    for idx, c in enumerate(candidati[:3], start=1):
        item = dict(c)
        item["posizione"] = idx
        item["pari_merito"] = False
        top3.append(item)

    return top3


def calcola_mvp_partita(p_val, db_partite, db_giocatori):
    """Restituisce l'MVP nr. 1 univoco di una singola partita."""
    top3 = calcola_top3_mvp_partita(p_val, db_partite, db_giocatori)
    if not top3:
        return []
    return [top3[0]]


def calcola_mvp_stagione(db_partite, db_giocatori):
    """
    Calcola l'MVP della stagione considerando SOLO i giocatori che compaiono
    almeno una volta come MVP nr. 1 in una singola partita.
    """
    giocatori_mvp_nr1 = set()
    for _, p_val in db_partite.items():
        mvp_gara = calcola_mvp_partita(p_val, db_partite, db_giocatori)
        for m in mvp_gara:
            if m.get("nome"):
                giocatori_mvp_nr1.add(m["nome"])

    if not giocatori_mvp_nr1:
        return []

    agg = {}
    for _, p_val in db_partite.items():
        for n, nome in p_val.get("formazione", {}).items():
            if not nome or nome not in giocatori_mvp_nr1:
                continue
            d_p = p_val.get("dati_prestazione", {}).get(nome, {})
            if not d_p:
                continue
            min_p = int(d_p.get("minuti", 0))
            if min_p <= 0:
                continue

            is_portiere = (str(n) in ["1", "12"])
            voto = calcola_voto(d_p, is_portiere=is_portiere)
            if voto is None:
                continue

            bm = calcola_bonus_malus_2dec(d_p, is_portiere=is_portiere)

            if nome not in agg:
                agg[nome] = {
                    "nome": nome,
                    "ruolo": ruolo_default_da_rosa(db_giocatori.get(nome, {}).get("ruolo", "")),
                    "voti": [],
                    "bm_totale": 0.00,
                    "gol": 0,
                    "assist": 0,
                    "errori": 0,
                    "min_stagione": 0,
                }

            agg[nome]["voti"].append(round(float(voto), 2))
            agg[nome]["bm_totale"] = round(agg[nome]["bm_totale"] + float(bm["totale"]), 2)
            agg[nome]["min_stagione"] += min_p

            if is_portiere or "sicurezza_portiere" in d_p or "parate_decisive" in d_p:
                dp = estrai_dati_portiere_compat(d_p)
                agg[nome]["assist"] += int(dp["parate_decisive"])
                agg[nome]["errori"] += int(dp["errori_gravi"] + dp["gol_subiti"])
                agg[nome]["ruolo"] = "POR"
            else:
                dm = estrai_dati_movimento_compat(d_p)
                agg[nome]["gol"] += int(dm["gol_fatti"])
                agg[nome]["assist"] += int(dm["assist"])
                agg[nome]["errori"] += int(dm["errori_gravi"])
                rc = d_p.get("ruolo_campo")
                if rc:
                    agg[nome]["ruolo"] = rc

    if not agg:
        return []

    candidati_stag = []
    for rec in agg.values():
        media_voto = round(sum(rec["voti"]) / len(rec["voti"]), 2)
        punteggio_tot = round((rec["gol"] + rec["assist"]) - rec["errori"], 2)
        candidati_stag.append({
            "nome": rec["nome"],
            "ruolo": rec["ruolo"],
            "media_voto": media_voto,
            "bm_totale": round(rec["bm_totale"], 2),
            "punteggio_contributo": punteggio_tot,
            "gol": rec["gol"],
            "assist": rec["assist"],
            "errori": rec["errori"],
            "min_stagione": rec["min_stagione"],
        })

    def _chiave_stag(c):
        return (
            -c["media_voto"],
            -c["bm_totale"],
            -c["punteggio_contributo"],
            -c["gol"],
            -c["assist"],
            c["errori"],
            c["min_stagione"],
        )

    migliore = min(candidati_stag, key=_chiave_stag)
    chiave_migliore = _chiave_stag(migliore)
    pari = [c for c in candidati_stag if _chiave_stag(c) == chiave_migliore]
    if len(pari) > 1:
        pari.sort(key=lambda c: c["nome"].lower())
        return [pari[0]]
    return pari


# =====================================================================
# GENERATORE PDF (OPZIONALE SE REPORTLAB È DISPONIBILE)
# =====================================================================
def _crea_immagine_pdf_adattata(img_path, max_w=34, max_h=34):
    """Crea un RLImage proporzionato entro max_w x max_h senza distorcere la foto."""
    if not img_path or not os.path.exists(img_path):
        return None
    try:
        if PIL_AVAILABLE:
            with PILImage.open(img_path) as im:
                w, h = im.size
                if w > 0 and h > 0:
                    scala = min(max_w / float(w), max_h / float(h))
                    return RLImage(img_path, width=max(12.0, w * scala), height=max(12.0, h * scala))
        return RLImage(img_path, width=max_w, height=max_h)
    except Exception:
        return None


def genera_pdf_partita(match_name, match_data, db_giocatori, accent_hex):
    if not REPORTLAB_AVAILABLE:
        return None
    filename = f"Report_Partita_{match_name.replace(' ', '_')}.pdf"
    doc = SimpleDocTemplate(filename, pagesize=A4)
    elements = []
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        'TitleStyle', parent=styles['Heading1'], fontName='Helvetica-Bold',
        fontSize=15, textColor=colors.HexColor(accent_hex), alignment=1, spaceAfter=8
    )
    sub_style = ParagraphStyle(
        'SubStyle', parent=styles['Normal'], fontName='Helvetica',
        fontSize=10, textColor=colors.HexColor("#cccccc"), alignment=1, spaceAfter=15
    )
    cell_style = ParagraphStyle(
        'CellStyle', parent=styles['Normal'], fontName='Helvetica',
        fontSize=8.5, textColor=colors.whitesmoke, alignment=1, leading=10
    )

    if LOGO_PATH and os.path.exists(LOGO_PATH):
        logo_pdf = _crea_immagine_pdf_adattata(LOGO_PATH, max_w=50, max_h=50)
        if logo_pdf:
            elements.append(logo_pdf)

    met_xg = calcola_metriche_xg_partita(match_data)
    xg_pdf_txt = (
        f"{fmt_dec2(met_xg['xg_partita'])} (Gol - xG: {met_xg['diff_gol_xg']:+.2f})"
        if (met_xg["compilato"] and not met_xg["nd"] and met_xg["diff_gol_xg"] is not None)
        else (f"{fmt_dec2(met_xg['xg_partita'])}" if (met_xg["compilato"] and not met_xg["nd"]) else "N.D.")
    )

    elements.append(Paragraph(f"<b>USO Nuvolento - Report Partita: {match_name}</b>", title_style))
    elements.append(Paragraph(
        f"<b>Avversario:</b> {match_data.get('avversario', '')} | "
        f"<b>Risultato:</b> {match_data.get('risultato', 'N.D.')} | "
        f"<b>{match_data.get('casa_trasferta', 'Casa')}</b> | <b>xG:</b> {xg_pdf_txt}",
        sub_style
    ))
    elements.append(Paragraph(
        f"<b>Modulo:</b> {match_data['modulo']} | <b>Data:</b> {match_data['data']}",
        sub_style
    ))
    elements.append(Spacer(1, 10))

    t_data = [["N°", "Foto", "Giocatore", "Ruolo / Area", "Min.", "Valutazione & B/M", "Voto"]]
    for num, nome in match_data["formazione"].items():
        if not nome:
            continue
        p_dati = match_data.get("dati_prestazione", {}).get(nome, {})
        is_portiere = (str(num) in ["1", "12"])
        voto_calcolato = calcola_voto(p_dati, is_portiere) if p_dati else None
        bm_dict = calcola_bonus_malus_2dec(p_dati, is_portiere=is_portiere) if p_dati else {"totale": 0.00}
        voto_str = fmt_dec2(voto_calcolato) if voto_calcolato is not None else "N.D."
        bm_str = f"{bm_dict['totale']:+.2f}"
        fp = estrai_fairplay_compat(p_dati)
        fp_txt = []
        if fp["ammonito"]:
            fp_txt.append("Amm.")
        if fp["espulso"]:
            fp_txt.append("Esp.")
        fp_suffix = f" | FP: {','.join(fp_txt)}" if fp_txt else ""

        if is_portiere:
            ruolo_label = "POR (Porta)"
            dp = estrai_dati_portiere_compat(p_dati)
            stats = (
                f"Sicurezza: {dp['sicurezza_portiere']} | Parate dec.: {dp['parate_decisive']} | "
                f"Gol sub.: {dp['gol_subiti']} | Errori: {dp['errori_gravi']} | B/M: {bm_str}{fp_suffix}"
            )
        else:
            ruolo_c = p_dati.get("ruolo_campo") or ruolo_default_da_rosa(
                db_giocatori.get(nome, {}).get("ruolo", "")
            )
            ruolo_label = f"{ruolo_c} ({get_etichetta_area(ruolo_c)})"
            dm = estrai_dati_movimento_compat(p_dati)
            stats = (
                f"Impatto: {dm['impatto_partita']} | Palla: {dm['gestione_palla']} | "
                f"Gol: {dm['gol_fatti']} | Assist: {dm['assist']} | Errori: {dm['errori_gravi']} | B/M: {bm_str}{fp_suffix}"
            )

        foto_path = ottieni_foto_valida(nome, db_giocatori)
        foto_cell = _crea_immagine_pdf_adattata(foto_path, max_w=28, max_h=28) if foto_path else Paragraph("-", cell_style)

        t_data.append([
            str(num),
            foto_cell,
            Paragraph(nome, cell_style),
            Paragraph(ruolo_label, cell_style),
            f"{p_dati.get('minuti', 80)}'",
            Paragraph(stats, cell_style),
            voto_str
        ])

    t = Table(t_data, colWidths=[28, 36, 85, 82, 40, 214, 44], repeatRows=1)
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor(accent_hex)),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 1), (-1, -1), 8.5),
        ('TEXTCOLOR', (0, 1), (-1, -1), colors.whitesmoke),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#333333")),
        ('BACKGROUND', (0, 1), (-1, -1), colors.HexColor("#141721")),
        ('TOPPADDING', (0, 1), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 1), (-1, -1), 4),
    ]))
    elements.append(t)
    doc.build(elements)
    return filename


# =====================================================================
# SIDEBAR, LOGIN ADMIN, PERSISTENZA SELEZIONE PARTITA & NAVIGAZIONE
# =====================================================================
db_giocatori = st.session_state["database_giocatori"]
db_partite = st.session_state["database_partite"]
auth_cfg = st.session_state["auth_config"]
pesi_xg_correnti = ottieni_pesi_xg_attivi()

if time.time() - st.session_state["last_auto_save"] > 30:
    st.session_state["last_auto_save"] = time.time()
    salva_dati_su_disco()

partite_ordinate_chiavi = [
    item[0] for item in sorted(
        db_partite.items(),
        key=lambda x: parse_data_partita(x[1].get("data", "01/01/2026"))
    )
]

if partite_ordinate_chiavi:
    if st.session_state.get("partita_attiva") not in partite_ordinate_chiavi:
        st.session_state["partita_attiva"] = partite_ordinate_chiavi[0]
else:
    st.session_state["partita_attiva"] = None


def get_partita_attiva_corrente():
    if not partite_ordinate_chiavi:
        return None
    curr = st.session_state.get("partita_attiva")
    if curr in partite_ordinate_chiavi:
        return curr
    st.session_state["partita_attiva"] = partite_ordinate_chiavi[0]
    return partite_ordinate_chiavi[0]


def selettore_partita_persistente(label, widget_key):
    """Renderizza un selectbox sincronizzato con partita_attiva e salvato su disco al cambio."""
    if not partite_ordinate_chiavi:
        return st.selectbox(label, ["Nessuna Partita"], key=widget_key)

    corrente = get_partita_attiva_corrente()
    idx = partite_ordinate_chiavi.index(corrente) if corrente in partite_ordinate_chiavi else 0

    def _on_change_partita():
        scelta = st.session_state.get(widget_key)
        if scelta in db_partite:
            st.session_state["partita_attiva"] = scelta
            salva_dati_su_disco()

    return st.selectbox(
        label,
        partite_ordinate_chiavi,
        index=idx,
        key=widget_key,
        on_change=_on_change_partita
    )


with st.sidebar:
    utente_corrente_sb = st.session_state.get("utente_attivo") or st.session_state.get("ultimo_utente_home")
    if utente_corrente_sb:
        tot_u_sb = st.session_state.get("statistiche_accessi", {}).get(utente_corrente_sb, {}).get("count", 0)
        st.caption(f"👤 Connesso come: **{utente_corrente_sb}** ({tot_u_sb} accessi)")

    if st.button("🏠 Schermata Home", use_container_width=True, key="btn_torna_home"):
        st.session_state["video_in_riproduzione_id"] = None
        st.session_state["home_entered"] = False
        st.rerun()

    st.markdown("### 🔐 Accesso & Ruoli")
    if st.session_state["is_admin"]:
        st.success("Modalità attiva: **Admin**")
        if st.button("🔒 Blocca (Passa a Ragazzi)", use_container_width=True, key="btn_lock_admin"):
            st.session_state["is_admin"] = False
            st.rerun()
    else:
        st.info(
            "Modalità attiva: **Ragazzi (Sola Lettura)**"
            if auth_cfg.get("read_only_boys", True)
            else "Modalità attiva: **Lettura Aperta**"
        )
        with st.popover("🔑 Login Admin", use_container_width=True):
            pin_input = st.text_input("Inserisci PIN Admin", type="password", key="admin_pin_input")
            if st.button("Sblocca Admin", use_container_width=True, key="btn_unlock_admin"):
                if _hash_pin(pin_input.strip()) == auth_cfg["admin_pin_hash"]:
                    st.session_state["is_admin"] = True
                    st.rerun()
                else:
                    st.error("PIN non valido.")

    st.divider()

    schede_attive_cfg = [
        s for s in auth_cfg.get("schede_attive", TUTTE_LE_SCHEDE_APP)
        if s in TUTTE_LE_SCHEDE_APP
    ] or ["📈 Riepilogo Squadra"]
    applica_nascoste_ad_admin = bool(auth_cfg.get("applica_nascoste_ad_admin", False))

    if st.session_state["is_admin"]:
        base_admin = schede_attive_cfg if applica_nascoste_ad_admin else TUTTE_LE_SCHEDE_APP
        sezioni_disponibili = list(base_admin) + ["🛡️ Pannello Admin"]
    else:
        ammesse_ragazzi = [
            s for s in auth_cfg.get("sezioni_ragazzi", [])
            if s in TUTTE_LE_SCHEDE_APP and s in schede_attive_cfg
        ]
        if not ammesse_ragazzi:
            ammesse_ragazzi = [
                s for s in schede_attive_cfg
                if s in [
                    "🎯 Expected Goals (xG)",
                    "🎥 Video Analisi",
                    "🎬 Altri Video",
                    "📈 Riepilogo Squadra",
                    "⚖️ Confronto Giocatori",
                    "📊 Grafici & Analisi Visiva",
                    "🏅 MVP",
                    "🟨 Fair Play",
                ]
            ] or [schede_attive_cfg[0]]
        sezioni_disponibili = ammesse_ragazzi

    menu = st.radio("Navigazione", sezioni_disponibili)
    if menu != "🎬 Altri Video" and st.session_state.get("video_in_riproduzione_id") is not None:
        st.session_state["video_in_riproduzione_id"] = None

if is_sola_lettura():
    st.info("👀 **Modalità Sola Lettura (Ragazzi):** puoi consultare i dati condivisi senza modificare formazioni, voti, video o impostazioni.")

# =====================================================================
# 1. SETUP PARTITE & FORMAZIONI
# =====================================================================
if menu == "📋 Setup Partite & Formazioni":
    st.title("📋 Setup Partite & Formazioni Titolari / Riserve")
    lettura_only = is_sola_lettura()

    col_sel_p, col_new_p, col_del_p = st.columns([3, 0.4, 0.4])
    with col_sel_p:
        partita_selezionata = selettore_partita_persistente("Seleziona Partita", "sel_partita_setup")
    with col_new_p:
        if not lettura_only:
            st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
            with st.expander("➕"):
                with st.form("form_nuova_partita"):
                    n_avv = st.text_input("Squadra Avversaria")
                    n_data = st.text_input("Data (es. 29/03/2026)")
                    n_mod = st.selectbox("Modulo Titolari", ["4-3-3", "4-4-2", "3-5-2", "4-2-3-1"])
                    n_ris = st.text_input("Risultato (es. 2-1)", value="N.D.")
                    n_ct = st.selectbox("Casa / Trasferta", ["Casa", "Trasferta"])
                    if st.form_submit_button("💾") and n_avv:
                        nome_p = f"{n_avv} ({n_data})"
                        if nome_p not in db_partite:
                            db_partite[nome_p] = {
                                "avversario": n_avv, "data": n_data, "modulo": n_mod,
                                "risultato": n_ris, "casa_trasferta": n_ct, "youtube_link": "",
                                "formazione": {str(i): "" for i in range(1, 21)},
                                "dati_prestazione": {},
                                "xg_dati": {
                                    "compilato": False,
                                    "nd": False,
                                    "tiri_area": 0,
                                    "tiri_fuori": 0,
                                    "rigori": 0,
                                    "gol_fatti": None,
                                },
                            }
                            st.session_state["partita_attiva"] = nome_p
                            salva_dati_su_disco()
                            st.success(f"Partita {nome_p} creata!")
                            st.rerun()
    with col_del_p:
        if not lettura_only:
            st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
            with st.expander("➖"):
                if db_partite and partita_selezionata in db_partite:
                    st.warning(f"Eliminare '{partita_selezionata}'?")
                    if st.button("🗑️ Conferma"):
                        del db_partite[partita_selezionata]
                        rimanenti = sorted(
                            db_partite.keys(),
                            key=lambda k: parse_data_partita(db_partite[k].get("data", "01/01/2026"))
                        )
                        st.session_state["partita_attiva"] = rimanenti[0] if rimanenti else None
                        salva_dati_su_disco()
                        st.success("Partita eliminata!")
                        st.rerun()
                else:
                    st.info("Nessuna partita.")

    if db_partite and partita_selezionata in db_partite:
        p_info = db_partite[partita_selezionata]
        assicura_struttura_xg(p_info)

        if "risultato" not in p_info:
            p_info["risultato"] = "N.D."
        if "casa_trasferta" not in p_info:
            p_info["casa_trasferta"] = "Casa"
        if "youtube_link" not in p_info:
            p_info["youtube_link"] = ""
        if "dati_prestazione" not in p_info:
            p_info["dati_prestazione"] = {}
        if "formazione" not in p_info or not isinstance(p_info["formazione"], dict):
            p_info["formazione"] = {str(i): "" for i in range(1, 21)}

        st.divider()
        st.subheader(f"⚙️ Configurazione Partita & Formazione: {partita_selezionata}")

        formazione_corrente = p_info["formazione"]

        if lettura_only:
            st.markdown(
                f"**Avversario:** {p_info.get('avversario', '')} · "
                f"**Risultato:** {p_info.get('risultato', 'N.D.')} · "
                f"**{p_info.get('casa_trasferta', 'Casa')}** · "
                f"**Modulo:** {p_info.get('modulo', 'N.D.')}"
            )
            righe_formazione = []
            for i in range(1, 21):
                gioc_slot = formazione_corrente.get(str(i), formazione_corrente.get(i, ""))
                if gioc_slot:
                    righe_formazione.append({
                        "Maglia": f"N° {i}",
                        "Tipo": "Titolare" if i <= 11 else "Riserva",
                        "Giocatore": gioc_slot,
                        "Ruolo Rosa": db_giocatori.get(gioc_slot, {}).get("ruolo", "-")
                    })
            if righe_formazione:
                st.table(pd.DataFrame(righe_formazione))
            else:
                st.info("Formazione non ancora impostata per questa partita.")
        else:
            tutta_rosa = list(db_giocatori.keys())

            formazione_live = {}
            for idx_slot in range(1, 21):
                chiave_w = f"tit_{idx_slot}_{partita_selezionata}" if idx_slot <= 11 else f"res_{idx_slot}_{partita_selezionata}"
                if chiave_w in st.session_state:
                    val_w = st.session_state[chiave_w]
                else:
                    val_w = formazione_corrente.get(str(idx_slot), formazione_corrente.get(idx_slot, ""))
                    st.session_state[chiave_w] = val_w if val_w in tutta_rosa else ""
                formazione_live[str(idx_slot)] = st.session_state[chiave_w]

            st.markdown('<div class="scoutai-box">', unsafe_allow_html=True)
            c_avv, c_res, c_ct, c_mod = st.columns(4)
            with c_avv:
                nuovo_avv = st.text_input(
                    "Squadra Avversaria",
                    value=p_info.get("avversario", ""),
                    key=f"cfg_avv_{partita_selezionata}"
                )
            with c_res:
                nuovo_risultato = st.text_input(
                    "Risultato (es. 3-1)",
                    value=p_info.get("risultato", "N.D."),
                    key=f"cfg_ris_{partita_selezionata}"
                )
            with c_ct:
                ct_opts = ["Casa", "Trasferta"]
                idx_ct = ct_opts.index(p_info.get("casa_trasferta", "Casa")) if p_info.get("casa_trasferta", "Casa") in ct_opts else 0
                nuovo_ct = st.selectbox(
                    "Casa / Trasferta",
                    ct_opts,
                    index=idx_ct,
                    key=f"cfg_ct_{partita_selezionata}"
                )
            with c_mod:
                moduli_disponibili = ["4-3-3", "4-4-2", "3-5-2", "4-2-3-1"]
                idx_mod = moduli_disponibili.index(p_info["modulo"]) if p_info["modulo"] in moduli_disponibili else 0
                nuovo_modulo = st.selectbox(
                    "Modulo di Gioco",
                    moduli_disponibili,
                    index=idx_mod,
                    key=f"cfg_mod_{partita_selezionata}"
                )

            st.info("ℹ️ I numeri **1** e **12** sono assegnati ai Portieri. Non appena inserisci un giocatore in un box, scompare automaticamente dalle tendine degli altri box.")

            def _aggiorna_slot_formazione(slot_str):
                chiave_w = f"tit_{slot_str}_{partita_selezionata}" if int(slot_str) <= 11 else f"res_{slot_str}_{partita_selezionata}"
                p_info["formazione"][slot_str] = st.session_state.get(chiave_w, "")

            st.markdown("### 🔴 Titolari (Maglie 1 - 11)")
            cols_tit = st.columns(4)
            for i in range(1, 12):
                with cols_tit[(i-1) % 4]:
                    slot_s = str(i)
                    curr_val = formazione_live.get(slot_s, "")
                    selezionati_altrove = {
                        val for k, val in formazione_live.items()
                        if str(k) != slot_s and val
                    }
                    opzioni_slot = [""] + [g for g in tutta_rosa if g not in selezionati_altrove or g == curr_val]
                    if curr_val not in opzioni_slot:
                        st.session_state[f"tit_{i}_{partita_selezionata}"] = ""
                    label_ruolo = "PORTIERE" if i == 1 else "Titolare"
                    scelto_tit = st.selectbox(
                        f"N° {i} ({label_ruolo})",
                        opzioni_slot,
                        key=f"tit_{i}_{partita_selezionata}",
                        on_change=_aggiorna_slot_formazione,
                        args=(slot_s,)
                    )
                    p_info["formazione"][slot_s] = scelto_tit

            st.markdown("### 🔵 Riserve / Panchina (Maglie 12 - 20)")
            cols_res = st.columns(3)
            for i in range(12, 21):
                with cols_res[(i-12) % 3]:
                    slot_s = str(i)
                    curr_val = formazione_live.get(slot_s, "")
                    selezionati_altrove = {
                        val for k, val in formazione_live.items()
                        if str(k) != slot_s and val
                    }
                    opzioni_slot = [""] + [g for g in tutta_rosa if g not in selezionati_altrove or g == curr_val]
                    if curr_val not in opzioni_slot:
                        st.session_state[f"res_{i}_{partita_selezionata}"] = ""
                    label_ruolo = "PORTIERE RIS." if i == 12 else "Riserva"
                    scelto_res = st.selectbox(
                        f"N° {i} ({label_ruolo})",
                        opzioni_slot,
                        key=f"res_{i}_{partita_selezionata}",
                        on_change=_aggiorna_slot_formazione,
                        args=(slot_s,)
                    )
                    p_info["formazione"][slot_s] = scelto_res

            st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)
            if st.button("Conferma e Salva Dati Partita", use_container_width=True, key=f"btn_salva_setup_{partita_selezionata}"):
                p_info["avversario"] = (nuovo_avv or "").strip()
                p_info["risultato"] = (nuovo_risultato or "N.D.").strip()
                p_info["casa_trasferta"] = nuovo_ct
                p_info["modulo"] = nuovo_modulo
                st.session_state["partita_attiva"] = partita_selezionata
                salva_dati_su_disco()
                st.success("Dati partita e formazione salvati con successo!")
                st.rerun()

            st.divider()
            render_compilazione_rapida_xg(
                partita_selezionata,
                p_info,
                key_prefix="setup",
                consent_modifica_pesi=False,
            )
            st.markdown('</div>', unsafe_allow_html=True)

# =====================================================================
# 2. INSERIMENTO PARAMETRI & VOTI (2 DECIMALI + FAIR PLAY + xG RAPIDO)
# =====================================================================
elif menu == "⚡ Inserimento Parametri & Voti":
    st.title("⚡ Valutazione Snella Post-Partita & Voti (2 Decimali)")
    lettura_only = is_sola_lettura()

    if not db_partite:
        st.warning("⚠️ Crea prima una partita nella sezione 'Setup Partite & Formazioni'.")
        st.stop()

    partita_sel = selettore_partita_persistente("Seleziona Partita da Analizzare", "analizza_partita")
    p_dati = db_partite[partita_sel]
    assicura_struttura_xg(p_dati)

    if "dati_prestazione" not in p_dati:
        p_dati["dati_prestazione"] = {}

    col_tit_sez, col_btn_reset = st.columns([3.5, 1])
    with col_tit_sez:
        st.subheader(f"Analisi Match: {partita_sel} (Risultato: {p_dati.get('risultato', 'N.D.')} | {p_dati.get('casa_trasferta', 'Casa')})")
    with col_btn_reset:
        if not lettura_only:
            st.markdown("<div style='height: 18px;'></div>", unsafe_allow_html=True)
            if st.button("🔄 Ripristina valori", use_container_width=True, key=f"btn_ripristina_valori_{partita_sel}"):
                ripristina_parametri_partita(partita_sel, p_dati, db_giocatori)
                st.success("Valori ripristinati ai dati base (ruoli mantenuti)!")
                st.rerun()

    st.caption(
        "Modello Snello & Visivo a **2 decimali**: scegli **Impatto partita** e **Gestione palla / duelli** (pesati su **Difesa**, **Centrocampo** o **Attacco**), "
        "segna **Gol**, **Assist**, **Errori gravi** e le spunte **Amm** / **Esp** accanto al nome. "
        "**Voto** e **Bonus/Malus** sono calcolati e mostrati con **2 decimali**; l'espulsione applica **-1.00**."
    )

    if lettura_only:
        righe_lettura = []
        for n, nome in p_dati.get("formazione", {}).items():
            if not nome:
                continue
            is_portiere = (str(n) in ["1", "12"])
            p_g = p_dati.get("dati_prestazione", {}).get(nome, {})
            min_g = int(p_g.get("minuti", 0)) if p_g else 0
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
                ruolo_str = "POR (Porta)"
                righe_lettura.append({
                    "N°": str(n),
                    "Giocatore": nome,
                    "Fair Play": " · ".join(fp_label) if fp_label else "-",
                    "Ruolo / Area": ruolo_str,
                    "Minuti": f"{min_g}'",
                    "Sicurezza / Impatto": dp["sicurezza_portiere"],
                    "Parate / Palla": f"{dp['parate_decisive']} parate dec.",
                    "Gol / Gol Sub.": f"{dp['gol_subiti']} subiti",
                    "Assist": "-",
                    "Errori Gravi": dp["errori_gravi"],
                    "B/M": f"{bm_g['totale']:+.2f}" if min_g > 0 else "0.00",
                    "Voto": f"{fmt_dec2(voto_g)} / 10" if voto_g is not None else "N.D."
                })
            else:
                ruolo_c = p_g.get("ruolo_campo") or ruolo_default_da_rosa(db_giocatori.get(nome, {}).get("ruolo", ""))
                ruolo_str = f"{ruolo_c} ({get_etichetta_area(ruolo_c)})"
                dm = estrai_dati_movimento_compat(p_g)
                righe_lettura.append({
                    "N°": str(n),
                    "Giocatore": nome,
                    "Fair Play": " · ".join(fp_label) if fp_label else "-",
                    "Ruolo / Area": ruolo_str,
                    "Minuti": f"{min_g}'",
                    "Sicurezza / Impatto": dm["impatto_partita"],
                    "Parate / Palla": dm["gestione_palla"],
                    "Gol / Gol Sub.": dm["gol_fatti"],
                    "Assist": dm["assist"],
                    "Errori Gravi": dm["errori_gravi"],
                    "B/M": f"{bm_g['totale']:+.2f}" if min_g > 0 else "0.00",
                    "Voto": f"{fmt_dec2(voto_g)} / 10" if voto_g is not None else "N.D."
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

                is_portiere = (i == 1)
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
                            unsafe_allow_html=True
                        )
                    with c_amm_chk:
                        amm_val = st.checkbox("Amm.", value=fp_curr["ammonito"], key=f"amm_{partita_sel}_{i}")
                    with c_amm_dot:
                        col_dot_a = "#eab308" if amm_val else "rgba(148,163,184,0.22)"
                        glow_dot_a = "box-shadow:0 0 8px #eab308;" if amm_val else ""
                        st.markdown(f"<span class='scoutai-fp-dot' style='background:{col_dot_a};{glow_dot_a}' title='Stato Ammonizione'></span>", unsafe_allow_html=True)
                    with c_esp_chk:
                        esp_val = st.checkbox("Esp.", value=fp_curr["espulso"], key=f"esp_{partita_sel}_{i}")
                    with c_esp_dot:
                        col_dot_e = "#ef4444" if esp_val else "rgba(148,163,184,0.22)"
                        glow_dot_e = "box-shadow:0 0 8px #ef4444;" if esp_val else ""
                        st.markdown(f"<span class='scoutai-fp-dot' style='background:{col_dot_e};{glow_dot_e}' title='Stato Espulsione (-1.00 voto)'></span>", unsafe_allow_html=True)

                    c1, c2, c3, c4, c5, c_voto = st.columns([0.9, 1.4, 1.0, 1.0, 1.0, 1.15])
                    with c1:
                        minuti = st.number_input("Minuti", 0, 80, int(current_vals.get("minuti", 80)), key=f"min_{partita_sel}_{i}")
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
                            unsafe_allow_html=True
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
                            unsafe_allow_html=True
                        )
                    with c_amm_chk:
                        amm_val = st.checkbox("Amm.", value=fp_curr["ammonito"], key=f"amm_{partita_sel}_{i}")
                    with c_amm_dot:
                        col_dot_a = "#eab308" if amm_val else "rgba(148,163,184,0.22)"
                        glow_dot_a = "box-shadow:0 0 8px #eab308;" if amm_val else ""
                        st.markdown(f"<span class='scoutai-fp-dot' style='background:{col_dot_a};{glow_dot_a}' title='Stato Ammonizione'></span>", unsafe_allow_html=True)
                    with c_esp_chk:
                        esp_val = st.checkbox("Esp.", value=fp_curr["espulso"], key=f"esp_{partita_sel}_{i}")
                    with c_esp_dot:
                        col_dot_e = "#ef4444" if esp_val else "rgba(148,163,184,0.22)"
                        glow_dot_e = "box-shadow:0 0 8px #ef4444;" if esp_val else ""
                        st.markdown(f"<span class='scoutai-fp-dot' style='background:{col_dot_e};{glow_dot_e}' title='Stato Espulsione (-1.00 voto)'></span>", unsafe_allow_html=True)
                    with c_ruolo:
                        idx_ruolo = TUTTI_RUOLI_MOVIMENTO.index(val_ruolo)
                        ruolo_campo = st.selectbox("Ruolo", TUTTI_RUOLI_MOVIMENTO, index=idx_ruolo, key=f"ruolo_{partita_sel}_{i}", label_visibility="collapsed")

                    c1, c2, c3, c4, c5, c6, c_voto = st.columns([0.85, 1.35, 1.35, 0.8, 0.85, 0.9, 1.15])
                    with c1:
                        minuti = st.number_input("Minuti", 0, 80, int(current_vals.get("minuti", 80)), key=f"min_{partita_sel}_{i}")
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
                            unsafe_allow_html=True
                        )

                    p_dati["dati_prestazione"][nome_g] = temp_dict

                st.markdown("---")

            st.markdown(f"<br><hr style='border: 2px dashed {accent_hex};'><br>", unsafe_allow_html=True)

            st.markdown("### 🔵 RISERVE / PANCHINA (Maglie 12 - 20)")
            for i in range(12, 21):
                nome_g = p_dati["formazione"].get(str(i), p_dati["formazione"].get(i, ""))
                if not nome_g:
                    continue

                is_portiere = (i == 12)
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
                            unsafe_allow_html=True
                        )
                    with c_amm_chk:
                        amm_val = st.checkbox("Amm.", value=fp_curr["ammonito"], key=f"amm_res_{partita_sel}_{i}")
                    with c_amm_dot:
                        col_dot_a = "#eab308" if amm_val else "rgba(148,163,184,0.22)"
                        glow_dot_a = "box-shadow:0 0 8px #eab308;" if amm_val else ""
                        st.markdown(f"<span class='scoutai-fp-dot' style='background:{col_dot_a};{glow_dot_a}' title='Stato Ammonizione'></span>", unsafe_allow_html=True)
                    with c_esp_chk:
                        esp_val = st.checkbox("Esp.", value=fp_curr["espulso"], key=f"esp_res_{partita_sel}_{i}")
                    with c_esp_dot:
                        col_dot_e = "#ef4444" if esp_val else "rgba(148,163,184,0.22)"
                        glow_dot_e = "box-shadow:0 0 8px #ef4444;" if esp_val else ""
                        st.markdown(f"<span class='scoutai-fp-dot' style='background:{col_dot_e};{glow_dot_e}' title='Stato Espulsione (-1.00 voto)'></span>", unsafe_allow_html=True)

                    c1, c2, c3, c4, c5, c_voto = st.columns([0.9, 1.4, 1.0, 1.0, 1.0, 1.15])
                    with c1:
                        minuti = st.number_input("Min sub", 0, 80, int(current_vals.get("minuti", 0)), key=f"min_res_{partita_sel}_{i}")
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
                            unsafe_allow_html=True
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
                            unsafe_allow_html=True
                        )
                    with c_amm_chk:
                        amm_val = st.checkbox("Amm.", value=fp_curr["ammonito"], key=f"amm_res_{partita_sel}_{i}")
                    with c_amm_dot:
                        col_dot_a = "#eab308" if amm_val else "rgba(148,163,184,0.22)"
                        glow_dot_a = "box-shadow:0 0 8px #eab308;" if amm_val else ""
                        st.markdown(f"<span class='scoutai-fp-dot' style='background:{col_dot_a};{glow_dot_a}' title='Stato Ammonizione'></span>", unsafe_allow_html=True)
                    with c_esp_chk:
                        esp_val = st.checkbox("Esp.", value=fp_curr["espulso"], key=f"esp_res_{partita_sel}_{i}")
                    with c_esp_dot:
                        col_dot_e = "#ef4444" if esp_val else "rgba(148,163,184,0.22)"
                        glow_dot_e = "box-shadow:0 0 8px #ef4444;" if esp_val else ""
                        st.markdown(f"<span class='scoutai-fp-dot' style='background:{col_dot_e};{glow_dot_e}' title='Stato Espulsione (-1.00 voto)'></span>", unsafe_allow_html=True)
                    with c_ruolo:
                        idx_ruolo = TUTTI_RUOLI_MOVIMENTO.index(val_ruolo)
                        ruolo_campo = st.selectbox("Ruolo", TUTTI_RUOLI_MOVIMENTO, index=idx_ruolo, key=f"ruolo_res_{partita_sel}_{i}", label_visibility="collapsed")

                    c1, c2, c3, c4, c5, c6, c_voto = st.columns([0.85, 1.35, 1.35, 0.8, 0.85, 0.9, 1.15])
                    with c1:
                        minuti = st.number_input("Min sub", 0, 80, int(current_vals.get("minuti", 0)), key=f"min_res_{partita_sel}_{i}")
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
                            unsafe_allow_html=True
                        )

                    p_dati["dati_prestazione"][nome_g] = temp_dict_res

                st.markdown("---")

            if st.form_submit_button("💾 Salva Valutazioni e Calcola Voti"):
                st.session_state["partita_attiva"] = partita_sel
                salva_dati_su_disco()
                st.success("Valutazioni salvate automaticamente e voti aggiornati a 2 decimali!")
                st.rerun()

        st.divider()
        st.markdown('<div class="scoutai-box">', unsafe_allow_html=True)
        render_compilazione_rapida_xg(
            partita_sel,
            p_dati,
            key_prefix="voti",
            consent_modifica_pesi=False,
        )
        st.markdown('</div>', unsafe_allow_html=True)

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
                st.info("ℹ️ Modulo PDF disabilitato (ReportLab non installato nell'ambiente). Puoi usare l'export CSV.")
        with col_csv:
            righe_csv = []
            for n, nome in p_dati["formazione"].items():
                if not nome:
                    continue
                is_portiere = (str(n) in ["1", "12"])
                p_dati_g = p_dati["dati_prestazione"].get(nome, {})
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
                        "Voto": fmt_dec2(voto) if voto is not None else "N.D."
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
                        "Voto": fmt_dec2(voto) if voto is not None else "N.D."
                    })

            df_match = pd.DataFrame(righe_csv)
            if not df_match.empty:
                csv_data = df_match.to_csv(index=False).encode('utf-8')
                st.download_button("📊 Esporta CSV Match", csv_data, file_name=f"Match_{partita_sel}.csv", mime="text/csv")

# =====================================================================
# 3. EXPECTED GOALS (xG)
# =====================================================================
elif menu == "🎯 Expected Goals (xG)":
    st.title("🎯 Expected Goals (xG)")
    lettura_only = is_sola_lettura()

    if not db_partite:
        st.warning("⚠️ Crea prima una partita nella sezione 'Setup Partite & Formazioni'.")
        st.stop()

    for _, _p_xg in db_partite.items():
        if isinstance(_p_xg, dict):
            assicura_struttura_xg(_p_xg)

    pesi_xg_att = ottieni_pesi_xg_attivi()

    if not lettura_only:
        with st.expander("⚙️ Pesi Base dei Tiri (Tiri in Area / Tiri da Fuori / Rigori)", expanded=False):
            p_c1, p_c2, p_c3, p_c4 = st.columns([1.0, 1.0, 1.0, 1.1])
            with p_c1:
                nuovo_peso_area = st.number_input(
                    "Tiri in Area",
                    min_value=0.00,
                    max_value=2.00,
                    step=0.01,
                    format="%.2f",
                    value=float(pesi_xg_att["area"]),
                    key="xg_peso_area_main"
                )
            with p_c2:
                nuovo_peso_fuori = st.number_input(
                    "Tiri da Fuori",
                    min_value=0.00,
                    max_value=2.00,
                    step=0.01,
                    format="%.2f",
                    value=float(pesi_xg_att["fuori"]),
                    key="xg_peso_fuori_main"
                )
            with p_c3:
                nuovo_peso_rig = st.number_input(
                    "Rigori",
                    min_value=0.00,
                    max_value=2.00,
                    step=0.01,
                    format="%.2f",
                    value=float(pesi_xg_att["rigori"]),
                    key="xg_peso_rig_main"
                )
            with p_c4:
                st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
                b_salva_pesi = st.button("💾 Salva Pesi", use_container_width=True, key="btn_salva_pesi_xg_main")
                b_reset_pesi = st.button("🔄 Default", use_container_width=True, key="btn_reset_pesi_xg_main")

            if b_salva_pesi:
                st.session_state["pesi_xg"] = normalizza_pesi_xg({
                    "area": nuovo_peso_area,
                    "fuori": nuovo_peso_fuori,
                    "rigori": nuovo_peso_rig,
                })
                salva_dati_su_disco()
                st.success("Pesi base dei tiri aggiornati e salvati su disco!")
                st.rerun()

            if b_reset_pesi:
                st.session_state["pesi_xg"] = PESI_XG_DEFAULT.copy()
                salva_dati_su_disco()
                st.info("Pesi base ripristinati ai valori predefiniti (Area 0.18, Fuori 0.05, Rigori 0.76).")
                st.rerun()

    pesi_xg_att = ottieni_pesi_xg_attivi()

    partita_xg_sel = selettore_partita_persistente("Seleziona Partita", "sel_partita_xg")
    p_xg = db_partite[partita_xg_sel]
    xg_corr = assicura_struttura_xg(p_xg)
    met_xg_sel = calcola_metriche_xg_partita(p_xg, pesi_xg_att)

    st.subheader(f"📌 Riepilogo Partita Singola: {partita_xg_sel}")
    st.caption(
        f"Dettaglio pesi base: **Tiri in Area = {fmt_dec2(pesi_xg_att['area'])}** · "
        f"**Tiri da Fuori = {fmt_dec2(pesi_xg_att['fuori'])}** · "
        f"**Rigori = {fmt_dec2(pesi_xg_att['rigori'])}**"
    )

    mostra_valori_xg_sel = met_xg_sel["compilato"] and not met_xg_sel["nd"]
    m_xg1, m_xg2, m_xg3, m_xg4 = st.columns(4)
    m_xg1.metric(
        "🎯 xG Partita",
        fmt_dec2(met_xg_sel["xg_partita"]) if mostra_valori_xg_sel else "N.D."
    )
    m_xg2.metric(
        "⚽ Gol Fatti",
        str(met_xg_sel["gol_fatti"]) if (mostra_valori_xg_sel and met_xg_sel["gol_fatti"] is not None) else "N.D."
    )
    m_xg3.metric(
        "⚖️ Differenza (Gol - xG)",
        f"{met_xg_sel['diff_gol_xg']:+.2f}" if (mostra_valori_xg_sel and met_xg_sel["diff_gol_xg"] is not None) else "N.D."
    )
    m_xg4.metric(
        "🥅 Tiri Totali",
        str(met_xg_sel["tiri_totali"]) if mostra_valori_xg_sel else "N.D."
    )

    st.divider()
    st.subheader(f"✍️ Compilazione e Aggiornamento Partita: {partita_xg_sel}")

    if lettura_only:
        if mostra_valori_xg_sel:
            st.info(
                f"Partita già compilata — Area: **{met_xg_sel['tiri_area']}** · "
                f"Fuori: **{met_xg_sel['tiri_fuori']}** · Rigori: **{met_xg_sel['rigori']}** · "
                f"xG: **{fmt_dec2(met_xg_sel['xg_partita'])}**"
            )
        else:
            st.info("Dati xG per questa partita attualmente segnati come **N.D.** / non ancora compilati.")
    else:
        st.markdown('<div class="scoutai-box">', unsafe_allow_html=True)
        in_c1, in_c2, in_c3, in_c4 = st.columns(4)
        with in_c1:
            tiri_area_val = st.number_input(
                f"Tiri in Area (×{fmt_dec2(pesi_xg_att['area'])})",
                min_value=0,
                max_value=80,
                step=1,
                value=int(xg_corr["tiri_area"]),
                key=f"xg_in_area_{partita_xg_sel}"
            )
        with in_c2:
            tiri_fuori_val = st.number_input(
                f"Tiri da Fuori (×{fmt_dec2(pesi_xg_att['fuori'])})",
                min_value=0,
                max_value=80,
                step=1,
                value=int(xg_corr["tiri_fuori"]),
                key=f"xg_in_fuori_{partita_xg_sel}"
            )
        with in_c3:
            rigori_val = st.number_input(
                f"Rigori (×{fmt_dec2(pesi_xg_att['rigori'])})",
                min_value=0,
                max_value=15,
                step=1,
                value=int(xg_corr["rigori"]),
                key=f"xg_in_rigori_{partita_xg_sel}"
            )
        with in_c4:
            gol_auto_or_saved = (
                int(xg_corr["gol_fatti"])
                if xg_corr.get("gol_fatti") is not None
                else int(estrai_gol_fatti_partita(p_xg) or 0)
            )
            gol_fatti_val = st.number_input(
                "Gol Fatti Partita",
                min_value=0,
                max_value=30,
                step=1,
                value=gol_auto_or_saved,
                key=f"xg_in_gol_{partita_xg_sel}"
            )

        xg_live_calc = round(
            (tiri_area_val * pesi_xg_att["area"])
            + (tiri_fuori_val * pesi_xg_att["fuori"])
            + (rigori_val * pesi_xg_att["rigori"]),
            2
        )
        diff_live_calc = round(float(gol_fatti_val) - xg_live_calc, 2)
        tiri_tot_live = tiri_area_val + tiri_fuori_val + rigori_val

        st.markdown(
            f"<div style='margin: 12px 0; padding: 12px 16px; border-radius: {max(6, radius_px - 4)}px; "
            f"background: rgba(255,255,255,0.03); border: 1px solid {glow_border_rgba};'>"
            f"<strong>Anteprima Live:</strong> &nbsp; "
            f"xG = <strong style='color:{accent_hex};'>{fmt_dec2(xg_live_calc)}</strong> &nbsp;|&nbsp; "
            f"Gol - xG = <strong>{diff_live_calc:+.2f}</strong> &nbsp;|&nbsp; "
            f"Tiri Totali = <strong>{tiri_tot_live}</strong>"
            f"</div>",
            unsafe_allow_html=True
        )

        act_c1, act_c2 = st.columns(2)
        with act_c1:
            if st.button("💾 Salva xG Partita", use_container_width=True, key=f"btn_salva_xg_{partita_xg_sel}"):
                p_xg["xg_dati"] = {
                    "compilato": True,
                    "nd": False,
                    "tiri_area": int(tiri_area_val),
                    "tiri_fuori": int(tiri_fuori_val),
                    "rigori": int(rigori_val),
                    "gol_fatti": int(gol_fatti_val),
                }
                st.session_state["partita_attiva"] = partita_xg_sel
                salva_dati_su_disco()
                st.success(f"Dati xG salvati su disco per '{partita_xg_sel}'!")
                st.rerun()
        with act_c2:
            if st.button("🚫 Azzera / Segna N.D.", use_container_width=True, key=f"btn_nd_xg_{partita_xg_sel}"):
                p_xg["xg_dati"] = {
                    "compilato": False,
                    "nd": True,
                    "tiri_area": 0,
                    "tiri_fuori": 0,
                    "rigori": 0,
                    "gol_fatti": None,
                }
                st.session_state["partita_attiva"] = partita_xg_sel
                salva_dati_su_disco()
                st.info(f"xG azzerato e segnato come N.D. per '{partita_xg_sel}'.")
                st.rerun()
        st.markdown('</div>', unsafe_allow_html=True)

    st.divider()
    st.subheader("📋 Stato Compilazione su Tutte le Partite")

    partite_ord_xg = sorted(
        db_partite.items(),
        key=lambda item: parse_data_partita(item[1].get("data", "01/01/2026"))
    )

    righe_stato_xg = []
    for p_n, p_d in partite_ord_xg:
        m_x = calcola_metriche_xg_partita(p_d, pesi_xg_att)
        is_ok = m_x["compilato"] and not m_x["nd"]
        stato_lbl = "✅ Compilato" if is_ok else "⏳ Da compilare"
        righe_stato_xg.append({
            "Partita": p_n,
            "Data": p_d.get("data", "N.D."),
            "Luogo": p_d.get("casa_trasferta", "Casa"),
            "Stato": stato_lbl,
            "Tiri (Area/Fuori/Rig.)": f"{m_x['tiri_area']} / {m_x['tiri_fuori']} / {m_x['rigori']}" if is_ok else "N.D.",
            "Tiri Tot.": str(m_x["tiri_totali"]) if is_ok else "N.D.",
            "xG": fmt_dec2(m_x["xg_partita"]) if is_ok else "N.D.",
            "Gol Fatti": str(m_x["gol_fatti"]) if (is_ok and m_x["gol_fatti"] is not None) else "N.D.",
            "Gol - xG": f"{m_x['diff_gol_xg']:+.2f}" if (is_ok and m_x["diff_gol_xg"] is not None) else "N.D.",
        })

    if righe_stato_xg:
        st.table(pd.DataFrame(righe_stato_xg))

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

    if "youtube_link" not in p_info:
        p_info["youtube_link"] = ""

    data_p = p_info.get("data", "N.D.")
    ris_p = p_info.get("risultato", "N.D.")
    luogo_p = p_info.get("casa_trasferta", "Casa")
    mod_p = p_info.get("modulo", "N.D.")

    st.markdown(f"""
    <div style="
        background-color: {tema['bg_card']};
        border: 1px solid {glow_border_rgba};
        border-radius: {max(8, radius_px - 2)}px;
        padding: 10px 16px;
        margin: 10px 0 14px 0;
        box-shadow: {box_shadow_soft};
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
    ">
        <div style="font-weight: 700; font-size: 14px; color: {accent_hex};">
            📌 {partita_sel}
        </div>
        <div style="display: flex; flex-wrap: wrap; gap: 12px; font-size: 13px; color: {tema['text_color']};">
            <span>📅 <strong>Data:</strong> {data_p}</span>
            <span>⚽ <strong>Risultato:</strong> {ris_p}</span>
            <span>🏟️ <strong>Luogo:</strong> {luogo_p}</span>
            <span>📐 <strong>Modulo:</strong> {mod_p}</span>
        </div>
    </div>
    """, unsafe_allow_html=True)

    if not lettura_only:
        col_link, col_btn = st.columns([3.5, 1.2])
        with col_link:
            link_inserito = st.text_input(
                "Link YouTube Partita",
                value=p_info.get("youtube_link", ""),
                placeholder="https://www.youtube.com/watch?v=...",
                label_visibility="collapsed",
                key=f"yt_input_{partita_sel}"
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
                    st.warning("Link salvato, ma non sembra un URL YouTube valido per l'anteprima.")
                st.rerun()

        st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)

    link_corrente = p_info.get("youtube_link", "")
    yt_id = estrai_youtube_id(link_corrente)

    if yt_id:
        embed_url = f"https://www.youtube.com/embed/{yt_id}"
        st.markdown(f"""
            <div style="
                width: 100%;
                max-width: 100%;
                margin: 0 auto;
                border-radius: {radius_px}px;
                overflow: hidden;
                border: 1px solid {glow_border_rgba};
                box-shadow: {box_shadow_glow};
                background-color: {tema['bg_card']};
            ">
                <div style="position: relative; width: 100%; aspect-ratio: 16 / 9; height: auto;">
                    <iframe
                        src="{embed_url}"
                        title="Video Analisi - {partita_sel}"
                        style="position: absolute; top: 0; left: 0; width: 100%; height: 100%; border: 0;"
                        allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                        allowfullscreen>
                    </iframe>
                </div>
            </div>
        """, unsafe_allow_html=True)
    else:
        st.markdown(f"""
            <div class="scoutai-video-empty" style="width: 100%; max-width: 100%; height: 260px;">
                <span style="font-size: 36px; margin-bottom: 8px;">📺</span>
                <p style="color: #a0aec0; margin: 0; font-size: 15px;">Nessun video caricato o link YouTube non valido.</p>
                <p style="color: #718096; margin-top: 6px; font-size: 13px;">{"Incolla un link YouTube qui sopra e clicca su <strong>Carica Video</strong>." if not lettura_only else "Il video per questa partita non è ancora stato caricato."}</p>
            </div>
        """, unsafe_allow_html=True)

# =====================================================================
# 4B. ALTRI VIDEO (NON LEGATI A PARTITE, RAGGRUPPABILI PER CATEGORIA)
# =====================================================================
elif menu == "🎬 Altri Video":
    st.title("🎬 Altri Video")
    st.caption("Raccolta di video YouTube extra (non legati a singole partite), organizzati per categoria e con anteprima rapida.")
    lettura_only = is_sola_lettura()

    categorie_disp = st.session_state.get("categorie_video") or ["Generale"]
    altri_video_lista = st.session_state.get("altri_video") or []

    if not lettura_only:
        with st.expander("➕ Aggiungi Nuovo Video YouTube", expanded=len(altri_video_lista) == 0):
            with st.form("form_aggiungi_altro_video"):
                c_tit, c_cat = st.columns([1.4, 1.0])
                with c_tit:
                    v_titolo = st.text_input("Titolo Video", placeholder="Es. Circuito pressing alto / Highlights")
                with c_cat:
                    v_cat = st.selectbox("Categoria", options=categorie_disp, index=0)
                v_url = st.text_input("Link YouTube", placeholder="https://www.youtube.com/watch?v=...")
                v_desc = st.text_input("Nota breve (opzionale)", placeholder="Es. Minuto 12:00 interessante per i terzini")
                if st.form_submit_button("💾 Salva Video", use_container_width=True):
                    yt_id_new = estrai_youtube_id((v_url or "").strip())
                    if not (v_titolo or "").strip():
                        st.error("Inserisci un titolo per il video.")
                    elif not yt_id_new:
                        st.error("Inserisci un link YouTube valido.")
                    else:
                        nuovo_vid = {
                            "id": f"vid_{int(time.time() * 1000)}_{len(altri_video_lista)}",
                            "titolo": v_titolo.strip(),
                            "categoria": v_cat,
                            "url": v_url.strip(),
                            "yt_id": yt_id_new,
                            "nota": (v_desc or "").strip(),
                        }
                        altri_video_lista.append(nuovo_vid)
                        st.session_state["altri_video"] = altri_video_lista
                        salva_dati_su_disco()
                        st.success(f"Video '{nuovo_vid['titolo']}' aggiunto in '{v_cat}'!")
                        st.rerun()

    st.divider()

    def _reset_player_on_filter_change():
        st.session_state["video_in_riproduzione_id"] = None

    filtro_cat = st.selectbox(
        "Filtra per Categoria",
        options=["Tutte le categorie"] + categorie_disp,
        key="filtro_cat_altri_video",
        on_change=_reset_player_on_filter_change
    )

    if "video_in_riproduzione_id" not in st.session_state:
        st.session_state["video_in_riproduzione_id"] = None

    video_filtrati = [
        v for v in altri_video_lista
        if filtro_cat == "Tutte le categorie" or v.get("categoria") == filtro_cat
    ]

    if not video_filtrati:
        st.info("Nessun video presente per il filtro selezionato.")
    else:
        vid_attivo = next(
            (v for v in video_filtrati if v.get("id") == st.session_state.get("video_in_riproduzione_id")),
            None
        )
        if vid_attivo:
            yt_act = vid_attivo.get("yt_id") or estrai_youtube_id(vid_attivo.get("url", ""))
            autoplay_flag = 1 if st.session_state.pop("video_autoplay_once", False) else 0
            st.markdown(f"### ▶️ In riproduzione: {vid_attivo.get('titolo', 'Video')}")
            st.caption(f"Categoria: **{vid_attivo.get('categoria', 'Generale')}**" + (f" · {vid_attivo.get('nota')}" if vid_attivo.get("nota") else ""))
            if yt_act:
                st.markdown(
                    f"""
                    <div style="
                        width: 100%;
                        max-width: 100%;
                        margin: 0 auto 12px auto;
                        border-radius: {radius_px}px;
                        overflow: hidden;
                        border: 1px solid {accent_hex};
                        box-shadow: {box_shadow_glow};
                        background-color: {tema['bg_card']};
                    ">
                        <div style="position: relative; width: 100%; aspect-ratio: 16 / 9; height: auto;">
                            <iframe
                                src="https://www.youtube.com/embed/{yt_act}?autoplay={autoplay_flag}"
                                title="{vid_attivo.get('titolo', 'Video')}"
                                style="position: absolute; top: 0; left: 0; width: 100%; height: 100%; border: 0; display: block;"
                                allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                                allowfullscreen>
                            </iframe>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            if st.button("✖️ Chiudi anteprima grande", key="btn_chiudi_player_extra"):
                st.session_state["video_in_riproduzione_id"] = None
                st.rerun()
            st.divider()

        categorie_da_mostrare = [filtro_cat] if filtro_cat != "Tutte le categorie" else list(categorie_disp)
        altre_cat_presenti = [
            v.get("categoria") or "Generale"
            for v in video_filtrati
            if (v.get("categoria") or "Generale") not in categorie_da_mostrare
        ]
        for c_ext in altre_cat_presenti:
            if c_ext not in categorie_da_mostrare:
                categorie_da_mostrare.append(c_ext)

        for cat_nome in categorie_da_mostrare:
            vids_cat = [v for v in video_filtrati if (v.get("categoria") or "Generale") == cat_nome]
            if not vids_cat:
                continue
            st.markdown(f"### 📁 {cat_nome} ({len(vids_cat)})")
            cols_grid = st.columns(3)
            for idx_v, vid in enumerate(vids_cat):
                with cols_grid[idx_v % 3]:
                    yt_v = vid.get("yt_id") or estrai_youtube_id(vid.get("url", ""))
                    thumb_url = f"https://img.youtube.com/vi/{yt_v}/hqdefault.jpg" if yt_v else ""
                    vid_id = vid.get("id", f"{cat_nome}_{idx_v}")
                    st.markdown(f"""
                    <div class="scoutai-box" style="padding:12px; margin-bottom:10px;">
                        <img src="{thumb_url}" alt="{vid.get('titolo', 'Anteprima')}" style="width:100%; aspect-ratio:16/9; object-fit:cover; border-radius:{max(6, radius_px-4)}px; margin-bottom:8px; display:block;" />
                        <div style="font-weight:700; font-size:15px; margin-bottom:4px;">{vid.get('titolo', 'Video')}</div>
                        <div style="font-size:12px; color:#94a3b8; margin-bottom:6px;">{vid.get('nota') or '&nbsp;'}</div>
                    </div>
                    """, unsafe_allow_html=True)
                    b_play, b_del = st.columns([2, 1] if not lettura_only else [1, 0.01])
                    with b_play:
                        if st.button("▶️ Apri", key=f"play_extra_{vid_id}_{idx_v}", use_container_width=True):
                            st.session_state["video_in_riproduzione_id"] = vid_id
                            st.session_state["video_autoplay_once"] = True
                            st.rerun()
                    if not lettura_only:
                        with b_del:
                            if st.button("🗑️", key=f"del_extra_{vid_id}_{idx_v}", use_container_width=True):
                                nuovi_vids = [x for x in altri_video_lista if x.get("id") != vid_id]
                                st.session_state["altri_video"] = nuovi_vids
                                if st.session_state.get("video_in_riproduzione_id") == vid_id:
                                    st.session_state["video_in_riproduzione_id"] = None
                                salva_dati_su_disco()
                                st.rerun()

# =====================================================================
# 5. RIEPILOGO SQUADRA & GIOCATORI (+ xG STAGIONE E PARTITE)
# =====================================================================
elif menu == "📈 Riepilogo Squadra":
    st.title("📈 Riepilogo Squadra & Statistiche Stagionali")

    def render_metric_box(titolo, valore_testo):
        st.markdown(f"""
        <div style="
            background-color: {tema['bg_card']};
            border: 1px solid {glow_border_rgba};
            border-radius: {radius_px}px;
            padding: 18px;
            box-shadow: {box_shadow_glow};
        ">
            <div style="font-size: 14px; color: #a0aec0; margin-bottom: 6px;">{titolo}</div>
            <div style="font-size: 28px; font-weight: 700; color: {accent_hex}; line-height: 1.15;">{valore_testo}</div>
        </div>
        """, unsafe_allow_html=True)

    st.subheader("🏆 Elenco Partite & Rendimento per Reparto")

    partite_ordinate = sorted(
        db_partite.items(),
        key=lambda item: parse_data_partita(item[1].get("data", "01/01/2026"))
    )

    partite_riepilogo = []
    voti_reparti_stagione = {"Difesa": [], "Centrocampo": [], "Attacco": []}
    serie_globale_match = []

    xg_compilate_lista = []
    xg_diff_compilate_lista = []

    for p_nome, p_val in partite_ordinate:
        assicura_struttura_xg(p_val)
        m_xg_p = calcola_metriche_xg_partita(p_val, pesi_xg_correnti)
        xg_ok_p = m_xg_p["compilato"] and not m_xg_p["nd"]

        if xg_ok_p:
            xg_compilate_lista.append(m_xg_p["xg_partita"])
            if m_xg_p["diff_gol_xg"] is not None:
                xg_diff_compilate_lista.append(m_xg_p["diff_gol_xg"])

        voti_match = []
        voti_rep_match = {"Difesa": [], "Centrocampo": [], "Attacco": []}
        gol_match = 0
        assist_match = 0
        errori_match = 0

        for n, nome in p_val.get("formazione", {}).items():
            if not nome:
                continue
            is_portiere = (str(n) in ["1", "12"])
            d_p = p_val.get("dati_prestazione", {}).get(nome, {})
            if d_p and int(d_p.get("minuti", 0)) > 0:
                v_g = calcola_voto(d_p, is_portiere)
                if v_g is not None:
                    voti_match.append(v_g)
                    if is_portiere:
                        dp = estrai_dati_portiere_compat(d_p)
                        errori_match += dp["errori_gravi"]
                    else:
                        ruolo_c = d_p.get("ruolo_campo") or ruolo_default_da_rosa(
                            db_giocatori.get(nome, {}).get("ruolo", "")
                        )
                        area_g = get_etichetta_area(ruolo_c)
                        voti_rep_match[area_g].append(v_g)
                        voti_reparti_stagione[area_g].append(v_g)

                        dm = estrai_dati_movimento_compat(d_p)
                        gol_match += dm["gol_fatti"]
                        assist_match += dm["assist"]
                        errori_match += dm["errori_gravi"]

        voto_medio = round(sum(voti_match) / len(voti_match), 2) if voti_match else None
        media_dif = round(sum(voti_rep_match["Difesa"]) / len(voti_rep_match["Difesa"]), 2) if voti_rep_match["Difesa"] else None
        media_cen = round(sum(voti_rep_match["Centrocampo"]) / len(voti_rep_match["Centrocampo"]), 2) if voti_rep_match["Centrocampo"] else None
        media_att = round(sum(voti_rep_match["Attacco"]) / len(voti_rep_match["Attacco"]), 2) if voti_rep_match["Attacco"] else None

        if voto_medio is not None:
            serie_globale_match.append(voto_medio)

        partite_riepilogo.append({
            "Partita": p_nome,
            "Data": p_val["data"],
            "Risultato": p_val.get("risultato", "N.D."),
            "Luogo": p_val.get("casa_trasferta", "Casa"),
            "Gol / Ass / Err": f"{gol_match} / {assist_match} / {errori_match}",
            "xG": fmt_dec2(m_xg_p["xg_partita"]) if xg_ok_p else "N.D.",
            "Gol - xG": f"{m_xg_p['diff_gol_xg']:+.2f}" if (xg_ok_p and m_xg_p["diff_gol_xg"] is not None) else "N.D.",
            "Difesa": fmt_dec2(media_dif) if media_dif is not None else "-",
            "Centrocampo": fmt_dec2(media_cen) if media_cen is not None else "-",
            "Attacco": fmt_dec2(media_att) if media_att is not None else "-",
            "Media Squadra": f"{fmt_dec2(voto_medio)} / 10" if voto_medio is not None else "N.D."
        })

    m_sq_stag = round(sum(serie_globale_match) / len(serie_globale_match), 2) if serie_globale_match else None
    m_stag_dif = round(sum(voti_reparti_stagione["Difesa"]) / len(voti_reparti_stagione["Difesa"]), 2) if voti_reparti_stagione["Difesa"] else None
    m_stag_cen = round(sum(voti_reparti_stagione["Centrocampo"]) / len(voti_reparti_stagione["Centrocampo"]), 2) if voti_reparti_stagione["Centrocampo"] else None
    m_stag_att = round(sum(voti_reparti_stagione["Attacco"]) / len(voti_reparti_stagione["Attacco"]), 2) if voti_reparti_stagione["Attacco"] else None

    mvp_stag_att = calcola_mvp_stagione(db_partite, db_giocatori)
    mvp_stag_nome = " & ".join(m["nome"] for m in mvp_stag_att) if mvp_stag_att else "N.D."

    col_sq_stag, col_rep1, col_rep2, col_rep3 = st.columns(4)
    with col_sq_stag:
        render_metric_box(
            "🏅 Voto Medio Squadra Stagionale",
            f"{fmt_dec2(m_sq_stag)} / 10" if m_sq_stag is not None else "N.D."
        )
    with col_rep1:
        render_metric_box(
            "🛡️ Media Reparto Difesa",
            f"{fmt_dec2(m_stag_dif)} / 10" if m_stag_dif is not None else "N.D."
        )
    with col_rep2:
        render_metric_box(
            "⚙️ Media Reparto Centrocampo",
            f"{fmt_dec2(m_stag_cen)} / 10" if m_stag_cen is not None else "N.D."
        )
    with col_rep3:
        render_metric_box(
            "⚡ Media Reparto Attacco",
            f"{fmt_dec2(m_stag_att)} / 10" if m_stag_att is not None else "N.D."
        )

    st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)

    xg_tot_stag = round(sum(xg_compilate_lista), 2) if xg_compilate_lista else None
    xg_media_partita = round(sum(xg_compilate_lista) / len(xg_compilate_lista), 2) if xg_compilate_lista else None
    xg_eff_stag = round(sum(xg_diff_compilate_lista), 2) if xg_diff_compilate_lista else None

    col_xg_s1, col_xg_s2, col_xg_s3 = st.columns(3)
    with col_xg_s1:
        render_metric_box(
            "🎯 xG Totali Stagione",
            fmt_dec2(xg_tot_stag) if xg_tot_stag is not None else "N.D."
        )
    with col_xg_s2:
        render_metric_box(
            "📊 Media xG / Partita",
            fmt_dec2(xg_media_partita) if xg_media_partita is not None else "N.D."
        )
    with col_xg_s3:
        render_metric_box(
            "⚡ Efficienza (Gol - xG)",
            f"{xg_eff_stag:+.2f}" if xg_eff_stag is not None else "N.D."
        )

    st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)
    render_metric_box("👑 MVP Stagionale Attuale", mvp_stag_nome)

    st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)

    if partite_riepilogo:
        st.table(pd.DataFrame(partite_riepilogo))

    st.divider()
    st.subheader("📊 Riepilogo Stagionale Giocatore")
    nomi_rosa_riepilogo = list(db_giocatori.keys()) if db_giocatori else ["Nessun Giocatore"]
    profilo_home = ottieni_profilo_home_attivo()
    idx_gioc_default = nomi_rosa_riepilogo.index(profilo_home) if profilo_home in nomi_rosa_riepilogo else 0

    giocatore_sel = st.selectbox(
        "Seleziona Giocatore",
        nomi_rosa_riepilogo,
        index=idx_gioc_default,
        key="sel_giocatore_riepilogo"
    )

    foto_giocatore_sel = ottieni_foto_valida(giocatore_sel, db_giocatori)
    ruolo_giocatore_sel = db_giocatori.get(giocatore_sel, {}).get("ruolo", "")

    col_foto_scheda, col_info_scheda = st.columns([0.14, 0.86])
    with col_foto_scheda:
        if foto_giocatore_sel:
            st.image(foto_giocatore_sel, width=76)
        else:
            st.markdown(
                "<div style='width:76px;height:76px;border-radius:12px;display:flex;align-items:center;"
                "justify-content:center;background:#1e2230;font-size:32px;'>🧑🏻</div>",
                unsafe_allow_html=True
            )
    with col_info_scheda:
        st.markdown(f"<h3 style='margin:4px 0 2px 0;'>{giocatore_sel}</h3>", unsafe_allow_html=True)
        if ruolo_giocatore_sel:
            st.caption(f"Ruolo in rosa: {ruolo_giocatore_sel}")

    storico_voti = []
    tot_minuti = 0
    presenze_titolare = 0
    presenze_subentro = 0
    tot_bm_gioc = 0.00

    lista_impatti = []
    lista_gestione = []
    tot_gol = 0
    tot_assist = 0
    tot_errori_mov = 0

    lista_sicurezza_p = []
    tot_parate_dec = 0
    tot_gol_sub = 0
    tot_errori_p = 0

    ha_dati_portiere = False
    ha_dati_movimento = False
    righe_match_giocatore = []

    for p_nome, p_val in partite_ordinate:
        formazione = p_val.get("formazione", {})
        for n, nome in formazione.items():
            if nome == giocatore_sel:
                d_p = p_val.get("dati_prestazione", {}).get(giocatore_sel, {})
                if d_p:
                    min_giocati = int(d_p.get("minuti", 0))
                    num_maglia = int(n) if str(n).isdigit() else 0
                    is_portiere = (str(n) in ["1", "12"])
                    ha_minuti = min_giocati > 0
                    voto_match = calcola_voto(d_p, is_portiere) if ha_minuti else None
                    bm_match = calcola_bonus_malus_2dec(d_p, is_portiere=is_portiere) if ha_minuti else {"totale": 0.00}
                    fp = estrai_fairplay_compat(d_p)
                    fp_txt = []
                    if fp["ammonito"]:
                        fp_txt.append("🟡 Amm.")
                    if fp["espulso"]:
                        fp_txt.append("🔴 Esp.")
                    fp_suffix = f" | {' · '.join(fp_txt)}" if fp_txt else ""

                    if ha_minuti and voto_match is not None:
                        tot_bm_gioc = round(tot_bm_gioc + bm_match["totale"], 2)
                        storico_voti.append(voto_match)
                        tot_minuti += min_giocati

                        if 1 <= num_maglia <= 11:
                            presenze_titolare += 1
                        elif 12 <= num_maglia <= 20:
                            presenze_subentro += 1

                    if is_portiere or "sicurezza_portiere" in d_p or "parate_decisive" in d_p or "parate" in d_p:
                        ha_dati_portiere = True
                        dp = estrai_dati_portiere_compat(d_p)
                        if ha_minuti:
                            lista_sicurezza_p.append(dp["sicurezza_portiere"])
                        tot_parate_dec += dp["parate_decisive"]
                        tot_gol_sub += dp["gol_subiti"]
                        tot_errori_p += dp["errori_gravi"]

                        ruolo_match = "POR (Porta)"
                        parametri_str = (
                            f"Sicurezza: {dp['sicurezza_portiere']} | Parate dec.: {dp['parate_decisive']} | "
                            f"Gol sub.: {dp['gol_subiti']} | Errori: {dp['errori_gravi']} | B/M: {bm_match['totale']:+.2f}{fp_suffix}"
                        )
                    else:
                        ha_dati_movimento = True
                        dm = estrai_dati_movimento_compat(d_p)
                        if ha_minuti:
                            lista_impatti.append(dm["impatto_partita"])
                            lista_gestione.append(dm["gestione_palla"])
                        tot_gol += dm["gol_fatti"]
                        tot_assist += dm["assist"]
                        tot_errori_mov += dm["errori_gravi"]

                        ruolo_c = d_p.get("ruolo_campo") or ruolo_default_da_rosa(
                            db_giocatori.get(giocatore_sel, {}).get("ruolo", "")
                        )
                        ruolo_match = f"{ruolo_c} ({get_etichetta_area(ruolo_c)})"
                        parametri_str = (
                            f"Impatto: {dm['impatto_partita']} | Palla/Duelli: {dm['gestione_palla']} | "
                            f"Gol: {dm['gol_fatti']} | Assist: {dm['assist']} | Errori: {dm['errori_gravi']} | B/M: {bm_match['totale']:+.2f}{fp_suffix}"
                        )

                    tipo_presenza = "Titolare" if 1 <= num_maglia <= 11 else ("Subentro" if 12 <= num_maglia <= 20 else "Rosa")
                    righe_match_giocatore.append({
                        "Partita": p_nome,
                        "Data": p_val.get("data", "N.D."),
                        "Presenza": tipo_presenza,
                        "Ruolo / Area": ruolo_match,
                        "Minuti": f"{min_giocati}'",
                        "Valutazione": parametri_str,
                        "Voto": f"{fmt_dec2(voto_match)} / 10" if voto_match is not None else "N.D. (0')"
                    })

    tot_presenze = presenze_titolare + presenze_subentro
    media_stagione = round(sum(storico_voti) / len(storico_voti), 2) if storico_voti else None
    trend = calcola_trend_giocatore(storico_voti)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Partite Votate", len(storico_voti))
    c2.metric("Media Voto Stagionale", f"{fmt_dec2(media_stagione)} / 10" if media_stagione is not None else "N.D.")
    c3.metric("Totale Bonus/Malus", f"{tot_bm_gioc:+.2f}")
    c4.metric("Trend di Rendimento", trend)

    st.markdown("<br>", unsafe_allow_html=True)

    st.markdown(f"""
    <div class="scoutai-box" style="margin-bottom: 18px;">
        <h4 style="margin-top: 0; color: {accent_hex}; border-bottom: 1px solid {tema['border_color']}; padding-bottom: 10px;">🧮 Sintesi Stagionale Snella: {giocatore_sel}</h4>
    """, unsafe_allow_html=True)

    if ha_dati_movimento:
        impatto_medio = calcola_media_giudizio(lista_impatti, OPZIONI_IMPATTO_PARTITA, SCALA_IMPATTO_PARTITA)
        gestione_media = calcola_media_giudizio(lista_gestione, OPZIONI_GESTIONE_PALLA, SCALA_GESTIONE_PALLA)

        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Impatto Medio", impatto_medio)
        m2.metric("Palla & Duelli", gestione_media)
        m3.metric("Gol Segnati", tot_gol)
        m4.metric("Assist", tot_assist)
        m5.metric("Errori Gravi", tot_errori_mov)

    if ha_dati_portiere:
        sicurezza_media = calcola_media_giudizio(lista_sicurezza_p, OPZIONI_SICUREZZA_PORTIERE, SCALA_SICUREZZA_PORTIERE)
        p1, p2, p3, p4 = st.columns(4)
        p1.metric("Sicurezza Media", sicurezza_media)
        p2.metric("Parate Decisive", tot_parate_dec)
        p3.metric("Gol Subiti", tot_gol_sub)
        p4.metric("Errori Gravi", tot_errori_p)

    if not ha_dati_movimento and not ha_dati_portiere:
        st.info("Nessun parametro registrato per questo giocatore.")

    st.markdown("</div>", unsafe_allow_html=True)

    st.markdown(f"""
    <div class="scoutai-box" style="margin-bottom: 18px;">
        <h4 style="margin-top: 0; color: {accent_hex}; border-bottom: 1px solid {tema['border_color']}; padding-bottom: 10px;">📋 Dettaglio Presenze & Minutaggio: {giocatore_sel}</h4>
        <div style="display: flex; justify-content: space-around; text-align: center; margin-top: 15px;">
            <div>
                <span style="font-size: 13px; color: #a0aec0; display: block;">PRESENZE TOTALI</span>
                <span style="font-size: 24px; font-weight: bold; color: {tema['text_color']};">{tot_presenze}</span>
            </div>
            <div>
                <span style="font-size: 13px; color: #a0aec0; display: block;">DA TITOLARE (1-11)</span>
                <span style="font-size: 24px; font-weight: bold; color: {accent_hex};">{presenze_titolare}</span>
            </div>
            <div>
                <span style="font-size: 13px; color: #a0aec0; display: block;">SUBENTRI (12-20)</span>
                <span style="font-size: 24px; font-weight: bold; color: #3b82f6;">{presenze_subentro}</span>
            </div>
            <div>
                <span style="font-size: 13px; color: #a0aec0; display: block;">MINUTI GIOCATI</span>
                <span style="font-size: 24px; font-weight: bold; color: {accent_hex};">{tot_minuti}'</span>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    st.markdown(f"#### 🗓️ Dettaglio Partita per Partita: {giocatore_sel}")
    if righe_match_giocatore:
        st.table(pd.DataFrame(righe_match_giocatore))
    else:
        st.info("Nessuna partita con dati registrati per questo giocatore.")

# =====================================================================
# 6. CONFRONTO GIOCATORI
# =====================================================================
elif menu == "⚖️ Confronto Giocatori":
    st.title("⚖️ Confronto Diretto Tra Due Giocatori")
    st.caption("Metti a confronto rendimento, voti a 2 decimali, bonus/malus, minutaggio e disciplina tra due giocatori della rosa.")

    nomi_rosa_comp = list(db_giocatori.keys()) if db_giocatori else []
    if len(nomi_rosa_comp) < 2:
        st.warning("⚠️ Servono almeno 2 giocatori in rosa per effettuare un confronto.")
        st.stop()

    col_sel_a, col_sel_b = st.columns(2)
    with col_sel_a:
        gioc_a = st.selectbox("🔵 Giocatore A", nomi_rosa_comp, index=0, key="comp_gioc_a")
    with col_sel_b:
        idx_b_def = 1 if len(nomi_rosa_comp) > 1 else 0
        gioc_b = st.selectbox("🟠 Giocatore B", nomi_rosa_comp, index=idx_b_def, key="comp_gioc_b")

    if gioc_a == gioc_b:
        st.info("ℹ️ Stai confrontando lo stesso giocatore. Seleziona un secondo giocatore diverso per vedere le differenze.")

    stat_a = calcola_statistiche_stagionali_giocatore(gioc_a, db_partite, db_giocatori)
    stat_b = calcola_statistiche_stagionali_giocatore(gioc_b, db_partite, db_giocatori)

    col_card_a, col_card_b = st.columns(2)
    for col_target, st_g, colore_bordo, badge_lbl in [
        (col_card_a, stat_a, accent_hex, "GIOCATORE A"),
        (col_card_b, stat_b, "#38bdf8", "GIOCATORE B"),
    ]:
        with col_target:
            foto_p = ottieni_foto_valida(st_g["nome"], db_giocatori)
            c_ph, c_inf = st.columns([0.24, 0.76])
            with c_ph:
                if foto_p:
                    st.image(foto_p, width=74)
                else:
                    st.markdown(
                        f"<div style='width:74px;height:74px;border-radius:12px;display:flex;align-items:center;"
                        f"justify-content:center;background:#1e2230;border:1px solid {colore_bordo};font-size:30px;'>🧑🏻</div>",
                        unsafe_allow_html=True
                    )
            with c_inf:
                st.markdown(
                    f"<span style='font-size:11px;font-weight:800;letter-spacing:1px;color:{colore_bordo};'>{badge_lbl}</span>"
                    f"<h3 style='margin:2px 0 4px 0;'>{st_g['nome']}</h3>"
                    f"<div style='font-size:13px;color:#cbd5e1;'>Ruolo rosa: <strong>{st_g['ruolo_rosa']}</strong> · "
                    f"Ruolo campo freq.: <strong>{st_g['ruolo_prevalente']}</strong></div>",
                    unsafe_allow_html=True
                )

    st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)

    k1, k2, k3, k4 = st.columns(4)
    k1.metric(
        f"Media Voto ({gioc_a})",
        f"{fmt_dec2(stat_a['media_voto'])} / 10" if stat_a["media_voto"] is not None else "N.D.",
        delta=f"{round(stat_a['media_voto'] - stat_b['media_voto'], 2):+.2f} vs {gioc_b}" if (stat_a["media_voto"] is not None and stat_b["media_voto"] is not None and gioc_a != gioc_b) else None
    )
    k2.metric(
        f"Media Voto ({gioc_b})",
        f"{fmt_dec2(stat_b['media_voto'])} / 10" if stat_b["media_voto"] is not None else "N.D.",
        delta=f"{round(stat_b['media_voto'] - stat_a['media_voto'], 2):+.2f} vs {gioc_a}" if (stat_a["media_voto"] is not None and stat_b["media_voto"] is not None and gioc_a != gioc_b) else None
    )
    k3.metric(
        f"Bonus/Malus ({gioc_a})",
        f"{stat_a['totale_bm']:+.2f}",
        delta=f"{round(stat_a['totale_bm'] - stat_b['totale_bm'], 2):+.2f} vs {gioc_b}" if gioc_a != gioc_b else None
    )
    k4.metric(
        f"Bonus/Malus ({gioc_b})",
        f"{stat_b['totale_bm']:+.2f}",
        delta=f"{round(stat_b['totale_bm'] - stat_a['totale_bm'], 2):+.2f} vs {gioc_a}" if gioc_a != gioc_b else None
    )

    st.divider()
    st.subheader("📋 Tabella Comparativa Stagionale")

    def _vincitore_num(val_a, val_b, higher_is_better=True):
        if val_a is None or val_b is None or val_a == val_b:
            return "Pareggio"
        if higher_is_better:
            return gioc_a if val_a > val_b else gioc_b
        return gioc_a if val_a < val_b else gioc_b

    righe_tab_comp = [
        {
            "Parametro": "Presenze Totali (Tit. / Sub.)",
            gioc_a: f"{stat_a['presenze']} ({stat_a['titolari']} / {stat_a['subentri']})",
            gioc_b: f"{stat_b['presenze']} ({stat_b['titolari']} / {stat_b['subentri']})",
            "Vantaggio": _vincitore_num(stat_a["presenze"], stat_b["presenze"], True),
        },
        {
            "Parametro": "Minuti Giocati",
            gioc_a: f"{stat_a['minuti']}'",
            gioc_b: f"{stat_b['minuti']}'",
            "Vantaggio": _vincitore_num(stat_a["minuti"], stat_b["minuti"], True),
        },
        {
            "Parametro": "Media Voto Stagionale",
            gioc_a: f"{fmt_dec2(stat_a['media_voto'])} / 10" if stat_a["media_voto"] is not None else "N.D.",
            gioc_b: f"{fmt_dec2(stat_b['media_voto'])} / 10" if stat_b["media_voto"] is not None else "N.D.",
            "Vantaggio": _vincitore_num(stat_a["media_voto"], stat_b["media_voto"], True),
        },
        {
            "Parametro": "Miglior Voto",
            gioc_a: f"{fmt_dec2(stat_a['best_voto'])} / 10" if stat_a["best_voto"] is not None else "N.D.",
            gioc_b: f"{fmt_dec2(stat_b['best_voto'])} / 10" if stat_b["best_voto"] is not None else "N.D.",
            "Vantaggio": _vincitore_num(stat_a["best_voto"], stat_b["best_voto"], True),
        },
        {
            "Parametro": "Totale Bonus / Malus",
            gioc_a: f"{stat_a['totale_bm']:+.2f}",
            gioc_b: f"{stat_b['totale_bm']:+.2f}",
            "Vantaggio": _vincitore_num(stat_a["totale_bm"], stat_b["totale_bm"], True),
        },
        {
            "Parametro": "Trend Rendimento",
            gioc_a: stat_a["trend"],
            gioc_b: stat_b["trend"],
            "Vantaggio": "-",
        },
    ]

    if stat_a["is_portiere"] and stat_b["is_portiere"]:
        righe_tab_comp.extend([
            {
                "Parametro": "Sicurezza Media",
                gioc_a: stat_a["sicurezza_media"],
                gioc_b: stat_b["sicurezza_media"],
                "Vantaggio": "-",
            },
            {
                "Parametro": "Parate Decisive",
                gioc_a: stat_a["parate"],
                gioc_b: stat_b["parate"],
                "Vantaggio": _vincitore_num(stat_a["parate"], stat_b["parate"], True),
            },
            {
                "Parametro": "Gol Subiti (meno = meglio)",
                gioc_a: stat_a["gol_subiti"],
                gioc_b: stat_b["gol_subiti"],
                "Vantaggio": _vincitore_num(stat_a["gol_subiti"], stat_b["gol_subiti"], False),
            },
        ])
    else:
        righe_tab_comp.extend([
            {
                "Parametro": "Impatto Medio",
                gioc_a: stat_a["impatto_medio"],
                gioc_b: stat_b["impatto_medio"],
                "Vantaggio": "-",
            },
            {
                "Parametro": "Gestione Palla & Duelli",
                gioc_a: stat_a["gestione_media"],
                gioc_b: stat_b["gestione_media"],
                "Vantaggio": "-",
            },
            {
                "Parametro": "Gol Segnati",
                gioc_a: stat_a["gol"],
                gioc_b: stat_b["gol"],
                "Vantaggio": _vincitore_num(stat_a["gol"], stat_b["gol"], True),
            },
            {
                "Parametro": "Assist",
                gioc_a: stat_a["assist"],
                gioc_b: stat_b["assist"],
                "Vantaggio": _vincitore_num(stat_a["assist"], stat_b["assist"], True),
            },
        ])

    righe_tab_comp.extend([
        {
            "Parametro": "Errori Gravi (meno = meglio)",
            gioc_a: stat_a["errori"],
            gioc_b: stat_b["errori"],
            "Vantaggio": _vincitore_num(stat_a["errori"], stat_b["errori"], False),
        },
        {
            "Parametro": "🟡 Ammonizioni (meno = meglio)",
            gioc_a: stat_a["ammonizioni"],
            gioc_b: stat_b["ammonizioni"],
            "Vantaggio": _vincitore_num(stat_a["ammonizioni"], stat_b["ammonizioni"], False),
        },
        {
            "Parametro": "🔴 Espulsioni (meno = meglio)",
            gioc_a: stat_a["espulsioni"],
            gioc_b: stat_b["espulsioni"],
            "Vantaggio": _vincitore_num(stat_a["espulsioni"], stat_b["espulsioni"], False),
        },
    ])

    st.table(pd.DataFrame(righe_tab_comp))

    st.divider()
    st.subheader("📊 Grafici Comparativi")

    c_graf_c1, c_graf_c2 = st.columns(2)
    with c_graf_c1:
        st.markdown("**Confronto Contributi & Disciplina**")
        if stat_a["is_portiere"] and stat_b["is_portiere"]:
            df_bar_comp = pd.DataFrame([
                {"Metrica": "Parate Dec.", "Giocatore": gioc_a, "Valore": stat_a["parate"]},
                {"Metrica": "Parate Dec.", "Giocatore": gioc_b, "Valore": stat_b["parate"]},
                {"Metrica": "Gol Subiti", "Giocatore": gioc_a, "Valore": stat_a["gol_subiti"]},
                {"Metrica": "Gol Subiti", "Giocatore": gioc_b, "Valore": stat_b["gol_subiti"]},
                {"Metrica": "Errori Gravi", "Giocatore": gioc_a, "Valore": stat_a["errori"]},
                {"Metrica": "Errori Gravi", "Giocatore": gioc_b, "Valore": stat_b["errori"]},
                {"Metrica": "Ammonizioni", "Giocatore": gioc_a, "Valore": stat_a["ammonizioni"]},
                {"Metrica": "Ammonizioni", "Giocatore": gioc_b, "Valore": stat_b["ammonizioni"]},
            ])
        else:
            df_bar_comp = pd.DataFrame([
                {"Metrica": "Gol", "Giocatore": gioc_a, "Valore": stat_a["gol"]},
                {"Metrica": "Gol", "Giocatore": gioc_b, "Valore": stat_b["gol"]},
                {"Metrica": "Assist", "Giocatore": gioc_a, "Valore": stat_a["assist"]},
                {"Metrica": "Assist", "Giocatore": gioc_b, "Valore": stat_b["assist"]},
                {"Metrica": "Errori Gravi", "Giocatore": gioc_a, "Valore": stat_a["errori"]},
                {"Metrica": "Errori Gravi", "Giocatore": gioc_b, "Valore": stat_b["errori"]},
                {"Metrica": "Ammonizioni", "Giocatore": gioc_a, "Valore": stat_a["ammonizioni"]},
                {"Metrica": "Ammonizioni", "Giocatore": gioc_b, "Valore": stat_b["ammonizioni"]},
            ])

        chart_bar_comp = (
            alt.Chart(df_bar_comp)
            .mark_bar(cornerRadiusTopLeft=5, cornerRadiusTopRight=5)
            .encode(
                x=alt.X("Metrica:N", title="Metrica"),
                y=alt.Y("Valore:Q", title="Totale"),
                xOffset=alt.XOffset("Giocatore:N"),
                color=alt.Color(
                    "Giocatore:N",
                    scale=alt.Scale(domain=[gioc_a, gioc_b], range=[accent_hex, "#38bdf8"]),
                    legend=alt.Legend(title="Giocatore")
                ),
                tooltip=["Giocatore", "Metrica", "Valore"]
            )
            .properties(height=280, background="transparent")
            .configure_view(stroke=None, fill="transparent")
            .configure_axis(labelColor=tema["text_color"], titleColor="#cbd5e1", gridColor=hex_to_rgba(tema["text_color"], 0.10))
            .configure_legend(labelColor=tema["text_color"], titleColor="#cbd5e1")
        )
        st.altair_chart(chart_bar_comp, use_container_width=True)

    with c_graf_c2:
        st.markdown("**Andamento Voti Partita per Partita**")
        righe_line_comp = []
        for item in stat_a["serie_match"]:
            righe_line_comp.append({
                "Ordine": item["Ordine"],
                "Partita": item["Partita"],
                "Giocatore": gioc_a,
                "Voto": item["Voto"],
                "Minuti": item["Minuti"],
            })
        for item in stat_b["serie_match"]:
            righe_line_comp.append({
                "Ordine": item["Ordine"],
                "Partita": item["Partita"],
                "Giocatore": gioc_b,
                "Voto": item["Voto"],
                "Minuti": item["Minuti"],
            })

        if righe_line_comp:
            df_line_comp = pd.DataFrame(righe_line_comp)
            chart_line_comp = (
                alt.Chart(df_line_comp)
                .mark_line(point=alt.OverlayMarkDef(filled=True, size=70), strokeWidth=3)
                .encode(
                    x=alt.X("Partita:N", sort=alt.EncodingSortField(field="Ordine", order="ascending"), title="Partita"),
                    y=alt.Y("Voto:Q", scale=alt.Scale(domain=[1, 10]), title="Voto"),
                    color=alt.Color(
                        "Giocatore:N",
                        scale=alt.Scale(domain=[gioc_a, gioc_b], range=[accent_hex, "#38bdf8"]),
                        legend=alt.Legend(title="Giocatore")
                    ),
                    tooltip=["Giocatore", "Partita", "Minuti", "Voto"]
                )
                .properties(height=280, background="transparent")
                .configure_view(stroke=None, fill="transparent")
                .configure_axis(labelColor=tema["text_color"], titleColor="#cbd5e1", gridColor=hex_to_rgba(tema["text_color"], 0.10))
                .configure_legend(labelColor=tema["text_color"], titleColor="#cbd5e1")
            )
            st.altair_chart(chart_line_comp, use_container_width=True)
        else:
            st.info("Nessun voto disponibile per tracciare l'andamento.")

# =====================================================================
# 7. GRAFICI & ANALISI VISIVA (+ GOL FATTI VS xG PER PARTITA)
# =====================================================================
elif menu == "📊 Grafici & Analisi Visiva":
    st.title("📊 Grafici & Analisi Visiva")

    glow_chart_px = max(4, min(28, int(glow_larghezza_px * 0.75)))
    glow_chart_color = hex_to_rgba(accent_hex, max(0.28, min(0.75, glow_intensita_alfa * 1.35)))

    st.markdown(f"""
    <style>
        .scoutai-chart-glow {{
            background-color: {tema['bg_card']};
            border: 1px solid {glow_border_rgba};
            border-radius: {radius_px}px;
            padding: 14px 16px 8px 16px;
            box-shadow: {box_shadow_glow};
            margin-bottom: 12px;
        }}
        .scoutai-chart-glow [data-testid="stVegaLiteChart"] canvas,
        .scoutai-chart-glow [data-testid="stVegaLiteChart"] svg {{
            filter: drop-shadow(0 0 {glow_chart_px}px {glow_chart_color});
        }}
    </style>
    """, unsafe_allow_html=True)

    def stile_chart_scoutai(chart, altezza=280):
        return (
            chart.properties(height=altezza, background="transparent")
            .configure_view(stroke=None, fill="transparent")
            .configure_axis(
                labelColor=tema["text_color"],
                titleColor="#cbd5e1",
                gridColor=hex_to_rgba(tema["text_color"], 0.10),
                domainColor=hex_to_rgba(tema["text_color"], 0.25),
                tickColor=hex_to_rgba(tema["text_color"], 0.25),
            )
            .configure_legend(
                labelColor=tema["text_color"],
                titleColor="#cbd5e1",
                symbolSize=120,
                symbolStrokeWidth=1.5,
            )
        )

    if not db_partite:
        st.warning("⚠️ Nessuna partita disponibile per generare i grafici.")
        st.stop()

    partite_ordinate = sorted(
        db_partite.items(),
        key=lambda item: parse_data_partita(item[1].get("data", "01/01/2026"))
    )

    st.subheader("🏆 Voto Medio Squadra per Partita")
    filtro_luogo = st.radio(
        "Filtra partite",
        ["Tutte", "Casa", "Trasferta"],
        horizontal=True,
        key="filtro_luogo_grafici"
    )

    righe_squadra_graf = []
    for idx_ord, (p_nome, p_val) in enumerate(partite_ordinate, start=1):
        luogo_m = p_val.get("casa_trasferta", "Casa")
        if filtro_luogo != "Tutte" and luogo_m != filtro_luogo:
            continue

        voti_match = []
        for n, nome in p_val.get("formazione", {}).items():
            if not nome:
                continue
            is_portiere = (str(n) in ["1", "12"])
            d_p = p_val.get("dati_prestazione", {}).get(nome, {})
            if d_p and int(d_p.get("minuti", 0)) > 0:
                v_g = calcola_voto(d_p, is_portiere)
                if v_g is not None:
                    voti_match.append(v_g)

        if voti_match:
            righe_squadra_graf.append({
                "Ordine": idx_ord,
                "Partita": p_nome,
                "Data": p_val.get("data", "N.D."),
                "Luogo": luogo_m,
                "Voto Medio": round(sum(voti_match) / len(voti_match), 2)
            })

    if righe_squadra_graf:
        df_sq = pd.DataFrame(righe_squadra_graf)
        chart_sq = (
            alt.Chart(df_sq)
            .mark_bar(
                cornerRadiusTopLeft=6,
                cornerRadiusTopRight=6,
                color=accent_hex,
                stroke=tema["text_color"],
                strokeWidth=0.6,
                strokeOpacity=0.35
            )
            .encode(
                x=alt.X("Partita:N", sort=alt.EncodingSortField(field="Ordine", order="ascending"), title="Partita"),
                y=alt.Y("Voto Medio:Q", scale=alt.Scale(domain=[0, 10]), title="Voto Medio Squadra"),
                tooltip=["Partita", "Data", "Luogo", "Voto Medio"]
            )
        )
        st.markdown("<div class='scoutai-chart-glow'>", unsafe_allow_html=True)
        st.altair_chart(stile_chart_scoutai(chart_sq, altezza=300), use_container_width=True)
        st.markdown("</div>", unsafe_allow_html=True)
    else:
        st.info("Nessun voto disponibile per il filtro selezionato.")

    st.divider()

    st.subheader("🎯 Confronto Gol Fatti vs Expected Goals (xG) per Partita")
    righe_xg_graf = []
    ordine_xg_part = []
    for idx_ord, (p_nome, p_val) in enumerate(partite_ordinate, start=1):
        luogo_m = p_val.get("casa_trasferta", "Casa")
        if filtro_luogo != "Tutte" and luogo_m != filtro_luogo:
            continue
        assicura_struttura_xg(p_val)
        m_xg_g = calcola_metriche_xg_partita(p_val, pesi_xg_correnti)
        if m_xg_g["compilato"] and not m_xg_g["nd"]:
            ordine_xg_part.append(p_nome)
            dettaglio_tiri_str = (
                f"Area: {m_xg_g['tiri_area']} | Fuori: {m_xg_g['tiri_fuori']} | "
                f"Rigori: {m_xg_g['rigori']} | Tot: {m_xg_g['tiri_totali']}"
            )
            gol_val_g = float(m_xg_g["gol_fatti"]) if m_xg_g["gol_fatti"] is not None else 0.0
            righe_xg_graf.append({
                "Ordine": idx_ord,
                "Partita": p_nome,
                "Luogo": luogo_m,
                "Metrica": "Gol Fatti",
                "Valore": round(gol_val_g, 2),
                "Gol Fatti": m_xg_g["gol_fatti"] if m_xg_g["gol_fatti"] is not None else 0,
                "xG": m_xg_g["xg_partita"],
                "Gol - xG": f"{m_xg_g['diff_gol_xg']:+.2f}" if m_xg_g["diff_gol_xg"] is not None else "N.D.",
                "Conteggio Tiri": dettaglio_tiri_str,
            })
            righe_xg_graf.append({
                "Ordine": idx_ord,
                "Partita": p_nome,
                "Luogo": luogo_m,
                "Metrica": "Expected Goals (xG)",
                "Valore": m_xg_g["xg_partita"],
                "Gol Fatti": m_xg_g["gol_fatti"] if m_xg_g["gol_fatti"] is not None else 0,
                "xG": m_xg_g["xg_partita"],
                "Gol - xG": f"{m_xg_g['diff_gol_xg']:+.2f}" if m_xg_g["diff_gol_xg"] is not None else "N.D.",
                "Conteggio Tiri": dettaglio_tiri_str,
            })

    if righe_xg_graf:
        df_xg_chart = pd.DataFrame(righe_xg_graf)
        chart_xg_bar = (
            alt.Chart(df_xg_chart)
            .mark_bar(
                cornerRadiusTopLeft=5,
                cornerRadiusTopRight=5,
                stroke="#ffffff",
                strokeWidth=0.9,
                strokeOpacity=0.55
            )
            .encode(
                x=alt.X("Partita:N", sort=ordine_xg_part, title="Partita"),
                y=alt.Y("Valore:Q", title="Gol / xG"),
                xOffset=alt.XOffset("Metrica:N", sort=["Gol Fatti", "Expected Goals (xG)"]),
                color=alt.Color(
                    "Metrica:N",
                    scale=alt.Scale(
                        domain=["Gol Fatti", "Expected Goals (xG)"],
                        range=[accent_hex, "#38bdf8"]
                    ),
                    legend=alt.Legend(title="Metrica")
                ),
                tooltip=[
                    "Partita",
                    "Luogo",
                    "Metrica",
                    "Gol Fatti",
                    "xG",
                    "Gol - xG",
                    "Conteggio Tiri",
                ]
            )
        )
        st.markdown("<div class='scoutai-chart-glow'>", unsafe_allow_html=True)
        st.altair_chart(stile_chart_scoutai(chart_xg_bar, altezza=300), use_container_width=True)
        st.markdown("</div>", unsafe_allow_html=True)
    else:
        st.info("Nessuna partita con dati xG compilati per il filtro selezionato.")

    st.divider()

    st.subheader("📈 Andamento Voti & Eventi Chiave Giocatore")
    nomi_rosa = list(db_giocatori.keys()) if db_giocatori else []
    if not nomi_rosa:
        st.info("Aggiungi almeno un giocatore in Gestione Rosa per visualizzare i grafici individuali.")
        st.stop()

    profilo_home_graf = ottieni_profilo_home_attivo()
    idx_graf_default = nomi_rosa.index(profilo_home_graf) if profilo_home_graf in nomi_rosa else 0

    gioc_graf = st.selectbox(
        "Seleziona Giocatore",
        nomi_rosa,
        index=idx_graf_default,
        key="sel_giocatore_grafici"
    )

    righe_voti_gioc = []
    tot_gol_g = 0
    tot_assist_g = 0
    tot_errori_g = 0
    tot_parate_g = 0
    tot_gol_sub_g = 0
    is_portiere_graf = False

    for idx_ord, (p_nome, p_val) in enumerate(partite_ordinate, start=1):
        formazione = p_val.get("formazione", {})
        for n, nome in formazione.items():
            if nome == gioc_graf:
                d_p = p_val.get("dati_prestazione", {}).get(gioc_graf, {})
                if not d_p:
                    continue
                min_m = int(d_p.get("minuti", 0))
                is_portiere = (str(n) in ["1", "12"])

                if min_m > 0:
                    v_m = calcola_voto(d_p, is_portiere)
                    if v_m is not None:
                        righe_voti_gioc.append({
                            "Ordine": idx_ord,
                            "Partita": p_nome,
                            "Minuti": min_m,
                            "Voto": v_m
                        })

                if is_portiere or "sicurezza_portiere" in d_p or "parate_decisive" in d_p or "parate" in d_p:
                    is_portiere_graf = True
                    dp = estrai_dati_portiere_compat(d_p)
                    tot_parate_g += dp["parate_decisive"]
                    tot_gol_sub_g += dp["gol_subiti"]
                    tot_errori_g += dp["errori_gravi"]
                else:
                    dm = estrai_dati_movimento_compat(d_p)
                    tot_gol_g += dm["gol_fatti"]
                    tot_assist_g += dm["assist"]
                    tot_errori_g += dm["errori_gravi"]

    col_g_sx, col_g_dx = st.columns(2)

    with col_g_sx:
        st.markdown(f"**Voto partita per partita ({gioc_graf})**")
        if righe_voti_gioc:
            df_vg = pd.DataFrame(righe_voti_gioc)
            media_g = round(df_vg["Voto"].mean(), 2)
            df_vg["Media Stagionale"] = media_g

            area_voto = (
                alt.Chart(df_vg)
                .mark_area(
                    color=alt.Gradient(
                        gradient="linear",
                        stops=[
                            alt.GradientStop(color=hex_to_rgba(accent_hex, 0.32), offset=0),
                            alt.GradientStop(color=hex_to_rgba(accent_hex, 0.02), offset=1),
                        ],
                        x1=0, x2=0, y1=0, y2=1
                    )
                )
                .encode(
                    x=alt.X("Partita:N", sort=alt.EncodingSortField(field="Ordine", order="ascending"), title="Partita"),
                    y=alt.Y("Voto:Q", scale=alt.Scale(domain=[1, 10]), title="Voto")
                )
            )
            linea_voto = (
                alt.Chart(df_vg)
                .mark_line(point=alt.OverlayMarkDef(filled=True, size=75, color=accent_hex, stroke="#ffffff", strokeWidth=1.5), strokeWidth=3.5, color=accent_hex)
                .encode(
                    x=alt.X("Partita:N", sort=alt.EncodingSortField(field="Ordine", order="ascending"), title="Partita"),
                    y=alt.Y("Voto:Q", scale=alt.Scale(domain=[1, 10]), title="Voto"),
                    tooltip=["Partita", "Minuti", "Voto", "Media Stagionale"]
                )
            )
            linea_media = (
                alt.Chart(df_vg)
                .mark_rule(strokeDash=[5, 5], strokeWidth=1.8, color="#e2e8f0")
                .encode(y="Media Stagionale:Q")
            )
            st.markdown("<div class='scoutai-chart-glow'>", unsafe_allow_html=True)
            st.altair_chart(stile_chart_scoutai(area_voto + linea_voto + linea_media, altezza=280), use_container_width=True)
            st.markdown("</div>", unsafe_allow_html=True)
        else:
            st.info("Nessuna partita votata (con minuti > 0) per questo giocatore.")

    with col_g_dx:
        st.markdown(f"**Eventi chiave accumulati ({gioc_graf})**")
        if is_portiere_graf:
            if tot_parate_g > 0 or tot_gol_sub_g > 0 or tot_errori_g > 0:
                df_param = pd.DataFrame({
                    "Evento": ["Parate Decisive", "Gol Subiti", "Errori Gravi"],
                    "Totale": [tot_parate_g, tot_gol_sub_g, tot_errori_g]
                })
                chart_ev = (
                    alt.Chart(df_param)
                    .mark_bar(
                        cornerRadiusTopLeft=6,
                        cornerRadiusTopRight=6,
                        stroke="#ffffff",
                        strokeWidth=1.2,
                        strokeOpacity=0.65
                    )
                    .encode(
                        x=alt.X("Evento:N", sort=["Parate Decisive", "Gol Subiti", "Errori Gravi"], title="Evento"),
                        y=alt.Y("Totale:Q", title="Totale"),
                        color=alt.Color(
                            "Evento:N",
                            scale=alt.Scale(
                                domain=["Parate Decisive", "Gol Subiti", "Errori Gravi"],
                                range=[accent_hex, "#38bdf8", "#f97316"]
                            ),
                            legend=alt.Legend(title="Tipo Evento")
                        ),
                        tooltip=["Evento", "Totale"]
                    )
                )
                st.markdown("<div class='scoutai-chart-glow'>", unsafe_allow_html=True)
                st.altair_chart(stile_chart_scoutai(chart_ev, altezza=280), use_container_width=True)
                st.markdown("</div>", unsafe_allow_html=True)
            else:
                st.info("Nessun evento registrato per questo portiere.")
        else:
            if tot_gol_g > 0 or tot_assist_g > 0 or tot_errori_g > 0:
                df_param = pd.DataFrame({
                    "Evento": ["Gol Segnati", "Assist", "Errori Gravi"],
                    "Totale": [tot_gol_g, tot_assist_g, tot_errori_g]
                })
                chart_ev = (
                    alt.Chart(df_param)
                    .mark_bar(
                        cornerRadiusTopLeft=6,
                        cornerRadiusTopRight=6,
                        stroke="#ffffff",
                        strokeWidth=1.2,
                        strokeOpacity=0.65
                    )
                    .encode(
                        x=alt.X("Evento:N", sort=["Gol Segnati", "Assist", "Errori Gravi"], title="Evento"),
                        y=alt.Y("Totale:Q", title="Totale"),
                        color=alt.Color(
                            "Evento:N",
                            scale=alt.Scale(
                                domain=["Gol Segnati", "Assist", "Errori Gravi"],
                                range=[accent_hex, "#38bdf8", "#f97316"]
                            ),
                            legend=alt.Legend(title="Tipo Evento")
                        ),
                        tooltip=["Evento", "Totale"]
                    )
                )
                st.markdown("<div class='scoutai-chart-glow'>", unsafe_allow_html=True)
                st.altair_chart(stile_chart_scoutai(chart_ev, altezza=280), use_container_width=True)
                st.markdown("</div>", unsafe_allow_html=True)
            else:
                st.info("Nessun evento chiave (gol, assist o errori) registrato.")

    st.divider()

    st.subheader("👥 Confronto Rosa: Minuti Giocati & Gol + Assist")
    righe_rosa_graf = []
    for nome_r in nomi_rosa:
        min_r = 0
        gol_r = 0
        assist_r = 0
        for _, p_val in partite_ordinate:
            for _, g_in_form in p_val.get("formazione", {}).items():
                if g_in_form == nome_r:
                    d_p = p_val.get("dati_prestazione", {}).get(nome_r, {})
                    if d_p:
                        min_r += int(d_p.get("minuti", 0))
                        dm = estrai_dati_movimento_compat(d_p)
                        gol_r += dm["gol_fatti"]
                        assist_r += dm["assist"]
        righe_rosa_graf.append({
            "Giocatore": nome_r,
            "Minuti Giocati": min_r,
            "Gol": gol_r,
            "Assist": assist_r,
        })

    if righe_rosa_graf:
        df_rosa_g = pd.DataFrame(righe_rosa_graf).sort_values("Minuti Giocati", ascending=False)
        c_r1, c_r2 = st.columns(2)

        with c_r1:
            st.markdown("**Minuti giocati in stagione**")
            chart_min = (
                alt.Chart(df_rosa_g)
                .mark_bar(
                    cornerRadiusTopLeft=5,
                    cornerRadiusTopRight=5,
                    color=accent_hex,
                    stroke="#ffffff",
                    strokeWidth=0.9,
                    strokeOpacity=0.55
                )
                .encode(
                    x=alt.X("Giocatore:N", sort="-y", title="Giocatore"),
                    y=alt.Y("Minuti Giocati:Q", title="Minuti"),
                    tooltip=["Giocatore", "Minuti Giocati"]
                )
            )
            st.markdown("<div class='scoutai-chart-glow'>", unsafe_allow_html=True)
            st.altair_chart(stile_chart_scoutai(chart_min, altezza=280), use_container_width=True)
            st.markdown("</div>", unsafe_allow_html=True)

        with c_r2:
            st.markdown("**Gol e Assist in stagione**")
            ordine_ga = (
                df_rosa_g.assign(_tot_ga=df_rosa_g["Gol"] + df_rosa_g["Assist"])
                .sort_values(["_tot_ga", "Gol"], ascending=False)["Giocatore"]
                .tolist()
            )
            df_ga_long = df_rosa_g.melt(
                id_vars=["Giocatore"],
                value_vars=["Gol", "Assist"],
                var_name="Voce",
                value_name="Conteggio"
            )
            chart_ga = (
                alt.Chart(df_ga_long)
                .mark_bar(
                    cornerRadiusTopLeft=5,
                    cornerRadiusTopRight=5,
                    stroke="#ffffff",
                    strokeWidth=1.1,
                    strokeOpacity=0.65
                )
                .encode(
                    x=alt.X("Giocatore:N", sort=ordine_ga, title="Giocatore"),
                    y=alt.Y("Conteggio:Q", title="Totale"),
                    xOffset=alt.XOffset("Voce:N", sort=["Gol", "Assist"]),
                    color=alt.Color(
                        "Voce:N",
                        scale=alt.Scale(
                            domain=["Gol", "Assist"],
                            range=[accent_hex, "#38bdf8"]
                        ),
                        legend=alt.Legend(title="Voce")
                    ),
                    tooltip=["Giocatore", "Voce", "Conteggio"]
                )
            )
            st.markdown("<div class='scoutai-chart-glow'>", unsafe_allow_html=True)
            st.altair_chart(stile_chart_scoutai(chart_ga, altezza=280), use_container_width=True)
            st.markdown("</div>", unsafe_allow_html=True)

# =====================================================================
# 8. MVP PER PARTITA & STAGIONE
# =====================================================================
elif menu == "🏅 MVP":
    st.title("🏅 MVP di Partita & Stagione")
    st.caption(
        "Podio netto con **1 solo giocatore al 1° posto, 1 al 2° posto e 1 al 3° posto** (voti e bonus/malus a **2 decimali**, "
        "con spareggi a cascata su bonus/malus, contributo netto, gol/assist, errori, minuti e numero di maglia/nome)."
    )

    if not db_partite:
        st.warning("⚠️ Nessuna partita disponibile per calcolare gli MVP.")
        st.stop()

    if "mostra_popup_mvp_stagione" not in st.session_state:
        st.session_state["mostra_popup_mvp_stagione"] = False

    col_btn_mvp_s, _ = st.columns([1.4, 2.6])
    with col_btn_mvp_s:
        if st.button("🏆 Genera MVP della stagione", use_container_width=True, key="btn_genera_mvp_stagione"):
            st.session_state["mostra_popup_mvp_stagione"] = True
            st.rerun()

    if st.session_state.get("mostra_popup_mvp_stagione"):
        mvp_stag_list = calcola_mvp_stagione(db_partite, db_giocatori)
        if not mvp_stag_list:
            nomi_mvp_stag = "Nessun dato disponibile"
            dettagli_mvp_stag = "Inserisci almeno una prestazione con minuti > 0 per individuare almeno un MVP nr. 1 di partita."
            badge_stag_lbl = "MVP DELLA STAGIONE"
        else:
            badge_stag_lbl = "MVP DELLA STAGIONE"
            nomi_mvp_stag = " & ".join(m["nome"] for m in mvp_stag_list)
            dettagli_mvp_stag = " · ".join(
                f"{m['nome']}: Media <strong>{fmt_dec2(m['media_voto'])}</strong> · "
                f"B/M <strong>{m['bm_totale']:+.2f}</strong> · "
                f"Gol <strong>{m['gol']}</strong> · Assist <strong>{m['assist']}</strong> · "
                f"Err <strong>{m['errori']}</strong> · Min <strong>{m['min_stagione']}'</strong>"
                for m in mvp_stag_list
            )

        st.markdown(f"""
        <div style="
            background: linear-gradient(155deg, {tema['bg_card']} 0%, {tema['bg_main']} 100%);
            border: 2px solid {accent_hex};
            border-radius: {radius_px + 4}px;
            padding: 34px 24px 28px 24px;
            margin: 14px 0 14px 0;
            box-shadow: 0 20px 46px rgba(0, 0, 0, 0.72), 0 0 {max(18, glow_larghezza_px + 8)}px {glow_rgba};
            text-align: center;
        ">
            <div style="
                font-size: 12px;
                font-weight: 800;
                letter-spacing: 2.2px;
                text-transform: uppercase;
                color: {accent_hex};
                margin-bottom: 10px;
            ">
                {badge_stag_lbl}
            </div>
            <div style="
                font-size: clamp(30px, 4.4vw, 48px);
                font-weight: 900;
                color: {tema['text_color']};
                line-height: 1.15;
                margin: 0 auto 14px auto;
            ">
                {nomi_mvp_stag}
            </div>
            <div style="
                font-size: 82px;
                line-height: 1.0;
                margin: 4px auto 16px auto;
                filter: drop-shadow(0 0 18px rgba(250, 204, 21, 0.55));
            " title="Pallone d'Oro">
                🟡
            </div>
            <div style="
                font-size: 58px;
                line-height: 1.0;
                margin-top: -68px;
                margin-bottom: 18px;
                pointer-events: none;
            ">
                ⚽
            </div>
            <div style="
                font-size: 13px;
                color: #cbd5e1;
                background-color: rgba(255, 255, 255, 0.03);
                border: 1px solid {glow_border_rgba};
                border-radius: {max(8, radius_px - 2)}px;
                padding: 10px 14px;
                display: inline-block;
                max-width: 100%;
            ">
                {dettagli_mvp_stag}
            </div>
        </div>
        """, unsafe_allow_html=True)

        col_c_pop, _ = st.columns([1.2, 2.8])
        with col_c_pop:
            if st.button("✖️ Chiudi popup MVP stagione", use_container_width=True, key="btn_chiudi_popup_mvp_stag"):
                st.session_state["mostra_popup_mvp_stagione"] = False
                st.rerun()

    st.divider()

    partite_ordinate_mvp = sorted(
        db_partite.items(),
        key=lambda item: parse_data_partita(item[1].get("data", "01/01/2026"))
    )

    medaglie_pos = {1: "🥇", 2: "🥈", 3: "🥉"}

    for idx_m in range(0, len(partite_ordinate_mvp), 3):
        cols_mvp = st.columns(3)
        for j in range(3):
            if idx_m + j >= len(partite_ordinate_mvp):
                continue
            p_nome, p_val = partite_ordinate_mvp[idx_m + j]
            top3_mvp = calcola_top3_mvp_partita(p_val, db_partite, db_giocatori)
            data_m = p_val.get("data", "N.D.")
            ris_m = p_val.get("risultato", "N.D.")

            with cols_mvp[j]:
                if not top3_mvp:
                    st.markdown(f"""
                    <div style="
                        background-color: {tema['bg_card']};
                        border: 1px solid {glow_border_rgba};
                        border-radius: {radius_px}px;
                        padding: 11px 13px;
                        margin-bottom: 10px;
                        box-shadow: {box_shadow_soft};
                    ">
                        <div style="font-weight:700; font-size:13px; color:{tema['text_color']};">⚽ {p_nome}</div>
                        <div style="font-size:11px; color:#94a3b8; margin-top:2px;">{data_m} · Ris. {ris_m}</div>
                        <div style="font-size:12px; color:#94a3b8; margin-top:6px;">TOP 3 MVP: <strong>N.D.</strong></div>
                    </div>
                    """, unsafe_allow_html=True)
                    continue

                badge_lbl = "TOP 3 MVP"
                righe_mvp_html = []
                for m_item in top3_mvp:
                    pos_i = m_item["posizione"]
                    med_i = medaglie_pos.get(pos_i, "🏅")
                    is_primo = (pos_i == 1)
                    bordo_riga = f"1px solid {accent_hex};" if is_primo else f"1px solid {glow_border_rgba};"
                    sfondo_riga = hex_to_rgba(accent_hex, 0.14) if is_primo else "rgba(255,255,255,0.02)"
                    col_voto_riga = accent_hex if is_primo else tema["text_color"]
                    dim_nome = "14px" if is_primo else "13px"

                    righe_mvp_html.append(
                        f"<div style='display:flex;align-items:center;justify-content:space-between;gap:8px;"
                        f"padding:6px 8px;margin-top:6px;border-radius:{max(6, radius_px - 4)}px;"
                        f"background:{sfondo_riga};border:{bordo_riga}'>"
                        f"<div style='text-align:left;line-height:1.2;'>"
                        f"<span style='font-size:{dim_nome};font-weight:800;color:{tema['text_color']};'>"
                        f"{med_i} {pos_i}° · {m_item['nome']}</span>"
                        f"<span style='font-size:10px;color:#94a3b8;margin-left:5px;'>(#{m_item['maglia']} · {m_item['ruolo']})</span>"
                        f"<div style='font-size:10.5px;color:#cbd5e1;margin-top:2px;'>"
                        f"B/M <strong>{m_item['bm_totale']:+.2f}</strong> · "
                        f"G <strong>{m_item['gol']}</strong> · A <strong>{m_item['assist']}</strong> · "
                        f"E <strong>{m_item['errori']}</strong> · {m_item['min_partita']}'"
                        f"</div></div>"
                        f"<div style='font-size:14px;font-weight:900;color:{col_voto_riga};white-space:nowrap;'>"
                        f"{fmt_dec2(m_item['voto'])}"
                        f"</div></div>"
                    )

                blocco_righe = "".join(righe_mvp_html)

                st.markdown(f"""
                <div style="
                    background-color: {tema['bg_card']};
                    border: 1px solid {glow_border_rgba};
                    border-radius: {radius_px}px;
                    padding: 11px 13px;
                    margin-bottom: 10px;
                    box-shadow: {box_shadow_soft};
                ">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                        <span style="font-weight:700;font-size:13px;color:{tema['text_color']};">⚽ {p_nome}</span>
                        <span style="font-size:10px;font-weight:800;letter-spacing:0.6px;color:{accent_hex};text-transform:uppercase;">{badge_lbl}</span>
                    </div>
                    <div style="font-size:11px;color:#94a3b8;margin-top:2px;">{data_m} · Ris. {ris_m}</div>
                    {blocco_righe}
                </div>
                """, unsafe_allow_html=True)

# =====================================================================
# 9. FAIR PLAY (AMMONIZIONI & ESPULSIONI)
# =====================================================================
elif menu == "🟨 Fair Play":
    st.title("🟨 Fair Play · Ammonizioni & Espulsioni")
    st.caption("Riepilogo disciplinare della rosa e dettaglio per singola partita (l'espulsione applica -1.00 sul voto di gara).")

    if not db_partite:
        st.warning("⚠️ Nessuna partita disponibile per il riepilogo Fair Play.")
        st.stop()

    partite_ordinate_fp = sorted(
        db_partite.items(),
        key=lambda item: parse_data_partita(item[1].get("data", "01/01/2026"))
    )

    stats_fp = {}
    for g_nome, g_info in db_giocatori.items():
        stats_fp[g_nome] = {
            "Giocatore": g_nome,
            "Ruolo": g_info.get("ruolo", "-"),
            "Ammonizioni": 0,
            "Espulsioni": 0,
            "Partite Coinvolte": [],
        }

    righe_dettaglio_fp = []
    tot_amm_squadra = 0
    tot_esp_squadra = 0

    for p_nome, p_val in partite_ordinate_fp:
        formazione = p_val.get("formazione", {})
        dati_prest = p_val.get("dati_prestazione", {})
        for n, nome_g in formazione.items():
            if not nome_g:
                continue
            d_p = dati_prest.get(nome_g, {})
            fp = estrai_fairplay_compat(d_p)
            if not fp["ammonito"] and not fp["espulso"]:
                continue

            if nome_g not in stats_fp:
                stats_fp[nome_g] = {
                    "Giocatore": nome_g,
                    "Ruolo": db_giocatori.get(nome_g, {}).get("ruolo", "-"),
                    "Ammonizioni": 0,
                    "Espulsioni": 0,
                    "Partite Coinvolte": [],
                }

            cartellini_txt = []
            if fp["ammonito"]:
                stats_fp[nome_g]["Ammonizioni"] += 1
                tot_amm_squadra += 1
                cartellini_txt.append("🟡 Ammonizione")
            if fp["espulso"]:
                stats_fp[nome_g]["Espulsioni"] += 1
                tot_esp_squadra += 1
                cartellini_txt.append("🔴 Espulsione (-1.00)")

            stats_fp[nome_g]["Partite Coinvolte"].append(f"{p_nome} ({', '.join(cartellini_txt)})")
            righe_dettaglio_fp.append({
                "Partita": p_nome,
                "Data": p_val.get("data", "N.D."),
                "N°": str(n),
                "Giocatore": nome_g,
                "Provvedimento": " · ".join(cartellini_txt),
            })

    c_fp1, c_fp2, c_fp3 = st.columns(3)
    c_fp1.metric("🟡 Ammonizioni Totali", tot_amm_squadra)
    c_fp2.metric("🔴 Espulsioni Totali", tot_esp_squadra)
    c_fp3.metric("⚖️ Totale Cartellini", tot_amm_squadra + tot_esp_squadra)

    st.divider()
    st.subheader("📋 Classifica Disciplinare Giocatori")

    righe_classifica_fp = []
    for rec in stats_fp.values():
        punti_penalita = rec["Ammonizioni"] + (rec["Espulsioni"] * 3)
        righe_classifica_fp.append({
            "Giocatore": rec["Giocatore"],
            "Ruolo": rec["Ruolo"],
            "🟡 Ammonizioni": rec["Ammonizioni"],
            "🔴 Espulsioni": rec["Espulsioni"],
            "Indice Disciplinare": punti_penalita,
            "Dettaglio Partite": " ; ".join(rec["Partite Coinvolte"]) if rec["Partite Coinvolte"] else "Nessun cartellino",
            "_amm": rec["Ammonizioni"],
            "_esp": rec["Espulsioni"],
        })

    righe_classifica_fp.sort(
        key=lambda x: (-x["_esp"], -x["_amm"], -x["Indice Disciplinare"], x["Giocatore"].lower())
    )
    df_fp_class = pd.DataFrame([
        {k: v for k, v in r.items() if not k.startswith("_")}
        for r in righe_classifica_fp
    ])
    st.table(df_fp_class)

    st.divider()
    st.subheader("🗓️ Cronologia Cartellini per Partita")
    if righe_dettaglio_fp:
        st.table(pd.DataFrame(righe_dettaglio_fp))
    else:
        st.success("✅ Nessuna ammonizione o espulsione registrata finora.")

# =====================================================================
# 10. GESTIONE ROSA GIOCATORI (CON FOTO, IMPORT/EXPORT & SYNC GITHUB)
# =====================================================================
elif menu == "👤 Gestione Rosa":
    st.title("👤 Gestione Rosa Giocatori")
    lettura_only = is_sola_lettura()

    if not lettura_only:
        with st.expander("➕ Aggiungi Nuovo Giocatore", expanded=False):
            with st.form("form_nuovo_giocatore"):
                col_n, col_r, col_f = st.columns([1.2, 1.2, 1.3])
                with col_n:
                    nome_g = st.text_input("Nome Giocatore")
                with col_r:
                    ruolo_g = st.selectbox("Ruolo", [
                        "Portiere (POR)", "Difensore Centrale (DC)", "Terzino (TS/TD)",
                        "Centrocampista (CC)", "Esterno (EST)", "Attaccante (ATT)", "Riserva / Jolly"
                    ])
                with col_f:
                    foto_nuovo_g = st.file_uploader(
                        "Foto Giocatore (opzionale)",
                        type=["png", "jpg", "jpeg", "webp"],
                        key="upload_foto_nuovo_gioc"
                    )
                if st.form_submit_button("Aggiungi alla Rosa") and nome_g:
                    nome_clean = nome_g.strip()
                    if nome_clean and nome_clean not in db_giocatori:
                        foto_salv = salva_foto_giocatore(nome_clean, foto_nuovo_g) if foto_nuovo_g else None
                        db_giocatori[nome_clean] = {"ruolo": ruolo_g, "partite": {}, "foto_path": foto_salv}
                        salva_dati_su_disco()
                        st.success(f"{nome_clean} aggiunto alla rosa!")
                        st.rerun()
                    else:
                        st.warning("Giocatore già presente o nome non valido.")

    st.subheader("Rosa Attuale della Squadra")
    if db_giocatori:
        for g_nome, g_info in list(db_giocatori.items()):
            with st.container():
                col_img, col_info, col_act = st.columns([0.12, 0.58, 0.30])
                foto_attuale = ottieni_foto_valida(g_nome, db_giocatori)
                with col_img:
                    if foto_attuale:
                        st.image(foto_attuale, width=64)
                    else:
                        st.markdown(
                            "<div style='width:64px;height:64px;border-radius:10px;display:flex;align-items:center;"
                            "justify-content:center;background:#1e2230;font-size:28px;'>🧑🏻</div>",
                            unsafe_allow_html=True
                        )
                with col_info:
                    st.markdown(f"**{g_nome}** — *{g_info.get('ruolo', 'N/D')}*")
                    st.caption(f"Foto: {'Caricata' if foto_attuale else 'Non impostata'}")
                with col_act:
                    if not lettura_only:
                        with st.popover("📷 Foto / 🗑️", use_container_width=True):
                            up_f = st.file_uploader(
                                f"Carica foto per {g_nome}",
                                type=["png", "jpg", "jpeg", "webp"],
                                key=f"up_foto_{g_nome}"
                            )
                            if st.button("💾 Salva Foto", key=f"btn_save_foto_{g_nome}", use_container_width=True):
                                if up_f:
                                    nuovo_path = salva_foto_giocatore(g_nome, up_f)
                                    db_giocatori[g_nome]["foto_path"] = nuovo_path
                                    salva_dati_su_disco()
                                    st.success(f"Foto aggiornata per {g_nome}!")
                                    st.rerun()
                                else:
                                    st.warning("Seleziona prima un'immagine.")

                            if foto_attuale and st.button("❌ Rimuovi Foto", key=f"btn_del_foto_{g_nome}", use_container_width=True):
                                try:
                                    if os.path.exists(foto_attuale):
                                        os.remove(foto_attuale)
                                except Exception:
                                    pass
                                db_giocatori[g_nome]["foto_path"] = None
                                salva_dati_su_disco()
                                st.rerun()

                            st.divider()
                            if st.button("🗑️ Rimuovi Giocatore", key=f"btn_del_gioc_{g_nome}", use_container_width=True):
                                del db_giocatori[g_nome]
                                salva_dati_su_disco()
                                st.rerun()
                st.divider()
    else:
        st.info("Nessun giocatore in rosa.")

    if not lettura_only:
        st.divider()
        st.subheader("💾 Backup & Sincronizzazione Dati (JSON / GitHub)")
        gh_attivo = _get_github_sync_cfg() is not None
        if gh_attivo:
            st.success("🔗 Sincronizzazione automatica su **GitHub** attiva tramite `st.secrets['github_sync']`.")
        else:
            st.info("ℹ️ Sincronizzazione GitHub non configurata in `st.secrets`: i dati vengono salvati in locale (`scoutai_database.json`) e puoi esportare/importare il backup JSON qui sotto.")

        col_exp, col_imp, col_sync = st.columns([1, 1.3, 1])
        with col_exp:
            payload_json_str = json.dumps(costruisci_payload_database(), ensure_ascii=False, indent=2)
            st.download_button(
                "⬇️ Esporta Backup JSON",
                data=payload_json_str.encode("utf-8"),
                file_name=f"scoutai_backup_{datetime.now().strftime('%Y%m%d_%H%M')}.json",
                mime="application/json",
                use_container_width=True,
                key="btn_export_json_rosa"
            )
        with col_imp:
            file_backup_up = st.file_uploader(
                "Importa file di backup JSON",
                type=["json"],
                key="upload_backup_json_rosa",
                label_visibility="collapsed"
            )
            if file_backup_up is not None and st.button("⬆️ Ripristina da JSON", use_container_width=True, key="btn_import_json_rosa"):
                try:
                    parsed_obj = json.loads(file_backup_up.getvalue().decode("utf-8"))
                    ok_imp, msg_imp = applica_payload_database(parsed_obj)
                    if ok_imp:
                        st.success(msg_imp)
                        st.rerun()
                    else:
                        st.error(msg_imp)
                except Exception as e:
                    st.error(f"Errore durante la lettura del file JSON: {e}")
        with col_sync:
            if st.button("🔄 Sincronizza Ora", use_container_width=True, key="btn_sync_now_rosa"):
                salva_dati_su_disco()
                st.success("Salvataggio / sincronizzazione completati!")

# =====================================================================
# 11. EDITOR GRAFICA E STILE AVANZATO (GLOW & OMBREGGIATURA ESTERNA)
# =====================================================================
elif menu == "🎨 Editor Grafica":
    st.title("🎨 Editor Grafica & Aspetto Visivo")
    lettura_only = is_sola_lettura()

    st.subheader("🎨 Preset Rapidi")
    cols_p = st.columns(len(PRESET_TEMI))
    for idx, (nome_preset, valori_preset) in enumerate(PRESET_TEMI.items()):
        with cols_p[idx]:
            if st.button(nome_preset, use_container_width=True, disabled=lettura_only, key=f"preset_{idx}"):
                st.session_state["ui_theme"] = valori_preset.copy()
                salva_dati_su_disco()
                st.session_state["ui_notice"] = ("✅", f"Preset **{nome_preset}** applicato e salvato!")
                st.rerun()

    st.divider()
    st.subheader("🎛️ Personalizzazione Colori, Glow & Ombreggiatura Esterna")

    t_curr = st.session_state["ui_theme"]
    col1, col2, col3 = st.columns(3)

    with col1:
        bg_main = st.color_picker("Sfondo Principale", t_curr["bg_main"], disabled=lettura_only, key="cp_bg_main")
        bg_card = st.color_picker("Sfondo Card / Box", t_curr["bg_card"], disabled=lettura_only, key="cp_bg_card")
        bg_sidebar = st.color_picker("Sfondo Sidebar", t_curr["bg_sidebar"], disabled=lettura_only, key="cp_bg_sidebar")

    with col2:
        accent = st.color_picker("Colore Accento & Glow", t_curr["accent"], disabled=lettura_only, key="cp_accent")
        text_color = st.color_picker("Colore Testo", t_curr["text_color"], disabled=lettura_only, key="cp_text")
        border_color = st.color_picker("Colore Bordo Interno", t_curr["border_color"], disabled=lettura_only, key="cp_border")

    with col3:
        border_radius = st.slider("Arrotondamento Angoli (px)", 0, 24, int(t_curr["border_radius"]), disabled=lettura_only, key="sl_radius")
        font_size = st.slider("Dimensione Testo Base (px)", 13, 20, int(t_curr["font_size"]), disabled=lettura_only, key="sl_font")
        shadow_intensity = st.slider("Intensità Ombra Esterna (%)", 0, 80, int(t_curr["shadow_intensity"]), disabled=lettura_only, key="sl_shadow")
        glow_intensity = st.slider("Intensità Bagliore / Glow (%)", 0, 75, int(t_curr.get("glow_intensity", 25)), disabled=lettura_only, key="sl_glow_int")
        glow_width = st.slider("Ampiezza Bagliore / Glow (px)", 0, 36, int(t_curr.get("glow_width", 14)), disabled=lettura_only, key="sl_glow_w")

    custom_css = st.text_area("CSS Personalizzato Aggiuntivo (opzionale)", value=t_curr.get("custom_css", ""), height=90, disabled=lettura_only, key="ta_custom_css")

    if not lettura_only:
        b1, b2, b3 = st.columns(3)
        with b1:
            if st.button("💾 Applica e Salva Tema", use_container_width=True, key="btn_save_theme"):
                st.session_state["ui_theme"] = {
                    "bg_main": bg_main,
                    "bg_card": bg_card,
                    "bg_sidebar": bg_sidebar,
                    "accent": accent,
                    "text_color": text_color,
                    "border_color": border_color,
                    "border_radius": border_radius,
                    "font_size": font_size,
                    "shadow_intensity": shadow_intensity,
                    "glow_intensity": glow_intensity,
                    "glow_width": glow_width,
                    "custom_css": custom_css,
                }
                salva_dati_su_disco()
                st.session_state["ui_notice"] = ("✅", "Tema, glow e ombreggiatura salvati su disco!")
                st.rerun()
        with b2:
            if st.button("🔄 Ripristina Default", use_container_width=True, key="btn_reset_theme"):
                st.session_state["ui_theme"] = PRESET_TEMI["Emerald Dark (Default)"].copy()
                salva_dati_su_disco()
                st.session_state["ui_notice"] = ("🔄", "Tema ripristinato ai valori predefiniti.")
                st.rerun()
        with b3:
            fs_label = "🖥️ Esci Schermo Intero" if is_fullscreen else "🖥️ Schermo Intero"
            if st.button(fs_label, use_container_width=True, key="btn_toggle_fullscreen"):
                st.session_state["fullscreen_mode"] = not is_fullscreen
                salva_dati_su_disco()
                st.rerun()

    if st.session_state.get("ui_notice"):
        icona_n, msg_n = st.session_state["ui_notice"]
        mostra_notifica_tema(msg_n, icona_n)
        st.session_state["ui_notice"] = None

# =====================================================================
# 12. PANNELLO ADMIN (SICUREZZA PIN, PERMESSI RAGAZZI & GESTIONE SCHEDE)
# =====================================================================
elif menu == "🛡️ Pannello Admin":
    st.title("🛡️ Pannello Amministratore")
    if not st.session_state.get("is_admin", False):
        st.error("Accesso riservato all'Amministratore. Effettua il login dalla barra laterale.")
        st.stop()

    cfg = st.session_state["auth_config"]

    st.subheader("🔒 Modalità Accesso Ragazzi")
    read_only_new = st.toggle(
        "Imposta modalità Sola Lettura per i ragazzi (blocca modifiche a formazioni, voti, video, rosa e grafica)",
        value=bool(cfg.get("read_only_boys", True)),
        key="tgl_read_only_boys"
    )

    st.divider()
    sezioni_ragazzi_new = st.multiselect(
        "Sezioni visibili ai ragazzi in modalità Sola Lettura",
        options=TUTTE_LE_SCHEDE_APP,
        default=[s for s in cfg.get("sezioni_ragazzi", []) if s in TUTTE_LE_SCHEDE_APP],
        key="ms_sezioni_ragazzi"
    )

    st.divider()
    schede_attive_new, applica_nascoste_admin_new = render_controllo_schede_ui(key_prefix="panel_admin")

    st.divider()
    st.subheader("📁 Categorie Scheda 'Altri Video'")
    cats_attuali = st.session_state.get("categorie_video") or ["Allenamenti", "Clip Tattiche", "Motivazione"]
    st.caption("Categorie attualmente disponibili: " + ", ".join(f"**{c}**" for c in cats_attuali))
    c_add_cat, c_del_cat = st.columns(2)
    with c_add_cat:
        nuova_cat_input = st.text_input("Nuova categoria video", placeholder="Es. Palle inattive", key="txt_nuova_cat_video")
        if st.button("➕ Aggiungi Categoria", use_container_width=True, key="btn_add_cat_video"):
            nc = (nuova_cat_input or "").strip()
            if not nc:
                st.warning("Inserisci un nome categoria.")
            elif nc in cats_attuali:
                st.info("Categoria già presente.")
            else:
                cats_attuali.append(nc)
                st.session_state["categorie_video"] = cats_attuali
                salva_dati_su_disco()
                st.success(f"Categoria '{nc}' aggiunta!")
                st.rerun()
    with c_del_cat:
        cat_da_rim = st.selectbox("Rimuovi categoria", options=[""] + cats_attuali, key="sel_del_cat_video")
        if st.button("🗑️ Rimuovi Categoria", use_container_width=True, key="btn_del_cat_video"):
            if not cat_da_rim:
                st.warning("Seleziona una categoria da rimuovere.")
            elif len(cats_attuali) <= 1:
                st.warning("Deve restare almeno una categoria.")
            else:
                cats_agg = [c for c in cats_attuali if c != cat_da_rim]
                st.session_state["categorie_video"] = cats_agg
                for v_item in (st.session_state.get("altri_video") or []):
                    if v_item.get("categoria") == cat_da_rim:
                        v_item["categoria"] = cats_agg[0]
                salva_dati_su_disco()
                st.success(f"Categoria '{cat_da_rim}' rimossa.")
                st.rerun()

    st.divider()
    st.subheader("🔑 Cambio PIN Admin")
    col_p1, col_p2 = st.columns(2)
    with col_p1:
        nuovo_pin = st.text_input("Nuovo PIN", type="password", key="txt_nuovo_pin")
    with col_p2:
        conferma_pin = st.text_input("Conferma Nuovo PIN", type="password", key="txt_conferma_pin")

    if st.button("💾 Salva Impostazioni Sicurezza & Schede", use_container_width=True, key="btn_save_auth_cfg"):
        cfg["read_only_boys"] = bool(read_only_new)
        cfg["sezioni_ragazzi"] = sezioni_ragazzi_new
        cfg["schede_attive"] = schede_attive_new
        cfg["applica_nascoste_ad_admin"] = bool(applica_nascoste_admin_new)
        if nuovo_pin or conferma_pin:
            if len(nuovo_pin) < 4:
                st.error("Il PIN deve contenere almeno 4 caratteri.")
                st.stop()
            if nuovo_pin != conferma_pin:
                st.error("I due PIN inseriti non coincidono.")
                st.stop()
            cfg["admin_pin_hash"] = _hash_pin(nuovo_pin)
            st.success("PIN Admin aggiornato!")
        salva_dati_su_disco()
        st.success("Impostazioni salvate su disco!")
        st.rerun()

    st.divider()
    st.subheader("👥 Statistiche Accessi Utenti (Schermata Home)")
    stats_acc = st.session_state.get("statistiche_accessi", {})
    if stats_acc:
        righe_stats = [
            {
                "Utente": u_nome,
                "Accessi Totali": int(u_dati.get("count", 0)),
                "Ultimo Accesso": u_dati.get("ultimo_accesso", "Mai"),
            }
            for u_nome, u_dati in stats_acc.items()
        ]
        righe_stats.sort(key=lambda r: (-r["Accessi Totali"], r["Utente"].lower()))
        st.table(pd.DataFrame(righe_stats))
    else:
        st.info("Nessun accesso registrato finora dalla schermata Home.")

    st.divider()
    st.subheader("💾 Backup / Ripristino Completo Database (JSON) & Sync GitHub")
    st.caption(
        "Repository di destinazione: [mirkocare81/soccer_scout (main)](https://github.com/mirkocare81/soccer_scout/tree/main) · "
        "File target: `scoutai_database.json`."
    )

    gh_admin_cfg = _get_github_sync_cfg()
    target_gh_cfg = {
        "token": gh_admin_cfg["token"] if gh_admin_cfg else "",
        "owner": "mirkocare81",
        "repo": "soccer_scout",
        "path": "scoutai_database.json",
        "branch": "main",
    }

    if target_gh_cfg["token"]:
        st.success("🔗 Token GitHub rilevato in `st.secrets['github_sync']`: sincronizzazione diretta abilitata su `mirkocare81/soccer_scout/scoutai_database.json` (`main`).")
    else:
        st.warning("⚠️ Token GitHub non trovato in `st.secrets['github_sync']`: configura il token in Secrets per scrivere direttamente su GitHub.")

    if st.button("🚀 Sincronizza scoutai_database.json su GitHub (main)", use_container_width=True, key="btn_sync_scoutai_db_github"):
        payload_db = costruisci_payload_database()
        try:
            with open("scoutai_database.json", "w", encoding="utf-8") as f_loc:
                json.dump(payload_db, f_loc, ensure_ascii=False, indent=4)
        except Exception as e_loc:
            st.warning(f"Salvataggio locale `scoutai_database.json` non riuscito: {e_loc}")

        if not target_gh_cfg["token"]:
            st.error("Impossibile sincronizzare su GitHub: manca il token in `st.secrets['github_sync']`.")
        else:
            try:
                _scrivi_json_github(
                    target_gh_cfg,
                    payload_db,
                    commit_message=f"Sync scoutai_database.json ({datetime.now().strftime('%Y-%m-%d %H:%M')})"
                )
                st.success(
                    "✅ File `scoutai_database.json` sincronizzato su "
                    "[mirkocare81/soccer_scout/tree/main](https://github.com/mirkocare81/soccer_scout/tree/main)!"
                )
            except Exception as e_gh:
                st.error(f"Errore durante la sincronizzazione su GitHub: {e_gh}")

    st.markdown("<div style='height: 8px;'></div>", unsafe_allow_html=True)

    col_b_exp, col_b_imp = st.columns([1, 1.4])
    with col_b_exp:
        backup_json_str = json.dumps(costruisci_payload_database(), ensure_ascii=False, indent=2)
        st.download_button(
            "⬇️ Scarica Backup JSON Completo",
            data=backup_json_str.encode("utf-8"),
            file_name=f"scoutai_full_backup_{datetime.now().strftime('%Y%m%d_%H%M')}.json",
            mime="application/json",
            use_container_width=True,
            key="btn_download_full_backup_admin"
        )
    with col_b_imp:
        up_full_json = st.file_uploader(
            "Seleziona file JSON di backup",
            type=["json"],
            key="uploader_full_backup_admin",
            label_visibility="collapsed"
        )
        if up_full_json is not None and st.button("⬆️ Ripristina Database da JSON", use_container_width=True, key="btn_restore_full_backup_admin"):
            try:
                dati_json = json.loads(up_full_json.getvalue().decode("utf-8"))
                ok_r, msg_r = applica_payload_database(dati_json)
                if ok_r:
                    st.success(msg_r)
                    st.rerun()
                else:
                    st.error(msg_r)
            except Exception as e:
                st.error(f"File JSON non valido: {e}")
