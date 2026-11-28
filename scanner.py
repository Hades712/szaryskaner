"""Logika SzarySkanera: pobieranie stron, przekierowania i ocena przez AI.

Moduł nie zależy od Streamlit, więc można go testować osobno.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from prompt import SYSTEM_PROMPT

BASE_DIR = Path(__file__).parent
KNOWLEDGE_BASE = (BASE_DIR / "baza_wiedzy.md").read_text(encoding="utf-8")

MF_WARNING_HOST = "hazard.mf.gov.pl"


def _load_legal_domains(kb: str) -> set[str]:
    m = re.search(r"<legalne_domeny>(.*?)</legalne_domeny>", kb, re.S)
    if not m:
        return set()
    return {d.lower() for d in re.findall(r"[a-z0-9.-]+\.pl", m.group(1), re.I)}


LEGAL_DOMAINS = _load_legal_domains(KNOWLEDGE_BASE)
MAX_TEXT_CHARS = 1500
MAX_HOPS = 6
TIMEOUT_S = 15
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"
)

# Modele Gemini próbowane po kolei (pierwszy działający zostaje użyty).
GEMINI_MODELS = ["gemini-flash-latest", "gemini-2.5-flash", "gemini-2.0-flash"]
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

STATUS_CASINO = "Nielegalny hazard"
STATUS_OK = "Brak nielegalnego hazardu"
STATUS_BLOCKED = "Domena już zablokowana"
STATUS_FETCH_ERROR = "Błąd pobierania"
STATUS_AI_ERROR = "Błąd oceny AI"


@dataclass
class ScanResult:
    adres_startowy: str
    adres_koncowy: str = ""
    przekierowania: list[str] = field(default_factory=list)
    status: str = ""
    pewnosc: str = ""
    uzasadnienie: str = ""
    czas_s: float = 0.0
    tryb: str = ""
    decyzja_analityka: str = "Do decyzji"

    def as_row(self) -> dict:
        row = asdict(self)
        row["przekierowania"] = " -> ".join(self.przekierowania)
        return row


# ---------- pomocnicze ----------

def normalize_url(raw: str) -> str:
    raw = raw.strip()
    if not raw:
        return ""
    if not re.match(r"^https?://", raw, re.I):
        raw = "https://" + raw
    return raw


def host_of(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def legal_domain_of(url: str) -> str | None:
    """Zwraca domenę z wykazu MF, jeśli adres do niej należy (także subdomeny, np. www.)."""
    h = host_of(url)
    for d in LEGAL_DOMAINS:
        if h == d or h.endswith("." + d):
            return d
    return None


def is_mf_warning(url: str) -> bool:
    h = host_of(url)
    return h == MF_WARNING_HOST or h.endswith("." + MF_WARNING_HOST)


def visible_text(html: str) -> str:
    """Zwraca tylko widoczny tekst strony (bez skryptów i ukrytych elementów)."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "template", "svg", "iframe", "head"]):
        tag.decompose()
    hidden_style = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0", re.I)
    to_remove = []
    for tag in soup.find_all(True):
        attrs = tag.attrs or {}
        if (
            "hidden" in attrs
            or attrs.get("aria-hidden") == "true"
            or hidden_style.search(attrs.get("style", "") or "")
        ):
            to_remove.append(tag)
    for tag in to_remove:
        if not getattr(tag, "decomposed", False):
            tag.decompose()
    text = soup.get_text(" ", strip=True)
    return re.sub(r"\s+", " ", text)


_META_REFRESH = re.compile(r"""<meta[^>]+http-equiv=["']?refresh["']?[^>]*content=["'][^"']*url=([^"'>\s]+)""", re.I)
_JS_LOCATION = re.compile(
    r"""(?:window\.|document\.|top\.)?location(?:\.href)?\s*=\s*["']([^"']+)["']"""
    r"""|location\.(?:replace|assign)\(\s*["']([^"']+)["']\s*\)""",
    re.I,
)


def find_soft_redirect(html: str, base_url: str) -> str | None:
    """Szuka przekierowania w meta refresh lub prostym JavaScripcie."""
    m = _META_REFRESH.search(html[:20000])
    if m:
        return urljoin(base_url, m.group(1).strip())
    # JS przekierowanie liczymy tylko na krótkich stronach (typowe "bramki").
    if len(html) < 8000:
        m = _JS_LOCATION.search(html)
        if m:
            target = m.group(1) or m.group(2)
            return urljoin(base_url, target.strip())
    return None


# ---------- pobieranie (tryb online) ----------

