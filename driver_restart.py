"""AMD display driver restart module.

Restarts the AMD GPU driver without a system reboot using pnputil.
"""

import subprocess
import time
import logging

logger = logging.getLogger(__name__)

STABILIZATION_DELAY = 8  # seconds to wait after driver restart for stabilization


def find_gpu_instance_id() -> str | None:
    """Find AMD/Radeon display device instance ID via pnputil.

    Returns:
        PCI instance ID string or None
    """
    try:
        result = subprocess.run(
            ["pnputil", "/enum-devices", "/class", "Display"],
            capture_output=True, text=True, timeout=15
        )
    except (subprocess.TimeoutExpired, FileNotFoundError) as e:
        logger.error("Failed to run pnputil: %s", e)
        return None

    if result.returncode != 0:
        logger.error("pnputil /enum-devices failed: %s", result.stderr)
        return None

    # Parse device blocks separated by blank lines (locale-independent)
    blocks = result.stdout.split("\n\n")
    for block in blocks:
        lines = block.strip().splitlines()
        if not lines:
            continue

        # Extract instance ID and description from block
        block_instance_id = None
        block_desc = None

        for line in lines:
            stripped = line.strip()
            # Instance ID line contains "PCI\VEN_" pattern
            # Works for both Korean ("인스턴스 ID:") and English ("Instance ID:")
            if "ID:" in stripped and "PCI\\" in stripped:
                block_instance_id = stripped.split(":", 1)[1].strip()
            # Description field containing AMD/Radeon
            elif ("RADEON" in stripped.upper() or "AMD" in stripped.upper()) and ":" in stripped:
                block_desc = stripped.split(":", 1)[1].strip()

        if block_instance_id and block_desc:
            desc_upper = block_desc.upper()
            if "RADEON" in desc_upper or "AMD" in desc_upper:
                logger.info("AMD GPU instance ID found: %s (desc: %s)",
                            block_instance_id, block_desc)
                return block_instance_id

    logger.warning("No AMD/Radeon display device found.")
    return None


def restart_amd_driver(instance_id: str) -> bool:
    """Restart the AMD display driver.

    Tries pnputil /restart-device first, falls back to disable/enable sequence.

    Args:
        instance_id: GPU PCI instance ID

    Returns:
        True on success, False on failure
    """
    logger.info("Restarting AMD driver: %s", instance_id)

    # Primary attempt: /restart-device
    try:
        result = subprocess.run(
            ["pnputil", "/restart-device", instance_id],
            capture_output=True, text=True, timeout=30
        )
        if result.returncode == 0:
            logger.info("Driver restart successful (/restart-device)")
            time.sleep(STABILIZATION_DELAY)
            return True
        else:
            logger.warning("/restart-device failed (rc=%d): %s", result.returncode, result.stderr)
    except subprocess.TimeoutExpired:
        logger.warning("/restart-device timed out")

    # Fallback: disable/enable sequence
    logger.info("Fallback: trying disable/enable sequence")
    try:
        disable_result = subprocess.run(
            ["pnputil", "/disable-device", instance_id],
            capture_output=True, text=True, timeout=15
        )
        if disable_result.returncode != 0:
            logger.error("Device disable failed: %s", disable_result.stderr)
            return False

        time.sleep(2)

        enable_result = subprocess.run(
            ["pnputil", "/enable-device", instance_id],
            capture_output=True, text=True, timeout=15
        )
        if enable_result.returncode != 0:
            logger.error("Device enable failed: %s", enable_result.stderr)
            return False

        logger.info("Driver restart successful (disable/enable)")
        time.sleep(STABILIZATION_DELAY)
        return True

    except subprocess.TimeoutExpired:
        logger.error("disable/enable sequence timed out")
        return False
