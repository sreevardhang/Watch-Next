"""Rank a small pool of movies using only information shared with the starting film."""

RESULT_LIMIT = 3


def _shared(left, right):
    return sorted({name.casefold() for name in left} & {name.casefold() for name in right})


def score_movie(selected, candidate):
    """Return the individual point contributions, or no match without a content link."""
    genres = _shared(selected["genres"], candidate["genres"])
    themes = _shared(selected["keywords"], candidate["keywords"])
    if not genres and not themes:
        return []

    reasons = []
    if genres:
        reasons.append((3 * len(genres), "Genres: " + ", ".join(genres)))
    if themes:
        reasons.append((3 * min(len(themes), 6), "Themes: " + ", ".join(themes[:6])))

    if selected["release_year"] and candidate["release_year"]:
        gap = abs(selected["release_year"] - candidate["release_year"])
        if gap <= 5:
            reasons.append((2, "Released within 5 years"))
        elif gap <= 10:
            reasons.append((1, "Released within 10 years"))
    return reasons


def rank_movies(selected, candidates):
    """Break ties by title and then ID, so remakes retain their own place."""
    matches = []
    for movie in candidates:
        contributions = score_movie(selected, movie)
        if contributions:
            matches.append(
                {
                    "id": movie["id"],
                    "title": movie["title"],
                    "release_date": movie["release_date"],
                    "poster_path": movie.get("poster_path"),
                    "score": sum(points for points, _ in contributions),
                    "reasons": [
                        {"points": points, "label": text} for points, text in contributions
                    ],
                }
            )

    matches.sort(key=lambda row: (-row["score"], row["title"].casefold(), row["id"]))
    return matches[:RESULT_LIMIT]
