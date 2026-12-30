"""Test Huckleberry child image entities."""
from unittest.mock import patch

from homeassistant.components.image import async_get_image
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.huckleberry.const import DOMAIN
from custom_components.huckleberry.features.child import _async_read_limited
from huckleberry_api.firebase_types import (
    FirebaseChildDocument,
    FirebaseUserChildRef,
    FirebaseUserDocument,
)

PHOTO_URL = "https://firebasestorage.googleapis.com/v0/b/simpleintervals.appspot.com/o/child.jpg?alt=media"
NEW_PHOTO_URL = "https://firebasestorage.googleapis.com/v0/b/simpleintervals.appspot.com/o/new-child.jpg?alt=media"


def _entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id="test_user_uid",
        data={
            CONF_EMAIL: "test@example.com",
            CONF_PASSWORD: "test_password",
        },
    )


async def test_child_photo_not_exposed_and_served_in_backend(
    hass: HomeAssistant,
    mock_huckleberry_api,
    aioclient_mock,
):
    """Test the photo URL stays private and the image entity serves the bytes."""
    mock_huckleberry_api.get_child.side_effect = lambda child_uid: FirebaseChildDocument(
        childsName="Test Child",
        birthdate="2023-01-01",
        gender="M",
        picture=PHOTO_URL,
    )
    aioclient_mock.get(
        PHOTO_URL,
        content=b"\xff\xd8\xffjpeg-photo",
        headers={"Content-Type": "image/jpeg"},
    )
    entry = _entry()
    entry.add_to_hass(hass)

    with patch(
        "custom_components.huckleberry.HuckleberryAPI",
        return_value=mock_huckleberry_api,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    profile = hass.states.get("sensor.test_child_profile")
    assert profile is not None
    assert "picture" not in profile.attributes
    children = hass.states.get("sensor.huckleberry_children")
    assert children is not None
    assert all("picture" not in child for child in children.attributes["children"])

    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, "child_1")})
    assert device is not None
    assert device.configuration_url is None

    image_entity_id = er.async_get(hass).async_get_entity_id(
        "image", DOMAIN, "child_1_picture"
    )
    assert image_entity_id is not None
    image_state = hass.states.get(image_entity_id)
    assert image_state is not None
    assert image_state.state != "unavailable"
    assert PHOTO_URL not in str(image_state.attributes)

    image = await async_get_image(hass, image_entity_id)
    assert image.content == b"\xff\xd8\xffjpeg-photo"
    assert image.content_type == "image/jpeg"