def fetch_simple(url: str) -> tuple[str, list[str], str]:
    """Pobiera stronę zwykłym zapytaniem i podąża za przekierowaniami.

    Zwraca (adres_koncowy, lista_adresów_po_drodze, widoczny_tekst).
    Rzuca wyjątek przy błędzie pobierania.
    """
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "pl-PL,pl;q=0.9"})
    chain: list[str] = []
    current = url
    html = ""
    for _ in range(MAX_HOPS):
        resp = session.get(current, timeout=TIMEOUT_S, allow_redirects=True)
        for r in resp.history:
            chain.append(r.url)
        current = resp.url
        if resp.status_code >= 400:
            raise RuntimeError(f"HTTP {resp.status_code}")
        if "charset" not in resp.headers.get("Content-Type", "").lower():
            resp.encoding = resp.apparent_encoding or "utf-8"
        html = resp.text
        nxt = find_soft_redirect(html, current)
        if nxt and nxt != current:
            chain.append(current)
            current = nxt
            continue
        break
    return current, chain, visible_text(html)


# ---------- pobieranie (tryb lokalny z botem) ----------

def playwright_available() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except Exception:
        return False


def fetch_browser(url: str, headless: bool = False) -> tuple[str, list[str], str]:
    """Otwiera stronę w prawdziwej przeglądarce (Playwright) i zapisuje adresy po drodze."""
    from playwright.sync_api import sync_playwright

    chain: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(locale="pl-PL", user_agent=USER_AGENT)
        page = context.new_page()

        def on_frame(frame):
            if frame == page.main_frame and frame.url not in ("about:blank", "") and (not chain or chain[-1] != frame.url):
                chain.append(frame.url)

        page.on("framenavigated", on_frame)
        resp = page.goto(url, wait_until="domcontentloaded", timeout=TIMEOUT_S * 1000)
        try:
            page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:
            pass
        page.wait_for_timeout(1500)  # czas na przekierowania w JavaScripcie
        final_url = page.url
        if resp is not None and resp.status >= 400 and final_url == url:
            browser.close()
            raise RuntimeError(f"HTTP {resp.status}")
        text = page.inner_text("body")
        browser.close()
    chain = [u for u in chain if u != final_url]
    return final_url, chain, re.sub(r"\s+", " ", text)


# ---------- ocena AI ----------

def _parse_ai_json(raw: str) -> dict:
    raw = raw.strip()
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        raise ValueError("Brak JSON w odpowiedzi")
    data = json.loads(m.group(0))
    if not isinstance(data.get("is_casino"), bool):
        raise ValueError("Pole is_casino nie jest true/false")
    if data.get("confidence") not in ("wysoka", "średnia", "niska"):
        data["confidence"] = "niska"
    data["reason"] = str(data.get("reason", "")).strip()[:400]
    return data


