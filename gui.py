"""AMD SAM Control tkinter GUI module."""

import os
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import logging

from sam_registry import get_sam_status, set_sam_status, SAM_ENABLED, SAM_DISABLED
from driver_restart import restart_amd_driver
from game_manager import load_config, save_config, add_game, remove_game, SAM_MODE_LABELS
from game_launcher import launch_game_with_sam_control

logger = logging.getLogger(__name__)

STATUS_POLL_MS = 2000  # SAM status polling interval


class SamControlApp:
    def __init__(self, gpu_info: dict, instance_id: str, recovered: bool = False):
        self.gpu_info = gpu_info
        self.instance_id = instance_id
        self.config = load_config()
        self.game_running = False

        self._build_ui()

        if recovered:
            self._set_app_status("Recovered from previous abnormal termination", "orange")

    def _build_ui(self):
        self.root = tk.Tk()
        self.root.title("AMD SAM Control")
        self.root.resizable(True, True)
        self.root.minsize(400, 350)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        main = ttk.Frame(self.root, padding=15)
        main.pack(fill=tk.BOTH, expand=True)

        # --- GPU Info Section ---
        info_frame = ttk.LabelFrame(main, text="GPU Info", padding=10)
        info_frame.pack(fill=tk.X, pady=(0, 10))

        ttk.Label(info_frame, text=f"GPU: {self.gpu_info['driver_desc']}").pack(anchor=tk.W)

        sam_row = ttk.Frame(info_frame)
        sam_row.pack(anchor=tk.W, pady=(5, 0))
        ttk.Label(sam_row, text="SAM Status: ").pack(side=tk.LEFT)
        self.sam_label = tk.Label(sam_row, text="...", font=("Segoe UI", 10, "bold"))
        self.sam_label.pack(side=tk.LEFT)

        # --- Status Display ---
        status_frame = ttk.Frame(main)
        status_frame.pack(fill=tk.X, pady=(0, 10))
        ttk.Label(status_frame, text="Status: ").pack(side=tk.LEFT)
        self.status_label = ttk.Label(status_frame, text="Ready")
        self.status_label.pack(side=tk.LEFT)

        # --- Game List Section ---
        game_frame = ttk.LabelFrame(main, text="Game List", padding=10)
        game_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

        self.game_listbox = tk.Listbox(game_frame, height=6, font=("Segoe UI", 9))
        self.game_listbox.pack(fill=tk.BOTH, expand=True)
        self._refresh_game_list()

        btn_row = ttk.Frame(game_frame)
        btn_row.pack(fill=tk.X, pady=(5, 0))
        ttk.Button(btn_row, text="Add Game", command=self._add_game).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(btn_row, text="Remove Selected", command=self._remove_game).pack(side=tk.LEFT)

        # --- Action Buttons ---
        action_frame = ttk.Frame(main)
        action_frame.pack(fill=tk.X)

        self.launch_btn = ttk.Button(action_frame, text="Launch Selected Game",
                                     command=self._launch_game)
        self.launch_btn.pack(fill=tk.X, pady=(0, 5))

        self.toggle_btn = ttk.Button(action_frame, text="Toggle SAM Manually",
                                     command=self._toggle_sam)
        self.toggle_btn.pack(fill=tk.X)

        # Start SAM status polling
        self._poll_sam_status()

    def _refresh_game_list(self):
        self.game_listbox.delete(0, tk.END)
        for game in self.config["games"]:
            sam_mode = game.get("sam_mode", "off")
            label = SAM_MODE_LABELS.get(sam_mode, "SAM:OFF")
            path_info = f" — {game['exe_path']}" if game["exe_path"] else " — (path not set)"
            self.game_listbox.insert(tk.END, f"({label}) {game['name']}{path_info}")

    def _poll_sam_status(self):
        try:
            status = get_sam_status(self.gpu_info["subkey"])
            if status == SAM_ENABLED:
                self.sam_label.config(text="Enabled", fg="green")
            elif status == SAM_DISABLED:
                self.sam_label.config(text="Disabled", fg="red")
            else:
                self.sam_label.config(text=f"Unknown ({status})", fg="gray")
        except Exception as e:
            self.sam_label.config(text=f"Read error: {e}", fg="gray")

        self.root.after(STATUS_POLL_MS, self._poll_sam_status)

    def _set_app_status(self, text: str, color: str = "black"):
        self.status_label.config(text=text, foreground=color)

    def _set_buttons_enabled(self, enabled: bool):
        state = "normal" if enabled else "disabled"
        self.launch_btn.config(state=state)
        self.toggle_btn.config(state=state)

    def _add_game(self):
        exe_path = filedialog.askopenfilename(
            title="Select Game Executable",
            filetypes=[("Executables", "*.exe"), ("All Files", "*.*")]
        )
        if not exe_path:
            return

        exe_name = os.path.basename(exe_path)
        name = os.path.splitext(exe_name)[0]

        # SAM mode selection dialog
        dlg = tk.Toplevel(self.root)
        dlg.title("SAM Setting")
        dlg.resizable(False, False)
        dlg.grab_set()

        ttk.Label(dlg, text=f"Game: {name}", padding=(10, 10, 10, 5)).pack(anchor=tk.W)
        ttk.Label(dlg, text="SAM setting when launching:", padding=(10, 0, 10, 5)).pack(anchor=tk.W)

        sam_var = tk.StringVar(value="off")
        combo_frame = ttk.Frame(dlg, padding=(10, 0, 10, 10))
        combo_frame.pack(fill=tk.X)
        combo = ttk.Combobox(combo_frame, textvariable=sam_var, state="readonly",
                             values=["off", "on", "default"])
        combo.pack(fill=tk.X)

        # Dropdown display text mapping
        display_map = {"off": "Disable SAM (OFF)", "on": "Enable SAM (ON)", "default": "Keep Current (Default)"}
        combo.config(values=list(display_map.values()))
        combo.set(display_map["off"])
        reverse_map = {v: k for k, v in display_map.items()}

        result = {"confirmed": False}

        def on_ok():
            result["confirmed"] = True
            dlg.destroy()

        ttk.Button(dlg, text="Add", command=on_ok, padding=(10, 5)).pack(pady=(0, 10))

        dlg.wait_window()

        if not result["confirmed"]:
            return

        selected_display = sam_var.get()
        sam_mode = reverse_map.get(selected_display, "off")

        self.config = add_game(self.config, name, exe_name, exe_path, sam_mode)
        self._refresh_game_list()

    def _remove_game(self):
        sel = self.game_listbox.curselection()
        if not sel:
            messagebox.showwarning("Selection Required", "Please select a game to remove.")
            return

        idx = sel[0]
        game_name = self.config["games"][idx]["name"]
        if messagebox.askyesno("Confirm Removal", f"Remove '{game_name}'?"):
            self.config = remove_game(self.config, idx)
            self._refresh_game_list()

    def _launch_game(self):
        sel = self.game_listbox.curselection()
        if not sel:
            messagebox.showwarning("Selection Required", "Please select a game to launch.")
            return

        idx = sel[0]
        game = self.config["games"][idx]

        if not game["exe_path"] or not os.path.exists(game["exe_path"]):
            messagebox.showerror("Path Error",
                                 f"Game executable not found:\n{game['exe_path']}\n\n"
                                 "Remove the game and re-add with the correct path.")
            return

        self.game_running = True
        self._set_buttons_enabled(False)

        def on_status(msg):
            self.root.after(0, lambda: self._set_app_status(msg, "blue"))

        def on_complete():
            self.game_running = False
            self.root.after(0, lambda: self._set_buttons_enabled(True))
            self.root.after(0, lambda: self._set_app_status("Ready"))

        thread = threading.Thread(
            target=launch_game_with_sam_control,
            args=(game, self.gpu_info["subkey"], self.instance_id),
            kwargs={"on_status": on_status, "on_complete": on_complete},
            daemon=True,
        )
        thread.start()

    def _toggle_sam(self):
        try:
            current = get_sam_status(self.gpu_info["subkey"])
            new_value = SAM_DISABLED if current == SAM_ENABLED else SAM_ENABLED
            action = "disable" if new_value == SAM_DISABLED else "enable"

            if not messagebox.askyesno("Toggle SAM",
                                       f"{action.capitalize()} SAM?\n"
                                       "Screen may flicker during driver restart."):
                return

            self._set_buttons_enabled(False)
            self._set_app_status(f"SAM {action} in progress...", "blue")

            def do_toggle():
                try:
                    set_sam_status(self.gpu_info["subkey"], new_value)
                    restart_amd_driver(self.instance_id)
                    self.root.after(0, lambda: self._set_app_status(f"SAM {action} complete"))
                except Exception as e:
                    self.root.after(0, lambda: self._set_app_status(f"Error: {e}", "red"))
                finally:
                    self.root.after(0, lambda: self._set_buttons_enabled(True))

            threading.Thread(target=do_toggle, daemon=True).start()

        except Exception as e:
            messagebox.showerror("Error", f"Failed to read SAM status: {e}")

    def _on_close(self):
        if self.game_running:
            if not messagebox.askyesno("Game Running",
                                       "A game is currently running. Closing will restore SAM immediately.\n"
                                       "Are you sure you want to exit?"):
                return
        self.root.destroy()

    def run(self):
        self.root.mainloop()
