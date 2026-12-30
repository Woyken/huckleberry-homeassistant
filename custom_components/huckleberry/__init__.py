"""Huckleberry integration for Home Assistant."""
from __future__ import annotations

import asyncio
import inspect
import logging
import math
from datetime import UTC, datetime, timedelta
from typing import Final, Literal, TypedDict, cast, get_args

import voluptuous as vol
from aiohttp import ClientError, ClientResponseError
from google.api_core.exceptions import GoogleAPICallError
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_DEVICE_ID, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryError,
    ConfigEntryNotReady,
    ServiceValidationError,
)
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from huckleberry_api import HuckleberryAPI
from huckleberry_api.firebase_types import (
    ActivityMode,
    BottleType,
    FeedSide,
    FirebaseActivityDocumentData,
    FirebaseChildDocument,
    FirebaseCuratedFoodDocument,
    FirebaseCustomFoodTypeDocument,
    FirebaseDiaperDocumentData,
    FirebaseFeedDocumentData,
    FirebaseHealthDocumentData,
    FirebaseMedicationTypeDocument,
    FirebasePumpDocumentData,
    FirebaseSleepDetails,
    FirebaseSleepDocumentData,
    FirebaseUserDocument,
    MedicationUnits,
    PooColor,
    PooConsistency,
    SolidsReaction,
    TemperatureUnits,
)
from huckleberry_api.models import SolidsFoodReference

from .const import (
    DOMAIN,
    LEGACY_CHILDREN_SENSOR_UNIQUE_ID,
    children_sensor_unique_id,
)
from .models import HuckleberryChildProfile, HuckleberryChildState

_LOGGER = logging.getLogger(__name__)

PLATFORMS: Final[list[Platform]] = [
    Platform.IMAGE,
    Platform.SWITCH,
    Platform.SENSOR,
    Platform.CALENDAR,
]
_DEVICE_ID_SCHEMA: Final = vol.All(
    cv.ensure_list,
    [cv.string],
    vol.Length(min=1, max=1),
)
SERVICE_CHILD_SCHEMA: Final = vol.Schema(
    {
        vol.Required(CONF_DEVICE_ID): _DEVICE_ID_SCHEMA,
    }
)
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


def _is_firebase_throttled(err: ClientResponseError) -> bool:
    """Return True when Firebase reports temporary login throttling."""
    return "TOO_MANY_ATTEMPTS_TRY_LATER" in (err.message or "")


def _is_auth_error(err: Exception) -> bool:
    """Return True when the error means the stored credentials were rejected."""
    if isinstance(err, ClientResponseError):
        if _is_firebase_throttled(err):
            return False
        return err.status in (400, 401, 403)
    if isinstance(err, GoogleAPICallError):
        return err.code in (401, 403)
    return False


def _is_retryable_error(err: Exception) -> bool:
    """Return True when the error is worth retrying later."""
    if isinstance(err, ClientResponseError):
        return (
            _is_firebase_throttled(err)
            or err.status in (408, 429)
            or err.status >= 500
        )
    if isinstance(err, GoogleAPICallError):
        return err.code in (408, 429, 500, 502, 503, 504)
    return isinstance(err, (TimeoutError, ClientError))


def _setup_error(
    err: Exception,
) -> ConfigEntryAuthFailed | ConfigEntryError | ConfigEntryNotReady | None:
    """Map an API error during setup to a Home Assistant config-entry error."""
    if _is_auth_error(err):
        return ConfigEntryAuthFailed("Huckleberry rejected the stored credentials")
    if _is_retryable_error(err):
        return ConfigEntryNotReady(f"Unable to connect to Huckleberry: {err}")
    if isinstance(err, (ClientResponseError, GoogleAPICallError)):
        return ConfigEntryError(f"Huckleberry rejected the request: {err}")
    return None
FEED_SIDE_OPTIONS: Final[tuple[str, ...]] = tuple(
    side for side in get_args(FeedSide) if side != "none"
)
POO_COLOR_OPTIONS: Final[tuple[str, ...]] = tuple(get_args(PooColor))
POO_CONSISTENCY_OPTIONS: Final[tuple[str, ...]] = tuple(get_args(PooConsistency))
BOTTLE_TYPE_LABELS: Final[dict[str, BottleType]] = {
    "formula": "Formula",
    "breast_milk": "Breast Milk",
    "tube_feeding": "Tube Feeding",
    "cow_milk": "Cow Milk",
    "goat_milk": "Goat Milk",
    "soy_milk": "Soy Milk",
    "other": "Other",
}
BOTTLE_TYPE_OPTIONS: Final[tuple[str, ...]] = tuple(BOTTLE_TYPE_LABELS)
BOTTLE_TYPE_LEGACY_OPTIONS: Final[tuple[str, ...]] = tuple(get_args(BottleType))
SOLIDS_REACTION_LABELS: Final[dict[str, SolidsReaction]] = {
    "loved": "LOVED",
    "meh": "MEH",
    "hated": "HATED",
    "allergic": "ALLERGIC",
}
SOLIDS_REACTION_OPTIONS: Final[tuple[str, ...]] = tuple(SOLIDS_REACTION_LABELS)
ACTIVITY_MODE_OPTIONS: Final[tuple[str, ...]] = tuple(get_args(ActivityMode))
TEMPERATURE_UNIT_OPTIONS: Final[tuple[str, ...]] = tuple(get_args(TemperatureUnits))
MEDICATION_UNIT_OPTIONS: Final[tuple[str, ...]] = tuple(get_args(MedicationUnits))
DiaperAmount = Literal["little", "medium", "big"]
GrowthUnits = Literal["metric", "imperial"]
BottleUnits = Literal["ml", "oz"]


class HuckleberryEntryData(TypedDict):
    """Stored config-entry data."""

    api: HuckleberryAPI
    coordinator: "HuckleberryDataUpdateCoordinator"
    children: list[HuckleberryChildProfile]
    ready: bool


async def _async_load_children(api: HuckleberryAPI) -> list[HuckleberryChildProfile]:
    """Load all children for the authenticated user."""
    user = await api.get_user()
    if user is None:
        return []

    return await _async_load_child_profiles(api, user)


