"""Game launch and automatic SAM control module.

Manages the flow: disable/enable SAM -> restart driver -> launch game -> monitor exit -> restore SAM.
"""

import subprocess
import time
import logging
from typing import Callable

import psutil

from sam_registry import get_sam_status, set_sam_status, SAM_ENABLED, SAM_DISABLED
from driver_restart import restart_amd_driver
from safety import write_safety_state, remove_safety_state

logger = logging.getLogger(__name__)

GAME_START_WAIT = 8  # seconds to wait for game process to start
POLL_INTERVAL = 3  # seconds between process exit polls
EXIT_CONFIRM_COUNT = 3  # consecutive "not found" checks before declaring exit


def find_game_process(exe_name: str) -> psutil.Process | None:
    """Find a running process matching exe_name."""
    exe_name_lower = exe_name.lower()
    for proc in psutil.process_iter(['name', 'pid']):
        try:
            if proc.info['name'] and proc.info['name'].lower() == exe_name_lower:
                return proc
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return None


def poll_for_process_exit(exe_name: str) -> None:
    """Poll until the exe_name process has exited."""
    not_found_count = 0

    while True:
        proc = find_game_process(exe_name)
        if proc is None:
            not_found_count += 1
            if not_found_count >= EXIT_CONFIRM_COUNT:
                logger.info("Game process exit confirmed (%s, %d consecutive misses)",
                            exe_name, EXIT_CONFIRM_COUNT)
                return
        else:
            not_found_count = 0

        time.sleep(POLL_INTERVAL)


def launch_game_with_sam_control(
    game: dict,
    gpu_subkey: str,
    instance_id: str,
    on_status: Callable[[str], None] | None = None,
    on_complete: Callable[[], None] | None = None,
) -> None:
    """Launch a game with SAM control and restore SAM after exit.

    This function should be called from a background thread.

    Args:
        game: {"name": str, "exe_name": str, "exe_path": str, "sam_mode": str}
        gpu_subkey: GPU registry subkey
        instance_id: GPU PnP instance ID
        on_status: status message callback
        on_complete: completion callback
    """
    def status(msg: str):
        logger.info(msg)
        if on_status:
            on_status(msg)

    # Save original SAM value
    original_sam = get_sam_status(gpu_subkey)
    status(f"Current SAM status: {'enabled' if original_sam == SAM_ENABLED else 'disabled'}")

    # Determine target value based on sam_mode
    sam_mode = game.get("sam_mode", "off")
    if sam_mode == "on":
        target_sam = SAM_ENABLED
    elif sam_mode == "off":
        target_sam = SAM_DISABLED
    else:  # "default" — keep current state
        target_sam = original_sam

    need_change = (original_sam != target_sam)

    # Write safety state
    write_safety_state(gpu_subkey, original_sam, instance_id)

    try:
        if need_change:
            action = "enabling" if target_sam == SAM_ENABLED else "disabling"
            status(f"SAM {action}...")
            set_sam_status(gpu_subkey, target_sam)

            # Restart driver
            status("Restarting AMD driver... (screen may flicker)")
            if not restart_amd_driver(instance_id):
                status("Driver restart failed! Attempting SAM restore...")
                raise RuntimeError("AMD driver restart failed")

            # Verify change
            actual = get_sam_status(gpu_subkey)
            if actual != target_sam:
                raise RuntimeError(f"SAM change not applied (current value: {actual})")

            status(f"SAM {action} complete")

        # Launch game
        status(f"Launching {game['name']}...")
        subprocess.Popen(game["exe_path"])

        # Wait for game process to start
        status(f"Waiting for {game['name']} to start...")
        time.sleep(GAME_START_WAIT)

        # Find process by exe name (handles Steam launcher scenarios)
        game_proc = find_game_process(game["exe_name"])
        if game_proc:
            status(f"{game['name']} detected (PID: {game_proc.pid}). Waiting for exit...")
            try:
                game_proc.wait()
            except psutil.NoSuchProcess:
                pass
        else:
            status(f"{game['name']} process not found directly. Switching to name polling...")

        # Final exit confirmation via polling
        poll_for_process_exit(game["exe_name"])
        status(f"{game['name']} exit detected")

    finally:
        # Restore SAM (always runs)
        if need_change:
            status("Restoring SAM...")
            try:
                set_sam_status(gpu_subkey, original_sam)
                status("Restarting AMD driver...")
                restart_amd_driver(instance_id)
            except Exception as e:
                status(f"Error restoring SAM: {e}")
                logger.error("SAM restore failed: %s", e)

        remove_safety_state()
        status("SAM restored. Ready.")

        if on_complete:
            on_complete()
