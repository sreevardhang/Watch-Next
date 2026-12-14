"""Check how much release dates affect the rankings on the 11 sample films."""

from recommendation import rank_movies
from recommendation_service import SAMPLES, with_year


def main():
    movies = [with_year(movie) for movie in SAMPLES]
    changed_first = changed_set = 0
    for seed in movies:
        pool = [m for m in movies if m["id"] != seed["id"]]
        normal = rank_movies(seed, pool)
        # With one missing date the same scoring function awards no year bonus.
        no_year = rank_movies({**seed, "release_year": None}, pool)
        if normal[0]["id"] != no_year[0]["id"]:
            changed_first += 1
            print(
                f"{seed['title']} | with year: {normal[0]['title']} | without: {no_year[0]['title']}"
            )
        if {m["id"] for m in normal} != {m["id"] for m in no_year}:
            changed_set += 1

    print(f"First pick changed for {changed_first}/{len(movies)} films.")
    print(f"Top-three membership changed for {changed_set}/{len(movies)} films.")


if __name__ == "__main__":
    main()
