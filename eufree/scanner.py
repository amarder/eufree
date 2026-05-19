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
    log_file: str | None,
) -> None:
    final_event = asyncio.Event()

    notify_chars = _find_notify_chars(client, verbose)

    if not notify_chars:
        print("No notify-capable characteristics found on this device.", file=sys.stderr)
        print("Run with --verbose to see available services and characteristics.", file=sys.stderr)
        raise SystemExit(5)

    print(f"Found {len(notify_chars)} notify characteristic(s).", file=sys.stderr)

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

    for char in notify_chars:
        print(f"  Subscribing to {char.uuid} …", file=sys.stderr)
        await client.start_notify(char, _notification_handler)

    print("Waiting for weight data (step on the scale) …", file=sys.stderr)

    try:
        await asyncio.wait_for(final_event.wait(), timeout=30)
    except asyncio.TimeoutError:
        print("No weight reading received within 30 s.", file=sys.stderr)
        raise SystemExit(4)
    finally:
        for char in notify_chars:
            await client.stop_notify(char)


def _append_log(path: str, reading: dict) -> None:
    with open(path, "a") as f:
        f.write(json.dumps(reading) + "\n")
