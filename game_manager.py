"""Game profile management module.

Stores/loads game list in config.json and provides CRUD operations.
"""

import os
import sys
import json
import logging

logger = logging.getLogger(__name__)


def _get_config_path() -> str:
    if getattr(sys, 'frozen', False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "config.json")


# sam_mode values: "on" = enable SAM, "off" = disable SAM, "default" = keep current state
DEFAULT_CONFIG = {
    "games": [
        {
            "name": "Monster Hunter Wilds",
            "exe_name": "MonsterHunterWilds.exe",
            "exe_path": "",
            "sam_mode": "off",
        }
    ]
}

SAM_MODE_LABELS = {
    "on": "SAM:ON",
    "off": "SAM:OFF",
    "default": "SAM:DEFAULT",
}


def load_config() -> dict:
    """Load config file. Creates default if missing."""
    path = _get_config_path()
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            logger.error("Failed to load config: %s", e)

    # Create default config
    save_config(DEFAULT_CONFIG)
    return DEFAULT_CONFIG.copy()


def save_config(config: dict) -> None:
    """Save config file."""
    path = _get_config_path()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)
    logger.info("Config saved: %s", path)


def add_game(config: dict, name: str, exe_name: str, exe_path: str, sam_mode: str = "off") -> dict:
    """Add a game to the list."""
    config["games"].append({
        "name": name,
        "exe_name": exe_name,
        "exe_path": exe_path,
        "sam_mode": sam_mode,
    })
    save_config(config)
    return config


def remove_game(config: dict, index: int) -> dict:
    """Remove a game from the list by index."""
    if 0 <= index < len(config["games"]):
        removed = config["games"].pop(index)
        save_config(config)
        logger.info("Game removed: %s", removed["name"])
    return config
