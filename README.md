# Watch Next

Pick a movie you liked. Watch Next suggests up to three more and shows exactly how each one earned its points. Mark a suggestion as watched and the remaining films move up.

**Python · FastAPI · SQLite · HTML, CSS and JavaScript**

The included 11-film catalog works without an API key. Add a TMDB read token to search the live catalog. Both modes use the same scoring function.

![Watch Next showing the Interstellar, Knives Out and Grand Budapest Hotel sample covers](docs/home.png)

[See the ranked results](docs/recommendations.png) · [Mobile view](docs/mobile.png) · [Scoring code](recommendation.py) · [Tests](tests/)

## Run locally

From the project folder, use Python 3.10 or 3.12. The commands below create a separate environment and run the app directly from it.

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn api:app
```

**macOS or Linux**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn api:app
```

Open [the app](http://127.0.0.1:8000/) or [the interactive API docs](http://127.0.0.1:8000/docs). The server creates `watch_next.sqlite3` on first launch. Stop it with Ctrl+C.

### Try a one-minute example

1. In **Sample catalog**, select the *Interstellar* cover. In an empty library you should see *The Martian* (17 points), *Arrival* (14) and *Gravity* (14).
2. Add *The Martian* to **Watchlist**, then mark it watched. It moves to **Watched** and drops out of the recommendations.
3. Choose **Back to watchlist** to make the film eligible again. Open **How scoring works** to check the arithmetic.

![Three recommendations for Interstellar, with the contribution from each shared feature](docs/recommendations.png)

## Why The Martian gets 17 points

| Signal | Rule | Shared with Interstellar | Points |
| --- | --- | --- | ---: |
| Genre | 3 per distinct match | Adventure, drama, science fiction | 9 |
| Theme | 3 per distinct keyword, up to 18 | Space travel, survival | 6 |
| Release year | 2 within 5 years, 1 within 6–10 years | 2014 and 2015 | 2 |
| **Total** | | | **17** |

The scorer requires at least one shared genre or theme. A missing year adds zero. It compares names without case distinctions, removes duplicate tags and breaks score ties by title, then movie ID. That puts *Arrival* ahead of *Gravity*. The points express overlap on a hand-chosen scale. They have no probability interpretation.

**Where the candidates come from.** In sample mode the other ten films form the pool. For live searches, TMDB supplies the first page of related movies. The app removes the starting title, duplicate IDs, adult entries and watched films before taking up to ten eligible candidates. Fewer than three may qualify. Watchlist entries remain eligible.

**What the year bonus changes.** [compare_scores.py](compare_scores.py) runs each of the 11 starting films twice with an empty history, once with the bonus and once without it. Only *Fantastic Mr. Fox* changes first pick, from *The Grand Budapest Hotel* to *Paddington 2* when the bonus is removed. All 11 retain the same set of three. This check measures sensitivity to one design choice. Evaluating viewer satisfaction would require feedback from actual viewers.

## Use the live catalog

1. Get an **API Read Access Token** from [TMDB account settings](https://www.themoviedb.org/settings/api).
2. If you have no `.env` file yet, copy [.env.example](.env.example) to `.env`. Set `TMDB_ACCESS_TOKEN` in that file and restart the server. The header under the search bar changes to **Live catalog · TMDB**.
3. To use the sample again, clear that setting in the environment and the file, then restart. A rejected token or service outage produces an error so the app never silently substitutes sample results.

The server combines the starting film, keywords and recommendations in [one TMDB request](https://developer.themoviedb.org/docs/append-to-response). It can make up to ten further keyword lookups. A bounded in-memory cache reuses recent responses until eviction or restart. The first live search for a film can take longer. The browser loads live posters from TMDB. No OpenAI key is required.

## Library and scope

Guest lists stay in browser storage, with a limit of 100 films per list. Signing in or registering merges them into that account on this server. Watched status wins if the same movie appears in both lists. The browser clears the guest copy only after a successful import.

This is a local portfolio app for movies. Accounts use salted password hashes and HTTP-only session cookies. Keep `.env` and the SQLite database private. A public service would need deployment hardening, HTTPS and account recovery. The older PostgreSQL prototype has no automatic migration to this local database.

## Check the results

Run these from the project folder using the same environment. On macOS or Linux use `.venv/bin/python` in place of the Windows executable.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe compare_scores.py
```

Tests cover ranking boundaries, exclusions, API failures, guest imports, account isolation and moving films between lists. They use in-memory test databases and mocked live requests. The comparison reads the sample catalog even when a live token is configured.

## Code map

| Files | Responsibility |
| --- | --- |
| [api.py](api.py) and [schemas.py](schemas.py) | HTTP routes, request validation and response shapes |
| [tmdb_api.py](tmdb_api.py) and [recommendation_service.py](recommendation_service.py) | Catalog access, candidate filtering and normalization |
| [recommendation.py](recommendation.py) | Score and sort eligible films without network or database calls |
| [database.py](database.py), [models.py](models.py) and [authentication.py](authentication.py) | SQLite tables, account sessions and password checks |
| [frontend/](frontend/) | Search, recommendation cards and guest library in plain JavaScript |

## Credits

[TMDB](https://www.themoviedb.org/) supplies live metadata and poster images. This product uses the TMDB API but is not endorsed or certified by TMDB. The [TMDB logo](https://www.themoviedb.org/about/logos-attribution) belongs to TMDB.

The [sample catalog](sample_movies.json) uses TMDB IDs with hand-selected tags and short descriptions for repeatable examples. Its illustrated covers are local SVGs. Live results can differ.

AI tools assisted with planning, code, testing and documentation. The running app ranks films entirely with the rules above.