async def _async_load_child_profiles(
    api: HuckleberryAPI,
    user: FirebaseUserDocument,
) -> list[HuckleberryChildProfile]:
    """Resolve user child references to full child documents."""
    child_documents = await asyncio.gather(
        *(api.get_child(child_ref.cid) for child_ref in user.childList)
    )

    profiles: list[HuckleberryChildProfile] = []
    for child_ref, child_document in zip(user.childList, child_documents, strict=True):
        if child_document is None:
            _LOGGER.warning("Child document not found for %s", child_ref.cid)
            continue

        profiles.append(
            HuckleberryChildProfile(
                uid=child_ref.cid,
                reference=child_ref,
                document=child_document,
            )
        )

    return profiles


async def _async_prune_orphaned_child_registry_entries(
    hass: HomeAssistant,
    entry: ConfigEntry,
    children: list[HuckleberryChildProfile],
) -> None:
    """Remove stale child entities and devices no longer present upstream."""
    current_child_uids = {child.uid for child in children}
    device_registry = dr.async_get(hass)
    entity_registry = er.async_get(hass)

    for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
        child_identifiers = {
            identifier_value
            for identifier_domain, identifier_value in device.identifiers
            if identifier_domain == DOMAIN
        }
        if not child_identifiers or not child_identifiers.isdisjoint(current_child_uids):
            continue

        _LOGGER.info(
            "Removing orphaned Huckleberry child device %s (%s)",
            device.name_by_user or device.name or device.id,
            ", ".join(sorted(child_identifiers)),
        )

        for entity_entry in er.async_entries_for_device(
            entity_registry,
            device.id,
            include_disabled_entities=True,
        ):
            if entity_entry.config_entry_id == entry.entry_id:
                entity_registry.async_remove(entity_entry.entity_id)

        device_registry.async_remove_device(device.id)


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate old config entries."""
    if entry.version > 2:
        return False

    if entry.version == 1:
        entity_registry = er.async_get(hass)
        new_unique_id = children_sensor_unique_id(entry.entry_id)
        for entity_entry in er.async_entries_for_config_entry(
            entity_registry, entry.entry_id
        ):
            if (
                entity_entry.platform == DOMAIN
                and entity_entry.domain == "sensor"
                and entity_entry.unique_id == LEGACY_CHILDREN_SENSOR_UNIQUE_ID
            ):
                entity_registry.async_update_entity(
                    entity_entry.entity_id,
                    new_unique_id=new_unique_id,
                )

        device_registry = dr.async_get(hass)
        for device in dr.async_entries_for_config_entry(
            device_registry, entry.entry_id
        ):
            if (
                any(domain == DOMAIN for domain, _ in device.identifiers)
                and device.configuration_url is not None
            ):
                device_registry.async_update_device(
                    device.id,
                    configuration_url=None,
                )

        hass.config_entries.async_update_entry(entry, version=2)

    return True


def _resolve_service_target(
    hass: HomeAssistant,
    call: ServiceCall,
) -> tuple[str, HuckleberryEntryData]:
    """Resolve a service call device to its child and loaded config entry."""
    device_ids = call.data.get(CONF_DEVICE_ID)
    if isinstance(device_ids, str):
        device_ids = [device_ids]
    if not isinstance(device_ids, list) or len(device_ids) != 1:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="invalid_child_device",
        )

    device = dr.async_get(hass).async_get(device_ids[0])
    if device is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="invalid_child_device",
        )

    child_uid = next(
        (
            identifier_value
            for identifier_domain, identifier_value in device.identifiers
            if identifier_domain == DOMAIN
        ),
        None,
    )
    if child_uid is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="invalid_child_device",
        )

    domain_data = cast(
        dict[str, HuckleberryEntryData],
        hass.data.get(DOMAIN, {}),
    )
    matches = [
        entry_data
        for entry_id in device.config_entries
        if (entry_data := domain_data.get(entry_id)) is not None
        and entry_data.get("ready")
        and any(child.uid == child_uid for child in entry_data["children"])
    ]
    if len(matches) != 1:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="invalid_child_device",
        )

    return child_uid, matches[0]


def _string_value(value: object) -> str | None:
    """Return a string value when present."""
    return value if isinstance(value, str) else None


def _local_datetime_value(value: object) -> datetime | None:
    """Return a service datetime in the configured time zone."""
    if not isinstance(value, datetime):
        return None
    return dt_util.as_local(value)


def _utc_datetime(value: datetime) -> datetime:
    """Return an aware datetime as a UTC instant for ordering comparisons."""
    return value.astimezone(UTC)


def _feed_side_value(value: object, *, default: FeedSide | None = None) -> FeedSide | None:
    """Return a validated feed-side literal from service data."""
    string_value = _string_value(value)
    if string_value is None:
        return default
    return cast(FeedSide, string_value)


def _diaper_amount_value(value: object) -> DiaperAmount | None:
    """Return a validated diaper amount literal from service data."""
    string_value = _string_value(value)
    return cast(DiaperAmount | None, string_value)


def _poo_color_value(value: object) -> PooColor | None:
    """Return a validated poo color literal from service data."""
    string_value = _string_value(value)
    return cast(PooColor | None, string_value)


def _poo_consistency_value(value: object) -> PooConsistency | None:
    """Return a validated poo consistency literal from service data."""
    string_value = _string_value(value)
    return cast(PooConsistency | None, string_value)


def _growth_units_value(value: object) -> GrowthUnits:
    """Return a validated growth units literal from service data."""
    string_value = _string_value(value)
    if string_value is None:
        return "metric"
    return cast(GrowthUnits, string_value)


def _finite_float(value: float) -> float:
    """Return the value only when it is finite."""
    if not math.isfinite(value):
        raise vol.Invalid("Value must be a finite number")
    return value


def _temperature_units_value(value: object) -> TemperatureUnits:
    """Return a validated temperature units literal from service data."""
    string_value = _string_value(value)
    if string_value is None:
        return "C"
    return cast(TemperatureUnits, string_value)


def _bottle_units_value(value: object) -> BottleUnits:
    """Return a validated bottle units literal from service data."""
    string_value = _string_value(value)
    if string_value is None:
        return "ml"
    return cast(BottleUnits, string_value)


def _medication_units_value(value: object) -> MedicationUnits:
    """Return a validated medication units literal from service data."""
    string_value = _string_value(value)
    if string_value is None:
        return "ml"
    return cast(MedicationUnits, string_value)


def _api_bottle_type(value: str | None) -> BottleType:
    """Normalize bottle type values to the API's expected literals."""
    if value is None:
        return "Formula"

    return BOTTLE_TYPE_LABELS.get(value, cast(BottleType, value))


