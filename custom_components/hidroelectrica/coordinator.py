"""Refresh and track data freshness independently for each contract."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import HidroelectricaApiError, HidroelectricaAuthError
from .helpers import parse_romanian_amount, safe_get

_LOGGER = logging.getLogger(__name__)
HEAVY_INTERVAL = timedelta(hours=2)


def _valid_payload(section, payload):
    """Distinguish structurally valid replies, real zero and missing fields."""
    result = safe_get(payload, "result")
    if not isinstance(result, dict):
        return False
    data = result.get("Data")
    if section == "bill":
        try:
            parse_romanian_amount(result.get("rembalance"))
        except ValueError:
            return False
        return True
    if section in ("window_dates", "window_dates_enc"):
        return isinstance(data, dict) and str(data.get("Is_Window_Open")) in {"0", "1"}
    if section == "billing_history":
        return isinstance(result.get("objBillingHistoryEntity"), list) or isinstance(data, list) or (
            isinstance(data, dict)
            and any(isinstance(data.get(key), list) for key in ("objBillingHistoryData", "objBillingData"))
        )
    if section == "multi_meter":
        return isinstance(result.get("MeterDetails"), list) or isinstance(data, (dict, list))
    if section == "pods":
        return isinstance(data, list) or (isinstance(data, dict) and isinstance(data.get("objPodData"), list))
    return isinstance(data, (dict, list)) and bool(data)


class HidroelectricaCoordinator(DataUpdateCoordinator[dict]):
    """Use one client per login, with a separate dataset per contract."""

    def __init__(self, hass, api_client, uan, account_number, update_interval, config_entry):
        super().__init__(
            hass, _LOGGER, config_entry=config_entry, name="Hidroelectrica",
            update_interval=timedelta(seconds=update_interval),
        )
        self.api_client = api_client
        self.uan = uan
        self.account_number = account_number
        self._next_heavy = None

    async def _fetch(self, section, request):
        try:
            payload = await request
        except HidroelectricaAuthError:
            raise ConfigEntryAuthFailed("Reconectarea contului iHidro este necesară.") from None
        except HidroelectricaApiError as err:
            _LOGGER.debug("Endpoint iHidro indisponibil (%s): %s", section, err)
            return section, None
        return section, payload if _valid_payload(section, payload) else None

    async def _async_update_data(self):
        previous = self.data or {}
        result = dict(previous)
        timestamps = dict(previous.get("timestamps", {}))
        stale = set(previous.get("stale_sections", ()))
        now = dt_util.utcnow()

        async def collect(requests):
            pairs = await asyncio.gather(
                *(self._fetch(section, req) for section, req in requests.items()),
                return_exceptions=True,
            )
            for pair in pairs:
                if isinstance(pair, BaseException):
                    raise pair
            for section, value in pairs:
                if value is None:
                    stale.add(section)
                    continue
                # A valid empty history can be temporary. Preserve display data,
                # but never present it as fresh for automations.
                if section == "billing_history":
                    def rows(payload):
                        data = payload["result"]
                        if "objBillingHistoryEntity" in data:
                            return data["objBillingHistoryEntity"]
                        inner = data.get("Data")
                        if isinstance(inner, list):
                            return inner
                        return (inner or {}).get("objBillingHistoryData") or (inner or {}).get("objBillingData")
                    if not rows(value) and previous.get(section) and rows(previous[section]):
                        stale.add(section)
                        continue
                result[section] = value
                timestamps[section] = now
                stale.discard(section)

        if not self.account_number:
            try:
                accounts = await self.api_client.async_fetch_utility_accounts()
            except HidroelectricaAuthError:
                raise ConfigEntryAuthFailed("Reconectarea contului iHidro este necesară.") from None
            except HidroelectricaApiError:
                raise UpdateFailed("Lista locurilor de consum nu este disponibilă.") from None
            self.account_number = next(
                (a.get("accountNumber") for a in accounts if a.get("contractAccountID") == self.uan), ""
            )
        if not self.account_number:
            raise UpdateFailed("Lipsește identificatorul contractului în iHidro.")

        api, uan, account = self.api_client, self.uan, self.account_number
        await collect({
            "multi_meter": api.async_fetch_multi_meter(uan, account),
            "bill": api.async_fetch_bill(uan, account),
            "window_dates_enc": api.async_fetch_window_dates_enc(uan, account),
            "window_dates": api.async_fetch_window_dates(uan, account),
            "pods": api.async_fetch_pods(uan, account),
        })

        pods = safe_get(result, "pods", "result", "Data", default=[])
        if isinstance(pods, dict):
            pods = pods.get("objPodData", [])
        if len(pods) == 1 and isinstance(pods[0], dict) and "pods" not in stale:
            pod = pods[0]
            installation = pod.get("installation") or pod.get("InstallationNumber")
            pod_id = pod.get("pod") or pod.get("podValue")
            if installation and pod_id:
                await collect({
                    "previous_meter_read": api.async_fetch_previous_meter_read(
                        uan, str(installation), str(pod_id), str(pod.get("accountID") or ""),
                    ),
                    "meter_counter_series": api.async_fetch_meter_counter_series(uan, str(installation), str(pod_id)),
                    "meter_read_history": api.async_fetch_meter_read_history(uan, str(installation), str(pod_id)),
                })
            else:
                stale.update(("previous_meter_read", "meter_counter_series", "meter_read_history"))
        else:
            stale.update(("previous_meter_read", "meter_counter_series", "meter_read_history"))
            if "pods" not in stale:
                # A contract with several PODs cannot safely use the first one.
                for section in ("previous_meter_read", "meter_counter_series", "meter_read_history"):
                    result.pop(section, None)
                    timestamps.pop(section, None)

        if self._next_heavy is None or now >= self._next_heavy:
            await collect({
                "usage": api.async_fetch_usage(uan, account),
                "billing_history": api.async_fetch_billing_history(
                    uan, account, (now.date() - timedelta(days=730)).isoformat(), now.date().isoformat()
                ),
            })
            self._next_heavy = now + HEAVY_INTERVAL

        if (
            timestamps == previous.get("timestamps", {})
            and not previous
        ):
            raise UpdateFailed("iHidro nu a furnizat încă date valide.")
        result["timestamps"] = timestamps
        result["stale_sections"] = sorted(stale)
        # When nothing succeeded, keep the snapshots, not the freshness claim.
        if now in timestamps.values():
            result["last_sync"] = now.isoformat()
        result["poll_ok"] = now in timestamps.values()
        return result

    def section_is_fresh(self, section):
        data = self.data or {}
        stamp = data.get("timestamps", {}).get(section)
        limit = HEAVY_INTERVAL if section in {"billing_history", "usage"} else self.update_interval
        return bool(
            self.last_update_success and data.get("poll_ok") and stamp
            and section not in data.get("stale_sections", ())
            and dt_util.utcnow() - stamp <= limit + self.update_interval
        )
