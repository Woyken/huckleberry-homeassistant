"""Test Huckleberry sensors."""
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest

from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.huckleberry.const import DOMAIN
from huckleberry_api.firebase_types import (
    FirebaseChildDocument,
    FirebaseChildSweetspot,
    FirebaseDiaperDocumentData,
    FirebaseDiaperPrefs,
    FirebaseFeedDocumentData,
    FirebaseFeedPrefs,
    FirebaseHealthDocumentData,
    FirebaseHealthPrefs,
    FirebaseLastBottleData,
    FirebaseLastDiaperData,
    FirebaseLastGrowthData,
    FirebaseLastMedicationData,
    FirebaseLastPottyData,
    FirebaseLastPumpData,
    FirebasePumpDocumentData,
    FirebasePumpPrefs,
)


async def test_sensors(hass: HomeAssistant, mock_huckleberry_api):
    """Test sensors."""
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

    # Get the coordinator
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]

    # Simulate growth and diaper data via typed models
    state = coordinator._realtime_data["child_1"]
    state.health_status = FirebaseHealthDocumentData(
        prefs=FirebaseHealthPrefs(
            lastGrowthEntry=FirebaseLastGrowthData(
                id_="growth-entry",
                type="health",
                mode="growth",
                start=1234567890,
                lastUpdated=1234567890,
                offset=0,
                weight=10.5,
                weightUnits="kg",
                height=75.0,
                heightUnits="cm",
                head=45.0,
                headUnits="hcm",
            ),
        ),
    )
    state.diaper_status = FirebaseDiaperDocumentData(
        prefs=FirebaseDiaperPrefs(
            lastDiaper=FirebaseLastDiaperData(
                mode="pee",
                start=1234567890,
                offset=0,
            ),
            lastPotty=FirebaseLastPottyData(
                mode="poo",
                start=1234567990,
                offset=0,
            ),
        ),
    )
    coordinator.async_set_updated_data(dict(coordinator._realtime_data))
    await hass.async_block_till_done()

    # Check children count sensor
    sensor_state = hass.states.get("sensor.huckleberry_children")
    assert sensor_state.state == "1"
    assert sensor_state.attributes["children"][0]["name"] == "Test Child"

    # Check child profile sensor
    sensor_state = hass.states.get("sensor.test_child_profile")
    assert sensor_state.state == "Test Child"
    assert sensor_state.attributes["birthday"] == "2023-01-01"

    # Check growth sensor
    sensor_state = hass.states.get("sensor.test_child_growth")
    expected_date = datetime.fromtimestamp(1234567890, tz=timezone.utc).isoformat()
    assert sensor_state.state == expected_date
    assert sensor_state.attributes["weight"] == 10.5
    assert sensor_state.attributes["height"] == 75.0

    # Check diaper sensor
    sensor_state = hass.states.get("sensor.test_child_diaper")
    assert sensor_state is not None
    assert sensor_state.state == expected_date
    assert sensor_state.attributes["type"] == "Pee"
    assert sensor_state.attributes["time"] == datetime.fromtimestamp(1234567890, tz=timezone.utc).isoformat()

    # Check potty sensor
    sensor_state = hass.states.get("sensor.test_child_potty")
    assert sensor_state is not None
    assert sensor_state.state == datetime.fromtimestamp(1234567990, tz=timezone.utc).isoformat()
    assert sensor_state.attributes["type"] == "Poo"

async def test_bottle_sensor(hass: HomeAssistant, mock_huckleberry_api):
    """Test bottle sensor."""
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

    # Get the coordinator
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]

    # Simulate bottle data via typed models
    state = coordinator._realtime_data["child_1"]
    state.feed_status = FirebaseFeedDocumentData(
        prefs=FirebaseFeedPrefs(
            lastBottle=FirebaseLastBottleData(
                mode="bottle",
                start=1234567890,
                bottleAmount=120.0,
                bottleUnits="ml",
                bottleType="Formula",
                offset=0,
            ),
        ),
    )
    coordinator.async_set_updated_data(dict(coordinator._realtime_data))
    await hass.async_block_till_done()

    # Check bottle sensor
    sensor_state = hass.states.get("sensor.test_child_bottle")
    assert sensor_state is not None
    assert sensor_state.state == datetime.fromtimestamp(1234567890, tz=timezone.utc).isoformat()
    assert sensor_state.attributes["amount"] == 120.0
    assert sensor_state.attributes["units"] == "ml"
    assert sensor_state.attributes["type"] == "Formula"
    assert sensor_state.attributes["time"] == datetime.fromtimestamp(1234567890, tz=timezone.utc).isoformat()


