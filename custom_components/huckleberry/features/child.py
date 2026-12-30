"""Child-related entities for Huckleberry."""
from __future__ import annotations

import asyncio
import logging
from urllib.parse import urlparse

from aiohttp import ClientError, StreamReader
from homeassistant.components.image import Image, ImageEntity
from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .. import HuckleberryDataUpdateCoordinator
from ..const import children_sensor_unique_id
from ..entity import HuckleberryBaseEntity
from ..models import HuckleberryChildProfile, children_sensor_attributes

_LOGGER = logging.getLogger(__name__)
_ALLOWED_PICTURE_HOSTS = frozenset(
    {"firebasestorage.googleapis.com", "storage.googleapis.com"}
)
_IMAGE_TIMEOUT_SECONDS = 10
_MAX_IMAGE_BYTES = 5 * 1024 * 1024


def _valid_picture_url(value: str | None) -> str | None:
    """Return a supported Huckleberry photo URL or None."""
    if not value:
        return None

    normalized = value.strip()
    if not normalized:
        return None

    parsed = urlparse(normalized)
    if (
        parsed.scheme != "https"
        or parsed.hostname not in _ALLOWED_PICTURE_HOSTS
    ):
        return None

    return normalized


async def _async_read_limited(content: StreamReader) -> bytes | None:
    """Read a complete response body while enforcing the image size limit."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in content.iter_chunked(64 * 1024):
        size += len(chunk)
        if size > _MAX_IMAGE_BYTES:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def build_child_sensors(
    coordinator: HuckleberryDataUpdateCoordinator,
    children: list[HuckleberryChildProfile],
    entry_id: str,
) -> list[SensorEntity]:
    """Build child profile sensors."""
    entities: list[SensorEntity] = [
        HuckleberryChildrenSensor(coordinator, children, entry_id)
    ]
    for child in children:
        entities.append(HuckleberryChildProfileSensor(coordinator, child))
    return entities


def build_child_images(
    hass: HomeAssistant,
    coordinator: HuckleberryDataUpdateCoordinator,
    children: list[HuckleberryChildProfile],
) -> list[ImageEntity]:
    """Build child profile image entities."""
    return [
        HuckleberryChildImage(hass, coordinator, child) for child in children
    ]


class HuckleberryChildrenSensor(CoordinatorEntity, SensorEntity):
    """Sensor showing children information."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:account-child"
    _attr_translation_key = "children"

    def __init__(
        self,
        coordinator: HuckleberryDataUpdateCoordinator,
        children: list[HuckleberryChildProfile],
        entry_id: str,
    ) -> None:
        super().__init__(coordinator)
        self._children = children
        self._attr_unique_id = children_sensor_unique_id(entry_id)

    @property
    def native_value(self):
        """Return the count of children."""
        return len(self._children)

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        """Return entity specific state attributes."""
        return children_sensor_attributes(self._children)

    @property
    def available(self) -> bool:
        """Return True if entity is available."""
        return self.coordinator.last_update_success


class HuckleberryChildProfileSensor(HuckleberryBaseEntity, SensorEntity):
    """Sensor showing individual child profile information."""

    _attr_icon = "mdi:account"
    _attr_translation_key = "profile"

    def __init__(
        self,
        coordinator: HuckleberryDataUpdateCoordinator,
        child: HuckleberryChildProfile,
    ) -> None:
        super().__init__(coordinator, child)
        self._attr_unique_id = f"{self.child_uid}_profile"

    @property
    def native_value(self):
        """Return the child's name as the state."""
        return self.child_name

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        """Return child profile attributes."""
        return self._child.as_attributes()


class HuckleberryChildImage(HuckleberryBaseEntity, ImageEntity):
    """Image entity that serves the child's Huckleberry profile photo."""

    _attr_translation_key = "picture"

    def __init__(
        self,
        hass: HomeAssistant,
        coordinator: HuckleberryDataUpdateCoordinator,
        child: HuckleberryChildProfile,
    ) -> None:
        HuckleberryBaseEntity.__init__(self, coordinator, child)
        ImageEntity.__init__(self, hass, verify_ssl=True)
        self._attr_unique_id = f"{self.child_uid}_picture"
        self._saw_live_picture = False
        self._picture_url = _valid_picture_url(self._current_picture())
        if self._picture_url is not None:
            self._attr_image_last_updated = dt_util.utcnow()

    def _current_picture(self) -> str | None:
        """Return the latest picture URL from live state or the initial profile."""
        document = self.coordinator.get_child_document(self.child_uid)
        if document is None:
            return self._child.picture
        if document.picture:
            self._saw_live_picture = True
            return document.picture
        if (
            not self._saw_live_picture
            and not self._child.document.picture
        ):
            return self._child.reference.picture
        return None

    @property
    def available(self) -> bool:
        """Return True when a valid picture URL is available."""
        return super().available and self._picture_url is not None

    @callback
    def _handle_coordinator_update(self) -> None:
        """Invalidate the cached image when the profile picture changes."""
        new_url = _valid_picture_url(self._current_picture())
        if new_url != self._picture_url:
            self._picture_url = new_url
            self._cached_image = None
            self._attr_image_last_updated = (
                dt_util.utcnow() if new_url is not None else None
            )
        super()._handle_coordinator_update()

    async def async_image(self) -> bytes | None:
        """Fetch the profile photo in the backend."""
        if self._cached_image is not None:
            return self._cached_image.content
        picture_url = self._picture_url
        if picture_url is None:
            return None

        try:
            async with asyncio.timeout(_IMAGE_TIMEOUT_SECONDS):
                async with async_get_clientsession(self.hass).get(
                    picture_url
                ) as response:
                    response.raise_for_status()
                    content = await _async_read_limited(response.content)
                    content_type = (
                        response.headers.get("Content-Type", "")
                        .split(";", 1)[0]
                        .strip()
                        .lower()
                    )
        except (ClientError, TimeoutError) as err:
            _LOGGER.warning(
                "Failed to fetch Huckleberry child picture: %s",
                type(err).__name__,
            )
            return None

        if picture_url != self._picture_url:
            return None
        if content is None:
            _LOGGER.warning("Huckleberry child picture exceeds size limit")
            return None
        if not content_type.startswith("image/"):
            _LOGGER.warning(
                "Huckleberry child picture has unsupported content type: %s",
                content_type,
            )
            return None

        self._attr_content_type = content_type
        self._cached_image = Image(content=content, content_type=content_type)
        return content