def _solids_reaction_value(value: object) -> SolidsReaction | None:
    """Return a validated solids reaction literal from service data."""
    string_value = _string_value(value)
    if string_value is None:
        return None
    return SOLIDS_REACTION_LABELS.get(string_value)


def _solids_food_list(value: object) -> list[str]:
    """Coerce service-call foods value to a list of non-empty food names."""
    if not isinstance(value, list) or not value:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="invalid_solids_foods",
        )
    foods: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_solids_foods",
            )
        stripped = item.strip()
        if not stripped:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_solids_foods",
            )
        foods.append(stripped)
    return foods


async def _async_get_curated_foods(
    coordinator: HuckleberryDataUpdateCoordinator,
) -> list[FirebaseCuratedFoodDocument]:
    """Return cached curated foods or fetch from API."""
    if coordinator.curated_foods is not None:
        return coordinator.curated_foods
    try:
        coordinator.curated_foods = await coordinator.api.list_solids_curated_foods()
    except Exception as err:
        _LOGGER.warning("Failed to fetch curated foods catalog: %s", err)
        return []
    return coordinator.curated_foods


async def _async_resolve_solids_food_references(
    api_client: HuckleberryAPI,
    coordinator: HuckleberryDataUpdateCoordinator,
    child_uid: str,
    food_names: list[str],
) -> list[SolidsFoodReference]:
    """Resolve food names to existing or newly created solid food references."""
    curated_foods = await _async_get_curated_foods(coordinator)
    try:
        custom_foods = await api_client.list_solids_custom_foods(child_uid)
    except Exception as err:
        _LOGGER.warning("Failed to list custom foods for child %s: %s", child_uid, err)
        custom_foods = []

    custom_by_name: dict[str, FirebaseCustomFoodTypeDocument] = {
        food.name.strip().casefold(): food
        for food in custom_foods
        if food.name and not food.archived
    }

    curated_by_name: dict[str, FirebaseCuratedFoodDocument] = {}
    curated_by_alias: dict[str, FirebaseCuratedFoodDocument] = {}

    for food in curated_foods:
        if food.name:
            curated_by_name[food.name.strip().casefold()] = food
        if food.aka:
            for alias in food.aka:
                if alias:
                    curated_by_alias[alias.strip().casefold()] = food

    food_refs: list[SolidsFoodReference] = []

    for name in food_names:
        cleaned_name = name.strip()
        name_key = cleaned_name.casefold()

        if name_key in curated_by_name:
            curated_match = curated_by_name[name_key]
            food_refs.append(
                SolidsFoodReference(
                    id=curated_match.id,
                    source="curated",
                    name=curated_match.name,
                    amount="",
                )
            )
            continue

        if name_key in curated_by_alias:
            curated_match = curated_by_alias[name_key]
            food_refs.append(
                SolidsFoodReference(
                    id=curated_match.id,
                    source="curated",
                    name=curated_match.name,
                    amount="",
                )
            )
            continue

        if name_key in custom_by_name:
            custom_match = custom_by_name[name_key]
            food_refs.append(
                SolidsFoodReference(
                    id=custom_match.id,
                    source="custom",
                    name=custom_match.name,
                    amount="",
                )
            )
            continue

        created_food = await api_client.create_solids_custom_food(child_uid, cleaned_name)
        custom_by_name[name_key] = created_food
        food_refs.append(
            SolidsFoodReference(
                id=created_food.id,
                source="custom",
                name=created_food.name,
                amount="",
            )
        )

    return food_refs


async def _async_resolve_medicine_type(
    api_client: HuckleberryAPI,
    child_uid: str,
    medication_name: str,
) -> FirebaseMedicationTypeDocument:
    """Return the child's medicine type for a name, creating it when missing."""
    medicine_types = await api_client.list_medicine_types(child_uid)
    name_key = medication_name.casefold()
    for medicine_type in medicine_types:
        if medicine_type.name.strip().casefold() == name_key:
            return medicine_type

    return await api_client.create_medicine_type(child_uid, medication_name)


