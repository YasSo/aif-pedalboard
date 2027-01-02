"""Bluetooth pairing controls for the AIFPB Web UI."""

import re
import subprocess as sp
import time


ADDRESS = re.compile(r"^[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}$")


def _run(args, timeout=8, agent=False):
    command = ["bluetoothctl"]
    if agent:
        command.extend(("--agent", "NoInputNoOutput"))
    command.extend(args)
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
    return values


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
        devices.append({"address": address.upper(), "name": name,
                        "paired": properties.get("paired") == "yes",
                        "trusted": properties.get("trusted") == "yes",
                        "connected": properties.get("connected") == "yes"})
    return {"powered": fields.get("powered") == "yes",
            "discovering": fields.get("discovering") == "yes",
            "devices": devices}


def manage(req):
    if not isinstance(req, dict):
        raise ValueError("Invalid Bluetooth request")
    op = req.get("op")
    if op == "scan":
        _power_on()
        _run(("scan", "on"), timeout=5)
    elif op == "stop-scan":
        _run(("scan", "off"), timeout=5)
    else:
        address = _address(req.get("address"))
        if op == "pair":
            _power_on()
            _run(("pair", address), timeout=40, agent=True)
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
