"""Logika SzarySkanera: pobieranie stron, przekierowania i ocena przez AI.

Moduł nie zależy od Streamlit, więc można go testować osobno.
"""
from __future__ import annotations

import hashlib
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

# Modele Gemini: lista pobierana z API (dostępne dla danego klucza), z zapasową listą stałą.
GEMINI_FALLBACK_MODELS = ["gemini-flash-latest", "gemini-flash-lite-latest", "gemini-2.5-flash", "gemini-2.5-flash-lite"]
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
GEMINI_URL = GEMINI_BASE + "/models/{model}:generateContent"
_MODEL_CACHE: dict[str, list[str]] = {}
_RESULT_CACHE: dict[tuple, dict] = {}
_PREFERRED: dict[str, str] = {}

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


def _model_rank(name: str) -> tuple:
    n = name.lower()
    bad = any(x in n for x in ("image", "tts", "audio", "live", "embedding", "vision", "robotics", "computer", "veo", "imagen", "learnlm", "gemma"))
    return (
        bad,
        "flash" not in n,          # najpierw szybkie modele flash
        "lite" in n,               # potem lite
        "preview" in n or "exp" in n,
        "latest" not in n,
        n,
    )


def list_gemini_models(api_key: str) -> list[str]:
    """Pobiera modele dostępne dla klucza, które obsługują generateContent."""
    if api_key in _MODEL_CACHE:
        return _MODEL_CACHE[api_key]
    models: list[str] = []
    try:
        r = requests.get(f"{GEMINI_BASE}/models", params={"key": api_key, "pageSize": 200}, timeout=15)
        if r.ok:
            for m in r.json().get("models", []):
                if "generateContent" in m.get("supportedGenerationMethods", []):
                    models.append(m.get("name", "").replace("models/", ""))
    except Exception:
        pass
    models = [m for m in sorted(set(models), key=_model_rank) if not _model_rank(m)[0]]
    # Każdy model ma osobny darmowy limit, więc mieszamy zwykłe modele flash z wersjami lite:
    # gdy limit zwykłych się skończy, lite zwykle nadal odpowiada.
    full = [m for m in models if "flash" in m.lower() and "lite" not in m.lower()]
    lite = [m for m in models if "flash" in m.lower() and "lite" in m.lower()]
    rest = [m for m in models if "flash" not in m.lower()]
    ordered = []
    for m in full[:4] + lite[:4] + GEMINI_FALLBACK_MODELS + rest[:2]:
        if m not in ordered:
            ordered.append(m)
    _MODEL_CACHE[api_key] = ordered
    return ordered


def ask_gemini(final_url: str, text: str, api_key, model_hint: str | None = None) -> dict:
    """Wysyła stronę do Gemini.

    api_key może być jednym kluczem albo listą kluczy (zapasowe klucze z innych kont).
    Ten sam adres z tą samą treścią jest brany z pamięci i nie zużywa limitu.
    Kolejność modeli: ostatnio działający, potem dostępne dla klucza.
    Przy przeciążeniu (429/5xx) lub braku modelu od razu próbuje następnego,
    a gdy wszystkie modele są niedostępne: krótka przerwa, potem kolejny klucz.
    """
    keys = [k for k in ([api_key] if isinstance(api_key, str) else list(api_key or [])) if k]
    if not keys:
        raise RuntimeError("Brak klucza Gemini API")
    snippet = text[:MAX_TEXT_CHARS]
    cache_key = (final_url, hashlib.sha256(snippet.encode("utf-8")).hexdigest())
    if cache_key in _RESULT_CACHE:
        return dict(_RESULT_CACHE[cache_key], cached=True)

    user_msg = f"Adres: {final_url}\n<tresc_strony>{snippet}</tresc_strony>"
    body = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT + "\n\nBAZA WIEDZY\n" + KNOWLEDGE_BASE}]},
        "contents": [{"role": "user", "parts": [{"text": user_msg}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
    }
    errors: list[str] = []
    for key_no, key in enumerate(keys, 1):
        candidates = list_gemini_models(key)
        first = model_hint or _PREFERRED.get(key)
        if first:
            candidates = [first] + [m for m in candidates if m != first]
        for round_no in range(2):
            result = _try_models(candidates, body, key, errors)
            if result is not None:
                _RESULT_CACHE[cache_key] = result
                return result
            limited = any((": 429" in e) or (": 503" in e) for e in errors)
            if round_no == 0 and limited and key_no == len(keys):
                time.sleep(12)  # ostatni klucz: krótka przerwa i jeszcze jedna runda
                preferred = _PREFERRED.get(key)
                if preferred:
                    candidates = [preferred] + [m for m in candidates if m != preferred]
                continue
            break  # następny klucz
    tried = len({e.split(":")[0] for e in errors})
    raise RuntimeError(
        f"Ocena AI nie powiodła się, prawdopodobnie limit darmowego planu Gemini "
        f"(sprawdzono {tried} modeli, kluczy: {len(keys)}; ostatnie: " + "; ".join(errors[-4:]) + ")"
    )


MAX_MODELS_PER_KEY = 10


def _quota_hint(r) -> str:
    """Krótki opis, który limit Gemini się skończył (dzienny, minutowy, brak darmowego planu)."""
    try:
        text = r.text
    except Exception:
        return ""
    if "limit: 0" in text:
        return " brak darmowego limitu"
    if "PerDay" in text:
        return " limit dzienny"
    if "PerMinute" in text:
        return " limit minutowy"
    return ""


def _try_models(candidates: list[str], body: dict, api_key: str, errors: list[str]) -> dict | None:
    for model in candidates[:MAX_MODELS_PER_KEY]:
        for attempt in range(2):
            try:
                r = requests.post(GEMINI_URL.format(model=model), params={"key": api_key}, json=body, timeout=25)
            except requests.RequestException as e:
                errors.append(f"{model}: {type(e).__name__}")
                break
            if r.status_code in (400, 401, 403):
                msg = ""
                try:
                    msg = r.json().get("error", {}).get("message", "")[:120]
                except Exception:
                    pass
                if "API key" in msg or r.status_code in (401, 403):
                    raise RuntimeError(f"Klucz Gemini odrzucony ({r.status_code}): {msg}")
                errors.append(f"{model}: {r.status_code}")
                break
            if r.status_code == 404 or r.status_code == 429 or r.status_code >= 500:
                errors.append(f"{model}: {r.status_code}{_quota_hint(r) if r.status_code == 429 else ''}")
                time.sleep(0.5)
                break  # następny model
            try:
                parts = r.json()["candidates"][0]["content"]["parts"]
                data = _parse_ai_json("".join(p.get("text", "") for p in parts))
                data["model"] = model
                _PREFERRED[api_key] = model
                return data
            except Exception as e:
                errors.append(f"{model}: zła odpowiedź ({type(e).__name__})")
                continue  # jedna ponowna próba tego samego modelu
    return None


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