_START_TIME_FIELDS: Final[dict[object, object]] = {
    vol.Optional("start_time"): cv.datetime,
}
_TIMER_FIELDS: Final[dict[object, object]] = {
    vol.Optional("start_time"): cv.datetime,
    vol.Optional("end_time"): cv.datetime,
}
_NOTES_FIELDS: Final[dict[object, object]] = {
    vol.Optional("notes"): cv.string,
}
_SIDE_FIELDS: Final[dict[object, object]] = {
    vol.Optional("side"): vol.In(FEED_SIDE_OPTIONS),
}
_SLEEP_LOG_FIELDS: Final[dict[object, object]] = {
    vol.Required("start_time"): cv.datetime,
    vol.Required("end_time"): cv.datetime,
    **_NOTES_FIELDS,
}
_DIAPER_FIELDS: Final[dict[object, object]] = {
    vol.Optional("pee_amount"): vol.In(("little", "medium", "big")),
    vol.Optional("poo_amount"): vol.In(("little", "medium", "big")),
    vol.Optional("color"): vol.In(POO_COLOR_OPTIONS),
    vol.Optional("consistency"): vol.In(POO_CONSISTENCY_OPTIONS),
    vol.Optional("diaper_rash", default=False): cv.boolean,
    **_NOTES_FIELDS,
}
_POTTY_FIELDS: Final[dict[object, object]] = {
    vol.Optional("pee_amount"): vol.In(("little", "medium", "big")),
    vol.Optional("poo_amount"): vol.In(("little", "medium", "big")),
    vol.Optional("color"): vol.In(POO_COLOR_OPTIONS),
    vol.Optional("consistency"): vol.In(POO_CONSISTENCY_OPTIONS),
    vol.Optional("how_it_happened"): vol.In(["wentPotty", "accident", "satButDry"]),
    **_NOTES_FIELDS,
}
_GROWTH_FIELDS: Final[dict[object, object]] = {
    vol.Optional("weight"): vol.Coerce(float),
    vol.Optional("height"): vol.Coerce(float),
    vol.Optional("head"): vol.Coerce(float),
    vol.Optional("units", default="metric"): vol.In(("metric", "imperial")),
}
_MEDICATION_FIELDS: Final[dict[object, object]] = {
    vol.Required("medication"): vol.All(cv.string, str.strip, vol.Length(min=1)),
    vol.Required("amount"): vol.All(vol.Coerce(float), _finite_float, vol.Range(min=0)),
    vol.Optional("units", default="ml"): vol.In(MEDICATION_UNIT_OPTIONS),
    **_NOTES_FIELDS,
}
_TEMPERATURE_FIELDS: Final[dict[object, object]] = {
    vol.Required("amount"): vol.All(vol.Coerce(float), _finite_float),
    vol.Optional("units", default="C"): vol.In(TEMPERATURE_UNIT_OPTIONS),
    vol.Optional("start_time"): cv.datetime,
    **_NOTES_FIELDS,
}
_BOTTLE_FIELDS: Final[dict[object, object]] = {
    vol.Optional("start_time"): cv.datetime,
    vol.Required("amount"): vol.Coerce(float),
    vol.Required("bottle_type"): vol.In(
        BOTTLE_TYPE_OPTIONS + BOTTLE_TYPE_LEGACY_OPTIONS
    ),
    vol.Optional("units", default="ml"): vol.In(("ml", "oz")),
    **_NOTES_FIELDS,
}
_PUMP_FIELDS: Final[dict[object, object]] = {
    vol.Required("total_amount"): vol.Coerce(float),
    vol.Required("duration"): vol.Coerce(int),
    vol.Optional("duration_unit", default="minutes"): vol.In(("minutes", "seconds")),
    vol.Optional("units", default="ml"): vol.In(("ml", "oz")),
}
_ACTIVITY_FIELDS: Final[dict[object, object]] = {
    vol.Required("mode"): vol.In(ACTIVITY_MODE_OPTIONS),
    vol.Optional("duration"): vol.Coerce(float),
    **_NOTES_FIELDS,
}
_SOLIDS_FIELDS: Final[dict[object, object]] = {
    vol.Required("foods"): list,
    **_NOTES_FIELDS,
    vol.Optional("reaction"): vol.In(SOLIDS_REACTION_OPTIONS),
}


def _service_schema(*field_groups: dict[object, object]) -> vol.Schema:
    """Build a service schema with the shared child target field."""
    schema: dict[object, object] = {vol.Required(CONF_DEVICE_ID): _DEVICE_ID_SCHEMA}
    for fields in field_groups:
        schema.update(fields)
    return vol.Schema(schema)


SERVICE_START_SLEEP_SCHEMA: Final = _service_schema(_START_TIME_FIELDS)
SERVICE_COMPLETE_SLEEP_SCHEMA: Final = _service_schema(_TIMER_FIELDS, _NOTES_FIELDS)
SERVICE_LOG_SLEEP_SCHEMA: Final = _service_schema(_SLEEP_LOG_FIELDS)
SERVICE_START_NURSING_SCHEMA: Final = _service_schema(_SIDE_FIELDS, _START_TIME_FIELDS)
SERVICE_RESUME_NURSING_SCHEMA: Final = _service_schema(_SIDE_FIELDS)
SERVICE_COMPLETE_NURSING_SCHEMA: Final = _service_schema(_TIMER_FIELDS)
SERVICE_DIAPER_SCHEMA: Final = _service_schema(_DIAPER_FIELDS, _START_TIME_FIELDS)
SERVICE_POTTY_SCHEMA: Final = _service_schema(_POTTY_FIELDS, _START_TIME_FIELDS)
SERVICE_LOG_GROWTH_SCHEMA: Final = _service_schema(_GROWTH_FIELDS, _START_TIME_FIELDS)
SERVICE_LOG_TEMPERATURE_SCHEMA: Final = _service_schema(_TEMPERATURE_FIELDS)
SERVICE_LOG_MEDICATION_SCHEMA: Final = _service_schema(_MEDICATION_FIELDS, _START_TIME_FIELDS)
SERVICE_LOG_BOTTLE_SCHEMA: Final = _service_schema(_BOTTLE_FIELDS)
SERVICE_LOG_PUMP_SCHEMA: Final = _service_schema(_PUMP_FIELDS, _START_TIME_FIELDS)
SERVICE_LOG_ACTIVITY_SCHEMA: Final = _service_schema(_ACTIVITY_FIELDS, _START_TIME_FIELDS)
SERVICE_LOG_SOLIDS_SCHEMA: Final = _service_schema(_SOLIDS_FIELDS, _START_TIME_FIELDS)


