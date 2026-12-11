"""Small mesh-CAD foundation: millimetre geometry, placed parts and offline exports."""

from importlib import import_module

__all__ = ["Assembly", "Instance", "Part", "Placement", "VisualRegion"]


def __getattr__(name):
    if name not in __all__:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = ".regions" if name == "VisualRegion" else ".assembly"
    value = getattr(import_module(module, __name__), name)
    globals()[name] = value
    return value
