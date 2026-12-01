"""Skrip Python untuk flash MicroPython ke ESP32 dan upload kode ParkInsight."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
ESP32_SRC_DIR = Path(__file__).resolve().parent / "esp32"
MP_PAGE_URL = "https://micropython.org/download/ESP32_GENERIC/"


def fetch_latest_bin(dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 500_000:
        print(f"[MP] Memakai cache firmware: {dest}")
        return dest
    print(f"[MP] Mengambil daftar firmware dari {MP_PAGE_URL} ...")
    html = urllib.request.urlopen(MP_PAGE_URL, timeout=20).read().decode("utf-8", "ignore")
    matches = re.findall(r"/resources/firmware/ESP32_GENERIC-[^\"'>\s]+\.bin", html)
    # Pilih rilis stabil (bukan preview/nightly jika ada)
    stable = [m for m in matches if "preview" not in m.lower()] or matches
    if not stable:
        raise RuntimeError("Tidak menemukan file .bin MicroPython ESP32_GENERIC.")
    url = f"https://micropython.org{stable[0]}"
    print(f"[MP] Mengunduh {url} ...")
    urllib.request.urlretrieve(url, dest)
    print(f"[MP] Tersimpan ({dest.stat().st_size} bytes)")
    return dest


def run(cmd: list[str]) -> None:
    print("[RUN]", " ".join(cmd))
    subprocess.run(cmd, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Flash MicroPython & Upload Kode ESP32")
    parser.add_argument("--port", default="COM11", help="Port COM ESP32 (default: COM11)")
    parser.add_argument("--skip-erase", action="store_true", help="Lewati erase & flash bin, hanya upload .py")
    args = parser.parse_args()

    py = sys.executable
    if not args.skip_erase:
        bin_path = fetch_latest_bin(Path(tempfile.gettempdir()) / "esp32_micropython_generic.bin")
        run([py, "-m", "esptool", "--chip", "esp32", "--port", args.port, "erase-flash"])
        run(
            [
                py,
                "-m",
                "esptool",
                "--chip",
                "esp32",
                "--port",
                args.port,
                "--baud",
                "460800",
                "write-flash",
                "-z",
                "0x1000",
                str(bin_path),
            ]
        )
        time.sleep(4.0)

    run(
        [
            py,
            "-m",
            "mpremote",
            "connect",
            args.port,
            "fs",
            "cp",
            str(ESP32_SRC_DIR / "config.py"),
            ":config.py",
            "+",
            "fs",
            "cp",
            str(ESP32_SRC_DIR / "main.py"),
            ":main.py",
            "+",
            "reset",
        ]
    )
    print("[DONE] MicroPython & kode ParkInsight berhasil di-upload ke ESP32!")


if __name__ == "__main__":
    main()
