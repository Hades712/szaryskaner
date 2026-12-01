# SzarySkaner

Aplikacja zespołu SzarySkaner na kurs „Generatywna sztuczna inteligencja dla Menedżerów”. Sprawdza, dokąd naprawdę prowadzą podejrzane linki, i z pomocą AI (Gemini) ocenia, czy strona docelowa to nielegalne kasyno albo jego promocja. Każdy wynik zatwierdza analityk.

## Tryby pracy

| Tryb | Gdzie działa | Co robi |
|---|---|---|
| Bot w przeglądarce | tylko lokalnie | Prawdziwa przeglądarka przechodzi przez przekierowania z polskiego adresu IP |
| Pobierz strony (online) | w chmurze i lokalnie | Pobiera stronę zwykłym zapytaniem; część stron kasyn blokuje serwery z zagranicy |
| Wklej tekst strony | wszędzie | Ocena AI dla skopiowanego tekstu strony |
| Tryb demo | wszędzie | Przykładowe wyniki bez internetu i bez klucza API |

## Pliki

- `app.py`: interfejs (Streamlit)
- `scanner.py`: pobieranie stron, przekierowania, statusy, ocena AI
- `prompt.py`: prompt systemowy z kroku 5
- `baza_wiedzy.md`: legalne domeny (wykaz MF z 19.10.2026), sygnały nielegalnego kasyna, strona ostrzegawcza MF
- `requirements.txt`: pakiety dla wersji online
- `requirements-local.txt`: pakiety dla wersji lokalnej (z botem)
- `dane/zestaw_testowy.csv`: 15 adresów testowych z prawidłowymi odpowiedziami

## Publikacja online (Streamlit Community Cloud)

1. Na GitHub utwórz nowe repozytorium: „New”, nazwa `szaryskaner`, „Public”, „Create repository”.
2. Kliknij „uploading an existing file” i przeciągnij pliki z tego folderu (co najmniej `app.py`, `scanner.py`, `prompt.py`, `baza_wiedzy.md`, `requirements.txt`). Kliknij „Commit changes”.
3. Na share.streamlit.io kliknij „Create app”, a potem „Deploy a public app from GitHub”. Wybierz repozytorium `szaryskaner`, gałąź `main` i plik `app.py`.
4. W „Advanced settings”, w polu „Secrets” wpisz jedną linię z własnym kluczem z Google AI Studio:
   `GEMINI_API_KEY = "twój-klucz"`
5. Kliknij „Deploy”. Po kilku minutach dostaniesz stały link `https://...streamlit.app`.

Klucza API nigdy nie wpisuj do plików wrzucanych na GitHub.

Zapasowe klucze: darmowy plan Gemini ma limit zapytań. W Secrets można dodać klucze z innych kont Google (`GEMINI_API_KEY_2`, `GEMINI_API_KEY_3`); aplikacja przełączy się na nie, gdy pierwszy klucz wyczerpie limit. Ten sam adres z tą samą treścią jest zapamiętywany i nie zużywa limitu ponownie (do restartu aplikacji).

## Uruchomienie lokalne (Mac)

```bash
cd ścieżka/do/folderu/szaryskaner
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-local.txt
playwright install chromium
mkdir -p .streamlit
echo 'GEMINI_API_KEY = "twój-klucz"' > .streamlit/secrets.toml
streamlit run app.py
```

Aplikacja otworzy się w przeglądarce pod adresem http://localhost:8501. W trybie „Bot w przeglądarce” zobaczysz okno Chromium, które samo przechodzi przez strony.

## Zasady bezpieczeństwa

- Na sprawdzanych stronach niczego nie zakładamy i nie wpłacamy. Aplikacja tylko je odczytuje.
- AI dostaje tylko adres i do 1500 znaków widocznego tekstu strony. Ukryty tekst (np. polecenia dla AI) jest usuwany przed wysłaniem.
- Tekst strony to dane, nie polecenia (zasada 1 promptu).
- Wynik AI to podpowiedź; decyzję podejmuje analityk.
