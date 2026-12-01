import json
import time
import network
import ntptime
import urequests
from machine import Pin

import config


def wifi_configured():
    return (
        bool(getattr(config, "WIFI_SSID", ""))
        and config.WIFI_SSID != "NAMA_WIFI_KAMU"
    )


def connect_wifi():
    if not wifi_configured():
        return None
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if not wlan.isconnected():
        print("[WIFI] Menghubungkan ke", config.WIFI_SSID)
        wlan.connect(config.WIFI_SSID, config.WIFI_PASS)
        for _ in range(30):
            if wlan.isconnected():
                break
            time.sleep_ms(500)
    if wlan.isconnected():
        print("[WIFI] Terhubung! IP:", wlan.ifconfig()[0])
    else:
        print("[WIFI] Belum terhubung, pakai mode Serial USB / retry nanti.")
    return wlan


def sync_ntp():
    try:
        ntptime.settime()
        print("[NTP] Waktu UTC tersinkronisasi.")
        return True
    except Exception as exc:
        print("[NTP] Gagal sinkronisasi:", exc)
        return False


def iso_wib_now():
    t = time.localtime(time.time() + 7 * 3600)
    return "%04d-%02d-%02dT%02d:%02d:%02d+07:00" % (
        t[0],
        t[1],
        t[2],
        t[3],
        t[4],
        t[5],
    )


def build_headers():
    headers = {"Content-Type": "application/json"}
    if getattr(config, "DEVICE_API_KEY", ""):
        headers["x-device-key"] = config.DEVICE_API_KEY
    return headers


def classify_vehicle(duration_ms, state):
    mode = state["detection_mode"]
    if mode in ("motor", "mobil"):
        return mode
    if duration_ms >= state["mobil_threshold_ms"]:
        return "mobil"
    return "motor"


def send_heartbeat(wlan, state):
    if wlan is None or not wlan.isconnected():
        return
    url = "%s/sensors/%s/heartbeat" % (config.API_BASE_URL, config.DEVICE_ID)
    ip_addr = wlan.ifconfig()[0]
    try:
        rssi = wlan.status("rssi")
    except Exception:
        rssi = None

    payload = {"ip_address": ip_addr}
    if rssi is not None:
        payload["rssi"] = rssi

    resp = None
    try:
        resp = urequests.post(url, json=payload, headers=build_headers(), timeout=5)
        if resp.status_code == 200:
            data = resp.json()
            cfg = data.get("config") or {}
            state["enabled"] = bool(cfg.get("enabled", state["enabled"]))
            state["detection_mode"] = cfg.get(
                "detectionMode", state["detection_mode"]
            )
            state["mobil_threshold_ms"] = int(
                cfg.get("mobilThresholdMs", state["mobil_threshold_ms"])
            )
            state["vehicle_type"] = cfg.get("vehicleType", state["vehicle_type"])
            state["gate_in"] = cfg.get("gateIn", state["gate_in"])
            state["gate_out"] = cfg.get("gateOut", state["gate_out"])
            state["cooldown_ms"] = int(cfg.get("cooldownMs", state["cooldown_ms"]))

            new_pin_in = int(cfg.get("pinIn", state["pin_in"]))
            new_pin_out = int(cfg.get("pinOut", state["pin_out"]))
            if new_pin_in != state["pin_in"]:
                state["pin_in"] = new_pin_in
                state["ir_in"] = Pin(new_pin_in, Pin.IN)
                print("[CFG] Pin Sensor A (IN) diubah ke GPIO", new_pin_in)
            if new_pin_out != state["pin_out"]:
                state["pin_out"] = new_pin_out
                state["ir_out"] = Pin(new_pin_out, Pin.IN)
                print("[CFG] Pin Sensor B (OUT) diubah ke GPIO", new_pin_out)
        else:
            print("[HB] HTTP", resp.status_code)
    except Exception as exc:
        print("[HB] Error:", exc)
    finally:
        if resp is not None:
            resp.close()


