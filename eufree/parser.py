from __future__ import annotations

from datetime import datetime, timezone


def parse_notification(data: bytes) -> list[dict]:
    results: list[dict] = []

    # Split frames: 16–17 byte payloads contain 2 sub-packets
    if len(data) == 16 or len(data) == 17:
        results.extend(parse_notification(data[:8]))
        results.extend(parse_notification(data[8:16]))
        if len(data) == 17:
            results.extend(parse_notification(data[16:]))
        return results

    # Minimum viable frame: 7 bytes (0xAC 0x02 + weight uint16 + 3 extra + status)
    if len(data) < 7:
        return results
    if data[0] != 0xAC or data[1] != 0x02:
        return results

    weight_raw = int.from_bytes(data[2:4], "little")
    weight_kg = weight_raw / 10.0
    status_byte = data[6]

    if status_byte == 0xCA:
        status = "final"
    elif status_byte == 0xCE:
        status = "settling"
    else:
        status = f"unknown (0x{status_byte:02X})"

    results.append({
        "weight_kg": weight_kg,
        "status": status,
        "raw_hex": data.hex(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })

    return results
