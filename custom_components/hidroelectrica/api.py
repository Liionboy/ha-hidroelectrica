"""Client API async pentru comunicarea cu Hidroelectrica România (platforma SEW).

Autentificare în 3 pași:
  1. GetId           → key + tokenId
  2. ValidateUserLogin → UserID + SessionToken  (Basic auth = key:tokenId)
  3. Apeluri post-auth → (Basic auth = UserID:SessionToken, SourceType=1)
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from datetime import datetime

from .const import (
    API_BASE,
    API_TIMEOUT,
    DEFAULT_LANGUAGE,
    ENDPOINT_GET_BILL,
    ENDPOINT_GET_BILLING_HISTORY,
    ENDPOINT_GET_ID,
    ENDPOINT_GET_METER_COUNTER_SERIES,
    ENDPOINT_GET_METER_READ_HISTORY,
    ENDPOINT_GET_MULTI_METER,
    ENDPOINT_GET_PODS,
    ENDPOINT_GET_PREVIOUS_METER_READ,
    ENDPOINT_GET_USAGE,
    ENDPOINT_GET_USER_SETTING,
    ENDPOINT_GET_WINDOW_DATES,
    ENDPOINT_GET_WINDOW_DATES_ENC,
    ENDPOINT_VALIDATE_LOGIN,
    POST_AUTH_HEADERS,
    PRE_AUTH_HEADERS,
)

_LOGGER = logging.getLogger(__name__)


class HidroelectricaApiError(Exception):
    """Eroare generică aruncată de API client."""


class HidroelectricaAuthError(HidroelectricaApiError):
    """Eroare de autentificare (credențiale invalide)."""


class HidroelectricaApiClient:
    """Client async pentru API-ul Hidroelectrica România (SEW platform)."""

    def __init__(
        self,
        username: str,
        password: str,
    ) -> None:
        self._username = username
        self._password = password

        # Stare autentificare
        self._key: str | None = None
        self._token_id: str | None = None
        self._user_id: str | None = None
        self._session_token: str | None = None

        # Lock pentru a preveni login-uri concurente
        self._auth_lock = asyncio.Lock()
        self._token_generation: int = 0
        self._request_slots = asyncio.Semaphore(3)
        self._auth_rejected = False
        self._retry_after = 0.0

    async def _run_curl(
        self, method: str, url: str, headers: dict, data: dict | None = None
    ) -> dict:
        """Keep the existing transport, with TLS verification and private stdin."""
        # JSON quoting escapes backslashes, quotes and line breaks in curl's config.
        options = [f"header = {json.dumps(f'{key}: {value}', ensure_ascii=False)}"
                   for key, value in headers.items()]
        if data is not None:
            options.append(f"data-binary = {json.dumps(json.dumps(data, ensure_ascii=False), ensure_ascii=False)}")
        config = ("\n".join(options) + "\n").encode()
        async with self._request_slots:
            if time.monotonic() < self._retry_after:
                raise HidroelectricaApiError("iHidro limitează temporar cererile.")
            try:
                process = await asyncio.create_subprocess_exec(
                    "curl", "--disable", "--config", "-", "--silent",
                    "--proto", "=https", "--max-time", str(API_TIMEOUT),
                    "--request", method, "--write-out", "\n%{http_code}", url,
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,
                )
            except OSError:
                raise HidroelectricaApiError("Transportul curl nu este disponibil.") from None
            try:
                stdout, _ = await asyncio.wait_for(process.communicate(config), API_TIMEOUT + 2)
            except (TimeoutError, asyncio.CancelledError) as err:
                if process.returncode is None:
                    try:
                        process.kill()
                    except ProcessLookupError:
                        pass
                await process.wait()
                if isinstance(err, asyncio.CancelledError):
                    raise
                raise HidroelectricaApiError("Cererea iHidro a expirat.") from None
        if process.returncode:
            raise HidroelectricaApiError(f"Eroare transport iHidro (curl {process.returncode}).")
        body, _, status = stdout.rpartition(b"\n")
        if status == b"429":
            self._retry_after = time.monotonic() + 60
        if status == b"401":
            raise HidroelectricaAuthError("Sesiune iHidro respinsă.")
        if len(status) != 3 or not status.startswith(b"2") or not status.isdigit():
            raise HidroelectricaApiError("iHidro a returnat HTTP " +
                                       (status.decode() if status.isdigit() else "necunoscut") + ".")
        try:
            result = json.loads(body)
        except (ValueError, UnicodeError):
            raise HidroelectricaApiError("Răspuns iHidro non-JSON.") from None
        if not isinstance(result, dict):
            raise HidroelectricaApiError("Structură de răspuns iHidro neașteptată.")
        if any(str(result.get(key, "")) == "401" for key in ("status", "status_code")):
            raise HidroelectricaAuthError("Sesiune iHidro respinsă.")
        return result

    async def async_login(self) -> bool:
        """Autentificare completă în 3 pași."""

        # ── Pas 1: GetId ──
        resp_id = await self._run_curl(
            method="POST",
            url=f"{API_BASE}{ENDPOINT_GET_ID}",
            headers=PRE_AUTH_HEADERS,
            data={}
        )

        data_id = self._extract_data(resp_id, "GetId")
        if not isinstance(data_id, dict):
            raise HidroelectricaApiError("Răspuns GetId neașteptat.")
        self._key = data_id.get("key")
        self._token_id = data_id.get("tokenId")

        if not self._key or not self._token_id:
            raise HidroelectricaApiError("GetId nu a returnat key/tokenId.")

        _LOGGER.debug("[LOGIN] Pas 1 OK: key/tokenId obținuți.")

        # ── Pas 2: ValidateUserLogin ──
        basic_pre = base64.b64encode(f"{self._key}:{self._token_id}".encode()).decode()
        login_headers = {**PRE_AUTH_HEADERS, "Authorization": f"Basic {basic_pre}"}

        login_payload = {
            "deviceType": "MobileApp",
            "OperatingSystem": "Android",
            "UpdatedDate": datetime.now().strftime("%m/%d/%Y %H:%M:%S"),
            "Deviceid": "",
            "SessionCode": "",
            "LanguageCode": DEFAULT_LANGUAGE,
            "password": self._password,
            "UserId": self._username,
            "TFADeviceid": "",
            "OSVersion": 14,
            "TimeOffSet": "120",
            "LUpdHideShow": datetime.now().strftime("%m/%d/%Y %H:%M:%S"),
            "Browser": "NA",
        }

        resp_login = await self._run_curl(
            method="POST",
            url=f"{API_BASE}{ENDPOINT_VALIDATE_LOGIN}",
            headers=login_headers,
            data=login_payload
        )

        data_login = self._extract_data(resp_login, "ValidateUserLogin")
        if not isinstance(data_login, dict):
            raise HidroelectricaApiError("Răspuns ValidateUserLogin neașteptat.")
        table = data_login.get("Table", [])
        if not isinstance(table, list):
            raise HidroelectricaApiError("Format de autentificare iHidro neașteptat.")
        if not table:
            raise HidroelectricaAuthError("Autentificare eșuată — credențiale invalide sau cont blocat.")

        first_row = table[0]
        if not isinstance(first_row, dict):
            raise HidroelectricaApiError("Format de autentificare iHidro neașteptat.")
        self._user_id = first_row.get("UserID", "")
        self._session_token = first_row.get("SessionToken", "")

        if not self._user_id or not self._session_token:
            raise HidroelectricaAuthError("Autentificare eșuată — UserID sau SessionToken lipsă.")

        self._token_generation += 1

        _LOGGER.debug("[LOGIN] Sesiune iHidro deschisă.")
        return True

    async def async_ensure_authenticated(self) -> bool:
        """Asigură că avem o sesiune validă."""
        async with self._auth_lock:
            return await self._ensure_session_locked()

    async def _ensure_session_locked(self) -> bool:
        if self._auth_rejected:
            raise HidroelectricaAuthError("Reconectarea contului iHidro este necesară.")
        if self._session_token:
            return True
        try:
            return await self.async_login()
        except HidroelectricaAuthError:
            self._auth_rejected = True
            raise

    def _build_auth_headers(self) -> dict[str, str]:
        basic = base64.b64encode(f"{self._user_id}:{self._session_token}".encode()).decode()
        return {**POST_AUTH_HEADERS, "Authorization": f"Basic {basic}"}

    async def _post_auth(self, endpoint: str, payload: dict) -> dict:
        """Retry once on authentication failure, with one shared renewal."""
        url = f"{API_BASE}{endpoint}"
        await self.async_ensure_authenticated()
        generation = self._token_generation

        async def send():
            body = {**payload, "UserID": self._user_id} if "UserID" in payload else payload
            return await self._run_curl("POST", url, self._build_auth_headers(), body)

        try:
            return await send()
        except HidroelectricaAuthError:
            async with self._auth_lock:
                if self._token_generation == generation:
                    self._session_token = None
                await self._ensure_session_locked()
            _LOGGER.debug("Sesiunea iHidro a fost verificată din nou.")
            try:
                return await send()
            except HidroelectricaAuthError:
                async with self._auth_lock:
                    self._auth_rejected = True
                raise

    @staticmethod
    def _extract_data(response: dict, label: str) -> dict:
        """Extrage 'result.Data' din răspunsul SEW standard."""
        try:
            return response["result"]["Data"]
        except (KeyError, TypeError) as exc:
            raise HidroelectricaApiError(f"{label}: Structură răspuns invalidă.") from exc

    async def async_fetch_user_setting(self) -> dict:
        """GetUserSetting — returnează tot JSON-ul brut."""
        payload = {"UserID": self._user_id}
        resp = await self._post_auth(endpoint=ENDPOINT_GET_USER_SETTING, payload=payload)
        return resp if resp else {}

    async def async_fetch_utility_accounts(self) -> list[dict]:
        """Extrage lista conturilor din GetUserSetting."""
        resp = await self.async_fetch_user_setting()
        data = self._extract_data(resp, "GetUserSetting")
        if not isinstance(data, dict):
            raise HidroelectricaApiError("Lista contractelor iHidro are un format neașteptat.")

        accounts: list[dict] = []
        seen: set[str] = set()

        for table_key in ("Table1", "Table2"):
            table = data.get(table_key) or []
            if not isinstance(table, list):
                raise HidroelectricaApiError("Lista contractelor iHidro are un format neașteptat.")
            for entry in table:
                if not isinstance(entry, dict):
                    continue
                uan = str(entry.get("UtilityAccountNumber") or "").strip()
                if uan and uan not in seen:
                    seen.add(uan)
                    accounts.append({
                        "contractAccountID": uan,
                        "accountNumber": str(entry.get("AccountNumber") or "").strip(),
                        "address": str(entry.get("Address") or ""),
                        "pod": entry.get("Pod", ""),
                        "equipmentNo": entry.get("EquipmentNo", ""),
                        "isDefault": entry.get("IsDefaultAccount", False),
                    })
        return accounts

    async def async_fetch_multi_meter(self, utility_account_number: str, account_number: str) -> dict | None:
        """GetMultiMeter — detalii contor(uri) pentru un cont."""
        payload = {
            "MeterType": "E",
            "UserID": self._user_id,
            "UtilityAccountNumber": utility_account_number,
            "AccountNumber": account_number,
        }
        return await self._post_auth(ENDPOINT_GET_MULTI_METER, payload)

    async def async_fetch_window_dates_enc(self, utility_account_number: str, account_number: str) -> dict | None:
        """GetWindowDatesENC — ferestre autocitire enc."""
        payload = {
            "LanguageCode": DEFAULT_LANGUAGE,
            "UserID": self._user_id,
            "UtilityAccountNumber": utility_account_number,
            "AccountNumber": account_number,
        }
        return await self._post_auth(ENDPOINT_GET_WINDOW_DATES_ENC, payload)

    async def async_fetch_window_dates(self, utility_account_number: str, account_number: str) -> dict | None:
        """GetWindowDates — ferestre autocitire."""
        payload = {
            "LanguageCode": DEFAULT_LANGUAGE,
            "UserID": self._user_id,
            "UtilityAccountNumber": utility_account_number,
            "AccountNumber": account_number,
        }
        return await self._post_auth(ENDPOINT_GET_WINDOW_DATES, payload)

    async def async_fetch_meter_counter_series(self, utility_account_number: str, installation_number: str, pod_value: str) -> dict | None:
        """GetMeterCounterSeries — serii contor pentru istoric."""
        payload = {
            "utilityAccountNumber": utility_account_number,
            "InstallationNumber": installation_number,
            "podValue": pod_value,
            "LanguageCode": DEFAULT_LANGUAGE,
        }
        return await self._post_auth(ENDPOINT_GET_METER_COUNTER_SERIES, payload)

    async def async_fetch_meter_read_history(self, utility_account_number: str, installation_number: str, pod_value: str, serial_numbers: list | None = None) -> dict | None:
        """GetMeterReadHistory — istoric citiri contor."""
        payload = {
            "utilityAccountNumber": utility_account_number,
            "podValue": pod_value,
            "LanguageCode": DEFAULT_LANGUAGE,
            "InstallationNumber": installation_number,
            "SerialNumber": serial_numbers or [],
        }
        return await self._post_auth(ENDPOINT_GET_METER_READ_HISTORY, payload)

    async def async_fetch_pods(self, utility_account_number: str, account_number: str) -> dict | None:
        """GetPods — puncte de livrare pentru autocitire."""
        payload = {
            "MeterType": "E",
            "UserID": self._user_id,
            "UtilityAccountNumber": utility_account_number,
            "AccountNumber": account_number,
        }
        return await self._post_auth(ENDPOINT_GET_PODS, payload)

    async def async_fetch_previous_meter_read(self, utility_account_number: str, installation_number: str = "", pod_value: str = "", customer_number: str = "") -> dict | None:
        """GetPreviousMeterRead — citirea anterioară a contorului."""
        payload = {
            "UtilityAccountNumber": utility_account_number,
            "InstallationNumber": installation_number,
            "podValue": pod_value,
            "LanguageCode": DEFAULT_LANGUAGE,
            "UserID": self._user_id,
            "BasicValue": "",
            "CustomerNumber": customer_number,
            "Distributor": "",
        }
        return await self._post_auth(ENDPOINT_GET_PREVIOUS_METER_READ, payload)

    async def async_fetch_bill(self, utility_account_number: str, account_number: str) -> dict | None:
        """GetBill — factura curentă."""
        payload = {
            "LanguageCode": DEFAULT_LANGUAGE,
            "UserID": self._user_id,
            "IsBillPDF": "0",
            "UtilityAccountNumber": utility_account_number,
            "AccountNumber": account_number,
        }
        return await self._post_auth(ENDPOINT_GET_BILL, payload)

    async def async_fetch_billing_history(self, utility_account_number: str, account_number: str, from_date: str = "", to_date: str = "") -> dict | None:
        """GetBillingHistoryList — istoricul facturilor."""
        payload = {
            "LanguageCode": DEFAULT_LANGUAGE,
            "UserID": self._user_id,
            "UtilityAccountNumber": utility_account_number,
            "AccountNumber": account_number,
            "FromDate": from_date,
            "ToDate": to_date,
        }
        return await self._post_auth(ENDPOINT_GET_BILLING_HISTORY, payload)

    async def async_fetch_usage(self, utility_account_number: str, account_number: str) -> dict | None:
        """GetUsageGeneration — istoric consum/generare."""
        payload = {
            "date": "", "IsCSR": False, "IsUSD": False, "Mode": "M", "HourlyType": "H",
            "UsageType": "e", "UsageOrGeneration": False, "GroupId": 0,
            "LanguageCode": DEFAULT_LANGUAGE, "Type": "D", "MeterNumber": "",
            "IsEnterpriseUser": False, "SeasonType": 0, "DateFromDaily": "",
            "IsNetUsage": False, "TimeOffset": "120", "UserType": "Residential",
            "DateToDaily": "", "UtilityId": 0, "IsLastTendays": False,
            "UserID": self._user_id, "UtilityAccountNumber": utility_account_number,
            "AccountNumber": account_number,
        }
        return await self._post_auth(ENDPOINT_GET_USAGE, payload)
