# IVL Volley Stats — Streamlit

Dashboard Streamlit per il girone IVL/USACLI `1088` (territorio `2`).

## Avvio in locale

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
streamlit run app.py
```

Apri l'indirizzo locale mostrato da Streamlit (di solito http://localhost:8501).

## Dati interrogati

- `GET https://ivl.usacli.it/Classifica/1088`
  - Parametri: `inizio_stagione`, `fine_stagione`, `_a=`
- `GET https://ivl.usacli.it/PartiteData`
  - Parametri: `girone_id=1088`, `territorio_id=2`, date stagione, `pubblicato=1` e filtri vuoti.

I dati sono memorizzati in cache per 5 minuti. Usa **Aggiorna dati** nella sidebar per forzare un nuovo caricamento.

## Contenuto

- Classifica ufficiale e quozienti derivati
- Calendario filtrabile per squadra, giornata e presenza del risultato
- Statistiche ricavate dai risultati pubblicati
- Scheda per ciascuna squadra
- Esportazione CSV

## Note tecniche

- La paginazione di `PartiteData` viene tentata con `offset` a incrementi di 100; se il backend ignora l'offset, l'app interrompe la lettura quando rileva record duplicati.
- Un match senza punteggio viene etichettato **Da disputare / risultato non pubblicato**: il solo JSON non permette di distinguere con certezza una gara futura da un referto non ancora pubblicato.
- I dati di distinta/assenze individuali non vengono esposti dalla dashboard.
- Se il portale cambia i nomi o il formato dei campi, potrebbe essere necessario aggiornare il mapping in `app.py`.
