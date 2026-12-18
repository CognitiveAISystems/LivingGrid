"""Entities: what the world is made of."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Entity:
    """One object in the world: its id, what it is called, and the predicates that hold of it."""

    id: int
    name: str = ""
    predicates: dict[str, Any] = field(default_factory=dict)
