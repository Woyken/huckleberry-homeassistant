"""Test Huckleberry services."""
from datetime import UTC, datetime, timedelta
from unittest.mock import ANY, AsyncMock, patch
import pytest
import voluptuous as vol
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from custom_components.huckleberry.const import DOMAIN, children_sensor_unique_id
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from huckleberry_api.firebase_types import (
    FirebaseCuratedFoodDocument,
    FirebaseCustomFoodTypeDocument,
    FirebaseMedicationTypeDocument,
    FirebaseSleepCondition,
    FirebaseSleepDetails,
    FirebaseSleepDocumentData,
    FirebaseSleepLocations,
    FirebaseSleepTimerData,
)
from pytest_homeassistant_custom_component.common import MockConfigEntry

async def test_services(hass: HomeAssistant, mock_huckleberry_api):
    """Test all services."""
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

    # Create a device to target
    device_registry = dr.async_get(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "child_1")},
        name="Test Child"
    )

    # Test start_sleep
    await hass.services.async_call(
        DOMAIN, "start_sleep", {"device_id": device.id}, blocking=True
    )
    mock_huckleberry_api.start_sleep.assert_called_with("child_1", start_time=None)

    # Test pause_sleep
    await hass.services.async_call(
        DOMAIN, "pause_sleep", {"device_id": device.id}, blocking=True
    )
    mock_huckleberry_api.pause_sleep.assert_called_with("child_1")

    # Test resume_sleep
    await hass.services.async_call(
        DOMAIN, "resume_sleep", {"device_id": device.id}, blocking=True
    )
    mock_huckleberry_api.resume_sleep.assert_called_with("child_1")

    # Test cancel_sleep
    await hass.services.async_call(
        DOMAIN, "cancel_sleep", {"device_id": device.id}, blocking=True
    )
    mock_huckleberry_api.cancel_sleep.assert_called_with("child_1")

    # Test complete_sleep
    await hass.services.async_call(
        DOMAIN, "complete_sleep", {"device_id": device.id}, blocking=True
    )
    mock_huckleberry_api.complete_sleep.assert_called_with(
        "child_1", start_time=None, end_time=None, details=None
    )

    # Test start_nursing (left)
    await hass.services.async_call(
        DOMAIN, "start_nursing", {"device_id": device.id, "side": "left"}, blocking=True
    )
    mock_huckleberry_api.start_nursing.assert_called_with(
        "child_1", "left", start_time=None
    )

    # Test start_nursing (right)
    await hass.services.async_call(
        DOMAIN, "start_nursing", {"device_id": device.id, "side": "right"}, blocking=True
    )
    mock_huckleberry_api.start_nursing.assert_called_with(
        "child_1", "right", start_time=None
    )

    # Test pause_nursing
    await hass.services.async_call(
        DOMAIN, "pause_nursing", {"device_id": device.id}, blocking=True
    )
    mock_huckleberry_api.pause_nursing.assert_called_with("child_1")

    # Test resume_nursing
    await hass.services.async_call(
        DOMAIN, "resume_nursing", {"device_id": device.id}, blocking=True
    )
    mock_huckleberry_api.resume_nursing.assert_called_with("child_1", None)

    # Test switch_nursing_side
    await hass.services.async_call(
        DOMAIN, "switch_nursing_side", {"device_id": device.id}, blocking=True
    )
    mock_huckleberry_api.switch_nursing_side.assert_called_with("child_1")

    # Test cancel_nursing
    await hass.services.async_call(
        DOMAIN, "cancel_nursing", {"device_id": device.id}, blocking=True
    )
    mock_huckleberry_api.cancel_nursing.assert_called_with("child_1")

    # Test complete_nursing
    await hass.services.async_call(
        DOMAIN, "complete_nursing", {"device_id": device.id}, blocking=True
    )
    mock_huckleberry_api.complete_nursing.assert_called_with(
        "child_1", start_time=None, end_time=None
    )

    # Test log_diaper_pee
    await hass.services.async_call(
        DOMAIN, "log_diaper_pee", {"device_id": device.id, "pee_amount": "medium"}, blocking=True
    )
    mock_huckleberry_api.log_diaper.assert_called_with(
        "child_1",
        start_time=ANY,
        mode="pee",
        pee_amount="medium",
        diaper_rash=False,
        notes=None,
    )

    # Test log_diaper_poo
    await hass.services.async_call(
        DOMAIN, "log_diaper_poo", {"device_id": device.id, "poo_amount": "big", "color": "brown", "consistency": "solid"}, blocking=True
    )
    mock_huckleberry_api.log_diaper.assert_called_with(
        "child_1",
        start_time=ANY,
        mode="poo",
        poo_amount="big",
        color="brown",
        consistency="solid",
        diaper_rash=False,
        notes=None,
    )

    # Test log_diaper_both
    await hass.services.async_call(
        DOMAIN, "log_diaper_both", {"device_id": device.id, "pee_amount": "little", "poo_amount": "medium"}, blocking=True
    )
    mock_huckleberry_api.log_diaper.assert_called_with(
        "child_1",
        start_time=ANY,
        mode="both",
        pee_amount="little",
        poo_amount="medium",
        color=None,
        consistency=None,
        diaper_rash=False,
        notes=None,
    )

    # Test log_diaper_dry
    await hass.services.async_call(
        DOMAIN, "log_diaper_dry", {"device_id": device.id}, blocking=True
    )
    mock_huckleberry_api.log_diaper.assert_called_with(
        "child_1",
        start_time=ANY,
        mode="dry",
        diaper_rash=False,
        notes=None,
    )

    # Test log_potty_pee
    await hass.services.async_call(
        DOMAIN, "log_potty_pee", {"device_id": device.id, "pee_amount": "medium"}, blocking=True
    )
    mock_huckleberry_api.log_potty.assert_called_with(
        "child_1",
        start_time=ANY,
        mode="pee",
        pee_amount="medium",
        how_it_happened="wentPotty",
        notes=None,
    )

    # Test log_potty_poo
    await hass.services.async_call(
        DOMAIN, "log_potty_poo", {"device_id": device.id, "poo_amount": "big", "color": "brown", "consistency": "solid"}, blocking=True
    )
    mock_huckleberry_api.log_potty.assert_called_with(
        "child_1",
        start_time=ANY,
        mode="poo",
        poo_amount="big",
        color="brown",
        consistency="solid",
        how_it_happened="wentPotty",
        notes=None,
    )

    # Test log_potty_both
    await hass.services.async_call(
        DOMAIN, "log_potty_both", {"device_id": device.id, "pee_amount": "little", "poo_amount": "medium"}, blocking=True
    )
    mock_huckleberry_api.log_potty.assert_called_with(
        "child_1",
        start_time=ANY,
        mode="both",
        pee_amount="little",
        poo_amount="medium",
        color=None,
        consistency=None,
        how_it_happened="wentPotty",
        notes=None,
    )

    # Test log_potty_dry
    await hass.services.async_call(
        DOMAIN, "log_potty_dry", {"device_id": device.id}, blocking=True
    )
    mock_huckleberry_api.log_potty.assert_called_with(
        "child_1",
        start_time=ANY,
        mode="dry",
        how_it_happened="satButDry",
        notes=None,
    )

    # Test log_growth
    await hass.services.async_call(
        DOMAIN, "log_growth", {"device_id": device.id, "weight": 10.5, "height": 75.0, "head": 45.0, "units": "metric"}, blocking=True
    )
    mock_huckleberry_api.log_growth.assert_called_with(
        "child_1",
        start_time=ANY,
        weight=10.5,
        height=75.0,
        head=45.0,
        units="metric",
    )

    # Test log_temperature with defaults
    await hass.services.async_call(
        DOMAIN, "log_temperature", {"device_id": device.id, "amount": 37.2}, blocking=True
    )
    mock_huckleberry_api.log_temperature.assert_called_with(
        "child_1",
        start_time=ANY,
        amount=37.2,
        units="C",
        notes=None,
    )

    # Test log_temperature with explicit units, start time, and notes
    await hass.services.async_call(
        DOMAIN,
        "log_temperature",
        {
            "device_id": device.id,
            "amount": 99.1,
            "units": "F",
            "start_time": "2026-01-02T03:04:05+00:00",
            "notes": "Slight fever",
        },
        blocking=True,
    )
    mock_huckleberry_api.log_temperature.assert_called_with(
        "child_1",
        start_time=datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
        amount=99.1,
        units="F",
        notes="Slight fever",
    )

    # A future temperature time is rejected without calling the API
    mock_huckleberry_api.log_temperature.reset_mock()
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "log_temperature",
            {
                "device_id": device.id,
                "amount": 37.2,
                "start_time": "2999-01-01T00:00:00+00:00",
            },
            blocking=True,
        )
    mock_huckleberry_api.log_temperature.assert_not_called()

    # A non-finite amount is rejected without calling the API
    with pytest.raises(Exception):
        await hass.services.async_call(
            DOMAIN,
            "log_temperature",
            {"device_id": device.id, "amount": float("nan")},
            blocking=True,
        )
    mock_huckleberry_api.log_temperature.assert_not_called()

    # Test log_bottle
    await hass.services.async_call(
        DOMAIN, "log_bottle", {"device_id": device.id, "amount": 4.0, "bottle_type": "formula", "units": "oz"}, blocking=True
    )
    mock_huckleberry_api.log_bottle.assert_called_with(
        "child_1",
        start_time=ANY,
        amount=4.0,
        bottle_type="Formula",
        units="oz",
        notes=None,
    )

    # Test log_bottle with app-specific bottle type values
    await hass.services.async_call(
        DOMAIN, "log_bottle", {"device_id": device.id, "amount": 120.0, "bottle_type": "Breast Milk", "units": "ml"}, blocking=True
    )
    mock_huckleberry_api.log_bottle.assert_called_with(
        "child_1",
        start_time=ANY,
        amount=120.0,
        bottle_type="Breast Milk",
        units="ml",
        notes=None,
    )

    # Test log_bottle with an explicit start time
    await hass.services.async_call(
        DOMAIN,
        "log_bottle",
        {
            "device_id": device.id,
            "start_time": "2026-01-02T03:04:05+00:00",
            "amount": 90.0,
            "bottle_type": "formula",
            "units": "ml",
        },
        blocking=True,
    )
    mock_huckleberry_api.log_bottle.assert_called_with(
        "child_1",
        start_time=datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
        amount=90.0,
        bottle_type="Formula",
        units="ml",
        notes=None,
    )

    # Test log_pump
    await hass.services.async_call(
        DOMAIN,
        "log_pump",
        {"device_id": device.id, "total_amount": 150.0, "duration": 15, "duration_unit": "minutes", "units": "ml"},
        blocking=True,
    )
    mock_huckleberry_api.log_pump.assert_called_with(
        "child_1",
        start_time=ANY,
        total_amount=150.0,
        duration=900,
        units="ml",
    )

    # Test log_activity
    await hass.services.async_call(
        DOMAIN,
        "log_activity",
        {"device_id": device.id, "mode": "tummyTime", "duration": 300.0},
        blocking=True,
    )
    mock_huckleberry_api.log_activity.assert_called_with(
        "child_1",
        mode="tummyTime",
        start_time=ANY,
        duration=300.0,
        notes=None,
    )

    # Test log_activity with notes
    await hass.services.async_call(
        DOMAIN,
        "log_activity",
        {"device_id": device.id, "mode": "bath", "notes": "Used lavender soap"},
        blocking=True,
    )
    mock_huckleberry_api.log_activity.assert_called_with(
        "child_1",
        mode="bath",
        start_time=ANY,
        duration=None,
        notes="Used lavender soap",
    )

    # Test log_activity with an explicit start time
    await hass.services.async_call(
        DOMAIN,
        "log_activity",
        {"device_id": device.id, "mode": "tummyTime", "start_time": "2026-01-02T03:04:05+00:00"},
        blocking=True,
    )
    mock_huckleberry_api.log_activity.assert_called_with(
        "child_1",
        mode="tummyTime",
        start_time=datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
        duration=None,
        notes=None,
    )

    # Configure mock food catalogs
    mock_huckleberry_api.list_solids_curated_foods.return_value = [
        FirebaseCuratedFoodDocument(
            id="banana_curated",
            name="Banana",
            source="curated",
            aka=["plantain"],
        ),
        FirebaseCuratedFoodDocument(
            id="apple_curated",
            name="Apple",
            source="curated",
        ),
    ]
    mock_huckleberry_api.list_solids_custom_foods.return_value = [
        FirebaseCustomFoodTypeDocument(
            id="custom_oatmeal_id",
            name="Oatmeal",
            source="custom",
            archived=False,
            created_at="2026-01-01T00:00:00Z",
            updated_at="2026-01-01T00:00:00Z",
            type="solids",
            image="",
        )
    ]

    # Test log_solids - curated food matching (by name and alias)
    await hass.services.async_call(
        DOMAIN,
        "log_solids",
        {"device_id": device.id, "foods": ["Banana", "plantain"]},
        blocking=True,
    )
    call_args = mock_huckleberry_api.log_solids.call_args
    assert call_args.args == ("child_1",)
    assert call_args.kwargs["notes"] == ""
    assert call_args.kwargs["reaction"] is None
    assert len(call_args.kwargs["foods"]) == 2
    assert call_args.kwargs["foods"][0].id == "banana_curated"
    assert call_args.kwargs["foods"][0].name == "Banana"
    assert call_args.kwargs["foods"][0].source == "curated"
    assert call_args.kwargs["foods"][1].id == "banana_curated"
    assert call_args.kwargs["foods"][1].name == "Banana"
    assert call_args.kwargs["foods"][1].source == "curated"
    mock_huckleberry_api.create_solids_custom_food.assert_not_called()

    # Test log_solids - custom food reuse
    await hass.services.async_call(
        DOMAIN,
        "log_solids",
        {"device_id": device.id, "foods": ["oatmeal"]},
        blocking=True,
    )
    call_args = mock_huckleberry_api.log_solids.call_args
    assert len(call_args.kwargs["foods"]) == 1
    assert call_args.kwargs["foods"][0].id == "custom_oatmeal_id"
    assert call_args.kwargs["foods"][0].name == "Oatmeal"
    assert call_args.kwargs["foods"][0].source == "custom"
    mock_huckleberry_api.create_solids_custom_food.assert_not_called()

    # Test log_solids - new custom food creation with lowercase reaction (UI)
    await hass.services.async_call(
        DOMAIN,
        "log_solids",
        {
            "device_id": device.id,
            "foods": ["Dragon Fruit"],
            "notes": "Loved it",
            "reaction": "loved",
        },
        blocking=True,
    )
    mock_huckleberry_api.create_solids_custom_food.assert_called_once_with(
        "child_1", "Dragon Fruit"
    )
    call_args = mock_huckleberry_api.log_solids.call_args
    assert call_args.kwargs["notes"] == "Loved it"
    assert call_args.kwargs["reaction"] == "LOVED"
    assert len(call_args.kwargs["foods"]) == 1
    assert call_args.kwargs["foods"][0].id == "custom_dragon_fruit"
    assert call_args.kwargs["foods"][0].name == "Dragon Fruit"
    assert call_args.kwargs["foods"][0].source == "custom"

    # Test log_solids - empty foods list rejected
    import pytest as _pytest
    with _pytest.raises(Exception):
        await hass.services.async_call(
            DOMAIN,
            "log_solids",
            {"device_id": device.id, "foods": []},
            blocking=True,
        )

