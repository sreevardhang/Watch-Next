RESULT_LIMIT = 3


def calculate_scores(selected_movie, candidate_movies):
    scores = {}
    selected_genres = {genre.lower() for genre in selected_movie["genres"]}
    selected_release_year = selected_movie["release_year"]
    selected_keywords = {keyword.lower() for keyword in selected_movie["keywords"]}

    for movie in candidate_movies:
        score = 0
        reasons = []

        candidate_genres = {genre.lower() for genre in movie["genres"]}
        shared_genres = selected_genres.intersection(candidate_genres)
        score += len(shared_genres) * 3
        if shared_genres:
            reasons.append(f"Genres: {', '.join(sorted(shared_genres))}")

        candidate_keywords = {keyword.lower() for keyword in movie["keywords"]}
        shared_keywords = selected_keywords.intersection(candidate_keywords)
        score += min(len(shared_keywords) * 3, 18)
        if shared_keywords:
            reasons.append(f"Themes: {', '.join(sorted(shared_keywords))}")

        candidate_release_year = movie["release_year"]
        if selected_release_year and candidate_release_year:
            year_difference = abs(selected_release_year - candidate_release_year)
            if year_difference <= 5:
                score += 2
                reasons.append("similar release era (within 5 years)")
            elif year_difference <= 10:
                score += 1
                reasons.append("similar release era (within 10 years)")

        scores[movie["id"]] = {
            "title": movie["title"],
            "score": score,
            "reasons": reasons,
            "movie": movie,
        }

    return scores


def get_recommendations(scores):
    positive_scores = [
        details for details in scores.values()
        if details["score"] > 0
    ]
    sorted_scores = sorted(
        positive_scores,
        key=lambda details: (
            -details["score"],
            details["title"].casefold(),
            details["movie"]["id"],
        ),
    )

    return [
        {
            "title": details["title"],
            "score": details["score"],
            "reasons": details["reasons"],
            "movie_details": details["movie"],
        }
        for details in sorted_scores[:RESULT_LIMIT]
    ]
