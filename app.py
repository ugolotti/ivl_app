
import requests
import json
import pandas as pd
import streamlit as st
from datetime import date, datetime
from urllib.parse import urljoin

# ------------------------------------------------------------
# Configuration
# ------------------------------------------------------------
BASE_URL = "https://ivl.usacli.it/"
GIRONE_ID = 1088
TERRITORIO_ID = 2
REQUEST_TIMEOUT = 25
PAGE_SIZE = 100

st.set_page_config(
    page_title="IVL Volley Stats",
    page_icon="🏐",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
    .main .block-container {padding-top: 1.6rem; padding-bottom: 2rem;}
    div[data-testid="stMetric"] {
        background: rgba(128,128,128,.07);
        border: 1px solid rgba(128,128,128,.18);
        padding: 14px 16px;
        border-radius: 12px;
    }
    .match-card {
        border: 1px solid rgba(128,128,128,.25);
        border-radius: 12px;
        padding: 14px 16px;
        margin: 8px 0;
    }
    .muted {color: #888; font-size: .9rem;}
</style>
""", unsafe_allow_html=True)

st.title("🏐 IVL Volley Stats")
st.caption("Campionato USACLI · Girone 1088 · Dati letti dal portale IVL")

# ------------------------------------------------------------
# API
# ------------------------------------------------------------
def season_iso(d: date, end_of_day=False) -> str:
    """Format the selected date as an ISO timestamp in UTC."""
    suffix = "23:59:59.999Z" if end_of_day else "00:00:00.000Z"
    return f"{d.isoformat()}T{suffix}"

def api_get(path: str, params=None):
    url = urljoin(BASE_URL, path)
    headers = {
        "Accept": "application/json, text/plain, */*",
        "User-Agent": "Mozilla/5.0 (compatible; IVLVolleyStats/1.0)",
    }
    response = requests.get(url, params=params, headers=headers, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    try:
        return response.json()
    except ValueError as exc:
        raise RuntimeError(
            f"L'endpoint {response.url} non ha restituito JSON. "
            "Potrebbe essere necessario un proxy o un aggiornamento dell'API."
        ) from exc

@st.cache_data(ttl=300, show_spinner=False)
def load_standings(start_iso: str, end_iso: str):
    data = api_get(
        f"Classifica/{GIRONE_ID}",
        {"_a": "", "inizio_stagione": start_iso, "fine_stagione": end_iso},
    )
    if isinstance(data, dict):
        # Accommodate APIs that wrap arrays in a data property.
        data = data.get("data", data.get("items", []))
    if not isinstance(data, list):
        raise RuntimeError("Formato inatteso nella risposta Classifica.")
    return pd.DataFrame(data)

@st.cache_data(ttl=300, show_spinner=False)
def load_matches(start_iso: str, end_iso: str):
    params = {
        "girone_id": GIRONE_ID,
        "territorio_id": TERRITORIO_ID,
        "campionato_id": "null",
        "inizio_stagione": start_iso,
        "fine_stagione": end_iso,
        "societa_id": "null",
        "squadra_id": "null",
        "pubblicato": 1,
        "search": "",
        "sort": "",
        "order": "",
        "offset": 0,
    }
    # The portal endpoint uses an offset parameter. Fetch subsequent
    # batches only when the previous batch is full; stop on duplicates
    # in case the backend ignores offset.
    collected = []
    seen = set()
    offset = 0
    for _ in range(50):
        params["offset"] = offset
        batch = api_get("PartiteData", params)
        if isinstance(batch, dict):
            batch = batch.get("data", batch.get("items", []))
        if not isinstance(batch, list) or not batch:
            break
        new_rows = []
        for row in batch:
            row_id = row.get("id")
            key = row_id if row_id is not None else repr(row)
            if key not in seen:
                seen.add(key)
                new_rows.append(row)
        collected.extend(new_rows)
        if len(batch) < PAGE_SIZE or not new_rows:
            break
        offset += PAGE_SIZE
    return pd.DataFrame(collected)

# ------------------------------------------------------------
# Sidebar controls
# ------------------------------------------------------------
with st.sidebar:
    st.header("Impostazioni")
    season_start = st.date_input("Inizio stagione", value=date(2026, 9, 1))
    season_end = st.date_input("Fine stagione", value=date(2027, 8, 31))
    st.caption("Le richieste vengono memorizzate in cache per 5 minuti.")
    refresh = st.button("↻ Aggiorna dati", use_container_width=True)
    if refresh:
        st.cache_data.clear()
        st.rerun()
    st.divider()
    st.markdown("**Endpoint**")
    st.code(f"/Classifica/{GIRONE_ID}", language="text")
    st.code("/PartiteData", language="text")

if season_start > season_end:
    st.error("La data iniziale deve precedere quella finale.")
    st.stop()

start_iso = season_iso(season_start)
end_iso = season_iso(season_end, end_of_day=True)

try:
    with st.spinner("Caricamento classifica e calendario dal portale IVL…"):
        standings = load_standings(start_iso, end_iso)
        matches = load_matches(start_iso, end_iso)
except requests.RequestException as exc:
    st.error(f"Errore di connessione al portale IVL: {exc}")
    st.info("Verifica che il portale sia raggiungibile e che gli endpoint siano ancora pubblici.")
    st.stop()
except Exception as exc:
    st.error(f"Impossibile caricare i dati: {exc}")
    st.stop()

if matches.empty:
    st.warning("L'API non ha restituito partite per il periodo selezionato.")
    st.stop()

# ------------------------------------------------------------
# Normalization and derived statistics
# ------------------------------------------------------------
matches = matches.copy()
for col in ["data_orario", "DataGioco", "data_orario_rinvio"]:
    if col in matches.columns:
        matches[col] = pd.to_datetime(matches[col], errors="coerce")

if "data_orario" in matches.columns and "DataGioco" in matches.columns:
    matches["Data partita"] = matches["data_orario"].fillna(matches["DataGioco"])
elif "data_orario" in matches.columns:
    matches["Data partita"] = matches["data_orario"]
else:
    matches["Data partita"] = pd.to_datetime(matches.get("DataGioco"), errors="coerce")

matches["Casa"] = matches.get("squadra_casa_name", pd.Series(index=matches.index, dtype="object"))
matches["Ospite"] = matches.get("squadra_ospite_name", pd.Series(index=matches.index, dtype="object"))
matches["Set casa"] = pd.to_numeric(matches.get("ris_set_casa"), errors="coerce")
matches["Set ospite"] = pd.to_numeric(matches.get("ris_set_ospite"), errors="coerce")
matches["Risultato disponibile"] = matches["Set casa"].notna() & matches["Set ospite"].notna()
matches["Giornata"] = matches.get("giornata", pd.Series("—", index=matches.index)).fillna("—")
matches["Palestra"] = matches.get("Palestra", matches.get("palestra1_name", pd.Series("—", index=matches.index))).fillna("—")
matches["Indirizzo"] = matches.get("Palestra_indirizzo", matches.get("palestra1_indirizzo", pd.Series("", index=matches.index))).fillna("")

matches = matches.sort_values("Data partita", na_position="last")

# Define the team list before building the player rosters.
teams = sorted(set(matches["Casa"].dropna()) | set(matches["Ospite"].dropna()))

def set_points_text(row):
    """Return per-set points as Casa-Ospite, using only populated set scores."""
    parts = []
    for n in range(1, 6):
        home = row.get(f"ris_punti{n}set_casa")
        away = row.get(f"ris_punti{n}set_ospite")
        if pd.notna(home) and pd.notna(away):
            parts.append(f"{int(home)}-{int(away)}")
    return ", ".join(parts)

matches["Punteggio set"] = matches.apply(set_points_text, axis=1)

def parse_roster(value):
    """Decode the roster JSON string without exposing medical/absence fields."""
    if value is None or (isinstance(value, float) and pd.isna(value)) or value == "":
        return []
    try:
        roster = json.loads(value) if isinstance(value, str) else value
        return roster if isinstance(roster, list) else []
    except (TypeError, ValueError):
        return []

# Build each team roster as the union of players present in any available match sheet.
# The source's assenti_distinta_* field is a match-sheet roster, despite its name.
team_players = {team: {} for team in teams}
for _, match in matches.iterrows():
    for side, team_col in [("casa", "Casa"), ("ospite", "Ospite")]:
        team = match.get(team_col)
        field = f"assenti_distinta_{side}"
        for player in parse_roster(match.get(field)):
            first = str(player.get("name") or "").strip()
            last = str(player.get("cognome") or "").strip()
            full_name = " ".join(x for x in [first, last] if x)
            if not full_name or not team:
                continue
            player_id = player.get("user_id")
            key = str(player_id) if player_id not in (None, "") else full_name.casefold()
            team_players.setdefault(team, {})[key] = {
                "Giocatore": full_name,
                "Numero": str(player.get("numero_maglia") or "").strip(),
                "Ruolo": str(player.get("ruolo") or "").strip().title(),
            }

# Scores from the two endpoints may be temporarily inconsistent.
# The standings endpoint remains the authoritative source for ranking.
if not standings.empty:
    standings = standings.copy()
    standings = standings.rename(columns={
        "name": "Squadra",
        "Punteggio": "Punti",
        "PartiteGiocate": "PG",
        "PartiteVinte": "V",
        "SetVinti": "Set vinti",
        "SetPersi": "Set persi",
        "PuntiVinti": "Punti fatti",
        "PuntiPersi": "Punti subiti",
    })
    for c in ["Punti", "PG", "V", "Set vinti", "Set persi", "Punti fatti", "Punti subiti"]:
        if c in standings.columns:
            standings[c] = pd.to_numeric(standings[c], errors="coerce")
    if "PG" in standings.columns and "V" in standings.columns:
        standings["P"] = standings["PG"] - standings["V"]
    if "Set vinti" in standings.columns and "Set persi" in standings.columns:
        standings["Quoziente set"] = standings.apply(
            lambda r: round(r["Set vinti"] / r["Set persi"], 3)
            if pd.notna(r["Set persi"]) and r["Set persi"] != 0 else None, axis=1
        )
    if "Punti fatti" in standings.columns and "Punti subiti" in standings.columns:
        standings["Quoziente punti"] = standings.apply(
            lambda r: round(r["Punti fatti"] / r["Punti subiti"], 3)
            if pd.notna(r["Punti subiti"]) and r["Punti subiti"] != 0 else None, axis=1
        )
    if "Punti" in standings.columns:
        standings = standings.sort_values(["Punti"], ascending=False)

played = int(matches["Risultato disponibile"].sum())
total = len(matches)
teams = sorted(set(matches["Casa"].dropna()) | set(matches["Ospite"].dropna()))
rounds = matches["Giornata"].nunique()

tab1, tab2, tab3, tab4 = st.tabs(["🏆 Classifica", "📅 Calendario", "📊 Statistiche", "🏐 Squadre"])

with tab1:
    st.subheader("Classifica ufficiale")
    if standings.empty:
        st.info("L'endpoint Classifica non ha restituito righe.")
    else:
        preferred = ["Squadra", "Punti", "PG", "V", "P", "Set vinti", "Set persi",
                     "Quoziente set", "Punti fatti", "Punti subiti", "Quoziente punti"]
        visible = [c for c in preferred if c in standings.columns]
        st.dataframe(
            standings[visible],
            use_container_width=True,
            hide_index=True,
            column_config={
                "Punti": st.column_config.NumberColumn("Punti", format="%d"),
                "Quoziente set": st.column_config.NumberColumn("Q set", format="%.3f"),
                "Quoziente punti": st.column_config.NumberColumn("Q punti", format="%.3f"),
            },
        )
        st.download_button(
            "⬇ Scarica classifica CSV",
            standings.to_csv(index=False).encode("utf-8-sig"),
            file_name="classifica_ivl.csv",
            mime="text/csv",
        )
    st.caption("La classifica è quella restituita dall'endpoint Classifica; le colonne aggiuntive sono calcolate a partire dai suoi valori.")

with tab2:
    st.subheader("Calendario e risultati")
    c1, c2, c3 = st.columns([1, 1, 1])
    team_filter = c1.selectbox("Squadra", ["Tutte"] + teams)
    round_options = ["Tutte"] + sorted(matches["Giornata"].dropna().astype(str).unique().tolist())
    round_filter = c2.selectbox("Giornata", round_options)
    status_filter = c3.selectbox("Stato", ["Tutte", "Con risultato", "Senza risultato"])
    view = matches.copy()
    if team_filter != "Tutte":
        view = view[(view["Casa"] == team_filter) | (view["Ospite"] == team_filter)]
    if round_filter != "Tutte":
        view = view[view["Giornata"].astype(str) == round_filter]
    if status_filter == "Con risultato":
        view = view[view["Risultato disponibile"]]
    elif status_filter == "Senza risultato":
        view = view[~view["Risultato disponibile"]]

    for _, row in view.iterrows():
        when = row["Data partita"].strftime("%d/%m/%Y · %H:%M") if pd.notna(row["Data partita"]) else "Data da definire"
        if row["Risultato disponibile"]:
            score = f'{int(row["Set casa"])} – {int(row["Set ospite"])}'
            set_detail = row["Punteggio set"]
            status = "Risultato"
        else:
            score = "vs"
            set_detail = ""
            status = "Da disputare / risultato non pubblicato"
        venue = str(row["Palestra"])
        address = str(row["Indirizzo"]).strip()
        moved = row.get("data_orario_rinvio")
        moved_text = ""
        if pd.notna(moved):
            moved_text = f" · Rinvio: {moved.strftime('%d/%m/%Y %H:%M')}"
        st.markdown(
            f"""
            <div class="match-card">
              <div class="muted">{row['Giornata']} · {when}{moved_text}</div>
              <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
                <strong>{row['Casa']} &nbsp; {score} &nbsp; {row['Ospite']}</strong>
                <span class="muted">{status}</span>
              </div>
              <div class="muted">{'Set: ' + set_detail if set_detail else ''}</div>
              <div class="muted">📍 {venue}{' · ' + address if address else ''}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    if view.empty:
        st.info("Nessuna partita corrisponde ai filtri selezionati.")
    export_cols = [c for c in ["id", "Giornata", "Data partita", "Casa", "Set casa", "Set ospite", "Ospite", "Palestra", "Indirizzo"] if c in view.columns]
    st.download_button(
        "⬇ Scarica partite filtrate CSV",
        view[export_cols].to_csv(index=False).encode("utf-8-sig"),
        file_name="calendario_ivl.csv",
        mime="text/csv",
    )

with tab3:
    st.subheader("Statistiche del girone")
    if not standings.empty and "Squadra" in standings.columns:
        chart_cols = [c for c in ["Squadra", "Punti"] if c in standings.columns]
        if len(chart_cols) == 2:
            chart_data = standings[chart_cols].dropna().set_index("Squadra")
            st.markdown("**Punti in classifica**")
            st.bar_chart(chart_data)
    st.markdown("**Confronti diretti — righe = squadra ospite, colonne = squadra di casa**")
    # N x N matrix. Each cell reports the set result for the match where the
    # column team hosted the row team; point scores are listed set by set.
    matrix = pd.DataFrame("—", index=teams, columns=teams, dtype=object)
    for _, match in matches[matches["Risultato disponibile"]].iterrows():
        home, away = match["Casa"], match["Ospite"]
        if home not in matrix.columns or away not in matrix.index or home == away:
            continue
        sets_result = f'{int(match["Set casa"])}-{int(match["Set ospite"])}'
        points = match["Punteggio set"]
        cell = f"{sets_result}\n{points}" if points else sets_result
        existing = matrix.loc[away, home]
        matrix.loc[away, home] = cell if existing == "—" else f"{existing}\n---\n{cell}"
    matrix.index.name = "Ospite ↓ / Casa →"
    st.dataframe(matrix, use_container_width=True, height=min(720, 90 + 48 * len(teams)))
    st.caption("Ogni cella mostra prima il risultato in set e sotto i punti dei singoli set, nell'ordine casa-ospite. La diagonale è vuota.")

    # Match score-derived team stats are useful even when the standings endpoint is unavailable.
    played_matches = matches[matches["Risultato disponibile"]].copy()
    if not played_matches.empty:
        records = []
        for _, r in played_matches.iterrows():
            home, away = r["Casa"], r["Ospite"]
            hs, aws = int(r["Set casa"]), int(r["Set ospite"])
            for team, opponent, won, sets_for, sets_against in [
                (home, away, hs > aws, hs, aws),
                (away, home, aws > hs, aws, hs),
            ]:
                records.append({
                    "Squadra": team, "Avversaria": opponent,
                    "Vittoria": int(won), "Sconfitta": int(not won),
                    "Set vinti": sets_for, "Set persi": sets_against,
                })
        team_stats = pd.DataFrame(records).groupby("Squadra", as_index=False).agg(
            PG=("Vittoria", "count"), V=("Vittoria", "sum"),
            P=("Sconfitta", "sum"), **{"Set vinti": ("Set vinti", "sum"), "Set persi": ("Set persi", "sum")}
        )
        team_stats["% vittorie"] = (team_stats["V"] / team_stats["PG"] * 100).round(1)
        st.markdown("**Rendimento nelle partite con risultato pubblicato**")
        st.dataframe(team_stats.sort_values(["V", "Set vinti"], ascending=False),
                     use_container_width=True, hide_index=True)
    else:
        st.info("Non ci sono ancora risultati disponibili per calcolare le statistiche delle partite.")

with tab4:
    st.subheader("Scheda squadra")
    selected_team = st.selectbox("Seleziona una squadra", teams, key="team_profile")
    st.markdown("**Giocatori rilevati dalle distinte delle partite**")
    roster_rows = list(team_players.get(selected_team, {}).values())
    if roster_rows:
        roster_df = pd.DataFrame(roster_rows)
        roster_df = roster_df.sort_values(["Numero", "Giocatore"], na_position="last")
        st.dataframe(roster_df, use_container_width=True, hide_index=True)
        st.caption("Elenco aggregato dalle distinte disponibili: può essere incompleto se una squadra non ha ancora caricato le distinte in tutte le partite.")
    else:
        st.info("Nessuna distinta con elenco giocatori disponibile per questa squadra.")
    team_matches = matches[(matches["Casa"] == selected_team) | (matches["Ospite"] == selected_team)].copy()
    wins = losses = 0
    for _, r in team_matches[team_matches["Risultato disponibile"]].iterrows():
        is_home = r["Casa"] == selected_team
        own = r["Set casa"] if is_home else r["Set ospite"]
        opp = r["Set ospite"] if is_home else r["Set casa"]
        wins += int(own > opp)
        losses += int(own < opp)
    a, b, c = st.columns(3)
    a.metric("Partite a calendario", len(team_matches))
    b.metric("Vittorie (risultati disponibili)", wins)
    c.metric("Sconfitte (risultati disponibili)", losses)
    st.markdown("**Partite della squadra**")
    profile_view = team_matches[["Giornata", "Data partita", "Casa", "Set casa", "Set ospite", "Punteggio set", "Ospite", "Palestra"]].copy()
    profile_view["Data partita"] = profile_view["Data partita"].dt.strftime("%d/%m/%Y %H:%M")
    st.dataframe(profile_view, use_container_width=True, hide_index=True)

st.divider()
st.caption(
    "Fonte: API del portale IVL/USACLI. I giocatori sono aggregati dalle distinte presenti "
    "nelle partite e vengono mostrati solo nome, numero e ruolo; i dati personali non necessari "
    "non vengono esposti. I campi non valorizzati dal portale restano vuoti. Le partite senza punteggio sono indicate come prive di risultato pubblicato: "
    "non si presume automaticamente che siano future."
)
