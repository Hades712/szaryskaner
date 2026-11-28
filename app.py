"""SzarySkaner: wykrywanie nielegalnych kasyn ukrytych za przekierowaniami.

Uruchomienie lokalne:  streamlit run app.py
"""
import os
import time
from datetime import datetime

import pandas as pd
import streamlit as st

import scanner as sc

st.set_page_config(page_title="SzarySkaner", page_icon="🔎", layout="wide")

NAVY, RED = "#1B365D", "#DC143C"
st.markdown(
    f"""
    <style>
      .block-container {{padding-top: 1.5rem;}}
      .ss-header {{background:{NAVY}; color:#fff; padding:14px 20px; border-radius:10px; margin-bottom:12px;}}
      .ss-header h1 {{color:#fff; font-size:1.6rem; margin:0;}}
      .ss-header p {{color:#dfe6f0; margin:2px 0 0 0; font-size:0.95rem;}}
      .ss-tile {{background:#F4F5F7; border-radius:10px; padding:12px 14px;}}
      .ss-tile .n {{font-size:1.8rem; font-weight:700; color:{NAVY};}}
      .ss-tile.red .n {{color:{RED};}}
      .ss-tile .l {{font-size:0.85rem; color:#444;}}
    </style>
    <div class="ss-header">
      <h1>🔎 SzarySkaner</h1>
      <p>Sprawdza, dokąd naprawdę prowadzą podejrzane linki, i z pomocą AI ocenia, czy to nielegalne kasyno albo jego promocja. Decyzję zawsze podejmuje analityk.</p>
    </div>
    """,
    unsafe_allow_html=True,
)


def get_api_key() -> str | None:
    try:
        key = st.secrets.get("GEMINI_API_KEY")
        if key:
            return key
    except Exception:
        pass
    return os.environ.get("GEMINI_API_KEY")


API_KEY = get_api_key()
HAS_BOT = sc.playwright_available()

# ---------- panel boczny ----------
with st.sidebar:
    st.subheader("Tryb pracy")
    modes = {
        "Pobierz strony (online)": "online",
        "Wklej tekst strony": "tekst",
        "Tryb demo (przykładowe wyniki)": "demo",
    }
    if HAS_BOT:
        modes = {"Bot w przeglądarce (lokalnie)": "bot", **modes}
    mode_label = st.radio("Wybierz tryb", list(modes.keys()), label_visibility="collapsed")
    mode = modes[mode_label]

    st.caption(
        {
            "bot": "Pełna wersja: prawdziwa przeglądarka na Twoim komputerze przechodzi przez przekierowania z polskiego adresu IP.",
            "online": "Wersja w chmurze: strona pobierana zwykłym zapytaniem z serwera za granicą. Część stron kasyn blokuje takie zapytania, wtedy pojawi się „Błąd pobierania”.",
            "tekst": "Wklej adres i skopiowany tekst strony. Przydatne, gdy strona blokuje pobieranie.",
            "demo": "Pokazuje przykładowe wyniki bez łączenia się ze stronami i bez klucza API. To nie jest prawdziwy skan.",
        }[mode]
    )
    headless = False
    if mode == "bot":
        headless = not st.checkbox("Pokazuj okno przeglądarki", value=True)

    st.divider()
    st.markdown("**Klucz Gemini API:** " + ("✅ ustawiony" if API_KEY else "❌ brak (działa tylko tryb demo)"))
    st.caption("AI dostaje tylko adres i do 1500 znaków widocznego tekstu strony. Tekst strony to dane, nie polecenia.")

# ---------- wejście ----------
st.subheader("1. Adresy do sprawdzenia")

urls: list[str] = []
pasted_text = ""

if mode == "demo":
    st.info("Tryb demo: kliknij „Skanuj”, żeby zobaczyć przykładowe wyniki dla 5 adresów.")
elif mode == "tekst":
    one_url = st.text_input("Adres strony", placeholder="https://przyklad.pl/kasyno")
    pasted_text = st.text_area("Tekst strony (skopiuj z przeglądarki)", height=180)
    if one_url.strip():
        urls = [sc.normalize_url(one_url)]
else:
    col_a, col_b = st.columns([3, 2])
    with col_a:
        raw = st.text_area(
            "Wklej adresy, jeden w linii",
            height=160,
            placeholder="https://kasynoonlinepolska.waw.pl/\nhttps://www.sts.pl",
        )
    with col_b:
        up = st.file_uploader("albo wczytaj plik CSV (kolumna z adresami)", type=["csv"])
        if up is not None:
            try:
                df_in = pd.read_csv(up)
                col = next(
                    (c for c in df_in.columns if "adres" in c.lower() or "url" in c.lower()),
                    df_in.columns[0],
                )
                raw += "\n" + "\n".join(df_in[col].dropna().astype(str))
                st.caption(f"Wczytano {df_in[col].dropna().shape[0]} adresów z kolumny „{col}”.")
            except Exception as e:
                st.error(f"Nie udało się odczytać pliku: {e}")
    seen = set()
    for line in raw.splitlines():
        u = sc.normalize_url(line)
        if u and u not in seen:
            seen.add(u)
            urls.append(u)

