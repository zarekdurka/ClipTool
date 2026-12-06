r"""
ClipTool, часть 6: новый дизайн окна настроек (тёмный с фиолетовым, CustomTkinter).
Запуск напрямую: python cliptool_app.py (обычно запускается через ClipTool.pyw).
Использует cliptool.py и audio_buffer.py из той же папки (их менять не нужно).
"""
import ctypes
import ctypes.wintypes as wt
import re
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk

import cliptool as core
from audio_buffer import AudioBuffer

# при изменении этих настроек запись нужно перезапустить
RESTART_KEYS = ("clip_seconds", "height", "fps", "bitrate_kbps", "monitor_mode",
                "mic_device", "system_device")
KEYS = ["Ё"] + [f"F{i}" for i in range(1, 25)] + list("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")

# ---- оформление ----
FONT = "Segoe UI"
BG = "#14111c"
CARD = "#1e1a2b"
FIELD = "#2a2438"
FIELD_HOVER = "#3a3250"
ACCENT = "#8b5cf6"
ACCENT_HOVER = "#7c3aed"
TEXT = "#ece8f5"
MUTED = "#9a92b0"
WARN = "#f0b429"
ERROR = "#f87171"
OK = "#4ade80"

CUSTOM = "Свои настройки"
PRESETS = {
    "Экономный: 720p, 30 fps": (720, 30, 6000),
    "Стандарт: 1080p, 30 fps": (1080, 30, 10000),
    "Плавный: 1080p, 60 fps": (1080, 60, 15000),
    "Максимум: 1080p, 60 fps, 20 Мбит/с": (1080, 60, 20000),
}


class Hotkey:
    """Хоткей живёт в своём потоке, чтобы окно не перехватывало его сообщения."""

    def __init__(self, text, callback):
        self.mods, self.vk = core.parse_hotkey(text)
        self.callback = callback
        self.ok = False
        self.ready = threading.Event()
        self.quit = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()
        self.ready.wait(2)

    def run(self):
        user32 = core.user32
        self.ok = bool(user32.RegisterHotKey(None, 1, self.mods | 0x4000, self.vk))
        self.ready.set()
        if not self.ok:
            return
        msg = wt.MSG()
        while not self.quit.is_set():
            while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                if msg.message == 0x0312:  # WM_HOTKEY
                    self.callback()
            time.sleep(0.03)
        user32.UnregisterHotKey(None, 1)

    def stop(self):
        self.quit.set()
        self.thread.join(2)


class Engine:
    """Запись видео и звука."""

    def __init__(self, cfg, ffmpeg):
        self.cfg = cfg
        self.ffmpeg = ffmpeg
        self.rec = None
        self.audio = None
        self.keeper = None
        self.audio_status = ""
        self.start_error = False
        self.exports = []

    def start(self):
        if self.rec is not None:
            return
        self.start_error = False
        self.audio = AudioBuffer(keep_seconds=self.cfg["clip_seconds"] + 30)
        try:
            self.audio.start(self.cfg["system_device"], self.cfg["mic_device"])
        except Exception as e:
            print(f"[!] звук не запустился: {e}")
        self.audio_status = (f"микрофон {'да' if self.audio.has_mic else 'НЕТ'}, "
                             f"звук системы {'да' if self.audio.has_system else 'НЕТ'}")
        self.rec = core.Recorder(self.cfg, self.ffmpeg, self.audio)
        try:
            self.rec.start_ffmpeg()
        except OSError as e:
            self.stop()
            self.start_error = True
            print(f"[!] Не удалось запустить FFmpeg: {e}")
            return
        self.keeper = threading.Thread(target=self.rec.keeper, daemon=True)
        self.keeper.start()

    def stop(self):
        if not self.rec:
            return
        rec, self.rec = self.rec, None
        rec.stopped.set()
        self.audio.stop()
        try:
            rec.stop()
        finally:
            if self.keeper:
                self.keeper.join()
                self.keeper = None

    def save(self):
        pressed = time.monotonic()
        rec = self.rec
        if rec and rec.status == "recording" and not rec.stop_flag:
            self.exports = [job for job in self.exports if job.is_alive()]
            if self.exports:
                return
            game = core.foreground_game(self.cfg)
            job = threading.Thread(target=rec.save_clip, args=(game, pressed))
            self.exports.append(job)
            job.start()


