import hashlib
from contextlib import asynccontextmanager
from pathlib import Path

import requests
from fastapi import (
    Depends,
    FastAPI,
    HTTPException,
    Path as PathParam,
    Query,
    Request,
    Response,
    status,
)
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from authentication import (
    SESSION_COOKIE,
    clear_session_cookie,
    current_user as resolve_current_user,
    hash_password,
    issue_session,
    require_user,
    verify_password,
)
from database import get_db, initialize_database
from models import User, UserSession, WatchedMovie, WatchlistItem
from recommendation_service import SAMPLES, generate_recommendations, search_movies
from schemas import (
    AccountCredentials,
    AccountResponse,
    LibraryImport,
    MovieEntryCreate,
    MovieEntryResponse,
    MovieSearchResponse,
    RecommendationResponse,
    WatchedMovieResponse,
)
from tmdb_api import live_catalog


FRONTEND_DIR = Path(__file__).resolve().parent / "frontend"


@asynccontextmanager
async def lifespan(_app):
    initialize_database()
    yield


app = FastAPI(
    title="Watch Next",
    description="Search for a film, compare shared movie details and keep a watchlist.",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


def get_optional_user(
    request: Request,
    session: Session = Depends(get_db),
) -> User | None:
    return resolve_current_user(request, session)


def get_authenticated_user(
    user: User | None = Depends(get_optional_user),
) -> User:
    return require_user(user)


@app.exception_handler(requests.RequestException)
async def tmdb_request_error_handler(_request, exc):
    detail = "TMDB is temporarily unavailable. Please try again."
    if (
        isinstance(exc, requests.HTTPError)
        and exc.response is not None
        and exc.response.status_code in (401, 403)
    ):
        detail = "TMDB rejected the access token. Check TMDB_ACCESS_TOKEN in .env."
    elif exc.response is not None and exc.response.status_code == 429:
        detail = "TMDB is busy. Wait a moment before searching again."
    return JSONResponse(
        status_code=status.HTTP_502_BAD_GATEWAY,
        content={"detail": detail},
    )


@app.get("/")
def frontend():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/catalog")
def catalog():
    """Let the page offer starting points without making external requests."""
    return {
        "mode": "live" if live_catalog() else "sample",
        "movies": [{"id": m["id"], "title": m["title"]} for m in SAMPLES],
    }


@app.post(
    "/auth/register",
    response_model=AccountResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(
    credentials: AccountCredentials,
    response: Response,
    session: Session = Depends(get_db),
):
    user = User(
        email=credentials.email,
        password_hash=hash_password(credentials.password),
    )
    session.add(user)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )
    session.refresh(user)
    issue_session(user, session, response)
    return {"email": user.email}


@app.post("/auth/login", response_model=AccountResponse)
def login(
    credentials: AccountCredentials,
    response: Response,
    session: Session = Depends(get_db),
):
    user = session.scalar(select(User).where(User.email == credentials.email))
    if user is None or not verify_password(credentials.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email or password is incorrect.",
        )
    issue_session(user, session, response)
    return {"email": user.email}


@app.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    session: Session = Depends(get_db),
):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        user_session = session.get(UserSession, token_hash)
        if user_session is not None:
            session.delete(user_session)
            session.commit()
    result = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookie(result)
    return result


@app.get("/auth/me", response_model=AccountResponse | None)
def get_account(user: User | None = Depends(get_optional_user)):
    return {"email": user.email} if user is not None else None


@app.get("/movies/search", response_model=list[MovieSearchResponse])
def movie_search(query: str = Query(min_length=1, max_length=100)):
    query = query.strip()
    if not query:
        raise HTTPException(
            status_code=422,
            detail="Enter a movie title to search.",
        )

    return [
        {
            "id": movie["id"],
            "title": movie["title"],
            "release_date": movie.get("release_date") or "",
            "poster_path": movie.get("poster_path"),
            "overview": movie.get("overview") or "",
        }
        for movie in search_movies(query)[:5]
    ]


@app.get(
    "/recommendations/{movie_id}",
    response_model=list[RecommendationResponse],
)
def recommendations(
    movie_id: int = PathParam(gt=0),
    watched_movie_ids: list[int] = Query(default=[], max_length=100),
    session: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
):
    watched_ids = set(watched_movie_ids)
    if user is not None:
        watched_ids.update(
            session.scalars(
                select(WatchedMovie.movie_id).where(WatchedMovie.user_id == user.id)
            ).all()
        )
    # Release the SQLite connection before waiting on an external catalog.
    session.close()
    result = generate_recommendations(movie_id, watched_ids)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Movie not found.",
        )
    return result


