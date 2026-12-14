import json
import logging
import os

from openai import OpenAI, OpenAIError

from recommendation import calculate_scores, get_recommendations
from tmdb_api import (
    get_movie_details,
    get_movie_genres,
    get_movie_keywords,
    get_tmdb_recommendations,
    normalize_movie,
)


NUM_OF_CANDIDATES = 10
RESULT_LIMIT = 3
logger = logging.getLogger(__name__)


class RecommendationConfigurationError(Exception):
    pass


class RecommendationServiceError(Exception):
    pass


def _rank_candidates_with_openai(selected_movie, candidates):
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RecommendationConfigurationError(
            "Set OPENAI_API_KEY in the project-root .env file to enable AI recommendations."
        )

    client = OpenAI(api_key=api_key, timeout=30.0)
    prompt_data = {
        "selected_movie": selected_movie,
        "candidates": candidates,
    }
    try:
        response = client.chat.completions.create(
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            temperature=0.4,
            response_format={"type": "json_object"},
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Recommend up to three candidate movies the viewer may enjoy "
                        "based on the selected movie. Use only supplied candidates. "
                        "Return JSON with a recommendations array. Each item must have "
                        "id (candidate TMDB id), score (integer 1-100), and reasons "
                        "(one or two concise strings). Scores are subjective match "
                        "estimates, not ratings or probabilities."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(prompt_data, ensure_ascii=True),
                },
            ],
        )
    except OpenAIError as error:
        raise RecommendationServiceError(
            "The AI recommendation service is temporarily unavailable."
        ) from error

    try:
        content = response.choices[0].message.content
    except (AttributeError, IndexError, TypeError) as error:
        raise RecommendationServiceError(
            "The AI recommendation service returned an invalid response."
        ) from error
    try:
        parsed = json.loads(content or "")
        recommendations = parsed["recommendations"]
        if not isinstance(recommendations, list):
            raise ValueError("recommendations must be a list")
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
        raise RecommendationServiceError(
            "The AI recommendation service returned an invalid response."
        ) from error

    candidate_by_id = {candidate["id"]: candidate for candidate in candidates}
    ranked = []
    seen_ids = set()
    for item in recommendations:
        if not isinstance(item, dict):
            raise RecommendationServiceError(
                "The AI recommendation service returned an invalid response."
            )
        movie_id = item.get("id")
        score = item.get("score")
        reasons = item.get("reasons")
        if type(movie_id) is not int:
            raise RecommendationServiceError(
                "The AI recommendation service returned an invalid response."
            )
        if movie_id not in candidate_by_id:
            continue
        if movie_id in seen_ids:
            continue
        if type(score) is not int or not isinstance(reasons, list):
            raise RecommendationServiceError(
                "The AI recommendation service returned an invalid response."
            )
        clean_reasons = [
            reason.strip()[:240]
            for reason in reasons
            if isinstance(reason, str) and reason.strip()
        ][:2]
        if not clean_reasons:
            raise RecommendationServiceError(
                "The AI recommendation service returned an invalid response."
            )
        candidate = candidate_by_id[movie_id]
        ranked.append(
            {
                "id": movie_id,
                "title": candidate["title"],
                "score": max(1, min(100, score)),
                "reasons": clean_reasons,
                "poster_path": candidate.get("poster_path"),
                "release_date": candidate.get("release_date", ""),
            }
        )
        seen_ids.add(movie_id)
        if len(ranked) == RESULT_LIMIT:
            break
    return ranked


def generate_recommendations(movie_id, watched_movie_ids=None):
    selected_details = get_movie_details(movie_id)
    if selected_details is None:
        return None

    genre_map = get_movie_genres()
    selected_keywords = get_movie_keywords(movie_id)
    normalized_selected = normalize_movie(
        selected_details,
        selected_keywords,
        genre_map,
    )

    candidates = [
        candidate
        for candidate in get_tmdb_recommendations(movie_id)
        if candidate["id"] != movie_id
    ]
    if watched_movie_ids is not None:
        candidates = [
            candidate
            for candidate in candidates
            if candidate["id"] not in watched_movie_ids
        ]

    normalized_candidates = []
    for candidate in candidates[:NUM_OF_CANDIDATES]:
        candidate_keywords = get_movie_keywords(candidate["id"])
        normalized_candidates.append(
            {
                **normalize_movie(candidate, candidate_keywords, genre_map),
                "overview": candidate.get("overview", ""),
                "poster_path": candidate.get("poster_path"),
                "release_date": candidate.get("release_date", ""),
            }
        )

    if not normalized_candidates:
        return []

    try:
        return _rank_candidates_with_openai(normalized_selected, normalized_candidates)
    except (RecommendationConfigurationError, RecommendationServiceError) as error:
        logger.warning(
            "AI ranking unavailable (%s). Ranking with TMDB movie metadata.",
            type(error.__cause__ or error).__name__,
        )

    local_matches = get_recommendations(
        calculate_scores(normalized_selected, normalized_candidates)
    )
    return [
        {
            "id": match["movie_details"]["id"],
            "title": match["title"],
            "score": match["score"],
            "reasons": match["reasons"],
            "poster_path": match["movie_details"]["poster_path"],
            "release_date": match["movie_details"]["release_date"],
            "source": "metadata",
        }
        for match in local_matches
    ]
