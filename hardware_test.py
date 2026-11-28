#!/usr/bin/env python3
"""Interactive, low-speed ESP32 motor test. Lift the wheels off the ground first."""
import time

from raspberry_pi.hardware import hardware

TEST_SPEED = 80
DURATION_SECONDS = 2


def run_test(label, action):
    print(f"\n{label}: running at {TEST_SPEED}/255 for {DURATION_SECONDS} seconds...")
    try:
        action()
        time.sleep(DURATION_SECONDS)
    finally:
        hardware.stop()
        hardware.flap_stop()
        print("Stopped.")


def main():
    print("WARNING: Lift all wheels off the ground before testing.")
    print(f"ESP32 bridge: {'MOCK (no ESP32 found)' if hardware.is_mock else hardware.port}")
    options = {
        "1": ("Left side only", lambda: hardware.drive(TEST_SPEED, 0)),
        "2": ("Right side only", lambda: hardware.drive(0, TEST_SPEED)),
        "3": ("Both forward", lambda: hardware.drive(TEST_SPEED, TEST_SPEED)),
        "4": ("Both reverse", lambda: hardware.drive(-TEST_SPEED, -TEST_SPEED)),
        "5": ("Flap", lambda: hardware.flap(TEST_SPEED, 0)),
        "6": ("Stop", lambda: (hardware.stop(), hardware.flap_stop())),
    }
    while True:
        print("\n1) Left  2) Right  3) Forward  4) Reverse  5) Flap  6) Stop  q) Quit")
        choice = input("> ").strip().lower()
        if choice in {"q", "quit", "exit"}:
            hardware.stop_scare_motion()
            return
        if choice == "6":
            hardware.stop_scare_motion()
            print("Stopped.")
        elif choice in options:
            run_test(*options[choice])
        else:
            print("Unknown choice.")


if __name__ == "__main__":
    main()