def _register_services(hass: HomeAssistant) -> None:
    """Register Huckleberry services once for all config entries."""

    async def handle_start_sleep(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        start_time = _local_datetime_value(call.data.get("start_time"))
        if start_time is not None and _utc_datetime(start_time) > _utc_datetime(dt_util.now()):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_sleep_start_time",
            )
        try:
            await api_client.start_sleep(
                child_uid,
                start_time=start_time,
            )
        except ValueError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_timer_interval",
                translation_placeholders={"error": str(err)},
            ) from err

    async def handle_pause_sleep(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        await api_client.pause_sleep(child_uid)

    async def handle_resume_sleep(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        await api_client.resume_sleep(child_uid)

    async def handle_cancel_sleep(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        await api_client.cancel_sleep(child_uid)

    async def handle_complete_sleep(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        start_time = _local_datetime_value(call.data.get("start_time"))
        end_time = _local_datetime_value(call.data.get("end_time"))
        now = dt_util.now()
        if start_time is not None and _utc_datetime(start_time) > _utc_datetime(now):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_sleep_start_time",
            )
        if (
            start_time is not None
            and end_time is not None
            and _utc_datetime(end_time) <= _utc_datetime(start_time)
        ):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_sleep_interval",
            )
        if end_time is not None and _utc_datetime(end_time) > _utc_datetime(now):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_sleep_end_time",
            )
        details: FirebaseSleepDetails | None = None
        if "notes" in call.data:
            # Read the timer that is about to be completed, not coordinator
            # state that may still describe a previous session.
            sleep_status = await api_client.get_sleep(child_uid)
            timer = sleep_status.timer if sleep_status is not None else None
            timer_details = timer.details if timer is not None else None
            notes = _string_value(call.data.get("notes")) or ""
            details = (
                timer_details.model_copy(update={"notes": notes})
                if timer_details is not None
                else FirebaseSleepDetails(notes=notes)
            )
        try:
            await api_client.complete_sleep(
                child_uid,
                start_time=start_time,
                end_time=end_time,
                details=details,
            )
        except ValueError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_timer_interval",
                translation_placeholders={"error": str(err)},
            ) from err

    async def handle_log_sleep(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        # Naive times are wall-clock times in the configured time zone. The API
        # calls timestamp(), which would read a naive value in the host's zone.
        start_time = dt_util.as_local(cast(datetime, call.data["start_time"]))
        end_time = dt_util.as_local(cast(datetime, call.data["end_time"]))
        if end_time <= start_time:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_sleep_interval",
            )
        if end_time > dt_util.now():
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_sleep_end_time",
            )
        notes = _string_value(call.data.get("notes"))
        await api_client.log_sleep(
            child_uid,
            start_time=start_time,
            end_time=end_time,
            details=FirebaseSleepDetails(notes=notes) if notes else None,
        )

    async def handle_start_nursing(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        start_time = _local_datetime_value(call.data.get("start_time"))
        if start_time is not None and _utc_datetime(start_time) > _utc_datetime(dt_util.now()):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_nursing_start_time",
            )
        try:
            await api_client.start_nursing(
                child_uid,
                _feed_side_value(call.data.get("side"), default="left") or "left",
                start_time=start_time,
            )
        except ValueError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_timer_interval",
                translation_placeholders={"error": str(err)},
            ) from err

    async def handle_pause_nursing(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        await api_client.pause_nursing(child_uid)

    async def handle_resume_nursing(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        await api_client.resume_nursing(
            child_uid,
            _feed_side_value(call.data.get("side")),
        )

    async def handle_switch_nursing_side(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        await api_client.switch_nursing_side(child_uid)

    async def handle_cancel_nursing(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        await api_client.cancel_nursing(child_uid)

    async def handle_complete_nursing(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        start_time = _local_datetime_value(call.data.get("start_time"))
        end_time = _local_datetime_value(call.data.get("end_time"))
        now = dt_util.now()
        if start_time is not None and _utc_datetime(start_time) > _utc_datetime(now):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_nursing_start_time",
            )
        if (
            start_time is not None
            and end_time is not None
            and _utc_datetime(end_time) <= _utc_datetime(start_time)
        ):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_nursing_interval",
            )
        if end_time is not None and _utc_datetime(end_time) > _utc_datetime(now):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_nursing_end_time",
            )
        try:
            await api_client.complete_nursing(
                child_uid,
                start_time=start_time,
                end_time=end_time,
            )
        except ValueError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_timer_interval",
                translation_placeholders={"error": str(err)},
            ) from err

    async def handle_log_diaper_pee(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        start_time = _local_datetime_value(call.data.get("start_time"))
        if start_time is not None and _utc_datetime(start_time) > _utc_datetime(dt_util.now()):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_event_start_time",
            )
        await api_client.log_diaper(
            child_uid,
            start_time=dt_util.as_local(start_time) if start_time is not None else dt_util.now(),
            mode="pee",
            pee_amount=_diaper_amount_value(call.data.get("pee_amount")),
            diaper_rash=bool(call.data.get("diaper_rash", False)),
            notes=_string_value(call.data.get("notes")),
        )

    async def handle_log_diaper_poo(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        start_time = _local_datetime_value(call.data.get("start_time"))
        if start_time is not None and _utc_datetime(start_time) > _utc_datetime(dt_util.now()):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_event_start_time",
            )
        await api_client.log_diaper(
            child_uid,
            start_time=dt_util.as_local(start_time) if start_time is not None else dt_util.now(),
            mode="poo",
            poo_amount=_diaper_amount_value(call.data.get("poo_amount")),
            color=_poo_color_value(call.data.get("color")),
            consistency=_poo_consistency_value(call.data.get("consistency")),
            diaper_rash=bool(call.data.get("diaper_rash", False)),
            notes=_string_value(call.data.get("notes")),
        )

    async def handle_log_diaper_both(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        start_time = _local_datetime_value(call.data.get("start_time"))
        if start_time is not None and _utc_datetime(start_time) > _utc_datetime(dt_util.now()):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_event_start_time",
            )
        await api_client.log_diaper(
            child_uid,
            start_time=dt_util.as_local(start_time) if start_time is not None else dt_util.now(),
            mode="both",
            pee_amount=_diaper_amount_value(call.data.get("pee_amount")),
            poo_amount=_diaper_amount_value(call.data.get("poo_amount")),
            color=_poo_color_value(call.data.get("color")),
            consistency=_poo_consistency_value(call.data.get("consistency")),
            diaper_rash=bool(call.data.get("diaper_rash", False)),
            notes=_string_value(call.data.get("notes")),
        )

    async def handle_log_diaper_dry(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        start_time = _local_datetime_value(call.data.get("start_time"))
        if start_time is not None and _utc_datetime(start_time) > _utc_datetime(dt_util.now()):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_event_start_time",
            )
        await api_client.log_diaper(
            child_uid,
            start_time=dt_util.as_local(start_time) if start_time is not None else dt_util.now(),
            mode="dry",
            diaper_rash=bool(call.data.get("diaper_rash", False)),
            notes=_string_value(call.data.get("notes")),
        )

    async def handle_log_potty_pee(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        start_time = _local_datetime_value(call.data.get("start_time"))
        if start_time is not None and _utc_datetime(start_time) > _utc_datetime(dt_util.now()):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_event_start_time",
            )
        await api_client.log_potty(
            child_uid,
            start_time=dt_util.as_local(start_time) if start_time is not None else dt_util.now(),
            mode="pee",
            pee_amount=_diaper_amount_value(call.data.get("pee_amount")),
            how_it_happened=call.data.get("how_it_happened", "wentPotty"),
            notes=_string_value(call.data.get("notes")),
        )

    async def handle_log_potty_poo(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        start_time = _local_datetime_value(call.data.get("start_time"))
        if start_time is not None and _utc_datetime(start_time) > _utc_datetime(dt_util.now()):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_event_start_time",
            )
        await api_client.log_potty(
            child_uid,
            start_time=dt_util.as_local(start_time) if start_time is not None else dt_util.now(),
            mode="poo",
            poo_amount=_diaper_amount_value(call.data.get("poo_amount")),
            color=_poo_color_value(call.data.get("color")),
            consistency=_poo_consistency_value(call.data.get("consistency")),
            how_it_happened=call.data.get("how_it_happened", "wentPotty"),
            notes=_string_value(call.data.get("notes")),
        )

    async def handle_log_potty_both(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        start_time = _local_datetime_value(call.data.get("start_time"))
        if start_time is not None and _utc_datetime(start_time) > _utc_datetime(dt_util.now()):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_event_start_time",
            )
        await api_client.log_potty(
            child_uid,
            start_time=dt_util.as_local(start_time) if start_time is not None else dt_util.now(),
            mode="both",
            pee_amount=_diaper_amount_value(call.data.get("pee_amount")),
            poo_amount=_diaper_amount_value(call.data.get("poo_amount")),
            color=_poo_color_value(call.data.get("color")),
            consistency=_poo_consistency_value(call.data.get("consistency")),
            how_it_happened=call.data.get("how_it_happened", "wentPotty"),
            notes=_string_value(call.data.get("notes")),
        )

    async def handle_log_potty_dry(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        start_time = _local_datetime_value(call.data.get("start_time"))
        if start_time is not None and _utc_datetime(start_time) > _utc_datetime(dt_util.now()):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_event_start_time",
            )
        await api_client.log_potty(
            child_uid,
            start_time=dt_util.as_local(start_time) if start_time is not None else dt_util.now(),
            mode="dry",
            how_it_happened="satButDry",
            notes=_string_value(call.data.get("notes")),
        )

    async def handle_log_growth(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        coordinator = entry_data["coordinator"]
        start_time = _local_datetime_value(call.data.get("start_time"))
        if start_time is not None and _utc_datetime(start_time) > _utc_datetime(dt_util.now()):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_event_start_time",
            )
        await api_client.log_growth(
            child_uid,
            start_time=dt_util.as_local(start_time) if start_time is not None else dt_util.now(),
            weight=cast(float | None, call.data.get("weight")),
            height=cast(float | None, call.data.get("height")),
            head=cast(float | None, call.data.get("head")),
            units=_growth_units_value(call.data.get("units")),
        )
        await coordinator.async_request_refresh()

    async def handle_log_temperature(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        start_time = _local_datetime_value(call.data.get("start_time"))
        if start_time is not None and _utc_datetime(start_time) > _utc_datetime(dt_util.now()):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_temperature_start_time",
            )
        await api_client.log_temperature(
            child_uid,
            start_time=dt_util.as_local(start_time) if start_time is not None else dt_util.now(),
            amount=cast(float, call.data["amount"]),
            units=_temperature_units_value(call.data.get("units")),
            notes=_string_value(call.data.get("notes")),
        )

    async def handle_log_medication(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        start_time = _local_datetime_value(call.data.get("start_time"))
        if start_time is not None and _utc_datetime(start_time) > _utc_datetime(dt_util.now()):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_event_start_time",
            )
        medicine_type = await _async_resolve_medicine_type(
            api_client,
            child_uid,
            cast(str, call.data["medication"]),
        )
        await api_client.log_medicine(
            child_uid,
            start_time=dt_util.as_local(start_time) if start_time is not None else dt_util.now(),
            medicine_type=medicine_type,
            amount=cast(float, call.data["amount"]),
            units=_medication_units_value(call.data.get("units")),
            notes=_string_value(call.data.get("notes")) or "",
        )

    async def handle_log_bottle(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        start_time = _local_datetime_value(call.data.get("start_time"))
        if start_time is not None and _utc_datetime(start_time) > _utc_datetime(dt_util.now()):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_event_start_time",
            )
        await api_client.log_bottle(
            child_uid,
            start_time=dt_util.as_local(start_time) if start_time is not None else dt_util.now(),
            amount=cast(float, call.data["amount"]),
            bottle_type=_api_bottle_type(_string_value(call.data.get("bottle_type"))),
            units=_bottle_units_value(call.data.get("units")),
            notes=_string_value(call.data.get("notes")),
        )

    async def handle_log_pump(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        start_time = _local_datetime_value(call.data.get("start_time"))
        if start_time is not None and _utc_datetime(start_time) > _utc_datetime(dt_util.now()):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_event_start_time",
            )
        duration_value = cast(int, call.data["duration"])
        duration_unit = _string_value(call.data.get("duration_unit")) or "minutes"
        duration_seconds = duration_value * 60 if duration_unit == "minutes" else duration_value
        await api_client.log_pump(
            child_uid,
            start_time=dt_util.as_local(start_time) if start_time is not None else dt_util.now(),
            total_amount=cast(float, call.data["total_amount"]),
            duration=duration_seconds,
            units=_bottle_units_value(call.data.get("units")),
        )

    async def handle_log_activity(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        start_time = _local_datetime_value(call.data.get("start_time"))
        if start_time is not None and _utc_datetime(start_time) > _utc_datetime(dt_util.now()):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_event_start_time",
            )
        await api_client.log_activity(
            child_uid,
            mode=cast(ActivityMode, call.data["mode"]),
            start_time=dt_util.as_local(start_time) if start_time is not None else dt_util.now(),
            duration=cast(float | None, call.data.get("duration")),
            notes=_string_value(call.data.get("notes")),
        )

    async def handle_log_solids(call: ServiceCall) -> None:
        child_uid, entry_data = _resolve_service_target(hass, call)
        api_client = entry_data["api"]
        coordinator = entry_data["coordinator"]
        start_time = _local_datetime_value(call.data.get("start_time"))
        if start_time is not None and _utc_datetime(start_time) > _utc_datetime(dt_util.now()):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_event_start_time",
            )
        food_names = _solids_food_list(call.data.get("foods"))
        food_refs = await _async_resolve_solids_food_references(
            api_client,
            coordinator,
            child_uid,
            food_names,
        )
        await api_client.log_solids(
            child_uid,
            start_time=dt_util.as_local(start_time) if start_time is not None else dt_util.now(),
            foods=food_refs,
            notes=_string_value(call.data.get("notes")) or "",
            reaction=_solids_reaction_value(call.data.get("reaction")),
        )

    hass.services.async_register(
        DOMAIN,
        "start_sleep",
        handle_start_sleep,
        schema=SERVICE_START_SLEEP_SCHEMA,
    )
    hass.services.async_register(DOMAIN, "pause_sleep", handle_pause_sleep, schema=SERVICE_CHILD_SCHEMA)
    hass.services.async_register(DOMAIN, "resume_sleep", handle_resume_sleep, schema=SERVICE_CHILD_SCHEMA)
    hass.services.async_register(DOMAIN, "cancel_sleep", handle_cancel_sleep, schema=SERVICE_CHILD_SCHEMA)
    hass.services.async_register(
        DOMAIN,
        "complete_sleep",
        handle_complete_sleep,
        schema=SERVICE_COMPLETE_SLEEP_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        "log_sleep",
        handle_log_sleep,
        schema=SERVICE_LOG_SLEEP_SCHEMA,
    )

    hass.services.async_register(
        DOMAIN,
        "start_nursing",
        handle_start_nursing,
        schema=SERVICE_START_NURSING_SCHEMA,
    )
    hass.services.async_register(DOMAIN, "pause_nursing", handle_pause_nursing, schema=SERVICE_CHILD_SCHEMA)
    hass.services.async_register(DOMAIN, "resume_nursing", handle_resume_nursing, schema=SERVICE_RESUME_NURSING_SCHEMA)
    hass.services.async_register(DOMAIN, "switch_nursing_side", handle_switch_nursing_side, schema=SERVICE_CHILD_SCHEMA)
    hass.services.async_register(DOMAIN, "cancel_nursing", handle_cancel_nursing, schema=SERVICE_CHILD_SCHEMA)
    hass.services.async_register(
        DOMAIN,
        "complete_nursing",
        handle_complete_nursing,
        schema=SERVICE_COMPLETE_NURSING_SCHEMA,
    )

    hass.services.async_register(DOMAIN, "log_diaper_pee", handle_log_diaper_pee, schema=SERVICE_DIAPER_SCHEMA)
    hass.services.async_register(DOMAIN, "log_diaper_poo", handle_log_diaper_poo, schema=SERVICE_DIAPER_SCHEMA)
    hass.services.async_register(DOMAIN, "log_diaper_both", handle_log_diaper_both, schema=SERVICE_DIAPER_SCHEMA)
    hass.services.async_register(DOMAIN, "log_diaper_dry", handle_log_diaper_dry, schema=SERVICE_DIAPER_SCHEMA)

    hass.services.async_register(DOMAIN, "log_potty_pee", handle_log_potty_pee, schema=SERVICE_POTTY_SCHEMA)
    hass.services.async_register(DOMAIN, "log_potty_poo", handle_log_potty_poo, schema=SERVICE_POTTY_SCHEMA)
    hass.services.async_register(DOMAIN, "log_potty_both", handle_log_potty_both, schema=SERVICE_POTTY_SCHEMA)
    hass.services.async_register(DOMAIN, "log_potty_dry", handle_log_potty_dry, schema=SERVICE_POTTY_SCHEMA)

    hass.services.async_register(
        DOMAIN,
        "log_growth",
        handle_log_growth,
        schema=SERVICE_LOG_GROWTH_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        "log_temperature",
        handle_log_temperature,
        schema=SERVICE_LOG_TEMPERATURE_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        "log_medication",
        handle_log_medication,
        schema=SERVICE_LOG_MEDICATION_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        "log_bottle",
        handle_log_bottle,
        schema=SERVICE_LOG_BOTTLE_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        "log_pump",
        handle_log_pump,
        schema=SERVICE_LOG_PUMP_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        "log_activity",
        handle_log_activity,
        schema=SERVICE_LOG_ACTIVITY_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        "log_solids",
        handle_log_solids,
        schema=SERVICE_LOG_SOLIDS_SCHEMA,
    )



