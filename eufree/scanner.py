from __future__ import annotations

import asyncio
import json
import sys
from typing import Callable

from bleak import BleakClient, BleakScanner
from bleak.backends.device import BLEDevice
from bleak.backends.characteristic import BleakGATTCharacteristic

from eufree.parser import parse_notification

EUFY_NAME_FRAGMENTS = ("eufy", "t9140", "bodysense", "scale")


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
    on_status: Callable[[str], None] | None = None,
) -> None:
    def _status(msg: str) -> None:
        if on_status:
            on_status(msg)
        else:
            print(msg, file=sys.stderr)

    _status("Scanning for Eufy scale…")

    try:
        device = await _find_eufy_device(timeout)
    except Exception as exc:
        _status(f"Bluetooth scan failed: {exc}")
        raise SystemExit(1) from exc

    if device is None:
        _status("No Eufy scale found within timeout.")
        raise SystemExit(2)

    device_name = device.name or "Unknown"
    device_address = device.address

    _status(f"Found {device_name} — connecting…")

    try:
        async with BleakClient(device, timeout=timeout) as client:
            _status("Connected — subscribing to notifications…")
            await _subscribe(client, device_name, device_address, verbose, on_reading, on_status, log_file)
    except asyncio.TimeoutError:
        _status("Connection timed out.")
        raise SystemExit(3)
    except Exception as exc:
        _status(f"Failed to connect: {exc}")
        raise SystemExit(3) from exc


def _find_notify_chars(client: BleakClient, verbose: bool) -> list[BleakGATTCharacteristic]:
    chars: list[BleakGATTCharacteristic] = []

    if verbose:
        print("Discovered services:", file=sys.stderr)

    for service in client.services:
        if verbose:
            print(f"  Service {service.uuid}:", file=sys.stderr)
        for char in service.characteristics:
            props = char.properties
            if verbose:
                print(f"    {char.uuid} props={props}", file=sys.stderr)
            if "notify" in props:
                chars.append(char)

    return chars


async def _subscribe(
    client: BleakClient,
    device_name: str,
    device_address: str,
    verbose: bool,
    on_reading: Callable[[dict], None],
    on_status: Callable[[str], None] | None,
    log_file: str | None,
) -> None:
    def _status(msg: str) -> None:
        if on_status:
            on_status(msg)
        else:
            print(msg, file=sys.stderr)

    final_event = asyncio.Event()

    notify_chars = _find_notify_chars(client, verbose)

    if not notify_chars:
        _status("No notify-capable characteristics found on this device.")
        _status("Run with --verbose to see available services and characteristics.")
        raise SystemExit(5)

    if verbose:
        print(f"Found {len(notify_chars)} notify characteristic(s).", file=sys.stderr)

    def _notification_handler(_sender: int, data: bytearray):
        readings = parse_notification(bytes(data))

        for r in readings:
            r["device_name"] = device_name
            r["device_address"] = device_address

            if verbose:
                print(f"  raw: {r['raw_hex']}", file=sys.stderr)

            on_reading(r)

            if r["status"] == "final":
                if log_file:
                    _append_log(log_file, r)
                final_event.set()

    for char in notify_chars:
        await client.start_notify(char, _notification_handler)

    _status("Waiting for weight — step on the scale…")

    try:
        await asyncio.wait_for(final_event.wait(), timeout=30)
    except asyncio.TimeoutError:
        _status("No weight reading received within 30 s.")
        raise SystemExit(4)
    finally:
        for char in notify_chars:
            await client.stop_notify(char)


def _append_log(path: str, reading: dict) -> None:
    with open(path, "a") as f:
        f.write(json.dumps(reading) + "\n")
