import os
import unittest
from unittest.mock import patch

import requests
from fastapi.testclient import TestClient

import api
import tmdb_api
from recommendation import rank_movies, score_movie
from recommendation_service import SAMPLES, generate_recommendations


def film(movie_id, year=2000, genres=("Drama",), keywords=(), title="A Film"):
    return {
        "id": movie_id,
        "title": title,
        "genres": genres,
        "keywords": keywords,
        "release_year": year,
        "release_date": str(year) if year else "",
    }


class ScoreTests(unittest.TestCase):
    def test_same_era_alone_is_not_a_match(self):
        self.assertEqual(rank_movies(film(1), [film(2, genres=["Comedy"])]), [])

    def test_release_gap_boundaries_and_unknown_dates(self):
        for year, total in [(1995, 5), (2006, 4), (2010, 4), (2011, 3), (None, 3)]:
            with self.subTest(year=year):
                rows = rank_movies(film(1), [film(2, year)])
                self.assertEqual(rows[0]["score"], total)

    def test_repeated_tags_and_casing_do_not_inflate_scores(self):
        a = film(1, genres=["Drama", "DRAMA"], keywords=["World", "world"])
        b = film(2, None, genres=["drama"], keywords=["WORLD"])
        self.assertEqual(score_movie(a, b), [(3, "Genres: drama"), (3, "Themes: world")])

    def test_keyword_points_cap_at_eighteen(self):
        a = film(1, keywords=list("abcdefgh"))
        b = film(2, None, genres=[], keywords=list("abcdefgh"))
        self.assertEqual(score_movie(a, b), [(18, "Themes: a, b, c, d, e, f")])

    def test_remakes_keep_their_ids_and_ties_have_a_stable_order(self):
        pool = [film(13), film(9, title="B"), film(12), film(11)]
        rows = rank_movies(film(1), pool)
        self.assertEqual([row["id"] for row in rows], [11, 12, 13])


@patch.dict(os.environ, {"TMDB_ACCESS_TOKEN": ""})
class SampleTests(unittest.TestCase):
    def test_readme_example_and_watched_exclusion(self):
        rows = generate_recommendations(157336)
        self.assertEqual(
            [(r["title"], r["score"]) for r in rows],
            [("The Martian", 17), ("Arrival", 14), ("Gravity", 14)],
        )
        self.assertEqual(generate_recommendations(157336, {286217})[0]["title"], "Arrival")

    def test_every_sample_has_three_explainable_distinct_matches(self):
        self.assertEqual(len({m["id"] for m in SAMPLES}), len(SAMPLES))
        for seed in SAMPLES:
            rows = generate_recommendations(seed["id"])
            self.assertEqual(len({r["id"] for r in rows}), 3)
            for row in rows:
                self.assertNotEqual(row["id"], seed["id"])
                self.assertEqual(sum(part["points"] for part in row["reasons"]), row["score"])

    def test_whole_demo_works_without_an_external_service(self):
        with patch("api.initialize_database"), patch.object(tmdb_api.session, "get") as http:
            with TestClient(api.app) as client:
                self.assertEqual(client.get("/catalog").json()["mode"], "sample")
                result = client.get("/movies/search", params={"query": "  stellAR "}).json()
                self.assertEqual(result[0]["id"], 157336)
                path = "/recommendations/157336"
                rows = client.get(path, params={"watched_movie_ids": 286217}).json()
                self.assertEqual(rows[0]["title"], "Arrival")
                watched = [m["id"] for m in SAMPLES]
                self.assertEqual(
                    client.get(path, params={"watched_movie_ids": watched}).json(), []
                )
                self.assertEqual(client.get("/recommendations/999").status_code, 404)
                self.assertEqual(client.get("/movies/search?query=%20").status_code, 422)
                http.assert_not_called()


@patch.dict(os.environ, {"TMDB_ACCESS_TOKEN": "mock-token"})
class LiveCatalogTests(unittest.TestCase):
    def setUp(self):
        for cached in [tmdb_api.get_movie_keywords, tmdb_api.movie_with_candidates]:
            cached.cache_clear()
            self.addCleanup(cached.cache_clear)

    def test_filter_before_limit_and_reuse_metadata(self):
        def data(path, **params):
            if path == "/movie/1":
                self.assertEqual(params["append_to_response"], "keywords,recommendations")
                return {
                    "id": 1,
                    "title": "Seed",
                    "release_date": None,
                    "genres": [{"id": 18, "name": "Drama"}],
                    "keywords": {"keywords": [{"name": "space"}]},
                    "recommendations": {
                        "results": [
                            {"id": n, "title": f"Movie {n}", "genre_ids": [18], "adult": n == 4}
                            for n in [1, 2, 3, 3, *range(4, 16)]
                        ]
                    },
                }
            return {"keywords": [{"name": "space"}] if path == "/movie/13/keywords" else []}

        with patch.object(tmdb_api, "_get_json", side_effect=data) as get:
            rows = generate_recommendations(1, {2})
            self.assertEqual(rows[0]["id"], 13)
            self.assertEqual(rows[0]["score"], 6)
            self.assertEqual(get.call_count, 11)
            self.assertEqual(rows, generate_recommendations(1, {2}))
            self.assertEqual(get.call_count, 11)

    def test_unavailable_seed_and_missing_keyword_page_have_different_meanings(self):
        response = requests.Response()
        response.status_code = 404
        with patch.object(
            tmdb_api, "_get_json", side_effect=requests.HTTPError(response=response)
        ):
            self.assertIsNone(generate_recommendations(9))
            self.assertEqual(tmdb_api.get_movie_keywords(9), [])

    def test_tmdb_outage_does_not_swap_in_the_sample_catalog(self):
        with (
            patch("api.initialize_database"),
            patch.object(tmdb_api.session, "get", side_effect=requests.Timeout),
            TestClient(api.app) as client,
        ):
            self.assertEqual(client.get("/catalog").json()["mode"], "live")
            self.assertEqual(client.get("/recommendations/157336").status_code, 502)

    def test_token_rejection_explains_the_setting_without_echoing_secrets(self):
        response = requests.Response()
        response.status_code = 401
        with (
            patch("api.initialize_database"),
            patch.object(tmdb_api.session, "get", return_value=response),
        ):
            with TestClient(api.app) as client:
                result = client.get("/movies/search?query=film")
                self.assertEqual(result.status_code, 502)
                self.assertIn("TMDB_ACCESS_TOKEN", result.text)
                self.assertNotIn("mock-token", result.text)


if __name__ == "__main__":
    unittest.main()
