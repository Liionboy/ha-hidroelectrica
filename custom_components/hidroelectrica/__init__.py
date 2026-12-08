"""Hidroelectrica integration lifecycle."""

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv

from .api import HidroelectricaApiClient, HidroelectricaApiError, HidroelectricaAuthError
from .const import (
    CONF_ACCOUNT_METADATA, CONF_PASSWORD, CONF_SELECTED_ACCOUNTS, CONF_UPDATE_INTERVAL,
    CONF_USERNAME, DEFAULT_UPDATE_INTERVAL, DOMAIN, PLATFORMS,
)
from .coordinator import HidroelectricaCoordinator

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass
class HidroelectricaRuntimeData:
    coordinators: dict[str, HidroelectricaCoordinator]
    api_client: HidroelectricaApiClient


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    settings = entry.data | entry.options
    api = HidroelectricaApiClient(entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD])
    try:
        await api.async_ensure_authenticated()
    except HidroelectricaAuthError as err:
        raise ConfigEntryAuthFailed("Reconectarea contului iHidro este necesară.") from err
    except HidroelectricaApiError as err:
        raise ConfigEntryNotReady("Serviciul iHidro nu a răspuns.") from err

    selected = settings.get(CONF_SELECTED_ACCOUNTS, [])
    if not selected:
        # Legacy config flows could save an entry before discovery succeeded.
        try:
            accounts = await api.async_fetch_utility_accounts()
        except HidroelectricaAuthError as err:
            raise ConfigEntryAuthFailed("Reconectarea contului iHidro este necesară.") from err
        except HidroelectricaApiError as err:
            raise ConfigEntryNotReady("Lista locurilor de consum nu este disponibilă.") from err
        from .helpers import build_account_metadata

        settings[CONF_ACCOUNT_METADATA] = build_account_metadata(accounts)
        selected = list(settings[CONF_ACCOUNT_METADATA])
        if not selected:
            raise ConfigEntryNotReady("Niciun loc de consum nu a fost găsit în iHidro.")
        hass.config_entries.async_update_entry(entry, data={
            **entry.data,
            CONF_SELECTED_ACCOUNTS: selected,
            CONF_ACCOUNT_METADATA: settings[CONF_ACCOUNT_METADATA],
        })

    metadata = settings.get(CONF_ACCOUNT_METADATA, {})
    coordinators = {}
    for uan in selected:
        coordinator = HidroelectricaCoordinator(
            hass, api, uan, metadata.get(uan, {}).get("accountNumber", ""),
            int(settings.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL)), entry,
        )
        await coordinator.async_config_entry_first_refresh()
        coordinators[uan] = coordinator

    entry.runtime_data = HidroelectricaRuntimeData(coordinators, api)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_migrate_entry(hass: HomeAssistant, config_entry: ConfigEntry) -> bool:
    """Drop persisted session tokens without changing account or entity IDs."""
    if config_entry.version > 4:
        return False
    if config_entry.version < 4:
        data = dict(config_entry.data)
        data.pop("token_data", None)
        hass.config_entries.async_update_entry(config_entry, data=data, version=4)
    return True
