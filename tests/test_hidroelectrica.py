"""Offline regression tests: no HA installation or iHidro account needed."""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
import importlib
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import AsyncMock, patch


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "custom_components" / "hidroelectrica"
NOW = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)


def module(name, **attributes):
    result = types.ModuleType(name)
    result.__dict__.update(attributes)
    return result


class CoordinatorBase:
    def __init__(self, hass, logger, *, config_entry, name, update_interval):
        self.data = None
        self.last_update_success = True
        self.update_interval = update_interval

    @classmethod
    def __class_getitem__(cls, item):
        return cls


class CoordinatorEntity(CoordinatorBase):
    def __init__(self, coordinator):
        self.coordinator = coordinator


class UpdateFailed(Exception):
    pass


class ConfigEntryAuthFailed(Exception):
    pass


stub = {
    "hidro_offline": module("hidro_offline", __path__=[str(PACKAGE)]),
    "homeassistant": module("homeassistant", __path__=[]),
    "homeassistant.components": module("homeassistant.components", __path__=[]),
    "homeassistant.components.sensor": module(
        "homeassistant.components.sensor", SensorEntity=type("SensorEntity", (), {}),
        SensorDeviceClass=types.SimpleNamespace(TIMESTAMP="timestamp", DATE="date", MONETARY="monetary"),
    ),
    "homeassistant.config_entries": module("homeassistant.config_entries", ConfigEntry=object),
    "homeassistant.const": module(
        "homeassistant.const", Platform=types.SimpleNamespace(SENSOR="sensor"),
        UnitOfEnergy=types.SimpleNamespace(KILO_WATT_HOUR="kWh"),
    ),
    "homeassistant.core": module("homeassistant.core", HomeAssistant=object),
    "homeassistant.exceptions": module("homeassistant.exceptions", ConfigEntryAuthFailed=ConfigEntryAuthFailed),
    "homeassistant.helpers": module("homeassistant.helpers", __path__=[], entity_registry=None),
    "homeassistant.helpers.selector": module("homeassistant.helpers.selector", SelectOptionDict=dict),
    "homeassistant.helpers.device_registry": module(
        "homeassistant.helpers.device_registry", DeviceEntryType=object, DeviceInfo=dict,
    ),
    "homeassistant.helpers.entity_platform": module("homeassistant.helpers.entity_platform", AddEntitiesCallback=object),
    "homeassistant.helpers.update_coordinator": module(
        "homeassistant.helpers.update_coordinator", DataUpdateCoordinator=CoordinatorBase,
        UpdateFailed=UpdateFailed, CoordinatorEntity=CoordinatorEntity,
    ),
    "homeassistant.util": module("homeassistant.util", dt=types.SimpleNamespace(utcnow=lambda: NOW, now=lambda: NOW)),
}

with patch.dict(sys.modules, stub):
    api = importlib.import_module("hidro_offline.api")
    helpers = importlib.import_module("hidro_offline.helpers")
    sensor = importlib.import_module("hidro_offline.sensor")
    coordinator = importlib.import_module("hidro_offline.coordinator")
    diagnostics = importlib.import_module("hidro_offline.diagnostics")


def result(**values):
    return {"result": values}


def invoice_payload(rows):
    return result(objBillingHistoryEntity=rows)


