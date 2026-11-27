# OpenWebUI → SearXNG Bridge

Kleiner Übersetzer-Container (Bridge): Er versteht die Anfrage der Open-WebUI-Suchmaschine **„external“**, formt sie in eine SearXNG-JSON-Suche um und gibt die Antwort wieder im Open-WebUI-Format zurück.

Die Bridge macht **keine Authentifizierung**. Die Zugriffskontrolle (virtueller API-Key) übernimmt Bifrost davor.

```
Open WebUI (external, API-Key = Bifrost VK)
      │  POST {"query": "...", "count": 5}
      ▼
   Bifrost  ──────────────▶  searxng-bridge  ──GET /search?q=…&format=json──▶  SearXNG
                              ◀── [{link,title,snippet}] ──  ◀────── {"results":[{url,title,content}]}
```

## Übersetzung

| Open WebUI (rein) | SearXNG | Open WebUI (raus) |
|---|---|---|
| `query` | `q` | – |
| `count` | – (Ergebnisse werden gekürzt) | Anzahl Einträge |
| – | `results[].url` | `link` |
| – | `results[].title` | `title` |
| – | `results[].content` | `snippet` |

Doppelte URLs werden entfernt, `count` wird auf `MAX_COUNT` begrenzt.

## Endpunkte

| Methode | Pfad | Beschreibung |
|---|---|---|
| POST | beliebig (z. B. `/search` oder `/`) | Open-WebUI-kompatible Suche |
| GET | `/health` | Healthcheck |

Der Such-Endpunkt nimmt POST auf jedem Pfad an. So passt er, egal mit welchem Pfad Bifrost die Anfrage weiterreicht.

## Start

```bash
cp .env.example .env
```

Fertiges Image aus der GitHub Container Registry nutzen:

```bash
docker compose pull && docker compose up -d
```

Oder lokal bauen:

```bash
docker compose up -d --build
```

### Image

GitHub Actions baut das Image automatisch für `linux/amd64` und `linux/arm64` und legt es unter `ghcr.io/lochmueller/openwebui-searxng-bridge` ab:

| Auslöser | Tags |
|---|---|
| Push auf `main` | `latest`, `sha-<commit>` |
| Tag `v1.2.3` | `1.2.3`, `1.2`, `sha-<commit>` |
| Pull Request | wird nur gebaut, nicht veröffentlicht |

Den Container ins gleiche Docker-Netzwerk wie Bifrost und SearXNG hängen (siehe `networks` in `docker-compose.yml`). Bifrost leitet die Suche dann an `http://searxng-bridge:8000/search` weiter.

## Konfiguration

| Variable | Default | Beschreibung |
|---|---|---|
| `SEARXNG_URL` | `http://searxng:8080` | Basis-URL der SearXNG-Instanz |
| `SEARXNG_CATEGORIES` | `general` | SearXNG-Kategorien |
| `SEARXNG_ENGINES` | – | Optional: feste Engines, z. B. `google,bing` |
| `SEARXNG_LANGUAGE` | `all` | z. B. `de`, `en` |
| `SEARXNG_SAFESEARCH` | `0` | `0`, `1`, `2` |
| `SEARXNG_TIME_RANGE` | – | `day`, `month`, `year` |
| `SEARXNG_AUTH_HEADER` | – | Optionaler `Authorization`-Header Richtung SearXNG |
| `DEFAULT_COUNT` / `MAX_COUNT` | `5` / `20` | Anzahl der Ergebnisse |
| `REQUEST_TIMEOUT` | `15` | Timeout Richtung SearXNG in Sekunden |

## SearXNG vorbereiten

SearXNG liefert JSON nur, wenn es in `settings.yml` erlaubt ist:

```yaml
search:
  formats:
    - html
    - json
```

Ohne das antwortet SearXNG mit `403`; die Bridge gibt dann `502` zurück und loggt den Hinweis.

## Manuell testen

```bash
curl -s http://localhost:8000/search -H "Content-Type: application/json" -d '{"query":"open webui","count":3}'
```