@pytest.mark.parametrize("multientry_key", [None, "medication-batch-entry"])
async def test_medication_sensor(hass: HomeAssistant, mock_huckleberry_api, multientry_key):
    """Test the latest medication sensor exposes dose metadata."""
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

    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    state = coordinator._realtime_data["child_1"]
    state.health_status = FirebaseHealthDocumentData(
        prefs=FirebaseHealthPrefs(
            lastMedication=FirebaseLastMedicationData.model_validate(
                {
                    "_id": "medication-entry",
                    "type": "health",
                    "isNight": False,
                    "multientry_key": multientry_key,
                    "mode": "medication",
                    "start": 1234567890,
                    "lastUpdated": 1234567890,
                    "offset": 0,
                    "medication_id": "vitamin-k-d",
                    "medication_name": "Vitamin K-D",
                    "amount": 0.08,
                    "units": "ml",
                    "notes": "Morning dose",
                }
            ),
        ),
    )
    coordinator.async_set_updated_data(dict(coordinator._realtime_data))
    await hass.async_block_till_done()

    sensor_state = hass.states.get("sensor.test_child_medication")
    assert sensor_state is not None
    assert sensor_state.state == datetime.fromtimestamp(1234567890, tz=timezone.utc).isoformat()
    assert sensor_state.attributes["medication_id"] == "vitamin-k-d"
    assert sensor_state.attributes["medication_name"] == "Vitamin K-D"
    assert sensor_state.attributes["amount"] == 0.08
    assert sensor_state.attributes["units"] == "ml"
    assert sensor_state.attributes["notes"] == "Morning dose"


async def test_entities_setup_with_blank_child_picture(hass: HomeAssistant, mock_huckleberry_api):
    """Test entities are created when the child picture URL is blank."""
    mock_huckleberry_api.get_child.return_value = FirebaseChildDocument(
        childsName="Test Child",
        birthdate="2023-01-01",
        gender="M",
        picture="",
    )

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
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert hass.states.get("switch.test_child_sleep_timer") is not None
    assert hass.states.get("sensor.test_child_profile") is not None
    assert hass.states.get("calendar.test_child_events") is not None


