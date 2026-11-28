"""Shared API schemas."""

from pydantic import BaseModel


class Page[T](BaseModel):
    """A page of results with the total count before limit/offset."""

    items: list[T]
    total: int
    limit: int
    offset: int
