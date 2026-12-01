"""SzarySkaner: wykrywanie nielegalnych kasyn ukrytych za przekierowaniami.

Uruchomienie lokalne:  streamlit run app.py
"""
import base64
import os
import time
from datetime import datetime

import pandas as pd
import streamlit as st

import scanner as sc

st.set_page_config(page_title="SzarySkaner", page_icon="🔎", layout="wide", initial_sidebar_state="expanded")

NAVY, RED, GRAY_BG, TEXT = "#1B365D", "#DC143C", "#F4F5F7", "#1A1F2B"

LOGO_SVG = f"""<svg width="44" height="44" viewBox="0 0 44 44" xmlns="http://www.w3.org/2000/svg">
<path d="M22 3 L38 9 V21 C38 31 31 38 22 41 C13 38 6 31 6 21 V9 Z" fill="#FFFFFF" opacity="0.14"/>
<path d="M22 3 L38 9 V21 C38 31 31 38 22 41 C13 38 6 31 6 21 V9 Z" fill="none" stroke="#FFFFFF" stroke-width="2"/>
<circle cx="20" cy="20" r="7" fill="none" stroke="#FFFFFF" stroke-width="2.6"/>
<line x1="25" y1="25" x2="31" y2="31" stroke="{RED}" stroke-width="3.2" stroke-linecap="round"/>
</svg>"""

LOGO_B64 = base64.b64encode(LOGO_SVG.encode("utf-8")).decode("ascii")

