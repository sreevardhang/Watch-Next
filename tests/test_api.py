import unittest
from http.cookies import SimpleCookie
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.requests import Request
from starlette.responses import Response
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import api
from authentication import (
    SESSION_COOKIE,
    current_user,
    hash_password,
    verify_password,
)
from models import Base, User
from schemas import AccountCredentials, LibraryImport, MovieEntryCreate


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.session = Session(self.engine)
        self.user = User(
            email="viewer@example.com",
            password_hash=hash_password("test-password-123"),
        )
        self.session.add(self.user)
        self.session.commit()
        self.session.refresh(self.user)

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_mark_watched_moves_movie_out_of_watchlist(self):
        movie_data = MovieEntryCreate(movie_id=42, movie_title="A Movie")
        api.add_to_watchlist(movie_data, self.session, self.user)

        watched = api.add_watched_movie(movie_data, self.session, self.user)

        self.assertEqual(watched.movie_id, 42)
        self.assertEqual(api.get_watchlist(self.session, self.user), [])
        self.assertEqual(
            [movie.movie_id for movie in api.get_watched_movies(self.session, self.user)],
            [42],
        )

    def test_duplicate_watchlist_entry_returns_conflict(self):
        movie_data = MovieEntryCreate(movie_id=42, movie_title="A Movie")
        api.add_to_watchlist(movie_data, self.session, self.user)

        with self.assertRaises(HTTPException) as error:
            api.add_to_watchlist(movie_data, self.session, self.user)

        self.assertEqual(error.exception.status_code, 409)
        self.assertEqual(len(api.get_watchlist(self.session, self.user)), 1)

    def test_recommendations_receive_the_local_watched_ids(self):
        api.add_watched_movie(
            MovieEntryCreate(movie_id=7, movie_title="Already watched"),
            self.session,
            self.user,
        )
        with patch("api.generate_recommendations", return_value=[]) as generate:
            api.recommendations(
                10,
                watched_movie_ids=[],
                session=self.session,
                user=self.user,
            )

        generate.assert_called_once_with(10, {7})

    def test_accounts_have_separate_watchlists(self):
        movie_data = MovieEntryCreate(movie_id=42, movie_title="A Movie")
        api.add_to_watchlist(movie_data, self.session, self.user)
        other_user = User(
            email="another@example.com",
            password_hash=hash_password("another-password-123"),
        )
        self.session.add(other_user)
        self.session.commit()

        self.assertEqual(api.get_watchlist(self.session, other_user), [])

    def test_passwords_are_hashed_and_verified(self):
        stored_hash = self.user.password_hash

        self.assertNotIn("test-password-123", stored_hash)
        self.assertTrue(verify_password("test-password-123", stored_hash))
        self.assertFalse(verify_password("wrong-password", stored_hash))

    def test_registration_creates_a_retrievable_session_and_logout_revokes_it(self):
        response = Response()
        account = api.register(
            AccountCredentials(
                email="NewViewer@example.com",
                password="another-password-123",
            ),
            response,
            self.session,
        )
        self.assertEqual(account, {"email": "newviewer@example.com"})

        cookies = SimpleCookie()
        cookies.load(response.headers["set-cookie"])
        token = cookies[SESSION_COOKIE].value
        request = self.request_with_session(token)
        signed_in_user = current_user(request, self.session)
        self.assertEqual(signed_in_user.email, "newviewer@example.com")

        logout_response = api.logout(request, self.session)

        self.assertEqual(logout_response.status_code, 204)
        self.assertIsNone(current_user(request, self.session))

    def test_account_api_flow_protects_and_persists_library_routes(self):
        def test_database():
            with Session(self.engine) as session:
                yield session

        api.app.dependency_overrides[api.get_db] = test_database
        try:
            with (
                patch.dict("os.environ", {"COOKIE_SECURE": "false", "TMDB_ACCESS_TOKEN": ""}),
                patch("api.initialize_database"),
                TestClient(api.app) as client,
            ):
                self.assertEqual(client.get("/auth/me").json(), None)
                self.assertEqual(client.get("/watchlist").status_code, 401)

                registered = client.post(
                    "/auth/register",
                    json={
                        "email": "new-viewer@example.com",
                        "password": "another-password-123",
                    },
                )
                self.assertEqual(registered.status_code, 201)
                self.assertEqual(
                    client.get("/auth/me").json()["email"], "new-viewer@example.com"
                )

                added = client.post(
                    "/watchlist",
                    json={"movie_id": 81, "movie_title": "A New Film"},
                )
                self.assertEqual(added.status_code, 201)
                self.assertEqual(client.get("/watchlist").json()[0]["movie_id"], 81)

                # The row ID and the TMDB ID must stay distinct across a move.
                movie = {"movie_id": 286217, "movie_title": "The Martian"}
                row = client.post("/watchlist", json=movie).json()
                self.assertNotEqual(row["id"], movie["movie_id"])
                self.assertEqual(client.post("/watched", json=movie).status_code, 201)
                path = "/recommendations/157336"
                ids = [item["id"] for item in client.get(path).json()]
                self.assertNotIn(286217, ids)
                restored = client.post("/watched/286217/restore")
                self.assertEqual(restored.json()["movie_id"], 286217)
                self.assertEqual(client.get(path).json()[0]["id"], 286217)

                client.post("/auth/logout")
                self.assertEqual(client.get("/watchlist").status_code, 401)
        finally:
            api.app.dependency_overrides.pop(api.get_db, None)

    def test_guest_library_import_is_idempotent_and_watched_wins(self):
        data = LibraryImport(
            watchlist=[
                MovieEntryCreate(movie_id=42, movie_title="A Movie"),
                MovieEntryCreate(movie_id=43, movie_title="Another Movie"),
            ],
            watched=[MovieEntryCreate(movie_id=42, movie_title="A Movie")],
        )

        api.import_library(data, self.session, self.user)
        api.import_library(data, self.session, self.user)

        self.assertEqual(
            [item.movie_id for item in api.get_watchlist(self.session, self.user)],
            [43],
        )
        self.assertEqual(
            [item.movie_id for item in api.get_watched_movies(self.session, self.user)],
            [42],
        )

    @staticmethod
    def request_with_session(token):
        return Request(
            {
                "type": "http",
                "headers": [
                    (b"cookie", f"{SESSION_COOKIE}={token}".encode("utf-8")),
                ],
                "method": "GET",
                "scheme": "http",
                "path": "/",
                "query_string": b"",
                "server": ("test", 80),
                "client": ("test", 1),
            }
        )

    def test_blank_movie_title_is_rejected(self):
        with self.assertRaises(ValueError):
            MovieEntryCreate(movie_id=42, movie_title="   ")

    def test_restore_moves_a_film_back_to_the_same_account(self):
        movie = MovieEntryCreate(movie_id=9, movie_title="Test", poster_path="/film.jpg")
        api.add_watched_movie(movie, self.session, self.user)
        other = User(email="other@example.com", password_hash="unusable")
        self.session.add(other)
        self.session.commit()
        with self.assertRaises(HTTPException) as caught:
            api.restore_to_watchlist(9, self.session, other)
        self.assertEqual(caught.exception.status_code, 404)
        restored = api.restore_to_watchlist(9, self.session, self.user)
        self.assertEqual(restored.poster_path, "/film.jpg")
        self.assertEqual(api.get_watched_movies(self.session, self.user), [])
        self.assertEqual(len(api.get_watchlist(self.session, self.user)), 1)


if __name__ == "__main__":
    unittest.main()