async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up Huckleberry services."""
    _register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Huckleberry from a config entry."""
    hass.data.setdefault(DOMAIN, {})

    api = HuckleberryAPI(
        email=entry.data["email"],
        password=entry.data["password"],
        timezone=str(hass.config.time_zone),
        websession=async_get_clientsession(hass),
    )

    try:
        await api.authenticate()
        children = await _async_load_children(api)
    except Exception as err:
        await _async_close_api_firestore_clients(api)
        if (mapped := _setup_error(err)) is not None:
            raise mapped from err
        raise

    await _async_prune_orphaned_child_registry_entries(hass, entry, children)

    if not children:
        await _async_close_api_firestore_clients(api)
        raise ConfigEntryError("No children found in Huckleberry account")

    coordinator = HuckleberryDataUpdateCoordinator(hass, api, children, entry)
    await coordinator.async_config_entry_first_refresh()
    try:
        await coordinator.async_setup_listeners()
    except Exception as err:
        if (mapped := _setup_error(err)) is not None:
            raise mapped from err
        raise

    entry_data: HuckleberryEntryData = {
        "api": api,
        "coordinator": coordinator,
        "children": children,
        "ready": False,
    }
    hass.data[DOMAIN][entry.entry_id] = entry_data

    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        hass.data[DOMAIN].pop(entry.entry_id, None)
        raise
    entry_data["ready"] = True
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id, None)

    return unload_ok


