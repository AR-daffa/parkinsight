"""Bridge Python USB Serial (COM Port) -> ParkInsight FastAPI Backend.

Membaca output serial dari ESP32 (MicroPython maupun firmware counter lain)
dan meneruskan heartbeat serta event MASUK/KELUAR + duration_ms ke FastAPI.
"""

from __future__ import annotations

import argparse
import json
import re
import socket
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

import serial
import serial.tools.list_ports

WIB_TZ = timezone(timedelta(hours=7))


def detect_esp32_port() -> str | None:
    ports = list(serial.tools.list_ports.comports())
    for p in ports:
        desc = f"{p.description} {p.manufacturer or ''}".upper()
        if any(k in desc for k in ("CH340", "CP210", "UART", "ESP32", "USB-SERIAL")):
            return p.device
    return ports[0].device if ports else None


def get_local_ip() -> str:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except OSError:
        return "127.0.0.1"


def post_json(url: str, payload: dict, device_key: str = "") -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if device_key:
        headers["x-device-key"] = device_key
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
            return resp.status, json.loads(body) if body else {}
    except urllib.error.HTTPError as err:
        body = err.read().decode("utf-8", errors="ignore")
        return err.code, {"error": body}
    except Exception as exc:
        return 0, {"error": str(exc)}


def parse_serial_event(line: str) -> tuple[str | None, int | None]:
    text = line.strip()
    if not text:
        return None, None

    upper = text.upper()
    if "=== PARKINSIGHT" in upper or ("A -> B = MASUK" in upper and "B -> A = KELUAR" in upper):
        return None, None
    if upper.startswith("SENSOR A:") or "TIDAK MEMBEDAKAN MOTOR" in upper:
        return None, None

    if text.startswith("{") and text.endswith("}"):
        try:
            obj = json.loads(text)
            d = str(obj.get("direction", "")).strip().upper()
            dur = obj.get("duration_ms")
            dur_val = int(dur) if dur is not None else None
            if d in ("IN", "OUT"):
                return d.lower(), dur_val
        except (json.JSONDecodeError, ValueError, TypeError):
            pass

    has_in = bool(re.search(r"\b(MASUK|ENTRY|IN)\b", upper))
    has_out = bool(re.search(r"\b(KELUAR|EXIT|OUT)\b", upper))
    if has_in and not has_out:
        return "in", None
    if has_out and not has_in:
        return "out", None
    return None, None


def main() -> None:
    parser = argparse.ArgumentParser(description="ParkInsight ESP32 Serial Bridge")
    parser.add_argument("--port", default="", help="Port COM ESP32 (misal COM11)")
    parser.add_argument("--baud", type=int, default=115200, help="Baud rate serial")
    parser.add_argument(
        "--api",
        default="http://127.0.0.1:8000/api/v1",
        help="Base URL backend FastAPI",
    )
    parser.add_argument("--device-id", default="esp32-motor-01", help="Device ID sensor")
    parser.add_argument("--device-key", default="", help="Opsional x-device-key")
    args = parser.parse_args()

    port = args.port or detect_esp32_port()
    if not port:
        raise SystemExit("Tidak ada port COM ESP32 yang terdeteksi. Pastikan kabel USB terpasang.")

    api_base = args.api.rstrip("/")
    local_ip = f"{get_local_ip()} ({port})"

    state = {
        "enabled": True,
        "vehicleType": "motor",
        "detectionMode": "auto",
        "mobilThresholdMs": 600,
        "gateIn": "Gerbang Masuk (Sensor A)",
        "gateOut": "Gerbang Keluar (Sensor B)",
    }

    def send_heartbeat() -> None:
        code, resp = post_json(
            f"{api_base}/sensors/{args.device_id}/heartbeat",
            {"ip_address": local_ip},
            device_key=args.device_key,
        )
        if code == 200 and isinstance(resp.get("config"), dict):
            cfg = resp["config"]
            state["enabled"] = bool(cfg.get("enabled", True))
            state["vehicleType"] = cfg.get("vehicleType", state["vehicleType"])
            state["detectionMode"] = cfg.get("detectionMode", state["detectionMode"])
            state["mobilThresholdMs"] = int(
                cfg.get("mobilThresholdMs", state["mobilThresholdMs"])
            )
            state["gateIn"] = cfg.get("gateIn", state["gateIn"])
            state["gateOut"] = cfg.get("gateOut", state["gateOut"])
        elif code != 200:
            print(f"[BRIDGE] Heartbeat gagal (HTTP {code}): {resp}")

    print(f"[BRIDGE] Membuka {port} @ {args.baud} baud -> {api_base} (device: {args.device_id})")
    ser = serial.Serial(port, args.baud, timeout=0.5)
    ser.setDTR(False)
    ser.setRTS(True)
    time.sleep(0.1)
    ser.setRTS(False)

    send_heartbeat()
    last_hb = time.monotonic()
    seq = 0

    try:
        while True:
            now_mono = time.monotonic()
            if now_mono - last_hb >= 8.0:
                last_hb = now_mono
                send_heartbeat()

            raw = ser.readline()
            if not raw:
                continue

            line = raw.decode("utf-8", errors="ignore").strip()
            if not line:
                continue
            print(f"[ESP32] {line}")

            direction, duration_ms = parse_serial_event(line)
            if not direction:
                continue

            if not state["enabled"]:
                print("[BRIDGE] Sensor dinonaktifkan dari website, event diabaikan.")
                continue

            mode = state["detectionMode"]
            if mode in ("motor", "mobil"):
                vtype = mode
            elif duration_ms is not None:
                vtype = "mobil" if duration_ms >= state["mobilThresholdMs"] else "motor"
            else:
                vtype = state["vehicleType"]

            seq += 1
            now_wib = datetime.now(WIB_TZ)
            gate = state["gateIn"] if direction == "in" else state["gateOut"]
            payload = {
                "event_id": f"{args.device_id}-{int(now_wib.timestamp())}-{seq}",
                "device_id": args.device_id,
                "gate": gate,
                "vehicle_type": vtype,
                "direction": direction,
                "count": 1,
                "duration_ms": duration_ms,
                "event_timestamp": now_wib.isoformat(timespec="seconds"),
            }
            code, resp = post_json(
                f"{api_base}/events", payload, device_key=args.device_key
            )
            print(
                f"[BRIDGE -> API] {direction.upper()} {vtype} "
                f"({duration_ms if duration_ms is not None else '-'} ms) HTTP {code}: {resp}"
            )
    except KeyboardInterrupt:
        print("\n[BRIDGE] Dihentikan.")
    finally:
        ser.close()


if __name__ == "__main__":
    main()
