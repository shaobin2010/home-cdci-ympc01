#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""YMPC01 WinUSB driverless hardware verification (Task 4).

Run this on the Windows host that has a freshly flashed YMPC01 connected
(VID_06CB / PID_C0DE). It prints one ``[PASS]`` / ``[FAIL]`` line per check and
exits 0 only when all four checks pass, so it can be used as a gate by Task 5.

The identity constants below are fixed by the driverless plan and are
intentionally NOT configurable through the CLI.

pyusb + libusb are consumed through the existing reusable wrapper in
``ympc_firmware/Application/py_tools/Libs`` (not modified here). Device I/O
checks fail with a readable message if pyusb / libusb is unavailable, while the
registry-based checks still run on a plain Windows Python.
"""

import argparse
import os
import re
import sys
import time
from dataclasses import dataclass
from typing import Callable, List, Tuple

# ---------------------------------------------------------------------------
# Fixed identity constants (verbatim from the task brief)
# ---------------------------------------------------------------------------
VID = 0x06CB
PID = 0xC0DE
NEW_GUID = "{9CDDFA60-CA94-4A39-997E-132EE89848B3}"

# Supporting constants for the individual checks.
EXPECTED_CDCI_ID = 0x1F          # identify id=0x1F (firmware emits id="001f")
HARDWARE_ID = "VID_06CB&PID_C0DE"
BAD_DRIVER_KEYWORDS = ("syntp", "synhid")  # Synaptics drivers that must NOT be bound

# Location of the reusable pyusb/libusb wrapper (relative to this file).
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_HOME_ROOT = os.path.dirname(os.path.dirname(_SCRIPT_DIR))
_PYTOOLS_DIR = os.path.join(_HOME_ROOT, "ympc_firmware", "Application", "py_tools")

# Registry paths built from the fixed hardware id / GUID.
_DEVICE_CLASSES_KEY = "SYSTEM\\CurrentControlSet\\Control\\DeviceClasses\\" + NEW_GUID
_ENUM_USB_KEY = "SYSTEM\\CurrentControlSet\\Enum\\USB\\" + HARDWARE_ID
_WINUSB_SERVICE_KEY = "SYSTEM\\CurrentControlSet\\Services\\WinUSB"


@dataclass
class CheckResult:
    """Outcome of a single verification check."""

    name: str
    passed: bool
    detail: str


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _load_winusb_module():
    """Import the reusable WinUSB wrapper, adding py_tools to sys.path."""
    if _PYTOOLS_DIR not in sys.path:
        sys.path.insert(0, _PYTOOLS_DIR)
    from Libs import winusb_device  # noqa: WPS433 (lazy on purpose)
    return winusb_device


def _scan_devices():
    """Return a list of WinUSB_Device objects matching VID/PID."""
    return _load_winusb_module().scan_winusb_devices(VID, PID)


def _read_text_until_newline(dev, in_ep: int, timeout_ms: int = 2000) -> str:
    """Read bulk IN packets until a newline or timeout, decoding as UTF-8."""
    ep_obj = None
    for ep in dev.ep_list:
        if ep.bEndpointAddress == in_ep:
            ep_obj = ep
            break
    if ep_obj is None:
        raise RuntimeError("bulk IN endpoint {:#04x} not found on device".format(in_ep))

    data = bytearray()
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        remaining_ms = max(1, int((deadline - time.monotonic()) * 1000))
        chunk = dev.device.read(ep_obj, 64, remaining_ms)
        if chunk:
            data.extend(chunk)
            if b"\n" in bytes(chunk):
                break
    return bytes(data).decode("utf-8", errors="replace")


def _winreg_or_error(name: str):
    """Return (winreg_module, None) or (None, CheckResult) on failure."""
    if sys.platform != "win32":
        return None, CheckResult(name, False, "Windows-only check; not supported on this platform")
    try:
        import winreg
    except ImportError as exc:  # pragma: no cover - only on non-Windows Python
        return None, CheckResult(name, False, "winreg unavailable: {}".format(exc))
    return winreg, None


def _interface_guid_evidence(winreg, guid: str) -> List[str]:
    """Collect registry evidence that ``guid`` is published/enumerated.

    Two signals are accepted:
      1. An enabled device-interface instance under Control\\DeviceClasses\\{guid}
         whose name contains our hardware id.
      2. A DeviceInterfaceGUIDs value (WCID) on the device's USB enum instance.
    """
    evidence: List[str] = []

    # (1) Device interface class instances.
    try:
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _DEVICE_CLASSES_KEY)
    except OSError:
        key = None
    if key is not None:
        try:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(key, i)
                except OSError:
                    break
                i += 1
                if HARDWARE_ID in sub.upper():
                    evidence.append("DeviceClasses\\{}:{}".format(guid, sub))
        finally:
            winreg.CloseKey(key)

    # (2) WCID DeviceInterfaceGUIDs published by the MS OS 2.0 descriptor.
    try:
        hw_key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _ENUM_USB_KEY)
    except OSError:
        hw_key = None
    if hw_key is not None:
        try:
            i = 0
            while True:
                try:
                    instance = winreg.EnumKey(hw_key, i)
                except OSError:
                    break
                i += 1
                try:
                    params = winreg.OpenKey(hw_key, instance + "\\Device Parameters")
                except OSError:
                    continue
                try:
                    try:
                        value, _ = winreg.QueryValueEx(params, "DeviceInterfaceGUIDs")
                    except OSError:
                        continue
                    values = [value] if isinstance(value, str) else list(value)
                    for entry in values:
                        if guid.lower() in str(entry).lower():
                            evidence.append(
                                "Enum\\USB\\{}\\{}\\Device Parameters:DeviceInterfaceGUIDs={!r}".format(
                                    HARDWARE_ID, instance, entry
                                )
                            )
                finally:
                    winreg.CloseKey(params)
        finally:
            winreg.CloseKey(hw_key)

    return evidence


def _bound_driver_service(winreg) -> Tuple[str, str]:
    """Return (service_name, image_path) for the connected device instance.

    ``ActiveService`` under ``Control`` is the authoritative bound service on
    modern Windows; the instance-level ``Service`` value is the legacy fallback.
    ``image_path`` is the ImagePath of that service (empty when unavailable).
    """
    try:
        hw_key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _ENUM_USB_KEY)
    except OSError:
        return "", ""

    service = ""
    try:
        i = 0
        while True:
            try:
                instance = winreg.EnumKey(hw_key, i)
            except OSError:
                break
            i += 1
            # Prefer Control\\ActiveService, fall back to the instance Service value.
            for sub_key, value_name in (
                (instance + "\\Control", "ActiveService"),
                (instance, "Service"),
            ):
                try:
                    inst_key = winreg.OpenKey(hw_key, sub_key)
                except OSError:
                    continue
                try:
                    try:
                        value, _ = winreg.QueryValueEx(inst_key, value_name)
                    except OSError:
                        continue
                    if isinstance(value, str) and value.strip():
                        service = value.strip()
                        break
                finally:
                    winreg.CloseKey(inst_key)
            if service:
                break
    finally:
        winreg.CloseKey(hw_key)

    image_path = ""
    if service:
        try:
            svc_key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                "SYSTEM\\CurrentControlSet\\Services\\" + service,
            )
        except OSError:
            svc_key = None
        if svc_key is not None:
            try:
                try:
                    value, _ = winreg.QueryValueEx(svc_key, "ImagePath")
                    image_path = value if isinstance(value, str) else ""
                except OSError:
                    pass
            finally:
                winreg.CloseKey(svc_key)

    return service, image_path


# ---------------------------------------------------------------------------
# The four checks
# ---------------------------------------------------------------------------
def check_usb_identity() -> CheckResult:
    """pyusb scans a device whose VID/PID match the fixed constants."""
    name = "usb_identity"
    try:
        devices = _scan_devices()
    except Exception as exc:
        return CheckResult(name, False, "pyusb/libusb scan failed: {}".format(exc))

    if not devices:
        return CheckResult(
            name,
            False,
            "no USB device with VID={:#06x} PID={:#06x} found".format(VID, PID),
        )
    return CheckResult(
        name,
        True,
        "found {} device(s) matching VID={:#06x} PID={:#06x}: {}".format(
            len(devices), VID, PID, "; ".join(str(d) for d in devices)
        ),
    )


def check_interface_guid(guid: str) -> CheckResult:
    """SetupAPI/registry can enumerate the NEW_GUID device interface."""
    name = "interface_guid"
    winreg, err = _winreg_or_error(name)
    if err is not None:
        return err

    try:
        evidence = _interface_guid_evidence(winreg, guid)
    except Exception as exc:
        return CheckResult(name, False, "registry query failed: {}".format(exc))

    if not evidence:
        return CheckResult(
            name,
            False,
            "GUID {} not found in DeviceClasses or DeviceInterfaceGUIDs for {}".format(
                guid, HARDWARE_ID
            ),
        )
    return CheckResult(
        name,
        True,
        "GUID {} published for {} ({} evidence): {}".format(
            guid, HARDWARE_ID, len(evidence), " | ".join(evidence)
        ),
    )


def check_winusb_binding() -> CheckResult:
    """The bound driver is inbox winusb.sys, not SynTP/SynHid."""
    name = "winusb_binding"
    winreg, err = _winreg_or_error(name)
    if err is not None:
        return err

    try:
        service, image_path = _bound_driver_service(winreg)
    except Exception as exc:
        return CheckResult(name, False, "registry query failed: {}".format(exc))

    if not service:
        return CheckResult(
            name,
            False,
            "no driver service bound to {}".format(HARDWARE_ID),
        )

    lowered = service.lower()
    if any(keyword in lowered for keyword in BAD_DRIVER_KEYWORDS):
        return CheckResult(
            name,
            False,
            "driver service '{}' is a Synaptics driver (expected inbox WinUSB)".format(service),
        )
    if lowered != "winusb":
        return CheckResult(
            name,
            False,
            "driver service '{}' is not inbox WinUSB (expected 'WinUSB')".format(service),
        )

    image_lower = image_path.lower()
    if "winusb.sys" not in image_lower or "system32\\drivers" not in image_lower:
        return CheckResult(
            name,
            False,
            "WinUSB service ImagePath {!r} does not point to inbox system32\\drivers\\winusb.sys".format(
                image_path
            ),
        )

    return CheckResult(
        name,
        True,
        "driver service 'WinUSB' bound via inbox {}".format(image_path),
    )


def check_cdci_identify() -> CheckResult:
    """bulk write "identify\\n" and read XML back with id=0x1F."""
    name = "cdci_identify"
    dev = None
    try:
        devices = _scan_devices()
        if not devices:
            return CheckResult(
                name,
                False,
                "no device VID={:#06x} PID={:#06x} for identify".format(VID, PID),
            )
        dev = devices[0]
        if not dev.open():
            return CheckResult(name, False, "failed to open device / claim interface")

        out_ep = dev.find_bulk_out_ep_address()
        in_ep = dev.find_bulk_in_ep_address()
        if not out_ep or not in_ep:
            return CheckResult(
                name,
                False,
                "bulk endpoints missing (OUT={:#04x}, IN={:#04x})".format(out_ep, in_ep),
            )

        if not dev.write_bytes(out_ep, b"identify\n", timeout=2000):
            return CheckResult(name, False, "bulk write of 'identify\\n' failed")

        text = _read_text_until_newline(dev, in_ep, timeout_ms=2000)
        match = re.search(r'<identify\b[^>]*\bid="([0-9a-fA-F]+)"', text)
        if not match:
            return CheckResult(
                name,
                False,
                "no <identify id=...> in response: {!r}".format(text),
            )

        raw_id = match.group(1)
        got = int(raw_id, 16)
        if got != EXPECTED_CDCI_ID:
            return CheckResult(
                name,
                False,
                "identify id={} (0x{:04x}) != expected 0x{:04x}".format(
                    raw_id, got, EXPECTED_CDCI_ID
                ),
            )
        return CheckResult(
            name,
            True,
            "identify id={} (0x{:04x}) matches 0x{:04x}; response={!r}".format(
                raw_id, got, EXPECTED_CDCI_ID, text.strip()
            ),
        )
    except Exception as exc:
        return CheckResult(name, False, "identify exchange failed: {}".format(exc))
    finally:
        if dev is not None:
            try:
                dev.close()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _iter_checks():
    plan: List[Tuple[str, Callable[[], CheckResult]]] = [
        ("usb_identity", check_usb_identity),
        ("interface_guid", lambda: check_interface_guid(NEW_GUID)),
        ("winusb_binding", check_winusb_binding),
        ("cdci_identify", check_cdci_identify),
    ]
    for name, fn in plan:
        try:
            yield fn()
        except Exception as exc:  # safety net: never abort the remaining checks
            yield CheckResult(name, False, "unexpected exception in check: {}".format(exc))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify a connected YMPC01 (VID_06CB/PID_C0DE) is WinUSB driverless."
    )
    parser.parse_args(argv)  # no functional arguments; --help is automatic

    results = list(_iter_checks())
    for result in results:
        tag = "PASS" if result.passed else "FAIL"
        print("[{}] {}: {}".format(tag, result.name, result.detail))

    return 0 if all(result.passed for result in results) else 1


if __name__ == "__main__":
    sys.exit(main())
