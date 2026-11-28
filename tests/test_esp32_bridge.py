"""Unit tests for the Pi-to-ESP32 actuator bridge; no physical serial device needed."""
import raspberry_pi.hardware as hw_module


class FakeSerial:
    instances = []
    fail_next_write = False

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.writes = []
        self.closed = False
        FakeSerial.instances.append(self)

    def write(self, data):
        if FakeSerial.fail_next_write:
            FakeSerial.fail_next_write = False
            raise OSError("USB unplugged")
        self.writes.append(data)

    def flush(self): pass
    def close(self): self.closed = True


def controller(monkeypatch, factory=FakeSerial):
    FakeSerial.instances.clear()
    monkeypatch.setenv("SCAREX_ESP32_PORT", "/dev/fake-esp32")
    return hw_module.HardwareController(serial_factory=factory, start_heartbeat=False)


def commands(fake):
    return [item.decode("ascii") for item in fake.writes]


def test_command_formatting_and_clamping(monkeypatch):
    bridge = controller(monkeypatch)
    bridge.drive(999, -999)
    bridge.forward(42)
    bridge.flap(300, 1)
    assert commands(FakeSerial.instances[0]) == ["DRIVE 255 -255\n", "DRIVE 42 42\n", "FLAP 255 1\n"]


def test_mock_mode_without_port(monkeypatch, capsys):
    monkeypatch.delenv("SCAREX_ESP32_PORT", raising=False)
    monkeypatch.setattr(hw_module.glob, "glob", lambda pattern: [])
    bridge = hw_module.HardwareController(serial_factory=FakeSerial, start_heartbeat=False)
    bridge.stop()
    assert bridge.is_mock
    assert "[MOCK-HW] STOP" in capsys.readouterr().out


def test_reconnect_after_serial_loss(monkeypatch):
    bridge = controller(monkeypatch)
    FakeSerial.fail_next_write = True
    bridge.stop()
    assert bridge.is_mock
    bridge._connect(force=True)
    bridge.drive(10, 20)
    assert len(FakeSerial.instances) == 2
    assert commands(FakeSerial.instances[-1]) == ["DRIVE 10 20\n"]


def test_emergency_stop_sends_wheel_and_flap_stops(monkeypatch):
    bridge = controller(monkeypatch)
    bridge.emergency_stop()
    assert commands(FakeSerial.instances[0]) == ["STOP\n", "FLAP_STOP\n", "ESTOP\n"]
