import os

import requests
from dotenv import load_dotenv
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


load_dotenv()

BASE_URL = "https://api.themoviedb.org/3"


class TMDBConfigurationError(Exception):
    pass


def _create_session():
    retry_strategy = Retry(
        total=3,
        backoff_factor=0.5,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
    )
    adapter = HTTPAdapter(max_retries=retry_strategy)
    http_session = requests.Session()
    http_session.mount("https://", adapter)
    return http_session


session = _create_session()


def _get_json(path, params=None, return_none_on_404=False):
    access_token = os.getenv("TMDB_ACCESS_TOKEN")
    if not access_token:
        raise TMDBConfigurationError(
            "Set TMDB_ACCESS_TOKEN in the project-root .env file."
        )

    response = session.get(
        f"{BASE_URL}{path}",
        headers={
            "Authorization": f"Bearer {access_token}",
            "accept": "application/json",
        },
        params=params,
        timeout=10,
    )
    if return_none_on_404 and response.status_code == 404:
        return None

    response.raise_for_status()
    return response.json()


def search_movies(query):
    result = _get_json(
        "/search/movie",
        params={
            "query": query,
            "include_adult": "false",
            "language": "en-US",
            "page": 1,
        },
    )
    return result.get("results", [])


def get_movie_genres():
    result = _get_json("/genre/movie/list", params={"language": "en"})
    return {
        genre["id"]: genre["name"]
        for genre in result.get("genres", [])
    }


def convert_genre_ids(genre_ids, genre_map):
    return [
        genre_map[genre_id]
        for genre_id in genre_ids
        if genre_id in genre_map
    ]


def get_movie_details(movie_id):
    return _get_json(f"/movie/{movie_id}", return_none_on_404=True)


def get_tmdb_recommendations(movie_id):
    result = _get_json(f"/movie/{movie_id}/recommendations")
    return result.get("results", [])


def normalize_movie(movie, keywords, genre_map):
    if "genre_ids" in movie:
        genres = convert_genre_ids(movie.get("genre_ids", []), genre_map)
    else:
        genres = [
            genre["name"]
            for genre in movie.get("genres", [])
            if "name" in genre
        ]

    release_date = movie.get("release_date", "")
    year_text = release_date[:4]

    return {
        "title": movie.get("title", "Untitled"),
        "overview": movie.get("overview", ""),
        "poster_path": movie.get("poster_path"),
        "genres": genres,
        "keywords": keywords,
        "rating": movie.get("vote_average", 0),
        "release_year": int(year_text) if year_text.isdigit() else None,
        "runtime": movie.get("runtime"),
        "id": movie["id"],
    }


def get_movie_keywords(movie_id):
    result = _get_json(f"/movie/{movie_id}/keywords")
    return [
        keyword["name"]
        for keyword in result.get("keywords", [])
        if "name" in keyword
    ]
