import unittest
from types import SimpleNamespace
from unittest.mock import patch

from recommendation import calculate_scores, get_recommendations
from recommendation_service import (
    RecommendationConfigurationError,
    RecommendationServiceError,
    _rank_candidates_with_openai,
    generate_recommendations,
)


def movie(movie_id, title, genres, keywords, release_year):
    return {
        "id": movie_id,
        "title": title,
        "genres": genres,
        "keywords": keywords,
        "release_year": release_year,
    }


class RecommendationTests(unittest.TestCase):
    def test_same_title_movies_are_kept_and_sorted_deterministically(self):
        selected = movie(1, "Selected", ["Drama"], ["journey"], 2000)
        candidates = [
            movie(12, "Shared Title", ["Drama"], ["journey"], 2001),
            movie(11, "Shared Title", ["Drama"], ["journey"], 2001),
            movie(13, "No Match", ["Comedy"], [], 1980),
        ]

        recommendations = get_recommendations(
            calculate_scores(selected, candidates)
        )

        self.assertEqual(
            [item["movie_details"]["id"] for item in recommendations],
            [11, 12],
        )
        self.assertIn("Genres: drama", recommendations[0]["reasons"])
        self.assertIn("Themes: journey", recommendations[0]["reasons"])

    def test_only_top_three_positive_matches_are_returned(self):
        selected = movie(1, "Selected", ["Drama"], ["journey"], 2000)
        candidates = [
            movie(10, "Weak", ["Drama"], [], 1980),
            movie(11, "Strong A", ["Drama"], ["journey"], 2000),
            movie(12, "Strong B", ["Drama"], ["journey"], 2000),
            movie(13, "Strong C", ["Drama"], ["journey"], 2000),
            movie(14, "Strong D", ["Drama"], ["journey"], 2000),
            movie(15, "No Match", ["Comedy"], [], 1980),
        ]

        recommendations = get_recommendations(
            calculate_scores(selected, candidates)
        )

        self.assertEqual(
            [item["title"] for item in recommendations],
            ["Strong A", "Strong B", "Strong C"],
        )

    def test_service_excludes_watched_candidates(self):
        selected_details = {
            "id": 1,
            "title": "Selected",
            "genres": [{"name": "Drama"}],
            "release_date": "2000-01-01",
        }
        candidates = [
            {"id": 2, "title": "Watched", "genres": [], "release_date": "2001-01-01"},
            {"id": 3, "title": "Unwatched", "genres": [], "release_date": "2001-01-01"},
        ]

        with (
            patch("recommendation_service.get_movie_details", return_value=selected_details),
            patch("recommendation_service.get_movie_genres", return_value={}),
            patch("recommendation_service.get_movie_keywords", return_value=[]),
            patch("recommendation_service.get_tmdb_recommendations", return_value=candidates),
            patch(
                "recommendation_service._rank_candidates_with_openai",
                return_value=[{"id": 3, "title": "Unwatched"}],
            ) as rank,
        ):
            recommendations = generate_recommendations(1, {2})

        self.assertEqual(
            [item["id"] for item in recommendations],
            [3],
        )
        self.assertEqual(
            [item["id"] for item in rank.call_args.args[1]],
            [3],
        )

    def test_metadata_ranking_is_used_when_openai_fails(self):
        selected = {
            "id": 1,
            "title": "Selected",
            "genres": [{"name": "Drama"}],
            "release_date": "2000-01-01",
        }
        candidates = [
            {"id": 2, "title": "Watched", "genre_ids": [18], "release_date": "2000-01-01"},
            {
                "id": 3,
                "title": "Unwatched",
                "genre_ids": [18],
                "release_date": "2001-01-01",
                "poster_path": "/poster.jpg",
            },
        ]
        with (
            patch("recommendation_service.get_movie_details", return_value=selected),
            patch("recommendation_service.get_movie_genres", return_value={18: "Drama"}),
            patch("recommendation_service.get_movie_keywords", return_value=[]),
            patch("recommendation_service.get_tmdb_recommendations", return_value=candidates),
            patch(
                "recommendation_service._rank_candidates_with_openai",
                side_effect=RecommendationServiceError("Provider unavailable"),
            ),
            self.assertLogs("recommendation_service", level="WARNING"),
        ):
            recommendations = generate_recommendations(1, {2})

        self.assertEqual(len(recommendations), 1)
        self.assertEqual(recommendations[0]["id"], 3)
        self.assertEqual(recommendations[0]["source"], "metadata")
        self.assertIn("Genres: drama", recommendations[0]["reasons"])
        self.assertEqual(recommendations[0]["poster_path"], "/poster.jpg")

    def test_openai_output_is_limited_to_tmdb_candidates(self):
        candidate = {
            "id": 3,
            "title": "TMDB title",
            "poster_path": "/poster.jpg",
            "release_date": "2020-01-01",
        }
        response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=(
                            '{"recommendations": ['
                            '{"id": 3, "score": 85, "reasons": ["A shared mood"]},'
                            '{"id": 999, "score": 90, "reasons": ["Made up"]}]}'
                        )
                    )
                )
            ]
        )
        with (
            patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}),
            patch("recommendation_service.OpenAI") as openai,
        ):
            openai.return_value.chat.completions.create.return_value = response
            result = _rank_candidates_with_openai({}, [candidate])

        self.assertEqual(
            result,
            [
                {
                    "id": 3,
                    "title": "TMDB title",
                    "score": 85,
                    "reasons": ["A shared mood"],
                    "poster_path": "/poster.jpg",
                    "release_date": "2020-01-01",
                }
            ],
        )

    def test_openai_key_is_required_for_recommendations(self):
        with patch.dict("os.environ", {"OPENAI_API_KEY": ""}):
            with self.assertRaises(RecommendationConfigurationError):
                _rank_candidates_with_openai({}, [])


if __name__ == "__main__":
    unittest.main()