@app.post(
    "/watchlist",
    response_model=MovieEntryResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_to_watchlist(
    movie_data: MovieEntryCreate,
    session: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
):
    already_watched = session.scalar(
        select(WatchedMovie).where(
            WatchedMovie.user_id == user.id,
            WatchedMovie.movie_id == movie_data.movie_id,
        )
    )
    if already_watched:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This movie is already marked watched.",
        )

    item = WatchlistItem(
        user_id=user.id,
        movie_id=movie_data.movie_id,
        movie_title=movie_data.movie_title,
        poster_path=movie_data.poster_path,
    )
    session.add(item)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This movie is already in your watchlist.",
        )
    session.refresh(item)
    return item


@app.get("/watchlist", response_model=list[MovieEntryResponse])
def get_watchlist(
    session: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
):
    statement = (
        select(WatchlistItem)
        .where(WatchlistItem.user_id == user.id)
        .order_by(WatchlistItem.added_at.desc(), WatchlistItem.id.desc())
    )
    return session.scalars(statement).all()


@app.delete(
    "/watchlist/{movie_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_watchlist_item(
    movie_id: int = PathParam(gt=0),
    session: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
):
    item = session.scalar(
        select(WatchlistItem).where(
            WatchlistItem.user_id == user.id,
            WatchlistItem.movie_id == movie_id,
        )
    )
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Movie not found in your watchlist.",
        )

    session.delete(item)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post(
    "/watched",
    response_model=WatchedMovieResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_watched_movie(
    movie_data: MovieEntryCreate,
    session: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
):
    existing = session.scalar(
        select(WatchedMovie).where(
            WatchedMovie.user_id == user.id,
            WatchedMovie.movie_id == movie_data.movie_id,
        )
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This movie is already marked watched.",
        )

    item = WatchedMovie(
        user_id=user.id,
        movie_id=movie_data.movie_id,
        movie_title=movie_data.movie_title,
        poster_path=movie_data.poster_path,
    )
    watchlist_item = session.scalar(
        select(WatchlistItem).where(
            WatchlistItem.user_id == user.id,
            WatchlistItem.movie_id == movie_data.movie_id,
        )
    )
    session.add(item)
    if watchlist_item is not None:
        session.delete(watchlist_item)

    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This movie is already marked watched.",
        )
    session.refresh(item)
    return item


@app.get("/watched", response_model=list[WatchedMovieResponse])
def get_watched_movies(
    session: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
):
    statement = (
        select(WatchedMovie)
        .where(WatchedMovie.user_id == user.id)
        .order_by(WatchedMovie.watched_at.desc(), WatchedMovie.id.desc())
    )
    return session.scalars(statement).all()


@app.delete(
    "/watched/{movie_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_watched_movie(
    movie_id: int = PathParam(gt=0),
    session: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
):
    item = session.scalar(
        select(WatchedMovie).where(
            WatchedMovie.user_id == user.id,
            WatchedMovie.movie_id == movie_id,
        )
    )
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Movie not found in your watched list.",
        )

    session.delete(item)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post("/watched/{movie_id}/restore", response_model=MovieEntryResponse)
def restore_to_watchlist(
    movie_id: int = PathParam(gt=0),
    session: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
):
    """Move the film back in one transaction, including its original poster."""
    watched = session.scalar(
        select(WatchedMovie).where(
            WatchedMovie.user_id == user.id, WatchedMovie.movie_id == movie_id
        )
    )
    if watched is None:
        raise HTTPException(404, "Movie not found in your watched list.")
    item = WatchlistItem(
        user_id=user.id,
        movie_id=movie_id,
        movie_title=watched.movie_title,
        poster_path=watched.poster_path,
    )
    session.add(item)
    session.delete(watched)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "Your library changed. Please reload the page.")
    session.refresh(item)
    return item


@app.post("/library/import")
def import_library(
    data: LibraryImport,
    session: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
):
    watched = {
        item.movie_id: item
        for item in session.scalars(
            select(WatchedMovie).where(WatchedMovie.user_id == user.id)
        ).all()
    }
    watchlist = {
        item.movie_id: item
        for item in session.scalars(
            select(WatchlistItem).where(WatchlistItem.user_id == user.id)
        ).all()
    }

    for movie in reversed(data.watched):
        if movie.movie_id not in watched:
            watched[movie.movie_id] = WatchedMovie(
                user_id=user.id,
                movie_id=movie.movie_id,
                movie_title=movie.movie_title,
                poster_path=movie.poster_path,
            )
            session.add(watched[movie.movie_id])
        existing_watchlist = watchlist.pop(movie.movie_id, None)
        if existing_watchlist is not None:
            session.delete(existing_watchlist)

    for movie in reversed(data.watchlist):
        if movie.movie_id not in watched and movie.movie_id not in watchlist:
            watchlist[movie.movie_id] = WatchlistItem(
                user_id=user.id,
                movie_id=movie.movie_id,
                movie_title=movie.movie_title,
                poster_path=movie.poster_path,
            )
            session.add(watchlist[movie.movie_id])

    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=409, detail="Library changed. Please retry the import.")
    return {"imported": True}