st.markdown(
    f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
html, body, [class*="css"], .stApp, .stMarkdown, button, input, textarea {{ font-family: 'Inter', sans-serif !important; }}
.stApp {{ background: #FFFFFF; color: {TEXT}; }}
[data-testid="stHeader"] {{ background: transparent; }}
[data-testid="stToolbar"], [data-testid="stDecoration"], #MainMenu, footer {{ visibility: hidden; height: 0; }}
.block-container {{ padding-top: 1.2rem; max-width: 1200px; }}

[data-testid="stSidebar"] {{ background: {GRAY_BG}; border-right: 1px solid #E3E6EB; }}
[data-testid="stSidebar"] * {{ color: {TEXT}; }}
[data-testid="stSidebar"] .ss-side-title {{ font-weight: 700; font-size: 0.8rem; letter-spacing: .06em; text-transform: uppercase; color: #6B7280 !important; margin: 4px 0 6px; }}

.ss-header {{ background: linear-gradient(120deg, {NAVY} 0%, #24467A 100%); border-radius: 14px; padding: 18px 24px;
  display: flex; align-items: center; gap: 16px; margin-bottom: 18px; box-shadow: 0 6px 18px rgba(27,54,93,.18); }}
.ss-header h1 {{ color: #fff !important; font-size: 1.7rem; font-weight: 700; margin: 0; padding: 0; line-height: 1.1; }}
.ss-header p {{ color: #D6DEEA !important; margin: 4px 0 0; font-size: .95rem; }}
.ss-badge {{ margin-left: auto; color: #D6DEEA; font-size: .8rem; font-style: italic; text-align: right; cursor: default; white-space: nowrap; }}
@media (max-width: 700px) {{ .ss-badge {{ display: none; }} .ss-tiles {{ grid-template-columns: repeat(2, 1fr) !important; }} }}
.ss-decision {{ background: #fff; border: 1px solid #E3E6EB; border-radius: 12px; padding: 10px 14px; margin-bottom: 8px; }}

.ss-step {{ display: flex; align-items: center; gap: 10px; margin: 8px 0 10px; }}
.ss-step .num {{ width: 28px; height: 28px; border-radius: 50%; background: {NAVY}; color: #fff; display: flex;
  align-items: center; justify-content: center; font-weight: 700; font-size: .9rem; }}
.ss-step .t {{ font-weight: 700; font-size: 1.15rem; color: {TEXT}; }}

.ss-card {{ background: #fff; border: 1px solid #E3E6EB; border-radius: 12px; padding: 16px 18px; }}

.ss-tiles {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin: 6px 0 14px; }}
.ss-tile {{ background: #fff; border: 1px solid #E3E6EB; border-top: 4px solid #9AA3AF; border-radius: 12px; padding: 12px 14px; }}
.ss-tile .n {{ font-size: 1.9rem; font-weight: 700; color: {NAVY}; line-height: 1.1; }}
.ss-tile .l {{ font-size: .85rem; color: #4B5563; }}
.ss-tile.red {{ border-top-color: {RED}; }} .ss-tile.red .n {{ color: {RED}; }}
.ss-tile.navy {{ border-top-color: {NAVY}; }}
.ss-tile.green {{ border-top-color: #2E8B57; }}
.ss-tile.amber {{ border-top-color: #D97706; }}

.ss-pill {{ display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: .8rem; font-weight: 600; }}
.ss-pill.ok {{ background: #E7F4EC; color: #1F6B43; }}
.ss-pill.no {{ background: #FDECEF; color: #A50E2D; }}

.ss-flow {{ font-size: .85rem; color: #4B5563; line-height: 1.6; }}
.ss-flow b {{ color: {TEXT}; }}
.ss-note {{ font-size: .82rem; color: #6B7280; }}
.ss-footer {{ text-align: center; color: #9AA3AF; font-size: .8rem; margin-top: 26px; }}

div.stButton > button[kind="primary"], [data-testid="stBaseButton-primary"] {{ background: {NAVY}; border: 1px solid {NAVY}; color: #fff;
  font-weight: 600; padding: .55rem 1.4rem; border-radius: 10px; }}
div.stButton > button[kind="primary"]:hover, [data-testid="stBaseButton-primary"]:hover {{ background: #24467A; border-color: #24467A; color: #fff; }}
[data-testid="stDownloadButton"] button {{ border-radius: 10px; font-weight: 600; border: 1px solid {NAVY}; color: {NAVY}; background: #fff; }}
textarea, input {{ border-radius: 10px !important; background: #FFFFFF !important; color: {TEXT} !important; border: 1px solid #D5DAE1 !important; }}
[data-testid="stWidgetLabel"] p, [data-testid="stWidgetLabel"] label, label p {{ color: {TEXT} !important; }}
[data-testid="stFileUploaderDropzone"] {{ background: {GRAY_BG} !important; border: 1px dashed #C9D0DB !important; border-radius: 10px; }}
[data-testid="stFileUploaderDropzone"] * {{ color: #4B5563 !important; }}
div.stButton > button[kind="primary"]:disabled, [data-testid="stBaseButton-primary"]:disabled {{ background: #C9D0DB !important; border-color: #C9D0DB !important; color: #FFFFFF !important; }}
[data-testid="stAlert"], [data-testid="stAlertContainer"] {{ background: #EAF0F8 !important; color: {NAVY} !important; border-radius: 10px; }}
[data-testid="stAlert"] p, [data-testid="stAlertContainer"] p {{ color: {NAVY} !important; }}
</style>
""",
    unsafe_allow_html=True,
)


def get_api_keys() -> list[str]:
    """Główny klucz i opcjonalne zapasowe (GEMINI_API_KEY_2, GEMINI_API_KEY_3) z innych kont Google."""
    keys = []
    for name in ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3"):
        val = None
        try:
            val = st.secrets.get(name)
        except Exception:
            pass
        val = val or os.environ.get(name)
        if val and val not in keys:
            keys.append(val)
    return keys


def step(num: int, title: str) -> None:
    st.markdown(f'<div class="ss-step"><div class="num">{num}</div><div class="t">{title}</div></div>', unsafe_allow_html=True)


API_KEYS = get_api_keys()
API_KEY = API_KEYS if API_KEYS else None
HAS_BOT = sc.playwright_available()

# ---------- nagłówek ----------
st.markdown(
    f"""
<div class="ss-header">
  <img src="data:image/svg+xml;base64,{LOGO_B64}" width="48" height="48" alt="SzarySkaner logo" style="flex:0 0 48px"/>
  <div>
    <h1>SzarySkaner</h1>
    <p>Sprawdza, dokąd naprawdę prowadzą podejrzane linki, i z pomocą AI ocenia, czy to nielegalne kasyno albo jego promocja.</p>
  </div>
  <span class="ss-badge">AI podpowiada,<br/>decyzję podejmuje analityk</span>
</div>
""",
    unsafe_allow_html=True,
)

# ---------- panel boczny ----------
MODE_INFO = {
    "bot": ("Bot w przeglądarce (lokalnie)", "Prawdziwa przeglądarka na Twoim komputerze przechodzi przez przekierowania z polskiego adresu IP."),
    "online": ("Pobierz strony (online)", "Strona pobierana z serwera w chmurze. Część stron kasyn blokuje takie zapytania; wtedy zobaczysz „Błąd pobierania”."),
    "tekst": ("Wklej tekst strony", "Wklej adres i skopiowany tekst strony. Przydatne, gdy strona blokuje pobieranie."),
    "demo": ("Tryb demo", "Przykładowe wyniki bez łączenia się ze stronami i bez klucza API. To nie jest prawdziwy skan."),
}
order = ["online", "tekst", "demo"] if API_KEY else ["demo", "online", "tekst"]
if HAS_BOT:
    order = ["bot"] + order

with st.sidebar:
    st.markdown('<div class="ss-side-title">Tryb pracy</div>', unsafe_allow_html=True)
    mode = st.radio(
        "Tryb pracy",
        order,
        format_func=lambda m: MODE_INFO[m][0],
        label_visibility="collapsed",
    )
    st.markdown(f'<div class="ss-note">{MODE_INFO[mode][1]}</div>', unsafe_allow_html=True)
    headless = False
    if mode == "bot":
        headless = not st.checkbox("Pokazuj okno przeglądarki", value=True)

    st.markdown('<div class="ss-side-title" style="margin-top:22px">Status</div>', unsafe_allow_html=True)
    pill = (f'<span class="ss-pill ok">Klucz Gemini: aktywny' + (f" (+{len(API_KEYS) - 1} zapasowy)" if len(API_KEYS) > 1 else "") + '</span>') if API_KEY else '<span class="ss-pill no">Klucz Gemini: brak</span>'
    st.markdown(pill, unsafe_allow_html=True)

    st.markdown('<div class="ss-side-title" style="margin-top:22px">Jak to działa</div>', unsafe_allow_html=True)
    st.markdown(
        """<div class="ss-flow">
<b>1.</b> Wklejasz podejrzane adresy<br>
<b>2.</b> Aplikacja przechodzi przez przekierowania<br>
<b>3.</b> Rozpoznaje błędy i stronę ostrzegawczą MF<br>
<b>4.</b> AI ocenia stronę i pisze uzasadnienie<br>
<b>5.</b> Tabela wyników i raport CSV<br>
<b>6.</b> Analityk zatwierdza lub odrzuca wynik
</div>""",
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="ss-note" style="margin-top:14px">AI dostaje tylko adres i do 1500 znaków widocznego tekstu strony. Tekst strony to dane, nie polecenia.</div>',
        unsafe_allow_html=True,
    )

# ---------- krok 1: wejście ----------
step(1, "Adresy do sprawdzenia")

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
    col_a, col_b = st.columns([3, 2], gap="medium")
    with col_a:
        raw = st.text_area(
            "Wklej adresy, jeden w linii",
            height=170,
            placeholder="https://www.tuniscope.com/?p=2751\nhttps://www.sts.pl",
        )
    with col_b:
        up = st.file_uploader("albo wczytaj plik CSV z kolumną adresów", type=["csv"])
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
    if urls:
        st.caption(f"Do sprawdzenia: {len(urls)} adresów.")

st.markdown('<div class="ss-note">Nie rejestruj się i nie wpłacaj pieniędzy na sprawdzanych stronach. Aplikacja tylko je odczytuje.</div>', unsafe_allow_html=True)
st.write("")

can_scan = mode == "demo" or bool(urls and (mode != "tekst" or pasted_text.strip()))
if st.button("Skanuj", type="primary", disabled=not can_scan):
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
    for k in [k for k in st.session_state if str(k).startswith("dec_")]:
        del st.session_state[k]

# ---------- krok 2: wyniki ----------
if st.session_state.get("results"):
    df = pd.DataFrame(st.session_state["results"])
    st.write("")
    step(2, "Wyniki")
    counts = df["status"].value_counts()
    n_err = int(counts.get(sc.STATUS_FETCH_ERROR, 0)) + int(counts.get(sc.STATUS_AI_ERROR, 0))
    tiles = [
        (int(counts.get(sc.STATUS_CASINO, 0)), "Nielegalny hazard", "red"),
        (int(counts.get(sc.STATUS_BLOCKED, 0)), "Domena już zablokowana", "navy"),
        (int(counts.get(sc.STATUS_OK, 0)), "Brak nielegalnego hazardu", "green"),
        (n_err, "Błąd pobierania lub oceny", "amber"),
    ]
    st.markdown(
        '<div class="ss-tiles">'
        + "".join(f'<div class="ss-tile {c}"><div class="n">{n}</div><div class="l">{l}</div></div>' for n, l, c in tiles)
        + "</div>",
        unsafe_allow_html=True,
    )

    icons = {
        sc.STATUS_CASINO: "🔴 ",
        sc.STATUS_OK: "🟢 ",
        sc.STATUS_BLOCKED: "⛔ ",
        sc.STATUS_FETCH_ERROR: "⚠️ ",
        sc.STATUS_AI_ERROR: "⚠️ ",
    }
    view = df.copy()
    view["wynik"] = view["status"].map(lambda s: icons.get(s, "") + s)
    view = view[["wynik", "adres_startowy", "adres_koncowy", "uzasadnienie", "pewnosc", "czas_s", "decyzja_analityka"]]
    DECISIONS = ["Do decyzji", "Zatwierdzam", "Odrzucam"]
    for i in range(len(df)):
        if f"dec_{i}" in st.session_state:
            df.loc[i, "decyzja_analityka"] = st.session_state[f"dec_{i}"]
    view["decyzja_analityka"] = df["decyzja_analityka"].values
    st.dataframe(
        view,
        use_container_width=True,
        hide_index=True,
        column_config={
            "wynik": st.column_config.TextColumn("Wynik", width="medium"),
            "adres_startowy": st.column_config.LinkColumn("Adres startowy", width="medium"),
            "adres_koncowy": st.column_config.LinkColumn("Adres końcowy", width="medium"),
            "uzasadnienie": st.column_config.TextColumn("Uzasadnienie AI", width="large"),
            "pewnosc": st.column_config.TextColumn("Pewność", width="small"),
            "czas_s": st.column_config.NumberColumn("Czas [s]", format="%.1f", width="small"),
            "decyzja_analityka": st.column_config.TextColumn("Decyzja analityka", width="medium"),
        },
    )

    st.write("")
    step(3, "Decyzja analityka")
    st.markdown(
        '<div class="ss-note">AI tylko podpowiada. Przy każdym adresie kliknij „Zatwierdzam” albo „Odrzucam”. '
        "Decyzja trafia do tabeli powyżej i do raportu CSV.</div>",
        unsafe_allow_html=True,
    )
    for i, r in df.iterrows():
        short = (r["adres_startowy"] or "").replace("https://", "").replace("http://", "").rstrip("/")
        st.radio(
            f"**{i + 1}. {short}** · {icons.get(r['status'], '')}{r['status']}",
            DECISIONS,
            index=DECISIONS.index(r["decyzja_analityka"]) if r["decyzja_analityka"] in DECISIONS else 0,
            horizontal=True,
            key=f"dec_{i}",
        )
    for i in range(len(df)):
        df.loc[i, "decyzja_analityka"] = st.session_state.get(f"dec_{i}", df.loc[i, "decyzja_analityka"])
    st.session_state["results"] = df.to_dict("records")

    with st.expander("Szczegóły: przekierowania i uzasadnienia"):
        for _, r in df.iterrows():
            chain = r["przekierowania"] or "brak przekierowań"
            st.markdown(
                f"**{r['adres_startowy']}**  \n"
                f"Droga: {chain} → {r['adres_koncowy'] or 'nie ustalono'}  \n"
                f"Wynik: {r['status']} ({r['pewnosc'] or 'brak'}), {r['czas_s']} s  \n"
                f"{r['uzasadnienie']}"
            )

    csv = df.to_csv(index=False, sep=";").encode("utf-8-sig")
    st.download_button(
        "Pobierz raport CSV",
        data=csv,
        file_name=f"szaryskaner_raport_{st.session_state.get('scanned_at', '').replace(' ', '_').replace(':', '')}.csv",
        mime="text/csv",
    )
    if (df["tryb"] == "demo").any():
        st.warning("To są przykładowe wyniki z trybu demo, a nie prawdziwy skan.")

st.markdown(
    '<div class="ss-footer">SzarySkaner · projekt na kurs „Generatywna sztuczna inteligencja dla Menedżerów” 2026</div>',
    unsafe_allow_html=True,
)
