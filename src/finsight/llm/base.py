"""The interface every language-model backend implements.

Agents ask for a *typed* result: they pass a Pydantic model class and get a validated
instance back, or an ``LLMError``. They also pass a structured ``context`` object, which
the offline demo provider uses instead of reading the prompt text.
"""

from __future__ import annotations

from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """The model call failed, was refused, or returned output that did not validate."""


class LLMProvider(Protocol):
    name: str

    async def generate(
        self, *, purpose: str, system: str, prompt: str, schema: type[T], context: BaseModel
    ) -> T: ...
