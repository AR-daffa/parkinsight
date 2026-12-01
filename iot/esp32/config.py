# Konfigurasi ESP32 MicroPython untuk ParkInsight
# Skema Demo 2 Sensor:
#   - Sensor A (GPIO 18) = Kendaraan MASUK (IN)
#   - Sensor B (GPIO 19) = Kendaraan KELUAR (OUT)
#   - Durasi halangan IR membedakan motor (< threshold) vs mobil (>= threshold)

# Isi nama & password Wi-Fi jika ingin ESP32 kirim langsung via Wi-Fi.
# Biarkan "NAMA_WIFI_KAMU" jika ingin pakai kabel USB lewat iot/serial_bridge.py.
WIFI_SSID = "NAMA_WIFI_KAMU"
WIFI_PASS = "PASSWORD_WIFI_KAMU"

# Base URL FastAPI (dipakai saat mode Wi-Fi aktif):
# - Lokal (1 Wi-Fi dengan ESP32): "http://192.168.1.15:8000/api/v1"
# - Hosting (Railway): "https://domain-railway-kamu.up.railway.app/api/v1"
API_BASE_URL = "http://192.168.1.15:8000/api/v1"

# Harus sama dengan Device ID di halaman /sensor website
DEVICE_ID = "esp32-motor-01"

# Opsional: isi jika PARKINSIGHT_DEVICE_KEY di backend diset
DEVICE_API_KEY = ""

# Default awal sebelum sinkron dengan pengaturan di website
DEFAULT_PIN_IN = 18
DEFAULT_PIN_OUT = 19
DEFAULT_COOLDOWN_MS = 1500
DEFAULT_DETECTION_MODE = "auto"   # "auto" | "motor" | "mobil"
DEFAULT_MOBIL_THRESHOLD_MS = 600  # < 600ms = motor, >= 600ms = mobil
DEFAULT_MIN_PULSE_MS = 50         # filter noise < 50ms
DEFAULT_MAX_PULSE_MS = 15000      # batas timeout jika objek diam terlalu lama
DEFAULT_VEHICLE_TYPE = "motor"
DEFAULT_GATE_IN = "Gerbang Masuk (Sensor A)"
DEFAULT_GATE_OUT = "Gerbang Keluar (Sensor B)"
