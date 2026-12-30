"""Test Huckleberry component setup."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import aiohttp
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.huckleberry import HuckleberryDataUpdateCoordinator
from custom_components.huckleberry.const import children_sensor_unique_id, DOMAIN

async def test_setup_entry(hass: HomeAssistant, mock_huckleberry_api):
    """Test setting up the integration."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_EMAIL: "test@example.com",
            CONF_PASSWORD: "test_password",
        },
    )
    entry.add_to_hass(hass)

    with patch(
        "custom_components.huckleberry.HuckleberryAPI",
        return_value=mock_huckleberry_api,
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state.value == "loaded"
    assert len(hass.states.async_all()) > 0




def _client_response_error(
    status: int, message: str = "Bad Request"
) -> aiohttp.ClientResponseError:
    return aiohttp.ClientResponseError(
        request_info=aiohttp.RequestInfo(
            url="https://example.com",
            method="POST",
            headers={},
            real_url="https://example.com",
        ),
        history=(),
        status=status,
        message=message,
    )


def _entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id="test_user_uid",
        data={
            CONF_EMAIL: "test@example.com",
            CONF_PASSWORD: "test_password",
        },
    )


async def test_setup_entry_auth_failed_starts_reauth(
    hass: HomeAssistant, mock_huckleberry_api
):
    """Test rejected credentials start reauthentication."""
    entry = _entry()
    entry.add_to_hass(hass)
    mock_huckleberry_api.authenticate.side_effect = _client_response_error(400)

    with patch(
        "custom_components.huckleberry.HuckleberryAPI",
        return_value=mock_huckleberry_api,
    ):
        assert not await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert any(flow["context"]["source"] == config_entries.SOURCE_REAUTH for flow in flows)


async def test_setup_entry_connection_error_retries(
    hass: HomeAssistant, mock_huckleberry_api
):
    """Test transient connection failures leave the entry ready for retry."""
    entry = _entry()
    entry.add_to_hass(hass)
    mock_huckleberry_api.authenticate.side_effect = aiohttp.ClientConnectionError(
        "offline"
    )

    with patch(
        "custom_components.huckleberry.HuckleberryAPI",
        return_value=mock_huckleberry_api,
    ):
        assert not await hass.config_entries.async_setup(entry.entry_id)

    assert entry.state is ConfigEntryState.SETUP_RETRY
    entry.async_cancel_retry_setup()


async def test_setup_entry_listener_failure_retries(
    hass: HomeAssistant, mock_huckleberry_api
):
    """Test listener setup failures are mapped to a retryable setup error."""
    entry = _entry()
    entry.add_to_hass(hass)

    with patch(
        "custom_components.huckleberry.HuckleberryAPI",
        return_value=mock_huckleberry_api,
    ), patch.object(
        HuckleberryDataUpdateCoordinator,
        "async_setup_listeners",
        side_effect=aiohttp.ClientConnectionError("listener offline"),
    ):
        assert not await hass.config_entries.async_setup(entry.entry_id)

    assert entry.state is ConfigEntryState.SETUP_RETRY
    mock_huckleberry_api.stop_all_listeners.assert_awaited_once()
    entry.async_cancel_retry_setup()


async def test_runtime_auth_failure_starts_reauth(
    hass: HomeAssistant, mock_huckleberry_api
):
    """Test auth rejections while running start reauthentication."""
    entry = _entry()
    entry.add_to_hass(hass)

    with patch(
        "custom_components.huckleberry.HuckleberryAPI",
        return_value=mock_huckleberry_api,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    mock_huckleberry_api.ensure_session.side_effect = _client_response_error(400)
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert any(flow["context"]["source"] == config_entries.SOURCE_REAUTH for flow in flows)


async def test_migrate_entry_clears_legacy_photo_and_unique_id(
    hass: HomeAssistant, mock_huckleberry_api
):
    """Test migration clears stored photo URLs and scopes the children sensor ID."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=1,
        unique_id="test_user_uid",
        data={
            CONF_EMAIL: "test@example.com",
            CONF_PASSWORD: "test_password",
        },
    )
    entry.add_to_hass(hass)

    device_registry = dr.async_get(hass)
    entity_registry = er.async_get(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "child_1")},
        manufacturer="Huckleberry",
        name="Test Child",
        configuration_url="https://example.com/child.jpg",
    )
    legacy_entity = entity_registry.async_get_or_create(
        "sensor",
        DOMAIN,
        "huckleberry_children",
        config_entry=entry,
        device_id=device.id,
        original_name="Huckleberry Children",
        suggested_object_id="huckleberry_children",
    )

    with patch(
        "custom_components.huckleberry.HuckleberryAPI",
        return_value=mock_huckleberry_api,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.version == 2
    migrated_entity = entity_registry.async_get(legacy_entity.entity_id)
    assert migrated_entity is not None
    assert migrated_entity.unique_id == children_sensor_unique_id(entry.entry_id)
    migrated_device = device_registry.async_get(device.id)
    assert migrated_device is not None
    assert migrated_device.configuration_url is None


async def test_coordinator_shutdown_closes_snapshot_listener_client(
    hass: HomeAssistant,
    mock_huckleberry_api,
):
    """Test listener transport is closed even though stop_all_listeners clears it."""
    entry = _entry()
    entry.add_to_hass(hass)

    with patch(
        "custom_components.huckleberry.HuckleberryAPI",
        return_value=mock_huckleberry_api,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    close_transport = AsyncMock()
    listener_client = SimpleNamespace(
        _firestore_api=SimpleNamespace(
            transport=SimpleNamespace(close=close_transport)
        )
    )
    mock_huckleberry_api._listener_client = listener_client

    async def _stop_listeners() -> None:
        mock_huckleberry_api._listener_client = None

    mock_huckleberry_api.stop_all_listeners.side_effect = _stop_listeners
    await coordinator.async_shutdown()

    close_transport.assert_awaited_once()


async def test_setup_entry_throttled_login_retries(
    hass: HomeAssistant, mock_huckleberry_api
):
    """Test Firebase login throttling is retried instead of starting reauth."""
    entry = _entry()
    entry.add_to_hass(hass)
    mock_huckleberry_api.authenticate.side_effect = _client_response_error(
        400,
        'Authentication failed with HTTP 400 Bad Request: {"error":{"message":"TOO_MANY_ATTEMPTS_TRY_LATER"}}',
    )

    with patch(
        "custom_components.huckleberry.HuckleberryAPI",
        return_value=mock_huckleberry_api,
    ):
        assert not await hass.config_entries.async_setup(entry.entry_id)

    assert entry.state is ConfigEntryState.SETUP_RETRY
    entry.async_cancel_retry_setup()