async def test_log_medication(hass: HomeAssistant, mock_huckleberry_api):
    """Test log_medication reuses or creates a medicine type before logging."""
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

    device_registry = dr.async_get(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "child_1")},
        name="Test Child",
    )
    mock_huckleberry_api.list_medicine_types.return_value = [
        FirebaseMedicationTypeDocument(
            _id="med_vitamin_d",
            active=True,
            mode="medication",
            name="Vitamin D",
        )
    ]

    # An existing medication is matched case-insensitively and reused
    await hass.services.async_call(
        DOMAIN,
        "log_medication",
        {
            "device_id": device.id,
            "medication": " vitamin d ",
            "amount": 2,
            "units": "drops",
            "notes": "After breakfast",
        },
        blocking=True,
    )
    mock_huckleberry_api.create_medicine_type.assert_not_called()
    call_args = mock_huckleberry_api.log_medicine.call_args
    assert call_args.args == ("child_1",)
    assert call_args.kwargs["medicine_type"].id_ == "med_vitamin_d"
    assert call_args.kwargs["amount"] == 2.0
    assert call_args.kwargs["units"] == "drops"
    assert call_args.kwargs["notes"] == "After breakfast"

    # An unknown medication is created, then logged with the created type
    mock_huckleberry_api.log_medicine.reset_mock()
    await hass.services.async_call(
        DOMAIN,
        "log_medication",
        {"device_id": device.id, "medication": "Paracetamol", "amount": 5},
        blocking=True,
    )
    mock_huckleberry_api.create_medicine_type.assert_called_once_with(
        "child_1", "Paracetamol"
    )
    call_args = mock_huckleberry_api.log_medicine.call_args
    assert call_args.kwargs["medicine_type"].id_ == "med_paracetamol"
    assert call_args.kwargs["amount"] == 5.0
    assert call_args.kwargs["units"] == "ml"
    assert call_args.kwargs["notes"] == ""

    # A blank medication name is rejected before any API call
    mock_huckleberry_api.log_medicine.reset_mock()
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            "log_medication",
            {"device_id": device.id, "medication": "   ", "amount": 1},
            blocking=True,
        )
    mock_huckleberry_api.log_medicine.assert_not_called()

    # A negative dose is rejected before any API call
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            "log_medication",
            {"device_id": device.id, "medication": "Paracetamol", "amount": -1},
            blocking=True,
        )
    mock_huckleberry_api.log_medicine.assert_not_called()


