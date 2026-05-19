from __future__ import annotations

import asyncio
import json
import sys
from typing import Callable

from bleak import BleakClient, BleakScanner
from bleak.backends.device import BLEDevice

from eufree.parser import parse_notification

NOTIFY_UUID = "4143f7b2-5300-4900-4700-414943415245"
NOTIFY_UUID_FALLBACK = "0000ffb2-0000-1000-8000-00805f9b34fb"
WRITE_UUID = "4143f7b1-5300-4900-4700-414943415245"

EUFY_NAME_FRAGMENTS = ("eufy", "t9140", "bodysense")


def _matches_eufy(device: BLEDevice) -> bool:
    name = (device.name or "").lower()
    return any(frag in name for frag in EUFY_NAME_FRAGMENTS)


async def _find_eufy_device(timeout: float) -> BLEDevice | None:
    stop_event = asyncio.Event()
    found: BLEDevice | None = None

    def _callback(device: BLEDevice, _advertisement_data):
        nonlocal found
        if _matches_eufy(device):
            found = device
            stop_event.set()

    async with BleakScanner(detection_callback=_callback):
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            pass

    return found


async def monitor(
    timeout: float,
    log_file: str | None,
    verbose: bool,
    on_reading: Callable[[dict], None],
) -> None:
    print("Scanning for Eufy scale …", file=sys.stderr)

    try:
        device = await _find_eufy_device(timeout)
    except Exception as exc:
        print(f"Bluetooth scan failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    if device is None:
        print("No Eufy scale found within timeout.", file=sys.stderr)
        raise SystemExit(2)

    device_name = device.name or "Unknown"
    device_address = device.address

    print(f"Found: {device_name} ({device_address})", file=sys.stderr)
    print("Connecting …", file=sys.stderr)

    try:
        async with BleakClient(device, timeout=timeout) as client:
            print("Connected.", file=sys.stderr)
            await _subscribe(client, device_name, device_address, verbose, on_reading, log_file)
    except asyncio.TimeoutError:
        print("Connection timed out.", file=sys.stderr)
        raise SystemExit(3)
    except Exception as exc:
        print(f"Failed to connect: {exc}", file=sys.stderr)
        raise SystemExit(3) from exc


async def _subscribe(
    client: BleakClient,
    device_name: str,
    device_address: str,
    verbose: bool,
    on_reading: Callable[[dict], None],
    log_file: str | None,
) -> None:
    final_event = asyncio.Event()

    notify_uuid = NOTIFY_UUID
    # Fall back to alternate UUID if primary not found
    svc = client.services
    if svc and not any(c.uuid == NOTIFY_UUID for c in svc.characteristics.values()):
        notify_uuid = NOTIFY_UUID_FALLBACK

    def _notification_handler(_sender: int, data: bytearray):
        readings = parse_notification(bytes(data))

        for r in readings:
            r["device_name"] = device_name
            r["device_address"] = device_address

            if verbose:
                print(f"  raw: {r['raw_hex']}", file=sys.stderr)

            on_reading(r)

            if log_file:
                _append_log(log_file, r)

            if r["status"] == "final":
                final_event.set()

    print(f"Subscribing to notifications …", file=sys.stderr)
    await client.start_notify(notify_uuid, _notification_handler)
    print("Waiting for weight data (step on the scale) …", file=sys.stderr)

    try:
        await asyncio.wait_for(final_event.wait(), timeout=30)
    except asyncio.TimeoutError:
        print("No weight reading received within 30 s.", file=sys.stderr)
        raise SystemExit(4)
    finally:
        await client.stop_notify(notify_uuid)


def _append_log(path: str, reading: dict) -> None:
    with open(path, "a") as f:
        f.write(json.dumps(reading) + "\n")
