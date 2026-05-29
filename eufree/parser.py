from __future__ import annotations

from datetime import datetime, timezone


def parse_notification(data: bytes, model: str = "eufy T9140") -> list[dict]:
    """Parse raw BLE notification bytes for a given Eufy model.

    Supported models: eufy T9120, T9130, T9140, T9146, T9147, T9148, T9149, T9150.
    """
    results: list[dict] = []

    if model == "eufy T9140":
        results.extend(_parse_t9120_t9140(data))
    elif model in {"eufy T9120"}:
        results.extend(_parse_t9120(data))
    elif model in {"eufy T9146", "eufy T9147"}:
        results.extend(_parse_t9146_t9147(data))
    elif model in {"eufy T9148", "eufy T9149"}:
        results.extend(_parse_t9148_t9149(data))
    else:
        results.extend(_parse_t9120_t9140(data))

    return results


def _common_fields(weight_kg: float, final: bool) -> dict:
    return {
        "weight_kg": weight_kg,
        "status": "final" if final else "settling",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def _parse_t9120_t9140(data: bytes) -> list[dict]:
    results: list[dict] = []

    if len(data) == 16 or len(data) == 17:
        results.extend(_parse_t9120_t9140(data[:8]))
        results.extend(_parse_t9120_t9140(data[8:16]))
        if len(data) == 17:
            results.extend(_parse_t9120_t9140(data[16:]))
        return results

    if len(data) < 7 or data[0] != 0xAC or data[1] != 0x02:
        return results

    weight_kg = ((data[2] << 8) | data[3]) / 10
    status_byte = data[6]

    if status_byte not in (0xCA, 0xCE):
        return results

    r = _common_fields(weight_kg, status_byte == 0xCA)
    r["raw_hex"] = data.hex()
    results.append(r)
    return results


def _parse_t9120(data: bytes) -> list[dict]:
    # t9120: 11 bytes, starts with 0xCF
    results: list[dict] = []

    if len(data) != 11 or data[0] != 0xCF:
        return results

    weight_kg = ((data[4] << 8) | data[3]) / 100
    is_final = data[9] == 0x00

    r = _common_fields(weight_kg, is_final)
    r["raw_hex"] = data.hex()
    if data[9] == 0x02:
        r["max_weight_exceeded"] = True
    results.append(r)
    return results


def _parse_t9146_t9147(data: bytes) -> list[dict]:
    # t9146/t9147: 11 bytes, starts with 0xCF, checksum-validated
    results: list[dict] = []

    if len(data) != 11 or data[0] != 0xCF:
        return results

    from eufylife_ble_client.util import validate_checksum
    if not validate_checksum(bytearray(data)):
        return results

    weight_kg = ((data[4] << 8) | data[3]) / 100
    is_final = data[9] == 0x00

    r = _common_fields(weight_kg, is_final)
    r["raw_hex"] = data.hex()
    if data[9] == 0x02:
        r["max_weight_exceeded"] = True
    results.append(r)
    return results


def _parse_t9148_t9149(data: bytes) -> list[dict]:
    # t9148/t9149: 16 bytes, starts with 0xCF 0x?? 0x00
    results: list[dict] = []

    if len(data) != 16 or data[0] != 0xCF or data[2] != 0x00:
        return results

    weight_kg = ((data[7] << 8) | data[6]) / 100
    is_final = data[12] == 0x00

    r = _common_fields(weight_kg, is_final)
    r["raw_hex"] = data.hex()
    results.append(r)
    return results