async def test_service_no_target_raises(hass: HomeAssistant, mock_huckleberry_api):
    """Test that calling a service without device_id raises an error."""
    import pytest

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

    # Calling without device_id should raise (schema requires device_id)
    with pytest.raises(Exception):
        await hass.services.async_call(
            DOMAIN, "start_sleep", {}, blocking=True
        )


async def test_log_sleep(hass: HomeAssistant, mock_huckleberry_api):
    """Test log_sleep reads naive times in the configured time zone."""
    await hass.config.async_set_time_zone("Europe/Copenhagen")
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

    device_registry = dr.async_get(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "child_1")},
        name="Test Child"
    )

    # 12:10 wall-clock time in Copenhagen (CEST) is 10:10 UTC
    await hass.services.async_call(
        DOMAIN,
        "log_sleep",
        {
            "device_id": device.id,
            "start_time": "2026-08-28 12:10:00",
            "end_time": "2026-08-28 13:30:00",
            "notes": "Daycare",
        },
        blocking=True,
    )
    call_args = mock_huckleberry_api.log_sleep.call_args
    assert call_args.args == ("child_1",)
    assert call_args.kwargs["start_time"] == datetime(2026, 8, 28, 10, 10, tzinfo=UTC)
    assert call_args.kwargs["end_time"] == datetime(2026, 8, 28, 11, 30, tzinfo=UTC)
    assert call_args.kwargs["details"] == FirebaseSleepDetails(notes="Daycare")

    # An aware time keeps its instant, and no notes means no details
    await hass.services.async_call(
        DOMAIN,
        "log_sleep",
        {
            "device_id": device.id,
            "start_time": "2026-08-28T10:10:00+00:00",
            "end_time": "2026-08-28T11:30:00+00:00",
        },
        blocking=True,
    )
    call_args = mock_huckleberry_api.log_sleep.call_args
    assert call_args.kwargs["start_time"] == datetime(2026, 8, 28, 10, 10, tzinfo=UTC)
    assert call_args.kwargs["end_time"] == datetime(2026, 8, 28, 11, 30, tzinfo=UTC)
    assert call_args.kwargs["details"] is None

    # An end before the start is rejected without calling the API
    mock_huckleberry_api.log_sleep.reset_mock()
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "log_sleep",
            {
                "device_id": device.id,
                "start_time": "2026-08-28 13:30:00",
                "end_time": "2026-08-28 12:10:00",
            },
            blocking=True,
        )
    mock_huckleberry_api.log_sleep.assert_not_called()

    # An end equal to the start is rejected without calling the API
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "log_sleep",
            {
                "device_id": device.id,
                "start_time": "2026-08-28 12:10:00",
                "end_time": "2026-08-28 12:10:00",
            },
            blocking=True,
        )
    mock_huckleberry_api.log_sleep.assert_not_called()

    # An end in the future is rejected without calling the API
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "log_sleep",
            {
                "device_id": device.id,
                "start_time": "2999-01-01 00:00:00",
                "end_time": "2999-01-01 01:00:00",
            },
            blocking=True,
        )
    mock_huckleberry_api.log_sleep.assert_not_called()