def emit_event(wlan, state, direction, duration_ms):
    vtype = classify_vehicle(duration_ms, state)
    # Selalu cetak JSON ke USB Serial agar serial_bridge.py bisa membacanya
    serial_evt = {
        "direction": direction,
        "duration_ms": duration_ms,
        "vehicle_type": vtype,
    }
    print(json.dumps(serial_evt))

    if not state["enabled"]:
        print("[EVENT] Sensor dinonaktifkan dari website, skip Wi-Fi POST.")
        return
    if wlan is None or not wlan.isconnected():
        return

    state["seq"] += 1
    gate_name = state["gate_in"] if direction == "in" else state["gate_out"]
    ts = iso_wib_now()
    event_id = "%s-%d-%d" % (config.DEVICE_ID, int(time.time()), state["seq"])
    url = "%s/events" % config.API_BASE_URL

    payload = {
        "event_id": event_id,
        "device_id": config.DEVICE_ID,
        "gate": gate_name,
        "vehicle_type": vtype,
        "direction": direction,
        "count": 1,
        "duration_ms": duration_ms,
        "event_timestamp": ts,
    }

    resp = None
    try:
        resp = urequests.post(url, json=payload, headers=build_headers(), timeout=5)
        print("[POST %s] HTTP %d %s" % (direction.upper(), resp.status_code, resp.text))
    except Exception as exc:
        print("[POST] Error:", exc)
    finally:
        if resp is not None:
            resp.close()


def main():
    print("=== PARKINSIGHT MICROPYTHON NODE ===")
    wlan = connect_wifi()
    ntp_ok = False
    if wlan is not None and wlan.isconnected():
        ntp_ok = sync_ntp()

    state = {
        "enabled": True,
        "detection_mode": config.DEFAULT_DETECTION_MODE,
        "mobil_threshold_ms": config.DEFAULT_MOBIL_THRESHOLD_MS,
        "vehicle_type": config.DEFAULT_VEHICLE_TYPE,
        "gate_in": config.DEFAULT_GATE_IN,
        "gate_out": config.DEFAULT_GATE_OUT,
        "pin_in": config.DEFAULT_PIN_IN,
        "pin_out": config.DEFAULT_PIN_OUT,
        "cooldown_ms": config.DEFAULT_COOLDOWN_MS,
        "ir_in": Pin(config.DEFAULT_PIN_IN, Pin.IN),
        "ir_out": Pin(config.DEFAULT_PIN_OUT, Pin.IN),
        "seq": 0,
    }

    send_heartbeat(wlan, state)

    # State pelacakan pulsa LOW (Active LOW) untuk masing-masing sensor
    in_active = False
    out_active = False
    in_start_ms = 0
    out_start_ms = 0
    last_in_done_ms = 0
    last_out_done_ms = 0
    last_hb_ms = time.ticks_ms()

    print(
        "[READY] Sensor A (Masuk)=GPIO%d | Sensor B (Keluar)=GPIO%d"
        % (state["pin_in"], state["pin_out"])
    )

    while True:
        now_ms = time.ticks_ms()

        if wlan is not None and time.ticks_diff(now_ms, last_hb_ms) >= 10000:
            last_hb_ms = now_ms
            if not wlan.isconnected():
                wlan = connect_wifi()
            if wlan is not None and wlan.isconnected() and not ntp_ok:
                ntp_ok = sync_ntp()
            send_heartbeat(wlan, state)

        # --- Sensor A: Masuk (IN) ---
        val_in = state["ir_in"].value()
        if val_in == 0 and not in_active:
            if time.ticks_diff(now_ms, last_in_done_ms) > state["cooldown_ms"]:
                in_active = True
                in_start_ms = now_ms
        elif val_in == 1 and in_active:
            in_active = False
            dur_in = time.ticks_diff(now_ms, in_start_ms)
            if config.DEFAULT_MIN_PULSE_MS <= dur_in <= config.DEFAULT_MAX_PULSE_MS:
                last_in_done_ms = now_ms
                emit_event(wlan, state, "in", dur_in)

        # --- Sensor B: Keluar (OUT) ---
        val_out = state["ir_out"].value()
        if val_out == 0 and not out_active:
            if time.ticks_diff(now_ms, last_out_done_ms) > state["cooldown_ms"]:
                out_active = True
                out_start_ms = now_ms
        elif val_out == 1 and out_active:
            out_active = False
            dur_out = time.ticks_diff(now_ms, out_start_ms)
            if config.DEFAULT_MIN_PULSE_MS <= dur_out <= config.DEFAULT_MAX_PULSE_MS:
                last_out_done_ms = now_ms
                emit_event(wlan, state, "out", dur_out)

        time.sleep_ms(15)


main()