async def test_child_photo_refreshes_when_picture_changes(
    hass: HomeAssistant,
    mock_huckleberry_api,
    aioclient_mock,
):
    """Test the image entity fetches the new photo after a child update."""
    mock_huckleberry_api.get_child.side_effect = lambda child_uid: FirebaseChildDocument(
        childsName="Test Child",
        birthdate="2023-01-01",
        gender="M",
        picture=PHOTO_URL,
    )
    aioclient_mock.get(
        PHOTO_URL,
        content=b"first-photo",
        headers={"Content-Type": "image/jpeg"},
    )
    aioclient_mock.get(
        NEW_PHOTO_URL,
        content=b"second-photo",
        headers={"Content-Type": "image/png"},
    )
    entry = _entry()
    entry.add_to_hass(hass)

    with patch(
        "custom_components.huckleberry.HuckleberryAPI",
        return_value=mock_huckleberry_api,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    image_entity_id = er.async_get(hass).async_get_entity_id(
        "image", DOMAIN, "child_1_picture"
    )
    assert image_entity_id is not None
    assert (await async_get_image(hass, image_entity_id)).content == b"first-photo"

    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    coordinator._realtime_data["child_1"].child_document = FirebaseChildDocument(
        childsName="Test Child",
        picture=NEW_PHOTO_URL,
    )
    coordinator.async_set_updated_data(dict(coordinator._realtime_data))
    await hass.async_block_till_done()

    image = await async_get_image(hass, image_entity_id)
    assert image.content == b"second-photo"
    assert image.content_type == "image/png"


async def test_child_image_unavailable_without_picture(
    hass: HomeAssistant,
    mock_huckleberry_api,
):
    """Test the image entity exists but stays unavailable without a photo URL."""
    mock_huckleberry_api.get_child.side_effect = lambda child_uid: FirebaseChildDocument(
        childsName="Test Child",
        picture="",
    )
    entry = _entry()
    entry.add_to_hass(hass)

    with patch(
        "custom_components.huckleberry.HuckleberryAPI",
        return_value=mock_huckleberry_api,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    image_entity_id = er.async_get(hass).async_get_entity_id(
        "image", DOMAIN, "child_1_picture"
    )
    assert image_entity_id is not None
    image_state = hass.states.get(image_entity_id)
    assert image_state is not None
    assert image_state.state == "unavailable"


async def test_child_image_unavailable_after_picture_removed(
    hass: HomeAssistant,
    mock_huckleberry_api,
):
    """Test removing the photo in the live child document hides the image."""
    mock_huckleberry_api.get_child.side_effect = lambda child_uid: FirebaseChildDocument(
        childsName="Test Child",
        birthdate="2023-01-01",
        gender="M",
        picture=PHOTO_URL,
    )
    entry = _entry()
    entry.add_to_hass(hass)

    with patch(
        "custom_components.huckleberry.HuckleberryAPI",
        return_value=mock_huckleberry_api,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    image_entity_id = er.async_get(hass).async_get_entity_id(
        "image", DOMAIN, "child_1_picture"
    )
    assert image_entity_id is not None
    assert hass.states.get(image_entity_id).state != "unavailable"

    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    coordinator._realtime_data["child_1"].child_document = FirebaseChildDocument(
        childsName="Test Child",
        picture="",
    )
    coordinator.async_set_updated_data(dict(coordinator._realtime_data))
    await hass.async_block_till_done()

    assert hass.states.get(image_entity_id).state == "unavailable"


async def test_reference_only_picture_survives_live_child_update(
    hass: HomeAssistant,
    mock_huckleberry_api,
    aioclient_mock,
):
    """Test a picture stored only on the user child reference stays available."""
    mock_huckleberry_api.get_user.return_value = FirebaseUserDocument(
        email="test@example.com",
        childList=[
            FirebaseUserChildRef(
                cid="child_1",
                nickname="Test Child",
                picture=PHOTO_URL,
            )
        ],
    )
    mock_huckleberry_api.get_child.side_effect = lambda child_uid: FirebaseChildDocument(
        childsName="Test Child",
        birthdate="2023-01-01",
        gender="M",
        picture="",
    )
    aioclient_mock.get(
        PHOTO_URL,
        content=b"reference-photo",
        headers={"Content-Type": "image/jpeg"},
    )
    entry = _entry()
    entry.add_to_hass(hass)

    with patch(
        "custom_components.huckleberry.HuckleberryAPI",
        return_value=mock_huckleberry_api,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    image_entity_id = er.async_get(hass).async_get_entity_id(
        "image", DOMAIN, "child_1_picture"
    )
    assert image_entity_id is not None
    assert hass.states.get(image_entity_id).state != "unavailable"

    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    coordinator._realtime_data["child_1"].child_document = FirebaseChildDocument(
        childsName="Test Child",
    )
    coordinator.async_set_updated_data(dict(coordinator._realtime_data))
    await hass.async_block_till_done()

    assert hass.states.get(image_entity_id).state != "unavailable"
    assert (await async_get_image(hass, image_entity_id)).content == b"reference-photo"


async def test_child_image_rejects_unsupported_picture_host(
    hass: HomeAssistant,
    mock_huckleberry_api,
):
    """Test photos outside Huckleberry's Firebase Storage hosts are ignored."""
    mock_huckleberry_api.get_child.side_effect = lambda child_uid: FirebaseChildDocument(
        childsName="Test Child",
        birthdate="2023-01-01",
        gender="M",
        picture="https://example.com/photo.jpg",
    )
    entry = _entry()
    entry.add_to_hass(hass)

    with patch(
        "custom_components.huckleberry.HuckleberryAPI",
        return_value=mock_huckleberry_api,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    image_entity_id = er.async_get(hass).async_get_entity_id(
        "image", DOMAIN, "child_1_picture"
    )
    assert image_entity_id is not None
    assert hass.states.get(image_entity_id).state == "unavailable"


class _ChunkedContent:
    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks

    async def iter_chunked(self, size: int):
        for chunk in self._chunks:
            yield chunk


async def test_read_limited_content_accumulates_streamed_chunks():
    """Test a streamed body is read completely instead of stopping at one chunk."""
    content = _ChunkedContent([b"first-", b"second-", b"third"])
    assert await _async_read_limited(content) == b"first-second-third"


async def test_read_limited_content_rejects_oversized_stream(monkeypatch):
    """Test a streamed body exceeding the size limit is rejected."""
    import custom_components.huckleberry.features.child as child_module

    monkeypatch.setattr(child_module, "_MAX_IMAGE_BYTES", 10)
    content = _ChunkedContent([b"123456", b"78901"])
    assert await _async_read_limited(content) is None