async def test_timer_times_and_bottle_notes(hass: HomeAssistant, mock_huckleberry_api):
    """Test explicit times on live timers and bottle notes."""
    await hass.config.async_set_time_zone("Europe/Copenhagen")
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

    device_registry = dr.async_get(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "child_1")},
        name="Test Child"
    )

    # 12:10 wall-clock time in Copenhagen (CEST) is 10:10 UTC
    await hass.services.async_call(
        DOMAIN,
        "start_sleep",
        {
            "device_id": device.id,
            "start_time": "2026-08-28 12:10:00",
        },
        blocking=True,
    )
    mock_huckleberry_api.start_sleep.assert_called_with(
        "child_1",
        start_time=datetime(2026, 8, 28, 10, 10, tzinfo=UTC),
    )

    # A start in the future is rejected without calling the API
    mock_huckleberry_api.start_sleep.reset_mock()
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "start_sleep",
            {
                "device_id": device.id,
                "start_time": "2999-01-01 00:00:00",
            },
            blocking=True,
        )
    mock_huckleberry_api.start_sleep.assert_not_called()

    # A library rejection is translated instead of leaking a ValueError
    mock_huckleberry_api.start_sleep.side_effect = ValueError(
        "start_time must not be after the paused sleep end time"
    )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "start_sleep",
            {
                "device_id": device.id,
                "start_time": "2026-08-28 12:10:00",
            },
            blocking=True,
        )
    mock_huckleberry_api.start_sleep.side_effect = None

    mock_huckleberry_api.get_sleep = AsyncMock(return_value=None)
    await hass.services.async_call(
        DOMAIN,
        "complete_sleep",
        {
            "device_id": device.id,
            "start_time": "2026-08-28 12:10:00",
            "end_time": "2026-08-28 13:30:00",
            "notes": "Daycare",
        },
        blocking=True,
    )
    mock_huckleberry_api.complete_sleep.assert_called_with(
        "child_1",
        start_time=datetime(2026, 8, 28, 10, 10, tzinfo=UTC),
        end_time=datetime(2026, 8, 28, 11, 30, tzinfo=UTC),
        details=FirebaseSleepDetails(notes="Daycare"),
    )

    # An end before the start is rejected without calling the API
    mock_huckleberry_api.complete_sleep.reset_mock()
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "complete_sleep",
            {
                "device_id": device.id,
                "start_time": "2026-08-28 13:30:00",
                "end_time": "2026-08-28 12:10:00",
            },
            blocking=True,
        )
    mock_huckleberry_api.complete_sleep.assert_not_called()

    # An empty notes value clears the timer notes while keeping other details
    sleep_status = FirebaseSleepDocumentData(
        timer=FirebaseSleepTimerData(
            active=True,
            paused=False,
            uuid="test_sleep",
            details=FirebaseSleepDetails(
                startSleepCondition=FirebaseSleepCondition(happy=True),
                sleepLocations=FirebaseSleepLocations(onOwnInBed=True),
            ),
        )
    )
    mock_huckleberry_api.get_sleep = AsyncMock(return_value=sleep_status)
    await hass.services.async_call(
        DOMAIN,
        "complete_sleep",
        {
            "device_id": device.id,
            "notes": "",
        },
        blocking=True,
    )
    mock_huckleberry_api.get_sleep.assert_called_once_with("child_1")
    mock_huckleberry_api.complete_sleep.assert_called_with(
        "child_1",
        start_time=None,
        end_time=None,
        details=FirebaseSleepDetails(
            startSleepCondition=FirebaseSleepCondition(happy=True),
            sleepLocations=FirebaseSleepLocations(onOwnInBed=True),
            notes="",
        ),
    )

    # Times spanning a DST fall-back compare as UTC instants, not wall time
    await hass.services.async_call(
        DOMAIN,
        "complete_sleep",
        {
            "device_id": device.id,
            "start_time": "2025-10-26T02:50:00+02:00",
            "end_time": "2025-10-26T02:10:00+01:00",
        },
        blocking=True,
    )
    call_args = mock_huckleberry_api.complete_sleep.call_args
    assert call_args.args == ("child_1",)
    assert call_args.kwargs["start_time"].astimezone(UTC) == datetime(
        2025, 10, 26, 0, 50, tzinfo=UTC
    )
    assert call_args.kwargs["end_time"].astimezone(UTC) == datetime(
        2025, 10, 26, 1, 10, tzinfo=UTC
    )
    assert call_args.kwargs["details"] is None

    await hass.services.async_call(
        DOMAIN,
        "start_nursing",
        {
            "device_id": device.id,
            "side": "right",
            "start_time": "2026-08-28 12:10:00",
        },
        blocking=True,
    )
    mock_huckleberry_api.start_nursing.assert_called_with(
        "child_1",
        "right",
        start_time=datetime(2026, 8, 28, 10, 10, tzinfo=UTC),
    )

    await hass.services.async_call(
        DOMAIN,
        "complete_nursing",
        {
            "device_id": device.id,
            "start_time": "2026-08-28 12:10:00",
            "end_time": "2026-08-28 12:40:00",
        },
        blocking=True,
    )
    mock_huckleberry_api.complete_nursing.assert_called_with(
        "child_1",
        start_time=datetime(2026, 8, 28, 10, 10, tzinfo=UTC),
        end_time=datetime(2026, 8, 28, 10, 40, tzinfo=UTC),
    )

    await hass.services.async_call(
        DOMAIN,
        "log_bottle",
        {
            "device_id": device.id,
            "amount": 90.0,
            "bottle_type": "formula",
            "units": "ml",
            "notes": "Fussy",
        },
        blocking=True,
    )
    mock_huckleberry_api.log_bottle.assert_called_with(
        "child_1",
        start_time=ANY,
        amount=90.0,
        bottle_type="Formula",
        units="ml",
        notes="Fussy",
    )


