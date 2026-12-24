"""Constants for the Huckleberry integration."""
from typing import Final

DOMAIN: Final = "huckleberry"
TIMER_STATE_OPTIONS: Final[tuple[str, ...]] = ("active", "paused", "none")
LEGACY_CHILDREN_SENSOR_UNIQUE_ID: Final = "huckleberry_children"


def children_sensor_unique_id(entry_id: str) -> str:
    """Return the entry-scoped unique ID for the children sensor."""
    return f"{entry_id}_children"
