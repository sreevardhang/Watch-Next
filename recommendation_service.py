"""Choose a catalog, remove ineligible IDs, then use the same scoring for both."""

import json
from pathlib import Path

import requests

import tmdb_api
from recommendation import rank_movies

CANDIDATE_LIMIT = 10
SAMPLES = json.loads(Path(__file__).with_name("sample_movies.json").read_text(encoding="utf-8"))


def search_movies(query):
    if tmdb_api.live_catalog():
        return tmdb_api.search_movies(query)
    return [movie for movie in SAMPLES if query.casefold() in movie["title"].casefold()]


def _eligible(movies, excluded):
    """Filter before taking ten so watched movies do not consume candidate slots."""
    seen = set(excluded)
    for movie in movies:
        if movie["id"] not in seen and not movie.get("adult"):
            seen.add(movie["id"])
            yield movie


def _with_year(movie):
    year = (movie.get("release_date") or "")[:4]
    return {
        **movie,
        "release_date": movie.get("release_date") or "",
        "release_year": int(year) if len(year) == 4 and year.isdigit() else None,
    }


def _live_movies(movie_id, excluded):
    try:
        raw = tmdb_api.movie_with_candidates(movie_id)
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 404:
            return None, []
        raise
    # Candidates have genre IDs. Only shared names can affect the score.
    genres = {genre["id"]: genre["name"] for genre in raw["genres"]}
    keywords = [tag["name"] for tag in raw["keywords"]["keywords"] if tag.get("name")]
    seed = {**raw, "genres": list(genres.values()), "keywords": keywords}
    candidates = []
    for movie in _eligible(raw["recommendations"]["results"], excluded):
        shared = [genres[g] for g in movie.get("genre_ids", []) if g in genres]
        tags = tmdb_api.get_movie_keywords(movie["id"]) if keywords else []
        candidates.append({**movie, "genres": shared, "keywords": tags})
        if len(candidates) == CANDIDATE_LIMIT:
            break
    return seed, candidates


def generate_recommendations(movie_id, watched_movie_ids=None):
    excluded = set(watched_movie_ids or ()) | {movie_id}
    if tmdb_api.live_catalog():
        selected, candidates = _live_movies(movie_id, excluded)
    else:
        selected = next((movie for movie in SAMPLES if movie["id"] == movie_id), None)
        candidates = list(_eligible(SAMPLES, excluded))[:CANDIDATE_LIMIT]

    if selected is None:
        return None
    return rank_movies(_with_year(selected), [_with_year(movie) for movie in candidates])
