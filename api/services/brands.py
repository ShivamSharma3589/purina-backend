"""Brand canonicalisation maps — port of `app/services/brands.py`."""
from __future__ import annotations

_NESTLE_BRANDS: frozenset[str] = frozenset([
    "Nescafé", "Nespresso", "KitKat", "Milkybar", "Felix", "Purina", "NAN",
    "San Pellegrino", "Perrier", "Nesquik", "Maggi", "Nestlé Health Science",
    "Lion", "Nestlé",
])

_BRAND_MAP: dict[str, str] = {
    "nescafe": "Nescafé",
    "nespresso": "Nespresso",
    "kitkat": "KitKat",
    "milkybar": "Milkybar",
    "felix": "Felix",
    "purina": "Purina",
    "nan": "NAN",
    "maggi": "Maggi",
    "lion": "Lion",
}


def nestle_brands() -> list[str]:
    return list(_NESTLE_BRANDS)


def canonical_brand(slug: str | None) -> str | None:
    if not slug:
        return None
    return _BRAND_MAP.get(slug.lower(), slug)