# ---- маленькие помощники для одинакового оформления ----
def label(parent, text, **kw):
    kw.setdefault("text_color", TEXT)
    kw.setdefault("font", ctk.CTkFont(FONT, 13))
    return ctk.CTkLabel(parent, text=text, **kw)


def combo(parent, var, values, width=150, state="normal"):
    return ctk.CTkComboBox(
        parent, variable=var, values=[str(v) for v in values], width=width, state=state,
        fg_color=FIELD, border_color=FIELD, button_color=ACCENT,
        button_hover_color=ACCENT_HOVER, dropdown_fg_color=CARD,
        dropdown_hover_color=FIELD_HOVER, dropdown_text_color=TEXT, text_color=TEXT,
        font=ctk.CTkFont(FONT, 13), dropdown_font=ctk.CTkFont(FONT, 13))


def switch(parent, text, var, command=None):
    return ctk.CTkSwitch(
        parent, text=text, variable=var, command=command, text_color=TEXT,
        font=ctk.CTkFont(FONT, 13), progress_color=ACCENT, fg_color=FIELD_HOVER,
        button_color=TEXT, button_hover_color="#ffffff")


class App:
    def __init__(self, root, cfg, ffmpeg, autostart=None):
        """autostart: пара функций (узнать_включён, включить_или_выключить) или None."""
        self.root = root
        self.cfg = cfg
        self.engine = Engine(cfg, ffmpeg)
        self.hotkey = None
        self.autostart = autostart
        self._lock = False

        root.title("ClipTool")
        root.geometry("560x710")
        root.resizable(False, False)
        root.configure(fg_color=BG)

        # шапка
        head = ctk.CTkFrame(root, fg_color="transparent")
        head.pack(fill="x", padx=22, pady=(18, 8))
        ctk.CTkLabel(head, text="●", text_color=ACCENT,
                     font=ctk.CTkFont(FONT, 20)).pack(side="left")
        ctk.CTkLabel(head, text=" ClipTool", text_color=TEXT,
                     font=ctk.CTkFont(FONT, 22, "bold")).pack(side="left")
        ctk.CTkLabel(head, text="настройки", text_color=MUTED,
                     font=ctk.CTkFont(FONT, 13)).pack(side="left", padx=(10, 0), pady=(6, 0))
        ctk.CTkButton(
            head, text="🎬 Библиотека клипов", command=self.open_library, height=30,
            fg_color=FIELD, hover_color=FIELD_HOVER, text_color=TEXT,
            font=ctk.CTkFont(FONT, 12)).pack(side="right")

        quick = ctk.CTkFrame(root, fg_color=CARD, corner_radius=12)
        quick.pack(fill="x", padx=18, pady=(0, 10))
        self.replay_enabled = tk.BooleanVar(value=bool(cfg.get("replay_enabled", True)))
        self.replay_switch = ctk.CTkSwitch(
            quick, text="Включён", variable=self.replay_enabled,
            command=self.toggle_replay, text_color=TEXT,
            font=ctk.CTkFont(FONT, 13), progress_color=ACCENT,
            fg_color=FIELD_HOVER, button_color=TEXT)
        self.replay_switch.pack(side="left", pady=9)
        self.update_replay_controls()

        tabs = ctk.CTkTabview(
            root, fg_color=CARD, corner_radius=14,
            segmented_button_fg_color=FIELD,
            segmented_button_selected_color=ACCENT,
            segmented_button_selected_hover_color=ACCENT_HOVER,
            segmented_button_unselected_color=FIELD,
            segmented_button_unselected_hover_color=FIELD_HOVER,
            text_color=TEXT)
        tabs.pack(fill="both", expand=True, padx=18, pady=(0, 8))
        tab_video = tabs.add("Видео")
        tab_audio = tabs.add("Звук")
        tab_general = tabs.add("Общее")
        for t in (tab_video, tab_audio, tab_general):
            t.columnconfigure(1, weight=1)

        self.build_video(tab_video)
        self.build_audio(tab_audio)
        self.build_general(tab_general)

        # низ окна
        ctk.CTkButton(
            root, text="Сохранить и применить", command=self.apply, height=42,
            corner_radius=10, fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#ffffff",
            font=ctk.CTkFont(FONT, 14, "bold")).pack(fill="x", padx=18, pady=(4, 6))
        self.status = ctk.CTkLabel(root, text="Запуск...", text_color=MUTED, wraplength=500,
                                   font=ctk.CTkFont(FONT, 12), justify="left")
        self.status.pack(fill="x", padx=22, pady=(0, 14))

        root.protocol("WM_DELETE_WINDOW", self.close)
        if cfg["replay_enabled"]:
            self.engine.start()
        if self.set_hotkey(cfg["hotkey"]):
            self.show_status()
        else:
            self.set_status("Горячая клавиша занята. Выберите другую и нажмите "
                            "«Сохранить и применить».", ERROR)
        self.capture_state = None
        self.root.after(500, self.refresh_capture_status)

    # ---- вкладки ----
    def build_video(self, f):
        cfg = self.cfg
        self.nums = {}
        for name in ("height", "fps", "bitrate_kbps", "clip_seconds"):
            self.nums[name] = tk.StringVar(value=str(cfg[name]))

        label(f, "Качество").grid(row=0, column=0, sticky="w", padx=(6, 12), pady=(14, 8))
        self.preset = tk.StringVar(value=CUSTOM)
        self.preset_menu = ctk.CTkOptionMenu(
            f, variable=self.preset, values=list(PRESETS) + [CUSTOM], command=self.on_preset,
            width=300, fg_color=FIELD, button_color=ACCENT, button_hover_color=ACCENT_HOVER,
            dropdown_fg_color=CARD, dropdown_hover_color=FIELD_HOVER, text_color=TEXT,
            dropdown_text_color=TEXT, font=ctk.CTkFont(FONT, 13),
            dropdown_font=ctk.CTkFont(FONT, 13))
        self.preset_menu.grid(row=0, column=1, sticky="w", pady=(14, 8))

        ctk.CTkLabel(f, text="Точная настройка", text_color=MUTED,
                     font=ctk.CTkFont(FONT, 12)).grid(
            row=1, column=0, columnspan=2, sticky="w", padx=6, pady=(10, 0))

        rows = [
            ("height", "Разрешение (высота, p)", [480, 720, 960, 1080]),
            ("fps", "Кадров в секунду (FPS)", [24, 30, 60]),
            ("bitrate_kbps", "Битрейт (кбит/с)", [3000, 5000, 8000, 12000, 15000, 20000]),
            ("clip_seconds", "Длина клипа (секунд)", [15, 30, 60, 90, 120]),
        ]
        for r, (name, text, values) in enumerate(rows, start=2):
            label(f, text).grid(row=r, column=0, sticky="w", padx=(6, 12), pady=8)
            combo(f, self.nums[name], values).grid(row=r, column=1, sticky="w")
            self.nums[name].trace_add("write", self.sync_preset)

        label(f, "Монитор для записи").grid(row=6, column=0, sticky="w", padx=(6, 12), pady=(14, 8))
        self.monitor_choices = core.monitor_options()
        self.monitor_labels = [label_text for label_text, _ in self.monitor_choices]
        self.monitor_values = {label_text: value for label_text, value in self.monitor_choices}
        saved_mode = str(self.cfg.get("monitor_mode", "0"))
        selected_label = next((label_text for label_text, value in self.monitor_choices
                               if value == saved_mode), self.monitor_labels[0])
        self.monitor = tk.StringVar(value=selected_label)
        combo(f, self.monitor, self.monitor_labels, width=300,
              state="readonly").grid(row=6, column=1, sticky="w", pady=(14, 8))
        ctk.CTkLabel(f, text="При выборе «Оба» экраны будут записаны рядом в одном широком видео.",
                     text_color=MUTED, font=ctk.CTkFont(FONT, 11), wraplength=470,
                     justify="left").grid(row=7, column=0, columnspan=2, sticky="w", padx=6)
        self.info = ctk.CTkLabel(f, text="", text_color=MUTED, font=ctk.CTkFont(FONT, 12),
                                 justify="left", wraplength=470)
        self.info.grid(row=8, column=0, columnspan=2, sticky="w", padx=6, pady=(10, 2))
        self.warn = ctk.CTkLabel(f, text="", text_color=WARN, font=ctk.CTkFont(FONT, 12),
                                 justify="left", wraplength=470)
        self.warn.grid(row=9, column=0, columnspan=2, sticky="w", padx=6)
        self.sync_preset()

    def build_audio(self, f):
        self.volumes = {}
        for r, (name, text) in enumerate(
                [("mic_volume", "Громкость микрофона"),
                 ("system_volume", "Громкость игры и системы")]):
            var = tk.DoubleVar(value=float(self.cfg[name]))
            self.volumes[name] = var
            label(f, text).grid(row=r * 2, column=0, columnspan=2, sticky="w", padx=6,
                                pady=(16, 0))
            val = ctk.CTkLabel(f, text=f"{int(var.get())}%", text_color=ACCENT, width=50,
                               font=ctk.CTkFont(FONT, 13, "bold"))
            slider = ctk.CTkSlider(
                f, from_=0, to=200, number_of_steps=40, variable=var, width=340,
                progress_color=ACCENT, button_color=ACCENT, button_hover_color=ACCENT_HOVER,
                fg_color=FIELD,
                command=lambda v, lb=val: lb.configure(text=f"{int(round(v))}%"))
            slider.grid(row=r * 2 + 1, column=0, sticky="w", padx=6, pady=(4, 0))
            val.grid(row=r * 2 + 1, column=1, sticky="w")

        ctk.CTkLabel(f, text="100% — как есть, меньше — тише, больше — громче.",
                     text_color=MUTED, font=ctk.CTkFont(FONT, 12)).grid(
            row=4, column=0, columnspan=2, sticky="w", padx=6, pady=(10, 0))

        self.beep = tk.BooleanVar(value=self.cfg["beep_on_save"])
        switch(f, "Писк при сохранении клипа", self.beep).grid(
            row=5, column=0, columnspan=2, sticky="w", padx=6, pady=(24, 0))

        default = "По умолчанию в Windows"
        try:
            systems, mics = AudioBuffer.device_names()
        except (OSError, ValueError, RuntimeError):
            systems, mics = [], []
        self.audio_devices = {}
        for row, name, title, devices in (
            (6, "system_device", "Источник системного звука", systems),
            (8, "mic_device", "Микрофон", mics),
        ):
            current = self.cfg[name]
            choices = [default, *devices]
            if current and current not in choices:
                choices.append(current)
            var = tk.StringVar(value=current or default)
            self.audio_devices[name] = (var, default)
            label(f, title).grid(row=row, column=0, sticky="w", padx=6, pady=(12, 0))
            combo(f, var, choices, width=350, state="readonly").grid(
                row=row + 1, column=0, columnspan=2, sticky="w", padx=6)
        self.audio_offset = tk.StringVar(value=str(self.cfg["audio_offset_ms"]))
        label(f, "Сдвиг звука, мс").grid(row=10, column=0, sticky="w", padx=6, pady=(12, 0))
        ctk.CTkEntry(f, textvariable=self.audio_offset, width=100).grid(
            row=11, column=0, sticky="w", padx=6)

    def build_general(self, f):
        cfg = self.cfg
        label(f, "Папка для клипов").grid(row=0, column=0, columnspan=2, sticky="w",
                                          padx=6, pady=(14, 4))
        self.save_dir = tk.StringVar(value=cfg["save_dir"])
        ctk.CTkEntry(f, textvariable=self.save_dir, fg_color=FIELD, border_color=FIELD,
                     text_color=TEXT, font=ctk.CTkFont(FONT, 13), width=330).grid(
            row=1, column=0, sticky="w", padx=6)
        ctk.CTkButton(f, text="Выбрать...", command=self.choose_dir, width=100,
                      fg_color=FIELD, hover_color=FIELD_HOVER, text_color=TEXT,
                      font=ctk.CTkFont(FONT, 13)).grid(row=1, column=1, sticky="w", padx=(6, 0))

        label(f, "Горячая клавиша").grid(row=2, column=0, columnspan=2, sticky="w",
                                         padx=6, pady=(20, 4))
        parts = [p.strip().lower() for p in cfg["hotkey"].split("+")]
        self.mods = {m: tk.BooleanVar(value=m in parts) for m in ("alt", "ctrl", "shift")}
        key = parts[-1]
        self.key = tk.StringVar(value="Ё" if key in ("`", "ё", "~") else key.upper())
        hk = ctk.CTkFrame(f, fg_color="transparent")
        hk.grid(row=3, column=0, columnspan=2, sticky="w", padx=6)
        for m, var in self.mods.items():
            ctk.CTkCheckBox(hk, text=m.capitalize(), variable=var, width=70,
                            checkbox_width=20, checkbox_height=20, fg_color=ACCENT,
                            hover_color=ACCENT_HOVER, border_color=FIELD_HOVER,
                            text_color=TEXT, font=ctk.CTkFont(FONT, 13)).pack(
                side="left", padx=(0, 10))
        combo(hk, self.key, KEYS, width=80, state="readonly").pack(side="left")

        self.cont = tk.BooleanVar(value=cfg["continue_from_last_clip"])
        switch(f, "Клипы встык, без повторов", self.cont).grid(
            row=4, column=0, columnspan=2, sticky="w", padx=6, pady=(24, 0))

        if self.autostart:
            self.auto = tk.BooleanVar(value=self.autostart[0]())
            switch(f, "Запускать вместе с Windows", self.auto, self.on_autostart).grid(
                row=5, column=0, columnspan=2, sticky="w", padx=6, pady=(14, 0))

    # ---- логика формы ----
    def on_autostart(self):
        get, setter = self.autostart
        try:
            setter(self.auto.get())
        except OSError as e:
            messagebox.showerror("ClipTool", f"Не удалось изменить автозапуск: {e}")
        self.auto.set(get())

    def on_preset(self, choice):
        if choice in PRESETS:
            h, fps, br = PRESETS[choice]
            self._lock = True
            self.nums["height"].set(str(h))
            self.nums["fps"].set(str(fps))
            self.nums["bitrate_kbps"].set(str(br))
            self._lock = False
            self.update_info()

    def sync_preset(self, *_):
        if self._lock:
            return
        try:
            cur = (int(self.nums["height"].get()), int(self.nums["fps"].get()),
                   int(self.nums["bitrate_kbps"].get()))
        except ValueError:
            cur = None
        self.preset.set(next((n for n, v in PRESETS.items() if v == cur), CUSTOM))
        self.update_info()

    def update_info(self):
        try:
            br = int(self.nums["bitrate_kbps"].get())
            sec = int(self.nums["clip_seconds"].get())
            self.info.configure(text=f"Примерный размер клипа: около {br * sec / 8000:.0f} МБ")
        except ValueError:
            self.info.configure(text="")
        try:
            low = int(self.nums["height"].get()) < 1080
        except ValueError:
            low = False
        self.warn.configure(
            text=("Ниже 1080p на некоторых компьютерах появляется мигающая розовая полоса. "
                  "Если заметишь её, выбери 1080p.") if low else "")

    def choose_dir(self):
        d = filedialog.askdirectory(initialdir=self.save_dir.get())
        if d:
            self.save_dir.set(d)

    def set_hotkey(self, text):
        if self.hotkey:
            self.hotkey.stop()
        self.hotkey = Hotkey(text, self.save_replay)
        return self.hotkey.ok

    def update_replay_controls(self):
        enabled = bool(self.cfg.get("replay_enabled", True))
        self.replay_enabled.set(enabled)
        self.replay_switch.configure(text="Включён" if enabled else "Выключен")

    def persist_config(self):
        try:
            core.save_config(self.cfg)
        except OSError as e:
            messagebox.showerror("ClipTool", f"Не удалось сохранить настройки: {e}")
            return False
        return True

    def save_replay(self):
        if self.cfg.get("replay_enabled", True):
            self.engine.save()

    def toggle_replay(self):
        self.cfg["replay_enabled"] = bool(self.replay_enabled.get())
        if self.cfg["replay_enabled"]:
            self.engine.start()
        else:
            self.engine.stop()
        self.update_replay_controls()
        self.show_status()
        self.persist_config()

    def apply_tray_monitor(self, mode):
        selected = next((label_text for label_text, value in self.monitor_choices
                         if value == str(mode)), self.monitor_labels[0])
        self.monitor.set(selected)
        self.apply()

    def apply_tray_preset(self, preset_name):
        if preset_name not in PRESETS:
            return
        h, fps, br = PRESETS[preset_name]
        self._lock = True
        self.nums["height"].set(str(h))
        self.nums["fps"].set(str(fps))
        self.nums["bitrate_kbps"].set(str(br))
        self._lock = False
        self.apply()

    def apply_tray_volume(self, name, value):
        if name not in ("mic_volume", "system_volume"):
            return
        self.cfg[name] = int(value)
        self.volumes[name].set(float(value))
        self.persist_config()
        self.set_status(f"Громкость сохранена: {value}%", OK)

    def set_status(self, text, color=MUTED):
        self.status.configure(text=text, text_color=color)

    def show_status(self):
        state = self.get_capture_state()
        text, color = {
            "off": ("Мгновенный повтор выключен", MUTED),
            "starting": ("Подготовка буфера…", MUTED),
            "recording": (f"● Идёт запись. Звук: {self.engine.audio_status}", OK),
            "restarting": ("Восстанавливаю запись…", WARN),
            "error": ("Запись остановлена. Подробности в ffmpeg.log", ERROR),
        }[state]
        if self.hotkey and not self.hotkey.ok:
            text += " · Горячая клавиша недоступна"
        self.set_status(text, color)

    def get_capture_state(self):
        if not self.cfg["replay_enabled"]:
            return "off"
        if self.engine.start_error:
            return "error"
        return self.engine.rec.status if self.engine.rec else "starting"

    def refresh_capture_status(self):
        state = self.get_capture_state()
        if state != self.capture_state:
            if state == "error" and self.engine.rec:
                self.engine.stop()
                self.engine.start_error = True
            self.capture_state = state
            self.show_status()
        self.root.after(500, self.refresh_capture_status)

    def read_form(self):
        new = {}
        limits = core.NUMBER_LIMITS
        names = {"height": "Разрешение", "fps": "FPS",
                 "bitrate_kbps": "Битрейт", "clip_seconds": "Длина клипа"}
        for name, var in self.nums.items():
            low, high = limits[name]
            try:
                value = int(var.get())
            except ValueError:
                raise ValueError(f"{names[name]}: нужно целое число")
            if not low <= value <= high:
                raise ValueError(f"{names[name]}: число от {low} до {high}")
            new[name] = value
        if new["height"] % 2:
            raise ValueError("Разрешение должно быть чётным числом")

        folder = self.save_dir.get().strip()
        if not folder:
            raise ValueError("Выберите папку для клипов")
        new["save_dir"] = folder
        new["monitor_mode"] = self.monitor_values.get(self.monitor.get(), "0")

        mods = [m for m, v in self.mods.items() if v.get()]
        key = self.key.get()
        is_fkey = re.fullmatch(r"F\d{1,2}", key) is not None
        if not mods and not is_fkey:
            raise ValueError("Добавьте Alt, Ctrl или Shift, иначе клавиша перестанет печататься")
        new["hotkey"] = "+".join(mods + ["`" if key == "Ё" else key.lower()])

        for name, var in self.volumes.items():
            new[name] = int(round(var.get()))
        for name, (var, default) in self.audio_devices.items():
            value = var.get()
            new[name] = "" if value == default else value
        try:
            offset = int(self.audio_offset.get())
        except ValueError:
            raise ValueError("Сдвиг звука: нужно целое число в миллисекундах") from None
        low, high = limits["audio_offset_ms"]
        if not low <= offset <= high:
            raise ValueError(f"Сдвиг звука: число от {low} до {high} мс")
        new["audio_offset_ms"] = offset
        new["continue_from_last_clip"] = self.cont.get()
        new["beep_on_save"] = self.beep.get()
        new["replay_enabled"] = bool(self.replay_enabled.get())
        return new

    def apply(self):
        try:
            new = self.read_form()
            core.Path(new["save_dir"]).expanduser().mkdir(parents=True, exist_ok=True)
        except (ValueError, OSError) as e:
            messagebox.showerror("ClipTool", str(e))
            return

        old_hotkey = self.cfg["hotkey"]
        if not self.set_hotkey(new["hotkey"]):
            self.set_hotkey(old_hotkey)
            messagebox.showerror("ClipTool", "Эта горячая клавиша занята другой программой")
            return

        restart = self.engine.start_error or any(new[k] != self.cfg[k] for k in RESTART_KEYS)
        if restart:
            self.set_status("Перезапускаю запись...", MUTED)
            self.root.update_idletasks()
            self.engine.stop()
        self.cfg.update(new)
        self.persist_config()
        if restart and self.cfg["replay_enabled"]:
            self.engine.start()
        self.update_replay_controls()
        self.show_status()

    def open_library(self):
        if getattr(self, "library_win", None) is not None and self.library_win.winfo_exists():
            self.library_win.lift()
            self.library_win.focus_force()
            return
        import cliptool_library
        # главное окно прячем, пока открыта библиотека; кнопка "Главное меню" вернёт его.
        # Если оно и так было скрыто (библиотеку открыли из трея), оно не всплывает.
        was_visible = self.root.state() != "withdrawn"

        def back():
            if was_visible:
                try:
                    self.root.deiconify()
                    self.root.lift()
                    self.root.focus_force()
                except tk.TclError:
                    pass  # программа уже закрывается

        self.library_win = cliptool_library.open_library(
            self.root, self.cfg, self.engine.ffmpeg, on_close=back)
        if was_visible:
            self.root.withdraw()

    def close(self):
        if self.hotkey:
            self.hotkey.stop()
        self.engine.stop()
        self.root.destroy()


def main():
    # не даём запустить вторую копию: она стёрла бы буфер первой
    ctypes.windll.kernel32.CreateMutexW(None, False, "ClipTool_single_instance")
    already = ctypes.windll.kernel32.GetLastError() == 183

    ctk.set_appearance_mode("dark")
    root = ctk.CTk()
    ffmpeg = core.find_ffmpeg()
    if already or not ffmpeg:
        root.withdraw()
        messagebox.showerror(
            "ClipTool", "ClipTool уже запущен" if already else "FFmpeg не найден")
        return
    App(root, core.load_config(), ffmpeg)
    root.mainloop()


if __name__ == "__main__":
    main()