async def test_event_start_times(hass: HomeAssistant, mock_huckleberry_api):
    """Test explicit start times on the instant logging services."""
    await hass.config.async_set_time_zone("Europe/Copenhagen")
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

    device_registry = dr.async_get(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "child_1")},
        name="Test Child",
    )

    cases = [
        ("log_diaper_pee", {"pee_amount": "medium"}, "log_diaper"),
        ("log_diaper_poo", {"poo_amount": "big"}, "log_diaper"),
        ("log_diaper_both", {"pee_amount": "little", "poo_amount": "medium"}, "log_diaper"),
        ("log_diaper_dry", {}, "log_diaper"),
        ("log_potty_pee", {"pee_amount": "medium"}, "log_potty"),
        ("log_potty_poo", {"poo_amount": "big"}, "log_potty"),
        ("log_potty_both", {"pee_amount": "little", "poo_amount": "medium"}, "log_potty"),
        ("log_potty_dry", {}, "log_potty"),
        ("log_growth", {"weight": 5.1}, "log_growth"),
        ("log_medication", {"medication": "Paracetamol", "amount": 5}, "log_medicine"),
        ("log_pump", {"total_amount": 100, "duration": 15}, "log_pump"),
        ("log_solids", {"foods": ["Banana"]}, "log_solids"),
        ("log_bottle", {"amount": 120, "bottle_type": "formula"}, "log_bottle"),
        ("log_activity", {"mode": "tummyTime"}, "log_activity"),
    ]

    # 12:10 wall-clock time in Copenhagen (CEST) is 10:10 UTC
    expected_start_time = datetime(2026, 8, 28, 10, 10, tzinfo=UTC)
    for service, data, api_method in cases:
        api_mock = getattr(mock_huckleberry_api, api_method)
        api_mock.reset_mock()
        await hass.services.async_call(
            DOMAIN,
            service,
            {"device_id": device.id, "start_time": "2026-08-28 12:10:00", **data},
            blocking=True,
        )
        assert api_mock.call_args.kwargs["start_time"] == expected_start_time, service

    for service, data, api_method in cases:
        api_mock = getattr(mock_huckleberry_api, api_method)
        api_mock.reset_mock()
        with pytest.raises(ServiceValidationError):
            await hass.services.async_call(
                DOMAIN,
                service,
                {"device_id": device.id, "start_time": "2999-01-01 00:00:00", **data},
                blocking=True,
            )
        api_mock.assert_not_called()


