import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RecommendationResponse(BaseModel):
    id: int
    title: str
    score: int
    reasons: list[str]
    poster_path: str | None = None
    release_date: str = ""
    source: Literal["ai", "metadata"] = "ai"


class MovieSearchResponse(BaseModel):
    id: int
    title: str
    release_date: str
    poster_path: str | None = None
    overview: str = ""


class MovieEntryCreate(BaseModel):
    movie_id: int = Field(gt=0)
    movie_title: str = Field(min_length=1, max_length=255)
    poster_path: str | None = Field(default=None, max_length=500)

    @field_validator("movie_title")
    @classmethod
    def title_must_not_be_blank(cls, value: str) -> str:
        title = value.strip()
        if not title:
            raise ValueError("Movie title must not be blank")
        return title


class MovieEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    movie_id: int
    movie_title: str
    poster_path: str | None
    added_at: datetime


class WatchedMovieResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    movie_id: int
    movie_title: str
    poster_path: str | None
    watched_at: datetime


class AccountCredentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
            raise ValueError("Enter a valid email address.")
        return normalized


class AccountResponse(BaseModel):
    email: str


class LibraryImport(BaseModel):
    watchlist: list[MovieEntryCreate] = Field(default_factory=list, max_length=100)
    watched: list[MovieEntryCreate] = Field(default_factory=list, max_length=100)