async def test_sweetspot_sensor_state_and_attributes(
    hass: HomeAssistant, mock_huckleberry_api
):
    """Test enabled sweetspot sensor follows selected nap-day mode."""
    mock_huckleberry_api.get_child = AsyncMock(
        return_value=FirebaseChildDocument(
            childsName="Test Child",
            birthdate="2023-01-01",
            gender="M",
        )
    )

    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_EMAIL: "test@example.com",
            CONF_PASSWORD: "test_password",
        },
    )
    entry.add_to_hass(hass)

    entity_registry = er.async_get(hass)
    entity_registry.async_get_or_create(
        "sensor",
        DOMAIN,
        "child_1_sweetspot",
        config_entry=entry,
        disabled_by=None,
        original_name="Sweetspot",
        suggested_object_id="test_child_sweetspot",
    )

    with patch(
        "custom_components.huckleberry.HuckleberryAPI",
        return_value=mock_huckleberry_api,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    future_zero = int((datetime.now(tz=timezone.utc) + timedelta(hours=3)).timestamp())
    future_one = int((datetime.now(tz=timezone.utc) + timedelta(hours=1)).timestamp())
    future_two = int((datetime.now(tz=timezone.utc) + timedelta(hours=2)).timestamp())

    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    coordinator._realtime_data["child_1"].child_document = FirebaseChildDocument(
        childsName="Test Child",
        birthdate="2023-01-01",
        gender="M",
        sweetspot=FirebaseChildSweetspot(
            selectedNapDay=0,
            sweetSpotTimes={"0": future_zero, "1": future_two, "2": future_one},
        ),
    )
    coordinator.async_set_updated_data(dict(coordinator._realtime_data))
    await hass.async_block_till_done()

    sensor_state = hass.states.get("sensor.test_child_sweetspot")
    assert sensor_state is not None
    assert sensor_state.state == datetime.fromtimestamp(future_zero, tz=timezone.utc).isoformat()
    assert sensor_state.attributes["selected_nap_day"] == 0
    assert sensor_state.attributes["0_nap_day_time"] == datetime.fromtimestamp(future_zero, tz=timezone.utc).isoformat()
    assert sensor_state.attributes["1_nap_day_time"] == datetime.fromtimestamp(future_two, tz=timezone.utc).isoformat()
    assert sensor_state.attributes["2_nap_day_time"] == datetime.fromtimestamp(future_one, tz=timezone.utc).isoformat()


async def test_sweetspot_sensor_unavailable_when_selected_time_missing(
    hass: HomeAssistant, mock_huckleberry_api
):
    """Test sweetspot sensor is unavailable when selectedNapDay cannot be resolved."""
    mock_huckleberry_api.get_child = AsyncMock(
        return_value=FirebaseChildDocument(
            childsName="Test Child",
            birthdate="2023-01-01",
            gender="M",
        )
    )

    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_EMAIL: "test@example.com",
            CONF_PASSWORD: "test_password",
        },
    )
    entry.add_to_hass(hass)

    entity_registry = er.async_get(hass)
    entity_registry.async_get_or_create(
        "sensor",
        DOMAIN,
        "child_1_sweetspot",
        config_entry=entry,
        disabled_by=None,
        original_name="Sweetspot",
        suggested_object_id="test_child_sweetspot",
    )

    with patch(
        "custom_components.huckleberry.HuckleberryAPI",
        return_value=mock_huckleberry_api,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    future_one = int((datetime.now(tz=timezone.utc) + timedelta(hours=1)).timestamp())

    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    coordinator._realtime_data["child_1"].child_document = FirebaseChildDocument(
        childsName="Test Child",
        birthdate="2023-01-01",
        gender="M",
        sweetspot=FirebaseChildSweetspot(
            selectedNapDay=3,
            sweetSpotTimes={"1": future_one, "2": future_one},
        ),
    )
    coordinator.async_set_updated_data(dict(coordinator._realtime_data))
    await hass.async_block_till_done()

    sensor_state = hass.states.get("sensor.test_child_sweetspot")
    assert sensor_state is not None
    assert sensor_state.state == "unknown"


async def test_sweetspot_sensor_handles_sparse_null_slots(
    hass: HomeAssistant, mock_huckleberry_api
):
    """Test sweetspot payloads with null slot values do not break setup."""
    future_zero = int((datetime.now(tz=timezone.utc) + timedelta(hours=3)).timestamp())
    mock_huckleberry_api.get_child = AsyncMock(
        return_value=FirebaseChildDocument(
            childsName="Test Child",
            birthdate="2023-01-01",
            gender="M",
            sweetspot=FirebaseChildSweetspot(
                selectedNapDay=0,
                sweetSpotTimes={"0": future_zero, "1": None},
            ),
        )
    )

    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_EMAIL: "test@example.com",
            CONF_PASSWORD: "test_password",
        },
    )
    entry.add_to_hass(hass)

    entity_registry = er.async_get(hass)
    entity_registry.async_get_or_create(
        "sensor",
        DOMAIN,
        "child_1_sweetspot",
        config_entry=entry,
        disabled_by=None,
        original_name="Sweetspot",
        suggested_object_id="test_child_sweetspot",
    )

    with patch(
        "custom_components.huckleberry.HuckleberryAPI",
        return_value=mock_huckleberry_api,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    sensor_state = hass.states.get("sensor.test_child_sweetspot")
    assert sensor_state is not None
    assert sensor_state.state == datetime.fromtimestamp(future_zero, tz=timezone.utc).isoformat()
    assert sensor_state.attributes["selected_nap_day"] == 0
    assert sensor_state.attributes["0_nap_day_time"] == datetime.fromtimestamp(future_zero, tz=timezone.utc).isoformat()
    assert "1_nap_day_time" not in sensor_state.attributes

async def test_pumping_sensors(hass: HomeAssistant, mock_huckleberry_api):
    """Test pumping sensors."""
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

    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]

    # Simulate a completed pump session via typed models
    state = coordinator._realtime_data["child_1"]
    state.pump_status = FirebasePumpDocumentData(
        prefs=FirebasePumpPrefs(
            lastPump=FirebaseLastPumpData(
                start=1234567890,
                duration=600,
                entryMode="leftright",
                leftAmount=10.0,
                rightAmount=15.0,
                units="ml",
                offset=0,
            ),
        ),
    )
    coordinator.async_set_updated_data(dict(coordinator._realtime_data))
    await hass.async_block_till_done()

    # Pumping state sensor exposes previous pump session
    sensor_state = hass.states.get("sensor.test_child_pumping")
    assert sensor_state is not None
    assert sensor_state.state == "none"
    expected_date = datetime.fromtimestamp(1234567890, tz=timezone.utc).isoformat()
    assert sensor_state.attributes["previous_start"] == expected_date
    assert sensor_state.attributes["previous_entry_mode"] == "leftright"
    assert sensor_state.attributes["previous_left_amount"] == 10.0
    assert sensor_state.attributes["previous_right_amount"] == 15.0
    assert sensor_state.attributes["previous_total_amount"] == 25.0
    assert sensor_state.attributes["previous_units"] == "ml"
    assert sensor_state.attributes["previous_duration"] == "PT10M"

