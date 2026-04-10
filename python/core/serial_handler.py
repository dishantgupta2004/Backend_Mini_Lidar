"""
serial_handler.py — ESP32 serial communication wrapper
======================================================
Thread-safe serial reader for Streamlit integration.
"""

import time
import threading
from collections import deque

try:
    import serial
    import serial.tools.list_ports
    HAS_SERIAL = True
except ImportError:
    HAS_SERIAL = False


def list_serial_ports():
    """Return list of available COM ports."""
    if not HAS_SERIAL:
        return []
    ports = serial.tools.list_ports.comports()
    return [p.device for p in ports]


def parse_cal_line(line):
    """
    Parse a CAL line from ESP32.
    Format: CAL,raw0,raw1,filt0,filt1,temp,hum,pres,bme_ok
    Returns dict or None.
    """
    if not line.startswith("CAL,"):
        return None
    parts = line.strip().split(",")
    if len(parts) != 9:
        return None
    try:
        return {
            "raw0": int(parts[1]),
            "raw1": int(parts[2]),
            "filt0": float(parts[3]),
            "filt1": float(parts[4]),
            "temperature": float(parts[5]),
            "humidity": float(parts[6]),
            "pressure": float(parts[7]),
            "bme_ok": int(parts[8]),
        }
    except (ValueError, IndexError):
        return None


def parse_debug_line(line):
    """Parse a debug CH line. Returns dict or None."""
    line = line.strip()
    if not line.startswith("CH"):
        return None
    try:
        # CH0: raw= 63  V=1235.3 mV  filt=1198.5 mV  cal=1.1985
        ch = int(line[2])
        parts = line.split()
        raw = int(parts[1].split("=")[1])
        voltage = float(parts[2].split("=")[1])
        filt = float(parts[4].split("=")[1])
        cal = float(parts[6].split("=")[1].rstrip(","))
        return {"channel": ch, "raw": raw, "voltage": voltage,
                "filtered": filt, "calibrated": cal}
    except (ValueError, IndexError):
        return None


class SensorReader:
    """
    Threaded serial reader that buffers sensor data.
    Used by Streamlit for non-blocking reads.
    """

    def __init__(self, port, baud=115200, maxlen=500):
        self.port = port
        self.baud = baud
        self.buffer = deque(maxlen=maxlen)
        self.raw_lines = deque(maxlen=100)
        self._running = False
        self._thread = None
        self._ser = None

    def start(self):
        if not HAS_SERIAL:
            raise RuntimeError("pyserial not installed")
        self._ser = serial.Serial(self.port, self.baud, timeout=1)
        time.sleep(2)
        self._running = True
        self._thread = threading.Thread(target=self._read_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=3)
        if self._ser and self._ser.is_open:
            self._ser.close()

    def send_command(self, cmd):
        """Send a single-character command to ESP32."""
        if self._ser and self._ser.is_open:
            self._ser.write(cmd.encode())

    def get_data(self):
        """Return list of all buffered readings and clear."""
        data = list(self.buffer)
        self.buffer.clear()
        return data

    def get_latest(self):
        """Return most recent reading or None."""
        if self.buffer:
            return self.buffer[-1]
        return None

    def get_raw_lines(self):
        """Return raw serial lines."""
        lines = list(self.raw_lines)
        self.raw_lines.clear()
        return lines

    @property
    def is_running(self):
        return self._running

    def _read_loop(self):
        while self._running:
            try:
                if self._ser.in_waiting:
                    line = self._ser.readline().decode('utf-8', errors='ignore').strip()
                    if line:
                        self.raw_lines.append(line)
                        parsed = parse_cal_line(line)
                        if parsed:
                            parsed["timestamp"] = time.time()
                            self.buffer.append(parsed)
                else:
                    time.sleep(0.05)
            except Exception:
                time.sleep(0.1)