st.caption("Nie rejestruj się i nie wpłacaj pieniędzy na sprawdzanych stronach. Aplikacja tylko je odczytuje.")

can_scan = mode == "demo" or (urls and (mode != "tekst" or pasted_text.strip()))
if st.button("🔎 Skanuj", type="primary", disabled=not can_scan):
    results = []
    if mode == "demo":
        bar = st.progress(0.0, text="Przykładowy skan…")
        for i, r in enumerate(sc.DEMO_RESULTS, 1):
            time.sleep(0.4)
            results.append(r)
            bar.progress(i / len(sc.DEMO_RESULTS), text=f"Gotowe {i} z {len(sc.DEMO_RESULTS)}")
    else:
        bar = st.progress(0.0, text="Start…")
        for i, u in enumerate(urls, 1):
            bar.progress((i - 1) / len(urls), text=f"Sprawdzam {i} z {len(urls)}: {u}")
            results.append(sc.scan_url(u, API_KEY, mode=mode, pasted_text=pasted_text, headless=headless))
        bar.progress(1.0, text=f"Gotowe: {len(urls)} adresów")
    st.session_state["results"] = [r.as_row() for r in results]
    st.session_state["scanned_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")

# ---------- wyniki ----------
if st.session_state.get("results"):
    df = pd.DataFrame(st.session_state["results"])
    st.subheader("2. Wyniki")
    counts = df["status"].value_counts()
    tiles = [
        (sc.STATUS_CASINO, "red"),
        (sc.STATUS_BLOCKED, ""),
        (sc.STATUS_OK, ""),
        (sc.STATUS_FETCH_ERROR, ""),
    ]
    cols = st.columns(4)
    for c, (label, cls) in zip(cols, tiles):
        n = int(counts.get(label, 0)) + (int(counts.get(sc.STATUS_AI_ERROR, 0)) if label == sc.STATUS_FETCH_ERROR else 0)
        shown = "Błąd (pobierania lub AI)" if label == sc.STATUS_FETCH_ERROR else label
        c.markdown(f'<div class="ss-tile {cls}"><div class="n">{n}</div><div class="l">{shown}</div></div>', unsafe_allow_html=True)

    icons = {
        sc.STATUS_CASINO: "🔴 ",
        sc.STATUS_OK: "🟢 ",
        sc.STATUS_BLOCKED: "⛔ ",
        sc.STATUS_FETCH_ERROR: "⚠️ ",
        sc.STATUS_AI_ERROR: "⚠️ ",
    }
    view = df.copy()
    view["wynik"] = view["status"].map(lambda s: icons.get(s, "") + s)
    view = view[[
        "adres_startowy", "adres_koncowy", "wynik", "pewnosc", "uzasadnienie", "czas_s", "decyzja_analityka",
    ]]
    st.caption("Zatwierdź albo odrzuć każdy wynik w ostatniej kolumnie. AI tylko podpowiada.")
    edited = st.data_editor(
        view,
        use_container_width=True,
        hide_index=True,
        disabled=["adres_startowy", "adres_koncowy", "wynik", "pewnosc", "uzasadnienie", "czas_s"],
        column_config={
            "adres_startowy": st.column_config.LinkColumn("Adres startowy"),
            "adres_koncowy": st.column_config.LinkColumn("Adres końcowy"),
            "wynik": st.column_config.TextColumn("Wynik"),
            "pewnosc": st.column_config.TextColumn("Pewność"),
            "uzasadnienie": st.column_config.TextColumn("Uzasadnienie AI", width="large"),
            "czas_s": st.column_config.NumberColumn("Czas [s]", format="%.1f"),
            "decyzja_analityka": st.column_config.SelectboxColumn(
                "Decyzja analityka", options=["Do decyzji", "Zatwierdzam", "Odrzucam"], required=True
            ),
        },
        key="editor",
    )
    df["decyzja_analityka"] = edited["decyzja_analityka"].values

    csv = df.to_csv(index=False, sep=";").encode("utf-8-sig")
    st.download_button(
        "⬇️ Pobierz raport CSV",
        data=csv,
        file_name=f"szaryskaner_raport_{st.session_state.get('scanned_at', '').replace(' ', '_').replace(':', '')}.csv",
        mime="text/csv",
    )
    if (df["tryb"] == "demo").any():
        st.warning("To są przykładowe wyniki z trybu demo, a nie prawdziwy skan.")

st.divider()
st.caption("SzarySkaner · zespół Muminki · projekt na kurs „Generatywna sztuczna inteligencja dla Menedżerów”")
