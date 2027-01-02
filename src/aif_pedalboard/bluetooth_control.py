"""Bluetooth pairing controls for the AIFPB Web UI."""

import re
import sys
import subprocess as sp
import time
from threading import Lock, Timer


ADDRESS = re.compile(r"^[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}$")
_pairing_timer = None
_audio_connect_lock = Lock()
_audio_connect_after = {}


def _end_pairing_window():
    global _pairing_timer
    for setting in ("pairable", "discoverable"):
        try:
            _run((setting, "off"), timeout=5)
        except RuntimeError:
            pass
    _pairing_timer = None


def _run(args, timeout=8):
    command = ["bluetoothctl", *args]
    try:
        result = sp.run(command, stdout=sp.PIPE, stderr=sp.STDOUT,
                        text=True, timeout=timeout,
                        env={"PATH": "/usr/bin:/bin", "NO_COLOR": "1"})
    except FileNotFoundError as error:
        raise RuntimeError("bluetoothctl is not installed") from error
    except sp.TimeoutExpired as error:
        raise RuntimeError("Bluetooth operation timed out") from error
    output = (result.stdout or "").strip()
    failure = re.search(r"(?im)^.*(?:failed|not authorized|not available|not ready|not found|error:).*$", output)
    if result.returncode or failure:
        raise RuntimeError(failure.group(0).strip() if failure else output or "Bluetooth command failed")
    return output


def _address(value):
    if not isinstance(value, str) or not ADDRESS.fullmatch(value):
        raise ValueError("Invalid Bluetooth device address")
    return value.upper()


def _properties(address):
    output = _run(("info", address), timeout=4)
    values = {}
    for line in output.splitlines():
        match = re.match(r"\s*([A-Za-z][A-Za-z ]+):\s*(.*?)\s*$", line)
        if match:
            values[match.group(1).strip().lower()] = match.group(2)
    values["audio_source"] = bool(re.search(r"(?im)^\s*UUID:\s*Audio Source\b", output))
    return values


def _audio_cards():
    try:
        output = _run(("list", "cards", "short"), timeout=4)
    except RuntimeError:
        return set()
    return {match.group(1).upper() for line in output.splitlines()
            if (match := re.search(r"\bbluez_card\.([0-9A-Fa-f_]{17})\b", line))}


def _power_on():
    _run(("power", "on"), timeout=8)
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline:
        output = _run(("show",), timeout=4)
        if re.search(r"(?im)^\s*Powered:\s*yes\s*$", output):
            return
        time.sleep(.25)
    raise RuntimeError("Bluetooth adapter did not power on. Check the adapter and bluetooth.service.")


def state():
    controller = _run(("show",), timeout=4)
    fields = {}
    for line in controller.splitlines():
        match = re.match(r"\s*([A-Za-z][A-Za-z ]*):\s*(.*?)\s*$", line)
        if match:
            fields[match.group(1).strip().lower()] = match.group(2)
    output = _run(("devices",), timeout=5)
    devices = []
    for line in output.splitlines():
        match = re.match(r"\s*Device\s+([0-9A-Fa-f:]{17})\s+(.+?)\s*$", line)
        if not match:
            continue
        address, name = match.groups()
        try:
            properties = _properties(address)
        except RuntimeError:
            properties = {}
        paired = properties.get("paired") == "yes"
        connected = properties.get("connected") == "yes"
        if paired or connected:
            devices.append({"address": address.upper(), "name": name,
                            "paired": paired,
                            "trusted": properties.get("trusted") == "yes",
                            "connected": connected,
                            "audio_source": properties.get("audio_source", False)})
    audio_cards = _audio_cards()
    if fields.get("discoverable") == "yes" and fields.get("pairable") == "yes":
        now = time.monotonic()
        with _audio_connect_lock:
            for device in devices:
                address = device["address"]
                card = address.replace(":", "_").upper()
                if not device["paired"] or not device["audio_source"] or card in audio_cards:
                    continue
                if now < _audio_connect_after.get(address, 0):
                    continue
                _audio_connect_after[address] = now + 10
                try:
                    _run(("connect", address, "a2dp-source"), timeout=12)
                except RuntimeError:
                    continue
                audio_cards = _audio_cards()
                if card in audio_cards:
                    _audio_connect_after.pop(address, None)
    for device in devices:
        device["audio_connected"] = device["address"].replace(":", "_").upper() in audio_cards
    return {"powered": fields.get("powered") == "yes",
            "alias": fields.get("alias") or fields.get("name") or "AIFPB",
            "discovering": fields.get("discovering") == "yes",
            "discoverable": fields.get("discoverable") == "yes",
            "pairable": fields.get("pairable") == "yes",
            "devices": devices}


def manage(req):
    global _pairing_timer
    if not isinstance(req, dict):
        raise ValueError("Invalid Bluetooth request")
    op = req.get("op")
    if op == "scan":
        _power_on()
        _run(("scan", "on"), timeout=5)
    elif op == "stop-scan":
        _run(("scan", "off"), timeout=5)
    elif op == "discoverable":
        enabled = req.get("enabled")
        if type(enabled) is not bool:
            raise ValueError("Invalid discoverable setting")
        if enabled:
            _power_on()
            _run(("discoverable-timeout", "180"), timeout=5)
            _run(("pairable", "on"), timeout=5)
            _run(("discoverable", "on"), timeout=5)
            if _pairing_timer:
                _pairing_timer.cancel()
            _pairing_timer = Timer(180, _end_pairing_window)
            _pairing_timer.daemon = True
            _pairing_timer.start()
        else:
            _run(("discoverable", "off"), timeout=5)
            _run(("pairable", "off"), timeout=5)
            if _pairing_timer:
                _pairing_timer.cancel()
                _pairing_timer = None
    else:
        address = _address(req.get("address"))
        if op == "pair":
            _power_on()
            _run(("pair", address), timeout=40)
        elif op == "connect":
            _power_on()
            _run(("connect", address), timeout=20)
        elif op == "disconnect":
            _run(("disconnect", address), timeout=10)
        elif op == "remove":
            _run(("remove", address), timeout=10)
        else:
            raise ValueError("Unknown Bluetooth operation")
    return state()


def agent():
    """Keep a BlueZ default agent registered for pairing initiated by phones."""
    process = sp.Popen(("bluetoothctl", "--agent", "NoInputNoOutput"),
                       stdin=sp.PIPE, text=True,
                       env={"PATH": "/usr/bin:/bin", "NO_COLOR": "1"})
    try:
        time.sleep(.5)
        if process.poll() is not None:
            raise RuntimeError("bluetoothctl pairing agent did not start")
        process.stdin.write("default-agent\n")
        process.stdin.flush()
        while process.poll() is None:
            time.sleep(1)
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except sp.TimeoutExpired:
                process.kill()
                process.wait()
    raise RuntimeError("bluetoothctl pairing agent stopped")


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "agent":
    agent()
