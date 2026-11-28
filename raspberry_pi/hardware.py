"""ESP32 USB-serial hardware bridge for ScareX movement and flap control.

Public compatibility surface retained from the former GPIO implementation:
``HardwareController``, ``hardware``, ``move_forward``, ``move_backward``,
``turn_left``, ``turn_right``, ``stop_motors``, ``rotate_camera_servo``,
``execute_scare_motion``, ``stop_scare_motion``, ``get_distance``, and
``emergency_stop``. Servo, ultrasonic, LEDs, and buzzer are safe stubs.
"""
import glob
import os
import threading
import time

import raspberry_pi.config as config

try:
    import serial
except ImportError:
    serial = None


class _NoopBuzzer:
    def on(self): print("[MOCK-HW] buzzer -> ON (not connected)")
    def off(self): print("[MOCK-HW] buzzer -> OFF (not connected)")
    def beep(self, on_time=0.15, off_time=0.1, n=3): print("[MOCK-HW] buzzer -> BEEP (not connected)")


class _NoopServo:
    def min(self): print("[MOCK-HW] camera servo -> MIN (not connected)")
    def mid(self): print("[MOCK-HW] camera servo -> MID (not connected)")
    def max(self): print("[MOCK-HW] camera servo -> MAX (not connected)")
    def detach(self): pass


class _NoopLED:
    def on(self): pass
    def off(self): pass
    def blink(self, on_time=0.5, off_time=0.5): pass


class HardwareController:
    """Thread-safe serial bridge with automatic reconnect and mock fallback."""

    def __init__(self, serial_factory=None, start_heartbeat=True):
        self.lock = threading.RLock()  # The single lock guarding every serial write.
        self._serial_factory = serial_factory or (serial.Serial if serial else None)
        self._serial = None
        self.port = None
        self.is_mock = True
        self.is_scaring = False
        self._closed = False
        self._last_connect_attempt = 0.0
        self.camera_servo, self.led_status, self.led_scare = _NoopServo(), _NoopLED(), _NoopLED()
        self.buzzer = _NoopBuzzer()
        self._connect()
        self._heartbeat_thread = None
        if start_heartbeat:
            self._heartbeat_thread = threading.Thread(target=self._heartbeat_loop, name="scarex-esp32-heartbeat", daemon=True)
            self._heartbeat_thread.start()

    @staticmethod
    def _clamp(value, low, high):
        return max(low, min(high, int(value)))

    def _candidate_ports(self):
        override = os.getenv("SCAREX_ESP32_PORT", getattr(config, "ESP32_PORT", "")).strip()
        return [override] if override else sorted(glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*"))

    def _connect(self, force=False):
        """Attempt a non-fatal connection; callers remain in mock mode on failure."""
        if self._closed or self._serial is not None or self._serial_factory is None:
            return self._serial is not None
        now = time.monotonic()
        if not force and now - self._last_connect_attempt < 0.2:
            return False
        self._last_connect_attempt = now
        baud = int(os.getenv("SCAREX_ESP32_BAUD", str(config.ESP32_BAUD)))
        for port in self._candidate_ports():
            try:
                self._serial = self._serial_factory(port=port, baudrate=baud, timeout=0.2, write_timeout=0.2)
                self.port, self.is_mock = port, False
                print(f"[Hardware] Connected to ESP32 bridge on {port} at {baud} baud.")
                return True
            except Exception as exc:
                print(f"[Hardware] ESP32 unavailable on {port}: {exc}")
        self.is_mock = True
        return False

    def _disconnect(self):
        connection, self._serial = self._serial, None
        self.port, self.is_mock = None, True
        if connection:
            try: connection.close()
            except Exception: pass

    def _send(self, command):
        """Write a newline-terminated command, reconnecting after USB loss."""
        with self.lock:
            if self._serial is None:
                self._connect()
            if self._serial is None:
                print(f"[MOCK-HW] {command}")
                return False
            try:
                self._serial.write((command + "\n").encode("ascii"))
                self._serial.flush()
                return True
            except Exception as exc:
                print(f"[Hardware] ESP32 connection lost: {exc}; using mock mode until it reconnects.")
                self._disconnect()
                print(f"[MOCK-HW] {command}")
                return False

    def _heartbeat_loop(self):
        while not self._closed:
            self._send("PING")
            time.sleep(0.2)

    def drive(self, left, right):
        maximum = int(config.MAX_DRIVE_SPEED)
        self._send(f"DRIVE {self._clamp(left, -maximum, maximum)} {self._clamp(right, -maximum, maximum)}")

    def stop(self): self._send("STOP")
    def _speed(self, speed): return self._clamp(config.DEFAULT_DRIVE_SPEED if speed is None else speed, 0, config.MAX_DRIVE_SPEED)
    def forward(self, speed=None): self.drive(self._speed(speed), self._speed(speed))
    def backward(self, speed=None): self.drive(-self._speed(speed), -self._speed(speed))
    def turn_left(self, speed=None):
        speed = self._speed(speed); self.drive(-speed, speed)
    def turn_right(self, speed=None):
        speed = self._speed(speed); self.drive(speed, -speed)

    # Existing movement API aliases.
    def move_forward(self): self.forward()
    def move_backward(self): self.backward()
    def stop_motors(self): self.stop()

    def flap(self, speed=None, direction=0):
        speed = self._clamp(config.FLAP_SPEED if speed is None else speed, 0, 255)
        self._send(f"FLAP {speed} {1 if int(direction) else 0}")

    def flap_stop(self): self._send("FLAP_STOP")

    def rotate_camera_servo(self):
        print("[MOCK-HW] camera servo sweep ignored: servo is not connected to the Pi.")

    def execute_scare_motion(self):
        """Start the flap motor and briefly wiggle the chassis while audio deters birds."""
        with self.lock:
            if self.is_scaring: return
            self.is_scaring = True
        self.flap()
        def wiggle():
            self.turn_left(min(80, config.MAX_DRIVE_SPEED)); time.sleep(0.20)
            if self.is_scaring:
                self.turn_right(min(80, config.MAX_DRIVE_SPEED)); time.sleep(0.20)
            if self.is_scaring: self.stop()
        threading.Thread(target=wiggle, name="scarex-chassis-wiggle", daemon=True).start()

    def stop_scare_motion(self):
        with self.lock: self.is_scaring = False
        self.stop()
        self.flap_stop()

    def get_distance(self):
        """HC-SR04 is not wired through this bridge; retain safe legacy telemetry."""
        return 1.0

    def emergency_stop(self):
        with self.lock:
            self.is_scaring = False
            # STOP commands assist older firmware; ESTOP latches the supported bridge.
            self._send("STOP")
            self._send("FLAP_STOP")
            self._send("ESTOP")

    def reset_emergency_stop(self): self._send("RESET")

    def close(self):
        self._closed = True
        with self.lock: self._disconnect()


hardware = HardwareController()
