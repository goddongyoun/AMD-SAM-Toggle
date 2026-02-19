"""AMD SAM (Smart Access Memory) registry control module.

Auto-detects Radeon discrete GPU and reads/writes KMD_RebarControlMode.
"""

import winreg
import logging

logger = logging.getLogger(__name__)

DISPLAY_CLASS_PATH = r"SYSTEM\ControlSet001\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"

SAM_UNSUPPORTED = 0
SAM_ENABLED = 1
SAM_DISABLED = 2

REBAR_KEY_NAME = "KMD_RebarControlMode"


def find_radeon_gpu() -> dict | None:
    """Auto-detect Radeon discrete GPU path in the registry.

    Returns:
        dict with keys: subkey, driver_desc, current_sam
        or None if not found
    """
    try:
        base = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, DISPLAY_CLASS_PATH)
    except OSError as e:
        logger.error("Failed to open display class registry path: %s", e)
        return None

    i = 0
    while True:
        try:
            subkey_name = winreg.EnumKey(base, i)
        except OSError:
            break
        i += 1

        try:
            sk = winreg.OpenKey(base, subkey_name)

            # Check DriverDesc
            try:
                desc, _ = winreg.QueryValueEx(sk, "DriverDesc")
            except FileNotFoundError:
                continue

            desc_upper = desc.upper()
            if "RADEON" not in desc_upper and "AMD" not in desc_upper:
                continue

            # Check KMD_RebarControlMode
            try:
                rebar_value, _ = winreg.QueryValueEx(sk, REBAR_KEY_NAME)
            except FileNotFoundError:
                continue

            # Value 0 means unsupported hardware — skip
            if rebar_value == SAM_UNSUPPORTED:
                continue

            logger.info("Radeon GPU detected: subkey=%s, desc=%s, SAM=%d", subkey_name, desc, rebar_value)
            winreg.CloseKey(sk)
            winreg.CloseKey(base)
            return {
                "subkey": subkey_name,
                "driver_desc": desc,
                "current_sam": rebar_value,
            }

        except OSError:
            continue

    winreg.CloseKey(base)
    logger.warning("No Radeon discrete GPU found.")
    return None


def get_sam_status(subkey: str) -> int:
    """Read current SAM status.

    Returns:
        1 (enabled) or 2 (disabled)
    """
    key_path = f"{DISPLAY_CLASS_PATH}\\{subkey}"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
        value, _ = winreg.QueryValueEx(key, REBAR_KEY_NAME)
    return value


def set_sam_status(subkey: str, value: int) -> None:
    """Set SAM status.

    Args:
        subkey: GPU registry subkey (e.g. "0001")
        value: SAM_ENABLED(1) or SAM_DISABLED(2)

    Raises:
        ValueError: if value is not 1 or 2 (prevents writing 0)
    """
    if value not in (SAM_ENABLED, SAM_DISABLED):
        raise ValueError(f"Invalid SAM value: {value}. Only 1 (enabled) or 2 (disabled) allowed.")

    key_path = f"{DISPLAY_CLASS_PATH}\\{subkey}"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, REBAR_KEY_NAME, 0, winreg.REG_DWORD, value)

    logger.info("SAM status changed: subkey=%s, value=%d (%s)", subkey, value,
                "enabled" if value == SAM_ENABLED else "disabled")