async def test_event_start_time_uses_configured_time_zone(
    hass: HomeAssistant, mock_huckleberry_api
):
    """Test the future check reads naive times in the configured time zone."""
    await hass.config.async_set_time_zone("Europe/Copenhagen")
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

    device_registry = dr.async_get(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "child_1")},
        name="Test Child",
    )

    # A naive wall-clock time one minute ago in Home Assistant's zone. A host
    # running in UTC would read the same value as hours in the future.
    start_time = (dt_util.now() - timedelta(minutes=1)).replace(tzinfo=None)
    await hass.services.async_call(
        DOMAIN,
        "log_diaper_pee",
        {
            "device_id": device.id,
            "pee_amount": "medium",
            "start_time": start_time,
        },
        blocking=True,
    )

    mock_huckleberry_api.log_diaper.assert_called_once()

async def test_services_target_list_and_multiple_accounts(
    hass: HomeAssistant,
    mock_huckleberry_api,
    mock_huckleberry_api_second_account,
):
    """Test target lists and per-entry service routing with two accounts."""
    first_entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="test_user_uid",
        data={
            CONF_EMAIL: "first@example.com",
            CONF_PASSWORD: "test_password",
        },
    )
    second_entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="second_user_uid",
        data={
            CONF_EMAIL: "second@example.com",
            CONF_PASSWORD: "test_password",
        },
    )
    first_entry.add_to_hass(hass)
    second_entry.add_to_hass(hass)

    def _api_for_email(**kwargs):
        if kwargs["email"] == "first@example.com":
            return mock_huckleberry_api
        return mock_huckleberry_api_second_account

    with patch(
        "custom_components.huckleberry.HuckleberryAPI",
        side_effect=_api_for_email,
    ):
        assert await hass.config_entries.async_setup(first_entry.entry_id)
        await hass.async_block_till_done()

    assert first_entry.state.value == "loaded"
    assert second_entry.state.value == "loaded"

    entity_registry = er.async_get(hass)
    assert (
        entity_registry.async_get_entity_id(
            "sensor", DOMAIN, children_sensor_unique_id(first_entry.entry_id)
        )
        is not None
    )
    assert (
        entity_registry.async_get_entity_id(
            "sensor", DOMAIN, children_sensor_unique_id(second_entry.entry_id)
        )
        is not None
    )

    device_registry = dr.async_get(hass)
    first_device = device_registry.async_get_device(
        identifiers={(DOMAIN, "child_1")}
    )
    second_device = device_registry.async_get_device(
        identifiers={(DOMAIN, "other_child")}
    )
    assert first_device is not None
    assert second_device is not None

    await hass.services.async_call(
        DOMAIN,
        "start_sleep",
        target={"device_id": second_device.id},
        blocking=True,
    )
    mock_huckleberry_api_second_account.start_sleep.assert_called_once_with(
        "other_child", start_time=None
    )
    mock_huckleberry_api.start_sleep.assert_not_called()

    await hass.services.async_call(
        DOMAIN,
        "pause_sleep",
        {"device_id": [first_device.id]},
        blocking=True,
    )
    mock_huckleberry_api.pause_sleep.assert_called_once_with("child_1")

    await hass.services.async_call(
        DOMAIN,
        "start_sleep",
        target={"device_id": [first_device.id]},
        blocking=True,
    )
    mock_huckleberry_api.start_sleep.assert_called_once_with(
        "child_1", start_time=None
    )

    assert await hass.config_entries.async_unload(second_entry.entry_id)
    await hass.async_block_till_done()
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "resume_sleep",
            {"device_id": second_device.id},
            blocking=True,
        )


async def test_service_rejects_entry_before_platform_setup_completes(
    hass: HomeAssistant,
    mock_huckleberry_api,
):
    """Test services do not use an entry while platform setup is incomplete."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="test_user_uid",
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

    assert hass.data[DOMAIN][entry.entry_id]["ready"] is True
    device = dr.async_get(hass).async_get_device(
        identifiers={(DOMAIN, "child_1")}
    )
    assert device is not None

    hass.data[DOMAIN][entry.entry_id]["ready"] = False
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "pause_sleep",
            {"device_id": device.id},
            blocking=True,
        )
