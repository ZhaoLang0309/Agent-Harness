"""Immutable local-source and retrieval records."""

from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator

from agent_harness.validation import FrozenModel, NonblankString


class Source(FrozenModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    title: NonblankString
    url: NonblankString
    file: NonblankString
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    kind: Literal["policy", "procedure", "faq"]

    @field_validator("url")
    @classmethod
    def public_link(cls, value: str) -> str:
        url = urlsplit(value)
        if url.scheme not in {"https", "http"} or not url.hostname or url.username or url.password:
            raise ValueError("Source URL must be an HTTP(S) provenance link.")
        return value


class Manifest(FrozenModel):
    version: Literal[1]
    sources: list[Source] = Field(min_length=1, max_length=64)


class Evidence(FrozenModel):
    id: str = Field(pattern=r"^E[0-9a-f]{16}$")
    source_id: NonblankString
    title: NonblankString
    url: NonblankString | None
    version: str
    location: NonblankString
    text: NonblankString


@dataclass(frozen=True)
class Corpus:
    fingerprint: str
    evidence: tuple[Evidence, ...]


@dataclass(frozen=True)
class Hit:
    evidence: Evidence
    score: float
