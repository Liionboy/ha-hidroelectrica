"""Configure and reconnect an iHidro account."""

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    SelectSelector, SelectSelectorConfig, TextSelector, TextSelectorConfig, TextSelectorType,
)

from .api import HidroelectricaApiClient, HidroelectricaApiError, HidroelectricaAuthError
from .const import (
    CONF_ACCOUNT_METADATA, CONF_SELECTED_ACCOUNTS, CONF_UPDATE_INTERVAL, CONF_USERNAME,
    DEFAULT_UPDATE_INTERVAL, DOMAIN, MAX_UPDATE_INTERVAL, MIN_UPDATE_INTERVAL,
)
from .helpers import build_account_metadata, build_account_options

_PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


class HidroelectricaConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Keep the original config entry and entity identities on reauthentication."""

    VERSION = 4

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return HidroelectricaOptionsFlow()

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]
            try:
                accounts = await HidroelectricaApiClient(username, password).async_fetch_utility_accounts()
                metadata = build_account_metadata(accounts)
                if metadata:
                    await self.async_set_unique_id(username.lower())
                    self._abort_if_unique_id_configured()
                    if any(str(e.data.get(CONF_USERNAME, "")).strip().lower() == username.lower()
                           for e in self._async_current_entries()):
                        return self.async_abort(reason="already_configured")
                    self._pending = {
                        CONF_USERNAME: username, CONF_PASSWORD: password,
                        CONF_ACCOUNT_METADATA: metadata,
                    }
                    self._accounts = accounts
                    return await self.async_step_accounts()
                errors["base"] = "no_accounts"
            except HidroelectricaAuthError:
                errors["base"] = "invalid_auth"
            except HidroelectricaApiError:
                errors["base"] = "cannot_connect"
        return self.async_show_form(
            step_id="user", errors=errors,
            data_schema=vol.Schema({vol.Required(CONF_USERNAME): str, vol.Required(CONF_PASSWORD): _PASSWORD}),
        )

    async def async_step_accounts(self, user_input=None):
        metadata = self._pending[CONF_ACCOUNT_METADATA]
        errors = {}
        if user_input is not None:
            selected = user_input[CONF_SELECTED_ACCOUNTS]
            if selected and set(selected) <= metadata.keys():
                return self.async_create_entry(
                    title=f"iHidro ({self._pending[CONF_USERNAME]})",
                    data={**self._pending, CONF_SELECTED_ACCOUNTS: list(dict.fromkeys(selected))},
                )
            errors["base"] = "select_accounts"
        return self.async_show_form(
            step_id="accounts", errors=errors,
            data_schema=_selection_schema(build_account_options(self._accounts), list(metadata)),
        )

    async def async_step_reauth(self, entry_data):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        entry = self._get_reauth_entry()
        errors = {}
        if user_input is not None:
            password = user_input[CONF_PASSWORD]
            try:
                await HidroelectricaApiClient(entry.data[CONF_USERNAME], password).async_ensure_authenticated()
            except HidroelectricaAuthError:
                errors["base"] = "invalid_auth"
            except HidroelectricaApiError:
                errors["base"] = "cannot_connect"
            else:
                return self.async_update_reload_and_abort(entry, data_updates={CONF_PASSWORD: password})
        return self.async_show_form(
            step_id="reauth_confirm", errors=errors,
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): _PASSWORD}),
        )


def _selection_schema(choices, selected):
    return vol.Schema({
        vol.Required(CONF_SELECTED_ACCOUNTS, default=selected): SelectSelector(
            SelectSelectorConfig(options=choices, multiple=True)
        ),
    })


class HidroelectricaOptionsFlow(config_entries.OptionsFlowWithReload):
    """Refresh the list of contracts and choose which ones to monitor."""

    async def async_step_init(self, user_input=None):
        entry = self.config_entry
        if not hasattr(self, "_accounts"):
            try:
                runtime = getattr(entry, "runtime_data", None)
                api = runtime.api_client if runtime else HidroelectricaApiClient(
                    entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD]
                )
                self._accounts = await api.async_fetch_utility_accounts()
            except HidroelectricaAuthError:
                entry.async_start_reauth(self.hass)
                return self.async_abort(reason="invalid_auth")
            except HidroelectricaApiError:
                return self.async_abort(reason="cannot_connect")
        metadata = build_account_metadata(self._accounts)
        if not metadata:
            return self.async_abort(reason="no_accounts")
        current = entry.data | entry.options
        selected = [account for account in current.get(CONF_SELECTED_ACCOUNTS, []) if account in metadata]
        errors = {}
        if user_input is not None:
            selected = user_input[CONF_SELECTED_ACCOUNTS]
            if selected and set(selected) <= metadata.keys():
                return self.async_create_entry(title="", data={
                    CONF_SELECTED_ACCOUNTS: list(dict.fromkeys(selected)),
                    CONF_ACCOUNT_METADATA: metadata,
                    CONF_UPDATE_INTERVAL: user_input[CONF_UPDATE_INTERVAL],
                })
            errors["base"] = "select_accounts"
        return self.async_show_form(
            step_id="init", errors=errors,
            data_schema=_selection_schema(build_account_options(self._accounts), selected).extend({
                vol.Required(CONF_UPDATE_INTERVAL, default=current.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL)):
                    vol.All(vol.Coerce(int), vol.Range(min=MIN_UPDATE_INTERVAL, max=MAX_UPDATE_INTERVAL)),
            }),
        )
