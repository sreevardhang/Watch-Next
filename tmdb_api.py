"""Small read-only TMDB client. The read token never goes to the browser."""

import os
from functools import lru_cache
from pathlib import Path

import requests
from dotenv import load_dotenv
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

load_dotenv(Path(__file__).with_name(".env"))

BASE_URL = "https://api.themoviedb.org/3"
session = requests.Session()
session.mount(
    "https://",
    HTTPAdapter(
        max_retries=Retry(
            total=1,
            status_forcelist=[500, 502, 503, 504],
            allowed_methods=["GET"],
            respect_retry_after_header=False,
        )
    ),
)


def live_catalog():
    return bool(os.getenv("TMDB_ACCESS_TOKEN", "").strip())


def _get_json(path, **params):
    token = os.getenv("TMDB_ACCESS_TOKEN", "").strip()
    if not token:
        raise RuntimeError("The live catalog requires TMDB_ACCESS_TOKEN.")
    response = session.get(
        f"{BASE_URL}{path}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        params=params,
        timeout=(3, 6),
    )
    response.raise_for_status()
    return response.json()


def search_movies(query):
    data = _get_json("/search/movie", query=query, include_adult="false", language="en-US")
    return data["results"]


@lru_cache(maxsize=64)
def movie_with_candidates(movie_id):
    """Get the seed, its keywords and the first page of candidates together."""
    return _get_json(f"/movie/{movie_id}", append_to_response="keywords,recommendations")


@lru_cache(maxsize=256)
def get_movie_keywords(movie_id):
    try:
        result = _get_json(f"/movie/{movie_id}/keywords")
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 404:
            return []
        raise
    return [tag["name"] for tag in result["keywords"] if tag.get("name")]
