"""Image platform for Huckleberry."""
from __future__ import annotations

from typing import cast

from homeassistant.components.image import ImageEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import HuckleberryEntryData
from .const import DOMAIN
from .features.child import build_child_images


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Huckleberry images."""
    entry_data = cast(HuckleberryEntryData, hass.data[DOMAIN][entry.entry_id])
    entities: list[ImageEntity] = build_child_images(
        hass,
        entry_data["coordinator"],
        entry_data["children"],
    )
    async_add_entities(entities)
