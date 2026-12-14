# Watch Next

Watch Next helps you discover a movie to watch next. Search TMDB, choose a
movie, and get recommendations with explanations. You can explore as
a guest, or create an account to keep a private watchlist and watched list.
The app uses a local SQLite database; no PostgreSQL server is required.

## Features

- Search TMDB for movies by title.
- Ask OpenAI to rank TMDB movie recommendations for a selected movie.
- Show the reasons behind each recommendation.
- Create an account with an email address and password.
- Save movies to an account watchlist, mark them watched, and move them back.
- Keep using the app without an account; guest lists stay in the current browser
  and are imported when you sign in or register.

The app currently supports movies only. Account data is stored in this app
instance's SQLite database, so separate installations do not synchronize.
Data from earlier server-side guest lists is not automatically assigned to an
account.

## Requirements

- Python 3.10 or newer
- A TMDB API Read Access Token
- An OpenAI API key for AI ranking (optional)
- Internet access while searching and generating recommendations

## Setup

Create and activate a virtual environment from the project directory.

Windows PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install the dependencies:

```text
python -m pip install -r requirements.txt
```

Create a `.env` file in the project directory and add your TMDB API Read Access
Token. You can create the TMDB token in your TMDB account's API settings. Add an
OpenAI API key to enable AI ranking. The OpenAI key is used only by the server.

```dotenv
TMDB_ACCESS_TOKEN=your_tmdb_read_access_token
OPENAI_API_KEY=your_openai_api_key
OPENAI_MODEL=gpt-4o-mini
```

Keep `.env` private; it contains credentials. `OPENAI_MODEL` is optional and
defaults to `gpt-4o-mini`. For HTTPS deployments, set `COOKIE_SECURE=true` so
the account session cookie is sent only over secure connections. Leave it
unset for local HTTP development. Use HTTPS and a production-grade deployment
configuration before exposing the app publicly.

## Run

Start the web app from the project directory:

```text
python -m uvicorn api:app --reload
```

Open <http://127.0.0.1:8000/>. The SQLite database is created automatically as
`watch_next.sqlite3` on first startup. API documentation is available at
<http://127.0.0.1:8000/docs>.

Guest lists are stored in that browser. After sign-in or registration, they are
merged into the account and stored in the app's local SQLite database on the
server. Account passwords are stored as salted PBKDF2 hashes; session tokens
are stored hashed and sent in an HTTP-only cookie. To reset all local accounts
and their libraries, stop the server and delete `watch_next.sqlite3`.

## Tests

Run the offline unit and API-logic tests with:

```text
python -m unittest discover -s tests -v
```

The tests use a temporary SQLite database and mocked TMDB and OpenAI calls;
they do not need API credentials or PostgreSQL.

## How recommendations work

TMDB supplies candidate recommendations and movie details. Watch Next sends
those candidates and the selected movie's details to OpenAI, which ranks up
to three candidates and explains the match. The model can only recommend from
the TMDB candidate list; the displayed match score is subjective, not a
probability or review rating. If OpenAI is unavailable or unconfigured, the app
ranks the same candidates locally using shared genres, keywords, and release era.
These cards show similarity points and identify TMDB movie details as the source.
The app displays TMDB attribution in the interface.

## CS50 final project and AI assistance

AI assistance was used during planning, implementation, and testing. Before
submission, review the project, make sure you can explain its design and code,
and follow the course's current instructions for disclosing AI assistance.