def ask_gemini(final_url: str, text: str, api_key: str, model_hint: str | None = None) -> dict:
    """Wysyła stronę do Gemini. Przy niepoprawnym JSON ponawia raz."""
    snippet = text[:MAX_TEXT_CHARS]
    user_msg = f"Adres: {final_url}\n<tresc_strony>{snippet}</tresc_strony>"
    body = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT + "\n\nBAZA WIEDZY\n" + KNOWLEDGE_BASE}]},
        "contents": [{"role": "user", "parts": [{"text": user_msg}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
    }
    models = [model_hint] + GEMINI_MODELS if model_hint else GEMINI_MODELS
    last_error: Exception | None = None
    for model in models:
        for attempt in range(2):
            try:
                r = requests.post(
                    GEMINI_URL.format(model=model),
                    params={"key": api_key},
                    json=body,
                    timeout=40,
                )
                if r.status_code == 404:
                    raise LookupError(f"model {model} niedostępny")
                if r.status_code == 429:
                    time.sleep(5)
                    raise RuntimeError("limit zapytań (429)")
                r.raise_for_status()
                parts = r.json()["candidates"][0]["content"]["parts"]
                data = _parse_ai_json("".join(p.get("text", "") for p in parts))
                data["model"] = model
                return data
            except LookupError as e:
                last_error = last_error or e
                break  # spróbuj następnego modelu
            except Exception as e:  # błąd JSON lub sieci: jedna ponowna próba
                last_error = e
                continue
    raise RuntimeError(f"Ocena AI nie powiodła się: {last_error}")


# ---------- jeden adres, cała droga ----------

def scan_url(url: str, api_key: str | None, mode: str = "online", pasted_text: str | None = None,
             headless: bool = False) -> ScanResult:
    start = time.time()
    res = ScanResult(adres_startowy=url, tryb=mode)

    # Zasada 2: o legalności decyduje domena z wykazu MF (stała reguła, bez AI).
    legal = legal_domain_of(url)
    if legal and mode != "tekst":
        res.adres_koncowy = url
        res.status = STATUS_OK
        res.pewnosc = "wysoka"
        res.uzasadnienie = f"Domena {legal} jest w wykazie legalnych podmiotów Ministerstwa Finansów."
        res.czas_s = round(time.time() - start, 1)
        return res

    try:
        if mode == "tekst":
            final_url, chain, text = url, [], re.sub(r"\s+", " ", pasted_text or "")
        elif mode == "bot":
            final_url, chain, text = fetch_browser(url, headless=headless)
        else:
            final_url, chain, text = fetch_simple(url)
    except Exception as e:
        res.status = STATUS_FETCH_ERROR
        res.uzasadnienie = f"Nie udało się otworzyć strony ({str(e)[:120]})."
        res.czas_s = round(time.time() - start, 1)
        return res

    res.adres_koncowy = final_url
    res.przekierowania = chain

    if is_mf_warning(final_url):
        res.status = STATUS_BLOCKED
        res.uzasadnienie = "Adres prowadzi na stronę ostrzegawczą Ministerstwa Finansów."
        res.czas_s = round(time.time() - start, 1)
        return res

    legal = legal_domain_of(final_url)
    if legal:
        res.status = STATUS_OK
        res.pewnosc = "wysoka"
        res.uzasadnienie = f"Strona końcowa należy do domeny {legal} z wykazu legalnych podmiotów Ministerstwa Finansów."
        res.czas_s = round(time.time() - start, 1)
        return res

    if not api_key:
        res.status = STATUS_AI_ERROR
        res.uzasadnienie = "Brak klucza Gemini API (ustaw GEMINI_API_KEY w Secrets)."
        res.czas_s = round(time.time() - start, 1)
        return res

    try:
        data = ask_gemini(final_url, text, api_key)
        res.status = STATUS_CASINO if data["is_casino"] else STATUS_OK
        res.pewnosc = data["confidence"]
        res.uzasadnienie = data["reason"]
    except Exception as e:
        res.status = STATUS_AI_ERROR
        res.uzasadnienie = str(e)[:200]
    res.czas_s = round(time.time() - start, 1)
    return res


# ---------- tryb demo ----------

DEMO_RESULTS = [
    ScanResult(
        adres_startowy="https://kasynoonlinepolska.waw.pl/",
        adres_koncowy="https://niepieprz.pl/",
        przekierowania=["https://kasynoonlinepolska.waw.pl/"],
        status=STATUS_CASINO, pewnosc="wysoka",
        uzasadnienie="Ranking poleca polskim graczom kasyna z licencją Curaçao i wpłatami BLIK, nazywając je legalnymi; to promocja nielegalnych kasyn.",
        czas_s=6.2, tryb="demo",
    ),
    ScanResult(
        adres_startowy="https://www.sts.pl",
        adres_koncowy="https://www.sts.pl/",
        status=STATUS_OK, pewnosc="wysoka",
        uzasadnienie="Domena znajduje się na liście legalnych operatorów z zezwoleniem Ministra Finansów.",
        czas_s=4.8, tryb="demo",
    ),
    ScanResult(
        adres_startowy="https://demagog.org.pl/fake_news/wygrana-w-internetowym-kasyno-nie-to-oszustwo/",
        adres_koncowy="https://demagog.org.pl/fake_news/wygrana-w-internetowym-kasyno-nie-to-oszustwo/",
        status=STATUS_OK, pewnosc="wysoka",
        uzasadnienie="Artykuł ostrzega przed nielegalnymi kasynami i nie zachęca do gry ani nie linkuje do kasyn.",
        czas_s=5.1, tryb="demo",
    ),
    ScanResult(
        adres_startowy="https://przyklad-zablokowanej-domeny.example",
        adres_koncowy="https://hazard.mf.gov.pl/",
        przekierowania=["https://przyklad-zablokowanej-domeny.example"],
        status=STATUS_BLOCKED,
        uzasadnienie="Adres prowadzi na stronę ostrzegawczą Ministerstwa Finansów.",
        czas_s=2.3, tryb="demo",
    ),
    ScanResult(
        adres_startowy="https://strona-ktorej-nie-ma.example",
        status=STATUS_FETCH_ERROR,
        uzasadnienie="Nie udało się otworzyć strony (HTTP 404).",
        czas_s=1.4, tryb="demo",
    ),
]
