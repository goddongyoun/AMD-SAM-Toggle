"""SAM restoration safety module.

Ensures SAM is always restored to its original state via multiple layers:
- state.json file: recovers after abnormal termination on next launch
- atexit handler: restores on normal Python exit
- signal handlers: restores on SIGTERM/SIGINT
"""

import os
import sys
import json
import atexit
import signal
import logging
from datetime import datetime

logger = logging.getLogger(__name__)


def _get_base_dir() -> str:
    """Return the base directory relative to the executable."""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


STATE_FILE = os.path.join(_get_base_dir(), "state.json")

# Module-level state — referenced by atexit/signal handlers
_pending_restore = None  # {"gpu_subkey": str, "original_sam": int, "instance_id": str}


def write_safety_state(gpu_subkey: str, original_sam: int, instance_id: str) -> None:
    """Write recovery state file before modifying SAM."""
    global _pending_restore
    state = {
        "gpu_subkey": gpu_subkey,
        "original_sam": original_sam,
        "instance_id": instance_id,
        "timestamp": datetime.now().isoformat(),
    }
    _pending_restore = state
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    logger.info("Safety state file written: %s", STATE_FILE)


def remove_safety_state() -> None:
    """Delete state file after SAM restoration is complete."""
    global _pending_restore
    _pending_restore = None
    if os.path.exists(STATE_FILE):
        os.remove(STATE_FILE)
        logger.info("Safety state file removed")


def check_and_recover() -> bool:
    """Check for abnormal termination from a previous session and recover.

    Returns:
        True if recovery was performed
    """
    if not os.path.exists(STATE_FILE):
        return False

    logger.warning("Safety state file found — recovering from previous abnormal termination")
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            state = json.load(f)

        from sam_registry import set_sam_status, get_sam_status
        from driver_restart import restart_amd_driver

        current = get_sam_status(state["gpu_subkey"])
        original = state["original_sam"]

        if current != original:
            logger.info("Restoring SAM: %d -> %d", current, original)
            set_sam_status(state["gpu_subkey"], original)
            restart_amd_driver(state["instance_id"])
            logger.info("SAM restoration complete")
        else:
            logger.info("SAM already at original value (%d). No driver restart needed.", original)

        remove_safety_state()
        return True

    except Exception as e:
        logger.error("Error during recovery: %s", e)
        return False


def _emergency_restore() -> None:
    """Emergency restore called from atexit/signal handlers."""
    if _pending_restore is None:
        return

    logger.warning("Emergency SAM restore triggered")
    try:
        from sam_registry import set_sam_status
        from driver_restart import restart_amd_driver

        set_sam_status(_pending_restore["gpu_subkey"], _pending_restore["original_sam"])
        restart_amd_driver(_pending_restore["instance_id"])
        remove_safety_state()
        logger.info("Emergency restore complete")
    except Exception as e:
        logger.error("Emergency restore failed: %s", e)


def _signal_handler(signum, frame):
    """Signal handler — restore SAM then exit."""
    logger.warning("Signal %d received, restoring SAM before exit", signum)
    _emergency_restore()
    sys.exit(1)


def register_safety_handlers() -> None:
    """Register atexit and signal handlers."""
    atexit.register(_emergency_restore)
    signal.signal(signal.SIGINT, _signal_handler)
    signal.signal(signal.SIGTERM, _signal_handler)
    logger.info("Safety handlers registered")
