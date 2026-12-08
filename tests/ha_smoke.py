"""CI-only compatibility smoke: import against real HA, without running a server."""

from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from homeassistant.config_entries import OptionsFlowWithReload
from homeassistant.util.yaml import load_yaml

from custom_components.hidroelectrica import HidroelectricaRuntimeData
from custom_components.hidroelectrica.config_flow import HidroelectricaConfigFlow, HidroelectricaOptionsFlow
from custom_components.hidroelectrica.coordinator import HidroelectricaCoordinator
from custom_components.hidroelectrica.diagnostics import async_get_config_entry_diagnostics
from custom_components.hidroelectrica.sensor import PaymentDueSensor

root = Path(__file__).resolve().parents[1]
assert HidroelectricaConfigFlow.VERSION == 4
assert issubclass(HidroelectricaOptionsFlow, OptionsFlowWithReload)
assert len(load_yaml(root / "examples/automations.yaml")) == 3
assert json.loads((root / "hacs.json").read_text())["homeassistant"] == "2025.12.0"
print("HA import and example YAML smoke passed")
