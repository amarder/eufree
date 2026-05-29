from __future__ import annotations

import asyncio
import json
import logging
import sys
import traceback
from datetime import datetime, timezone
from typing import Callable

from bleak import BleakScanner
from bleak.backends.device import BLEDevice
from bleak.backends.scanner import AdvertisementData
from bleak_retry_connector import BleakClientWithServiceCache
from eufylife_ble_client import EufyLifeBLEDevice, EufyLifeBLEState, MODEL_TO_NAME

# bleak v3 / bleak-retry-connector v4 removed get_services(), but
# eufylife-ble-client v0.1.10 still calls it as a fallback in _ensure_connected.
if not hasattr(BleakClientWithServiceCache, "get_services"):

    async def _get_services(self):
        return self.services

    BleakClientWithServiceCache.get_services = _get_services

MODEL_IDS_BY_PRIORITY = sorted(MODEL_TO_NAME.keys(), key=len, reverse=True)

_LOGGER = logging.getLogger(__name__)


class _EufyDevice(EufyLifeBLEDevice):
    """Wrapper that captures raw hex, adds debug logging, and handles missing battery."""

    raw_hex: str | None = None

    def _notification_handler(self, _sender: int, data: bytearray) -> None:
        if self.raw_hex is None:
            self.raw_hex = data.hex()
        try:
            super()._notification_handler(_sender, data)
        finally:
            self.raw_hex = None

    async def _read_battery_level(self):
        if self._battery_char is None:
            return
        await super()._read_battery_level()

    def _resolve_characteristics(self, services):
        _LOGGER.debug("Resolving characteristics for model=%s", self._model_id)
        _LOGGER.debug("  auth: %s", self._model.auth_characteristics)
        _LOGGER.debug("  notify: %s", self._model.notify_characteristics)
        _LOGGER.debug("  write: %s", self._model.write_characteristics)
        _LOGGER.debug("  battery: %s", self._model.battery_characteristics)

        if services is None:
            _LOGGER.debug("  services is None!")
        else:
            try:
                svc_uuids = [str(s.uuid) for s in services.services.values()]
                _LOGGER.debug("  available services: %s", svc_uuids)
                for svc in services.services.values():
                    char_uuids = [str(c.uuid) for c in svc.characteristics]
                    _LOGGER.debug("    chars in %s: %s", svc.uuid, char_uuids)
            except Exception as e:
                _LOGGER.debug("  error listing services: %s", e)

        return super()._resolve_characteristics(services)


def _detect_model(device: BLEDevice) -> str:
    name = (device.name or "").lower()
    for model_id in MODEL_IDS_BY_PRIORITY:
        if model_id.lower() in name:
            return model_id
    return "eufy T9140"


def _state_to_dict(
    state: EufyLifeBLEState,
    device_name: str,
    device_address: str,
    raw_hex: str | None = None,
) -> dict:
    if state.final_weight_kg is not None:
        weight = state.final_weight_kg
        status = "final"
    elif state.weight_kg is not None:
        weight = state.weight_kg
        status = "settling"
    else:
        weight = 0.0
        status = "settling"

    result: dict = {
        "weight_kg": weight,
        "status": status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "device_name": device_name,
        "device_address": device_address,
    }

    if state.heart_rate is not None:
        result["heart_rate"] = state.heart_rate

    if state.max_weight_exceeded is not None:
        result["max_weight_exceeded"] = state.max_weight_exceeded

    if raw_hex is not None:
        result["raw_hex"] = raw_hex

    return result


async def _find_eufy_device(
    timeout: float,
) -> tuple[BLEDevice, AdvertisementData] | None:
    stop_event = asyncio.Event()
    found: tuple[BLEDevice, AdvertisementData] | None = None

    def _callback(device: BLEDevice, advertisement_data: AdvertisementData) -> None:
        nonlocal found
        name = (device.name or "").lower()
        if "eufy" in name:
            found = (device, advertisement_data)
            stop_event.set()

    async with BleakScanner(detection_callback=_callback):
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            pass

    return found


def _ad_hex_for_model(
    advertisement_data: AdvertisementData, model_id: str
) -> str | None:
    """Extract the relevant manufacturer-data hex for the given model."""
    manufacturer_data = advertisement_data.manufacturer_data
    if not manufacturer_data:
        return None
    values = list(manufacturer_data.values())

    if len(values) > 1:
        if model_id in ("eufy T9130", "eufy T9150"):
            data = next(
                (d for d in values if len(d) >= 18 and d[10] in (0x01, 0x05)), None
            )
        else:
            data = values[-1]
    else:
        data = values[0]

    return data.hex() if data is not None else None


async def monitor(
    timeout: float,
    log_file: str | None,
    verbose: bool,
    on_reading: Callable[[dict], None],
    on_status: Callable[[str], None] | None = None,
) -> None:
    def _status(msg: str) -> None:
        if on_status:
            on_status(msg)
        else:
            print(msg, file=sys.stderr)

    _status("Scanning for Eufy scale…")

    if verbose:
        logging.basicConfig(level=logging.DEBUG, format="%(name)s: %(message)s", stream=sys.stderr)

    try:
        result = await _find_eufy_device(timeout)
    except Exception as exc:
        _status(f"Bluetooth scan failed: {exc}")
        raise SystemExit(1) from exc

    if result is None:
        _status("No Eufy scale found within timeout.")
        raise SystemExit(2)

    device, advertisement_data = result
    device_name = device.name or "Unknown"
    device_address = device.address

    model = _detect_model(device)
    _status(f"Found {device_name} ({model}) — connecting…")

    eufy_device = _EufyDevice(model)

    final_event = asyncio.Event()

    # For ad-only models (T9130/T9150), raw hex comes from advertisement data.
    # For notification models, it's captured by _EufyDevice._notification_handler.
    ad_raw_hex = _ad_hex_for_model(advertisement_data, model)

    def _callback(state: EufyLifeBLEState) -> None:
        if state is None:
            return
        if state.weight_kg is None and state.final_weight_kg is None:
            return
        raw_hex = eufy_device.raw_hex or ad_raw_hex
        reading = _state_to_dict(state, device_name, device_address, raw_hex)
        if verbose:
            _status(f"  weight={reading['weight_kg']} status={reading['status']}")
        on_reading(reading)
        if reading["status"] == "final":
            if log_file:
                _append_log(log_file, reading)
            final_event.set()

    eufy_device.register_callback(_callback)
    eufy_device.set_ble_device_and_advertisement_data(device, advertisement_data)

    if not final_event.is_set():
        try:
            await eufy_device.connect()
        except Exception as exc:
            _status(f"Failed to connect: {exc}")
            _status(traceback.format_exc())
            raise SystemExit(3) from exc

    if not final_event.is_set():
        _status("Waiting for weight — step on the scale…")
        try:
            await asyncio.wait_for(final_event.wait(), timeout=30)
        except asyncio.TimeoutError:
            _status("No weight reading received within 30 s.")
            raise SystemExit(4)

    await eufy_device.stop()


def _append_log(path: str, reading: dict) -> None:
    with open(path, "a") as f:
        f.write(json.dumps(reading) + "\n")
