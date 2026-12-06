"""Business models of the portfolio app that are not stored in the database."""

import uuid
from typing import TypedDict


class LineInitial(TypedDict):
    """Initial data of one snapshot line inline in the admin."""

    holding: uuid.UUID
    quantity: str
