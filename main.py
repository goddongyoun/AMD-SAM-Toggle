"""AMD SAM Control utility entry point.

Admin check -> previous session recovery -> GPU detection -> launch GUI
"""

import sys
import ctypes
import logging
from tkinter import messagebox

# Logging setup
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("sam_control.log", encoding="utf-8"),
    ]
)
logger = logging.getLogger(__name__)


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def elevate_and_exit():
    """Re-launch self with administrator privileges."""
    try:
        ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, " ".join(sys.argv), None, 1
        )
    except Exception as e:
        logger.error("Elevation failed: %s", e)
    sys.exit(0)


def main():
    # Check admin privileges
    if not is_admin():
        elevate_and_exit()

    logger.info("AMD SAM Control started (admin privileges confirmed)")

    # Register safety handlers
    from safety import register_safety_handlers, check_and_recover
    register_safety_handlers()

    # Check for previous session recovery
    recovered = check_and_recover()
    if recovered:
        logger.info("Previous session recovery complete")

    # Detect GPU
    from sam_registry import find_radeon_gpu
    gpu_info = find_radeon_gpu()
    if gpu_info is None:
        messagebox.showerror(
            "GPU Detection Failed",
            "No AMD Radeon GPU with SAM support found.\n\n"
            "Possible causes:\n"
            "- No AMD Radeon discrete GPU installed\n"
            "- SAM (Resizable BAR) disabled in BIOS\n"
            "- AMD driver not installed"
        )
        sys.exit(1)

    logger.info("GPU detected: %s (subkey: %s, SAM: %d)",
                gpu_info["driver_desc"], gpu_info["subkey"], gpu_info["current_sam"])

    # Find PnP instance ID
    from driver_restart import find_gpu_instance_id
    instance_id = find_gpu_instance_id()
    if instance_id is None:
        messagebox.showerror(
            "Device ID Lookup Failed",
            "Could not find AMD GPU PnP instance ID.\n"
            "Please verify pnputil is working correctly."
        )
        sys.exit(1)

    logger.info("PnP instance ID: %s", instance_id)

    # Launch GUI
    from gui import SamControlApp
    app = SamControlApp(gpu_info, instance_id, recovered)
    app.run()


if __name__ == "__main__":
    main()
