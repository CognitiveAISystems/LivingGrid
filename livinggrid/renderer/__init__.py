"""Pictures of the household: `Renderer(palette).render(state, tile)` gives a pygame Surface; `layout` tells what to draw without pygame."""

from importlib import import_module

__all__ = ["Palette", "Renderer", "fit_tile"]
_EXPORTS = {"Palette": ".palette", "Renderer": ".scene", "fit_tile": ".scene"}


def __getattr__(name: str):
    # pygame loads with the first picture asked for, so `layout` and `palette` import without it.
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(import_module(_EXPORTS[name], __name__), name)