class FinancialTests(unittest.TestCase):
    def setUp(self):
        self.co = types.SimpleNamespace(uan="a", data={}, section_is_fresh=lambda section: True)

    def test_numeric_formats(self):
        for value in (1234.56, "1234.56", "1.234,56", "1\u202f234,56"):
            with self.subTest(value=value):
                self.assertEqual(helpers.parse_romanian_amount(value), Decimal("1234.56"))

    def test_empty_is_not_paid(self):
        item = sensor.SoldFacturaSensor(self.co, None)
        for missing in (None, "", "NaN", "inf", "unknown", True):
            self.co.data["bill"] = result(rembalance=missing)
            self.assertIsNone(item.native_value)
            self.assertIsNone(item.extra_state_attributes["payable_ron"])

    def test_credit_balance_and_invoice_are_independent(self):
        item = sensor.SoldFacturaSensor(self.co, None)
        self.co.data["bill"] = result(rembalance="-15,50", billamount="200.25")
        self.assertEqual(item.native_value, "Credit")
        self.assertEqual(item.extra_state_attributes["payable_ron"], 0)
        self.assertEqual(item.extra_state_attributes["credit_ron"], 15.50)
        self.assertEqual(item.extra_state_attributes["last_invoice_amount_ron"], 200.25)
        self.co.data["bill"] = result(rembalance=0)
        self.assertEqual(item.native_value, "Nu")

    def test_due_date_not_overdue_on_the_due_day(self):
        item = sensor.FacturaRestantaSensor(self.co, None)
        self.co.data["bill"] = result(rembalance="20", duedate="20261208")
        self.assertEqual(item.native_value, "Nu")
        self.co.data["bill"] = result(rembalance="20", duedate="20261207")
        self.assertEqual(item.native_value, "Da")
        self.co.data["bill"] = result(rembalance="20")
        self.assertIsNone(item.native_value)

    def test_latest_invoice_stable_and_ignores_invalid_dates(self):
        item = sensor.LatestInvoiceSensor(self.co, None)
        latest = {"invoiceDate": "08/12/2026", "invoiceId": "private-ref", "amount": "60,20"}
        older = {"invoiceDate": "01/12/2026", "invoiceId": "older"}
        self.co.data["billing_history"] = invoice_payload([latest, {"invoiceDate": "?"}, older])
        previous = item.extra_state_attributes["invoice_key"]
        self.co.data["billing_history"] = invoice_payload([older, latest])
        self.assertEqual(previous, item.extra_state_attributes["invoice_key"])
        self.assertNotEqual(previous, "private-ref")
        self.assertEqual(item.native_value, 60.20)
        self.assertEqual(item._attr_native_unit_of_measurement, "RON")
        self.assertEqual(item._attr_icon, "mdi:receipt-text-outline")
        self.assertEqual(item.extra_state_attributes["amount_ron"], 60.20)
        self.co.section_is_fresh = lambda _: False
        self.assertFalse(item.extra_state_attributes["data_fresh"])

    def test_latest_invoice_negative_zero_and_equal_amounts(self):
        item = sensor.LatestInvoiceSensor(self.co, None)
        def invoice(value, identity):
            return invoice_payload([{"invoiceDate": "08/12/2026", "invoiceId": identity, "amount": value}])
        self.assertIsNone(item.native_value)
        self.co.data["billing_history"] = invoice("-172,87", "first")
        self.assertEqual(item.native_value, -172.87)
        first = item.extra_state_attributes["invoice_key"]
        self.co.data["billing_history"] = invoice("-172,87", "second")
        self.assertEqual(item.native_value, -172.87)
        self.assertNotEqual(item.extra_state_attributes["invoice_key"], first)
        self.co.data["billing_history"] = invoice(0, "third")
        self.assertEqual(item.native_value, 0)
        self.co.data["billing_history"] = invoice("", "fourth")
        self.assertIsNone(item.native_value)

    def test_import_never_uses_export_register(self):
        self.co.data["meter_read_history"] = result(Data=[
            {"Date": "08/12/2026", "Registers": "2.8.0", "Index": "900"},
            {"Date": "02/12/2026", "Registers": "1.8.0", "Index": "210"},
        ])
        self.assertEqual(sensor.IndexEnergieSensor(self.co, None).native_value, 210)
        self.assertEqual(sensor.IndexEnergieProdusSensor(self.co, None).native_value, 900)

    def test_window_unknown_when_stale_and_february_boundary(self):
        window = sensor.CitirePermisaSensor(self.co, None)
        self.co.data["window_dates"] = result(Data={"Is_Window_Open": 1})
        self.assertEqual(window.native_value, "Da")
        self.co.section_is_fresh = lambda _: False
        self.assertIsNone(window.native_value)
        self.assertEqual(sensor._compute_closing_date({
            "OpeningDate": "28", "ClosingDate": "2", "NextMonthOpeningDate": "28/02/2027"
        }), "02/03/2027")


class TransportTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = api.HidroelectricaApiClient("test@example.invalid", "synthetic-password")

    async def test_timeout_flags_and_no_secrets_in_arguments(self):
        process = types.SimpleNamespace(
            returncode=0, communicate=AsyncMock(return_value=(b'{"result":{}}\n200', b""))
        )
        with patch.object(api.asyncio, "create_subprocess_exec", AsyncMock(return_value=process)) as launch:
            await self.client._run_curl("POST", "https://example.invalid", {"Authorization": "Basic test-token"},
                                        {"password": 'synthetic-password "quoted"'})
        args, _ = launch.call_args
        self.assertNotIn("-k", args)
        self.assertNotIn("--insecure", args)
        self.assertNotIn("-v", args)
        self.assertIn("--max-time", args)
        self.assertNotIn("synthetic-password", " ".join(args))
        self.assertNotIn("test-token", " ".join(args))
        self.assertIn(b"synthetic-password", process.communicate.call_args.args[0])
        self.assertIn(b"test-token", process.communicate.call_args.args[0])

    @unittest.skipUnless(shutil.which("curl") and shutil.which("openssl"), "curl and openssl required")
    async def test_real_curl_requires_trusted_tls_and_preserves_stdin_json(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                content = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                payload = json.dumps({
                    "data": json.loads(content),
                    "auth": self.headers.get("Authorization"),
                }).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        with tempfile.TemporaryDirectory() as tmp:
            cert, key = str(Path(tmp) / "cert.pem"), str(Path(tmp) / "key.pem")
            subprocess.run([
                "openssl", "req", "-x509", "-nodes", "-newkey", "rsa:2048", "-days", "1",
                "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1",
                "-keyout", key, "-out", cert,
            ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            with HTTPServer(("127.0.0.1", 0), Handler) as server:
                tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                tls.load_cert_chain(cert, key)
                server.socket = tls.wrap_socket(server.socket, server_side=True)
                worker = threading.Thread(target=server.serve_forever)
                worker.start()
                try:
                    url = f"https://127.0.0.1:{server.server_port}/"
                    auth = {"Authorization": "Basic synthetic-token"}
                    body = {"password": 'non-secret "quotes" \u021b \n \\ preserved'}
                    with patch.dict(os.environ, {"NO_PROXY": "127.0.0.1"}):
                        with self.assertRaisesRegex(api.HidroelectricaApiError, "curl 60"):
                            await self.client._run_curl("POST", url, auth, body)
                        with patch.dict(os.environ, {"CURL_CA_BUNDLE": cert}):
                            response = await self.client._run_curl("POST", url, auth, body)
                    self.assertEqual(response, {"data": body, "auth": "Basic synthetic-token"})
                finally:
                    server.shutdown()
                    worker.join()

    async def test_http_errors_do_not_read_or_expose_error_body(self):
        responses = {401: api.HidroelectricaAuthError, 429: api.HidroelectricaApiError, 500: api.HidroelectricaApiError}
        for status, exception in responses.items():
            self.client._retry_after = 0
            process = types.SimpleNamespace(returncode=0, communicate=AsyncMock(
                return_value=(f"test-token\n{status}".encode(), b"")
            ))
            with patch.object(api.asyncio, "create_subprocess_exec", AsyncMock(return_value=process)):
                with self.assertRaises(exception) as error:
                    await self.client._run_curl("POST", "https://example.invalid", {})
            self.assertNotIn("test-token", str(error.exception))
            if status == 429:
                with patch.object(api.asyncio, "create_subprocess_exec", AsyncMock()) as launch:
                    with self.assertRaises(api.HidroelectricaApiError):
                        await self.client._run_curl("POST", "https://example.invalid", {})
                    launch.assert_not_awaited()

    async def test_concurrent_expiry_renews_once(self):
        client = self.client
        client._session_token = "old"
        client._user_id = "original"
        arrived = 0
        both = asyncio.Event()

        async def send(method, url, headers, body):
            nonlocal arrived
            if body["UserID"] == "original":
                arrived += 1
                if arrived == 2:
                    both.set()
                await both.wait()
                raise api.HidroelectricaAuthError("Expired")
            self.assertEqual(body["UserID"], "renewed")
            return {"ok": True}

        async def login():
            client._session_token = "new"
            client._user_id = "renewed"
            client._token_generation += 1
            return True

        with patch.object(client, "_run_curl", side_effect=send), patch.object(client, "async_login", side_effect=login) as auth:
            outputs = await asyncio.wait_for(asyncio.gather(
                client._post_auth("/one", {"UserID": "original"}),
                client._post_auth("/two", {"UserID": "original"}),
            ), timeout=1)
        self.assertEqual(outputs, [{"ok": True}, {"ok": True}])
        auth.assert_awaited_once()

    async def test_network_failure_does_not_trigger_login(self):
        self.client._session_token = "valid"
        with patch.object(self.client, "_run_curl", side_effect=api.HidroelectricaApiError("HTTP 500")), \
             patch.object(self.client, "async_login", new_callable=AsyncMock) as auth:
            with self.assertRaises(api.HidroelectricaApiError):
                await self.client._post_auth("/bill", {})
        auth.assert_not_awaited()


class PollingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = types.SimpleNamespace(**{
            f"async_fetch_{name}": AsyncMock(return_value=value) for name, value in {
                "multi_meter": result(MeterDetails=[]),
                "bill": result(rembalance="80,12"),
                "window_dates_enc": result(Data={"Is_Window_Open": 0}),
                "window_dates": result(Data={"Is_Window_Open": 0}),
                "pods": result(Data=[{"installation": "id", "pod": "pod"}]),
                "previous_meter_read": result(Data=[{"registerNo": "1.8.0"}]),
                "meter_counter_series": result(Data=[{"CounterSeries": "one"}]),
                "meter_read_history": result(Data=[{"Index": "3"}]),
                "usage": result(Data=[{"UsageValue": 10}]),
                "billing_history": invoice_payload([{"invoiceDate": "08/12/2026"}]),
            }.items()
        })
        self.co = coordinator.HidroelectricaCoordinator(None, self.client, "uan", "contr", 1800, None)

    async def test_failed_bill_does_not_discard_fresh_window_or_report_old_balance_as_fresh(self):
        self.co.data = await self.co._async_update_data()
        self.assertTrue(self.co.section_is_fresh("bill"))
        self.client.async_fetch_bill.side_effect = api.HidroelectricaApiError("timeout")
        self.client.async_fetch_window_dates.return_value = result(Data={"Is_Window_Open": 1})
        with patch.object(coordinator.dt_util, "utcnow", return_value=NOW + timedelta(minutes=30)):
            self.co.data = await self.co._async_update_data()
            self.assertFalse(self.co.section_is_fresh("bill"))
            self.assertTrue(self.co.section_is_fresh("window_dates"))
            self.assertEqual(self.co.data["bill"]["result"]["rembalance"], "80,12")
        self.client.async_fetch_billing_history.assert_awaited_once()

    async def test_empty_history_marks_snapshot_stale_and_zero_updates_balance(self):
        self.co.data = await self.co._async_update_data()
        self.client.async_fetch_billing_history.return_value = invoice_payload([])
        self.client.async_fetch_bill.return_value = result(rembalance=0)
        with patch.object(coordinator.dt_util, "utcnow", return_value=NOW + coordinator.HEAVY_INTERVAL):
            self.co.data = await self.co._async_update_data()
            self.assertEqual(self.co.data["bill"]["result"]["rembalance"], 0)
            self.assertTrue(self.co.section_is_fresh("bill"))
            self.assertFalse(self.co.section_is_fresh("billing_history"))
            self.assertTrue(self.co.data["billing_history"]["result"]["objBillingHistoryEntity"])

    async def test_auth_failure_surfaces_even_after_a_successful_poll(self):
        self.co.data = await self.co._async_update_data()
        self.client.async_fetch_bill.side_effect = api.HidroelectricaAuthError("expired")
        with self.assertRaises(ConfigEntryAuthFailed):
            await self.co._async_update_data()

    async def test_multiple_pods_never_use_first_arbitrarily(self):
        self.client.async_fetch_pods.return_value = result(Data=[
            {"pod": "a", "installation": "x"}, {"pod": "b", "installation": "y"},
        ])
        self.co.data = await self.co._async_update_data()
        self.client.async_fetch_meter_read_history.assert_not_awaited()
        self.assertTrue(self.co.section_is_fresh("bill"))

    async def test_diagnostics_does_not_expose_raw_data_or_credentials(self):
        self.co.data = await self.co._async_update_data()
        entry = types.SimpleNamespace(data={"password": "top-secret"}, runtime_data=types.SimpleNamespace(
            coordinators={"uan": self.co}
        ))
        dump = json.dumps(await diagnostics.async_get_config_entry_diagnostics(None, entry))
        for value in ("top-secret", "rembalance", "uan", "80,12"):
            self.assertNotIn(value, dump)