class HuckleberryDataUpdateCoordinator(DataUpdateCoordinator[dict[str, HuckleberryChildState]]):
    """Coordinator that keeps session state alive and stores realtime documents."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: HuckleberryAPI,
        children: list[HuckleberryChildProfile],
        entry: ConfigEntry,
    ) -> None:
        self.api = api
        self.children = children
        self.curated_foods: list[FirebaseCuratedFoodDocument] | None = None
        self._realtime_data: dict[str, HuckleberryChildState] = {
            child.uid: HuckleberryChildState(profile=child) for child in children
        }
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=60),
        )

    async def async_setup_listeners(self) -> None:
        """Set up realtime listeners for all tracked child documents."""
        for child in self.children:
            child_uid = child.uid

            def sleep_callback(data: FirebaseSleepDocumentData, uid: str = child_uid) -> None:
                self._realtime_data[uid].sleep_status = data
                self.hass.loop.call_soon_threadsafe(self.async_set_updated_data, dict(self._realtime_data))

            def feed_callback(data: FirebaseFeedDocumentData, uid: str = child_uid) -> None:
                self._realtime_data[uid].feed_status = data
                self.hass.loop.call_soon_threadsafe(self.async_set_updated_data, dict(self._realtime_data))

            def health_callback(data: FirebaseHealthDocumentData, uid: str = child_uid) -> None:
                self._realtime_data[uid].health_status = data
                self.hass.loop.call_soon_threadsafe(self.async_set_updated_data, dict(self._realtime_data))

            def diaper_callback(data: FirebaseDiaperDocumentData, uid: str = child_uid) -> None:
                self._realtime_data[uid].diaper_status = data
                self.hass.loop.call_soon_threadsafe(self.async_set_updated_data, dict(self._realtime_data))

            def pump_callback(data: FirebasePumpDocumentData, uid: str = child_uid) -> None:
                self._realtime_data[uid].pump_status = data
                self.hass.loop.call_soon_threadsafe(self.async_set_updated_data, dict(self._realtime_data))

            def activity_callback(data: FirebaseActivityDocumentData, uid: str = child_uid) -> None:
                self._realtime_data[uid].activity_status = data
                self.hass.loop.call_soon_threadsafe(self.async_set_updated_data, dict(self._realtime_data))

            def child_callback(data: FirebaseChildDocument, uid: str = child_uid) -> None:
                self._realtime_data[uid].child_document = data
                self.hass.loop.call_soon_threadsafe(self.async_set_updated_data, dict(self._realtime_data))

            await self.api.setup_sleep_listener(child_uid, sleep_callback)
            await self.api.setup_feed_listener(child_uid, feed_callback)
            await self.api.setup_health_listener(child_uid, health_callback)
            await self.api.setup_diaper_listener(child_uid, diaper_callback)
            await self.api.setup_pump_listener(child_uid, pump_callback)
            await self.api.setup_activity_listener(child_uid, activity_callback)
            await self.api.setup_child_listener(child_uid, child_callback)

    async def _async_update_data(self) -> dict[str, HuckleberryChildState]:
        """Refresh auth/session state while listeners provide live data."""
        try:
            await self.api.ensure_session()
        except Exception as err:
            if _is_auth_error(err):
                raise ConfigEntryAuthFailed(
                    "Huckleberry rejected the stored credentials"
                ) from err
            if _is_retryable_error(err):
                raise UpdateFailed(f"Unable to connect to Huckleberry: {err}") from err
            raise
        return dict(self._realtime_data)

    async def async_shutdown(self) -> None:
        """Shutdown coordinator and stop active listeners."""
        await super().async_shutdown()
        listener_client = getattr(self.api, "_listener_client", None)
        await self.api.stop_all_listeners()
        await _async_close_api_firestore_clients(
            self.api,
            listener_client=listener_client,
        )

    def get_state(self, child_uid: str) -> HuckleberryChildState | None:
        """Return the tracked state for a child."""
        return self.data.get(child_uid)

    def get_sleep_status(self, child_uid: str) -> FirebaseSleepDocumentData | None:
        """Return the current sleep document for a child."""
        state = self.get_state(child_uid)
        return state.sleep_status if state is not None else None

    def get_feed_status(self, child_uid: str) -> FirebaseFeedDocumentData | None:
        """Return the current feed document for a child."""
        state = self.get_state(child_uid)
        return state.feed_status if state is not None else None

    def get_pump_status(self, child_uid: str) -> FirebasePumpDocumentData | None:
        """Return the current pump document for a child."""
        state = self.get_state(child_uid)
        return state.pump_status if state is not None else None

    def get_health_status(self, child_uid: str) -> FirebaseHealthDocumentData | None:
        """Return the current health document for a child."""
        state = self.get_state(child_uid)
        return state.health_status if state is not None else None

    def get_diaper_status(self, child_uid: str) -> FirebaseDiaperDocumentData | None:
        """Return the current diaper document for a child."""
        state = self.get_state(child_uid)
        return state.diaper_status if state is not None else None

    def get_activity_status(self, child_uid: str) -> FirebaseActivityDocumentData | None:
        """Return the current activities document for a child."""
        state = self.get_state(child_uid)
        return state.activity_status if state is not None else None

    def get_child_document(self, child_uid: str) -> FirebaseChildDocument | None:
        """Return the current child document for a child."""
        state = self.get_state(child_uid)
        return state.child_document if state is not None else None

async def _async_close_api_firestore_clients(
    api: HuckleberryAPI,
    *,
    listener_client: object | None = None,
) -> None:
    """Close Firestore transports held by the API client.

    The upstream API stops listeners but leaves gRPC transports alive. In tests
    and on config-entry unload, that can leave background polling threads behind.
    """

    async def _async_close_transport(client: object | None) -> None:
        if client is None:
            return

        firestore_api = getattr(client, "_firestore_api", None)
        transport = getattr(firestore_api, "transport", None)
        close = getattr(transport, "close", None)
        if not callable(close):
            return

        result = close()
        if inspect.isawaitable(result):
            await result

    clients = (
        getattr(api, "_firestore_client", None),
        getattr(api, "_listener_client", None),
        listener_client,
    )
    closed_ids: set[int] = set()
    for client in clients:
        if client is None or id(client) in closed_ids:
            continue
        closed_ids.add(id(client))
        await _async_close_transport(client)

    if hasattr(api, "_firestore_client"):
        api._firestore_client = None
    if hasattr(api, "_firestore_client_loop"):
        api._firestore_client_loop = None
    if hasattr(api, "_listener_client"):
        api._listener_client = None

