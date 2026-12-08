"""Diagnostics intentionally omit all credentials, identifiers and raw payloads."""


async def async_get_config_entry_diagnostics(hass, config_entry):
    runtime = getattr(config_entry, "runtime_data", None)
    if runtime is None:
        return {"loaded": False}
    return {
        "loaded": True,
        "locations": [
            {
                "last_sync": coordinator.data.get("last_sync"),
                "stale_sections": coordinator.data.get("stale_sections", ()),
                "failed_poll": not (coordinator.last_update_success and coordinator.data.get("poll_ok", False)),
            }
            for coordinator in runtime.coordinators.values()
            if coordinator.data is not None
        ],
    }
