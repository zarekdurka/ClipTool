r"""
ClipTool: мини-окошко над треем (правый клик по значку возле часов).

Вместо обычного меню Windows - тёмное окошко в стиле главного окна: ползунки громкости,
длина клипа, плашки выбора монитора и качества, кнопки записи и быстрые действия.
Левый клик по значку, как и раньше, открывает полное окно настроек.

Всё, что меняется здесь, сразу сохраняется и применяется через App.set_values()
(то же самое, что делает полное окно), поэтому окно настроек и это окошко всегда совпадают.
"""
import ctypes
import ctypes.wintypes as wt
import time
import tkinter as tk

import customtkinter as ctk

import cliptool as core
import cliptool_record as rec
from cliptool_app import (ACCENT, ACCENT_HOVER, BG, ERROR, FIELD, FIELD_HOVER, FONT, MUTED,
                          PRESETS, REC_PRESETS, TEXT, WARN, folder_icon)

user32 = ctypes.windll.user32

WIDTH = 360                      # ширина окошка (при масштабе экрана 100%)
TRANSPARENT = "#010101"          # этот цвет прозрачный: так получаются скруглённые углы
# длина клипа: ползунок прыгает по этим значениям (секунды) - от 5 секунд до 30 минут
LENGTH_STOPS = [5, 10, 15, 20, 30, 45, 60, 90, 120, 150, 180, 240, 300,
                420, 600, 900, 1200, 1800]
QUALITY_SHORT = ["Эко", "Стандарт", "Плавный", "Макс"]   # подписи плашек по порядку пресетов


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT),
                ("dwFlags", wt.DWORD)]


def work_area(px, py):
    """Рабочая область (без панели задач) монитора, на котором находится точка."""
    try:
        user32.MonitorFromPoint.argtypes = [wt.POINT, wt.DWORD]
        user32.MonitorFromPoint.restype = ctypes.c_void_p
        user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_MONITORINFO)]
        mon = user32.MonitorFromPoint(wt.POINT(px, py), 2)  # 2 = ближайший монитор
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(info)
        if mon and user32.GetMonitorInfoW(mon, ctypes.byref(info)):
            r = info.rcWork
            return r.left, r.top, r.right, r.bottom
    except Exception:
        pass
    return 0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


def mouse_down():
    """Нажата ли сейчас любая кнопка мыши (левая, правая, средняя)."""
    try:
        return any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x01, 0x02, 0x04))
    except Exception:
        return False


def fmt_len(sec):
    sec = int(sec)
    if sec < 60:
        return f"{sec} с"
    m, s = divmod(sec, 60)
    return f"{m} мин" if not s else f"{m} мин {s} с"


def fmt_mb(mb):
    return f"{mb:.0f} МБ" if mb < 1000 else f"{mb / 1000:.1f} ГБ"


def short_monitor(text, limit=13):
    if text.lower().startswith("оба"):
        return "Оба"
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def quality_options(table):
    return [(QUALITY_SHORT[i] if i < len(QUALITY_SHORT) else name, name)
            for i, name in enumerate(table)]


def match_preset(cfg, table, prefix):
    """(название подходящего пресета или None, (высота, fps, битрейт))."""
    try:
        cur = (int(cfg.get(prefix + "height", 0)), int(cfg.get(prefix + "fps", 0)),
               int(cfg.get(prefix + "bitrate_kbps", 0)))
    except (TypeError, ValueError):
        return None, None
    return next((n for n, v in table.items() if v == cur), None), cur


def quality_caption(cfg, table, prefix):
    name, cur = match_preset(cfg, table, prefix)
    if cur is None:
        return ""
    text = f"{cur[0]}p · {cur[1]} fps · {cur[2] / 1000:g} Мбит/с"
    return text if name else "Свои: " + text


def _nearest(value):
    return min(range(len(LENGTH_STOPS)), key=lambda i: abs(LENGTH_STOPS[i] - value))


class Pills:
    """Ряд плашек-кнопок: выбранная подсвечена фиолетовым."""

    def __init__(self, parent, options, on_pick, max_cols=4):
        self.frame = ctk.CTkFrame(parent, fg_color="transparent")
        self.on_pick = on_pick
        self.buttons = {}
        cols = max(1, min(len(options), max_cols))
        for c in range(cols):
            self.frame.columnconfigure(c, weight=1, uniform="pill")
        for i, (text, value) in enumerate(options):
            b = ctk.CTkButton(
                self.frame, text=text, height=32, width=10, corner_radius=9, fg_color=FIELD,
                hover_color=FIELD_HOVER, text_color=TEXT, font=ctk.CTkFont(FONT, 12),
                command=lambda v=value: self._click(v))
            b.grid(row=i // cols, column=i % cols, sticky="ew", padx=2, pady=2)
            self.buttons[value] = b

    def _click(self, value):
        self.select(value)
        self.on_pick(value)

    def select(self, value):
        for v, b in self.buttons.items():
            on = v == value
            b.configure(fg_color=ACCENT if on else FIELD,
                        hover_color=ACCENT_HOVER if on else FIELD_HOVER,
                        text_color="#ffffff" if on else TEXT)


class SliderRow:
    """Подпись, значение справа и ползунок. Применяется, когда отпустили кнопку мыши."""

    def __init__(self, parent, title, lo, hi, steps, fmt, commit, to_value=None, to_pos=None):
        self.fmt, self.commit = fmt, commit
        self.to_value = to_value or (lambda p: int(round(p)))
        self.to_pos = to_pos or (lambda v: v)
        self.dragging = False
        self.job = None
        self.current = None
        self.committed = None
        self.frame = ctk.CTkFrame(parent, fg_color="transparent")
        self.frame.columnconfigure(0, weight=1)
        ctk.CTkLabel(self.frame, text=title, text_color=TEXT,
                     font=ctk.CTkFont(FONT, 12)).grid(row=0, column=0, sticky="w")
        self.value_label = ctk.CTkLabel(self.frame, text="", text_color=ACCENT,
                                        font=ctk.CTkFont(FONT, 12, "bold"))
        self.value_label.grid(row=0, column=1, sticky="e")
        self.slider = ctk.CTkSlider(
            self.frame, from_=lo, to=hi, number_of_steps=steps, command=self._move, height=16,
            progress_color=ACCENT, button_color=ACCENT, button_hover_color=ACCENT_HOVER,
            fg_color=FIELD)
        self.slider.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        self.slider.bind("<ButtonPress-1>", self._press, add="+")
        self.slider.bind("<ButtonRelease-1>", self._release, add="+")

    def _move(self, pos):
        self.current = self.to_value(pos)
        self.value_label.configure(text=self.fmt(self.current))
        if not self.dragging:  # колесо/клавиши: применяем, если пару секунд ничего не менялось
            self._cancel()
            self.job = self.frame.after(700, self.flush)

    def _press(self, _e):
        self.dragging = True
        self._cancel()

    def _release(self, _e):
        self.dragging = False
        self.flush()

    def _cancel(self):
        if self.job is not None:
            try:
                self.frame.after_cancel(self.job)
            except Exception:
                pass
            self.job = None

    def flush(self):
        """Применить значение, если оно изменилось."""
        self._cancel()
        if self.current is not None and self.current != self.committed:
            self.committed = self.current
            self.commit(self.current)

    def set(self, value):
        """Показать значение из настроек (пока человек тянет ползунок - не трогаем)."""
        if self.dragging or self.job is not None:
            return
        self.current = self.committed = value
        self.slider.set(self.to_pos(value))
        self.value_label.configure(text=self.fmt(value))


class TrayPanel:
    def __init__(self, root, app, actions):
        """actions: {"show", "library", "folder", "rec_folder", "quit"} - функции без аргументов."""
        self.root, self.app, self.actions = root, app, actions
        self.win = None
        self.visible = False
        self.tab_name = "Повтор"
        self.anchor = (0, 0)
        self.opened_at = 0.0
        self.closed_at = 0.0
        self._prev_down = False
        self._poll_job = None
        self._tick_job = None
        self.rows = []

    # ---------- построение ----------
    def _section(self, parent, text, pady=(10, 3)):
        ctk.CTkLabel(parent, text=text, text_color=MUTED,
                     font=ctk.CTkFont(FONT, 11, "bold")).pack(anchor="w", pady=pady)

    def _button(self, parent, text, command, image=None, color=TEXT):
        return ctk.CTkButton(parent, text=text, image=image, command=command, height=32,
                             width=10, corner_radius=8, fg_color=FIELD, hover_color=FIELD_HOVER,
                             text_color=color, font=ctk.CTkFont(FONT, 12), compound="left")

    def _rule(self, parent, pady=(12, 8)):
        ctk.CTkFrame(parent, height=1, fg_color=FIELD_HOVER).pack(fill="x", pady=pady)

    def build(self):
        if self.win is not None:
            return
        win = tk.Toplevel(self.root)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=TRANSPARENT)
        try:
            win.attributes("-transparentcolor", TRANSPARENT)
        except tk.TclError:
            pass
        win.bind("<Escape>", lambda e: self.close())
        self.win = win

        outer = ctk.CTkFrame(win, fg_color=BG, bg_color=TRANSPARENT, corner_radius=16,
                             border_width=1, border_color=FIELD_HOVER)
        outer.pack(fill="both", expand=True)
        body = ctk.CTkFrame(outer, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=14, pady=(12, 14))
        ctk.CTkFrame(body, width=WIDTH - 28, height=1, fg_color="transparent").pack()

        # шапка
        head = ctk.CTkFrame(body, fg_color="transparent")
        head.pack(fill="x")
        ctk.CTkLabel(head, text="●", text_color=ACCENT,
                     font=ctk.CTkFont(FONT, 16)).pack(side="left")
        ctk.CTkLabel(head, text=" ClipTool", text_color=TEXT,
                     font=ctk.CTkFont(FONT, 16, "bold")).pack(side="left")
        self.status = ctk.CTkLabel(head, text="", text_color=MUTED, font=ctk.CTkFont(FONT, 11))
        self.status.pack(side="right")

        self.switch = ctk.CTkSwitch(
            body, text="Мгновенный повтор", command=self.on_replay, text_color=TEXT,
            font=ctk.CTkFont(FONT, 13), progress_color=ACCENT, fg_color=FIELD_HOVER,
            button_color=TEXT, button_hover_color="#ffffff")
        self.switch.pack(anchor="w", pady=(10, 8))

        self.tabs = ctk.CTkSegmentedButton(
            body, values=["Повтор", "Запись"], command=self.show_tab, height=32,
            fg_color=FIELD, selected_color=ACCENT, selected_hover_color=ACCENT_HOVER,
            unselected_color=FIELD, unselected_hover_color=FIELD_HOVER, text_color=TEXT,
            font=ctk.CTkFont(FONT, 13, "bold"))
        self.tabs.set("Повтор")
        self.tabs.pack(fill="x")
        host = ctk.CTkFrame(body, fg_color="transparent")
        host.pack(fill="x")
        self.repl = ctk.CTkFrame(host, fg_color="transparent")
        self.recf = ctk.CTkFrame(host, fg_color="transparent")

        monitors = [(short_monitor(t), v) for t, v in core.monitor_options()]

        # --- вкладка «Повтор» ---
        self._section(self.repl, "МОНИТОР")
        self.mon_replay = Pills(self.repl, monitors,
                                lambda v: self.app.set_values({"monitor_mode": v}), max_cols=3)
        self.mon_replay.frame.pack(fill="x")
        self._section(self.repl, "КАЧЕСТВО")
        self.q_replay = Pills(self.repl, quality_options(PRESETS),
                              lambda n: self.app.apply_preset("replay", n))
        self.q_replay.frame.pack(fill="x")
        self.q_replay_note = ctk.CTkLabel(self.repl, text="", text_color=MUTED,
                                          font=ctk.CTkFont(FONT, 11))
        self.q_replay_note.pack(anchor="w", padx=3)
        self.len_row = SliderRow(
            self.repl, "Длина клипа", 0, len(LENGTH_STOPS) - 1, len(LENGTH_STOPS) - 1, fmt_len,
            lambda v: self.app.set_values({"clip_seconds": v}),
            to_value=lambda p: LENGTH_STOPS[int(round(p))], to_pos=_nearest)
        self.len_row.frame.pack(fill="x", pady=(12, 0))
        self.rows.append(self.len_row)
        self.len_note = ctk.CTkLabel(self.repl, text="", text_color=MUTED, wraplength=290,
                                     justify="left", font=ctk.CTkFont(FONT, 11))
        self.len_note.pack(anchor="w", padx=3, pady=(2, 0))

        # --- вкладка «Запись» ---
        self._section(self.recf, "МОНИТОР ЗАПИСИ")
        self.mon_rec = Pills(self.recf, monitors,
                             lambda v: self.app.set_values({"rec_monitor_mode": v}), max_cols=3)
        self.mon_rec.frame.pack(fill="x")
        self._section(self.recf, "КАЧЕСТВО ЗАПИСИ")
        self.q_rec = Pills(self.recf, quality_options(REC_PRESETS),
                           lambda n: self.app.apply_preset("rec", n))
        self.q_rec.frame.pack(fill="x")
        self.q_rec_note = ctk.CTkLabel(self.recf, text="", text_color=MUTED,
                                       font=ctk.CTkFont(FONT, 11))
        self.q_rec_note.pack(anchor="w", padx=3)
        self._section(self.recf, "ЗАПИСЬ ЭКРАНА", pady=(14, 4))
        self.rec_state = ctk.CTkLabel(self.recf, text="", text_color=MUTED,
                                      font=ctk.CTkFont(FONT, 13, "bold"))
        self.rec_state.pack(anchor="w", padx=3, pady=(0, 6))
        line = ctk.CTkFrame(self.recf, fg_color="transparent")
        line.pack(fill="x")
        for c in range(3):
            line.columnconfigure(c, weight=1, uniform="rb")
        self.btn_start = ctk.CTkButton(
            line, text="● Начать", height=32, width=10, corner_radius=8, fg_color=ACCENT,
            hover_color=ACCENT_HOVER, text_color="#ffffff", font=ctk.CTkFont(FONT, 12),
            command=lambda: self.rec_action(self.app.start_recording))
        self.btn_pause = self._button(line, "⏸ Пауза",
                                      lambda: self.rec_action(self.app.toggle_pause_recording))
        self.btn_stop = self._button(line, "■ Стоп",
                                     lambda: self.rec_action(self.app.stop_recording))
        for c, b in enumerate((self.btn_start, self.btn_pause, self.btn_stop)):
            b.grid(row=0, column=c, sticky="ew", padx=2)

        # --- громкость (общая для повтора и записи) ---
        self._rule(body, pady=(14, 8))
        self.mic = SliderRow(body, "Микрофон", 0, 200, 40, lambda v: f"{v}%",
                             lambda v: self.app.set_values({"mic_volume": v}))
        self.game = SliderRow(body, "Игра и система", 0, 200, 40, lambda v: f"{v}%",
                              lambda v: self.app.set_values({"system_volume": v}))
        self.beep = SliderRow(body, "Сигнал сохранения", 0, 100, 20, lambda v: f"{v}%",
                              self.on_beep)
        for row in (self.mic, self.game, self.beep):
            row.frame.pack(fill="x", pady=(0, 8))
            self.rows.append(row)

        # --- быстрые действия ---
        self._rule(body, pady=(4, 10))
        grid = ctk.CTkFrame(body, fg_color="transparent")
        grid.pack(fill="x")
        for c in range(2):
            grid.columnconfigure(c, weight=1, uniform="act")
        icon = folder_icon()
        items = [
            ("  Папка клипов", icon, "folder", TEXT),
            ("  Папка записей", icon, "rec_folder", TEXT),
            ("🎬 Библиотека", None, "library", TEXT),
            ("⚙ Все настройки", None, "show", TEXT),
        ]
        for i, (text, img, name, color) in enumerate(items):
            self._button(grid, text, lambda n=name: self.act(n), image=img, color=color).grid(
                row=i // 2, column=i % 2, sticky="ew", padx=2, pady=2)
        self._button(grid, "Выход", lambda: self.act("quit"), color=ERROR).grid(
            row=2, column=0, columnspan=2, sticky="ew", padx=2, pady=(2, 0))

        self.repl.pack(fill="x")
        win.update_idletasks()

    # ---------- действия ----------
    def on_replay(self):
        self.app.replay_enabled.set(bool(self.switch.get()))
        self.app.toggle_replay()
        self.refresh()

    def on_beep(self, value):
        self.app.set_values({"save_sound_volume": value})
        try:
            self.app.test_sound()  # как в окне настроек: короткий сигнал уже с новой громкостью
        except Exception:
            pass

    def rec_action(self, func):
        try:
            func()
        finally:
            self.win.after(250, self.refresh)

    def act(self, name):
        self.close()
        func = self.actions.get(name)
        if func:
            func()

    def show_tab(self, name):
        self.tab_name = name
        self.repl.pack_forget()
        self.recf.pack_forget()
        (self.recf if name == "Запись" else self.repl).pack(fill="x")
        if self.visible:
            self.place()

    # ---------- обновление значений из настроек ----------
    def refresh(self):
        if self.win is None:
            return
        cfg = self.app.cfg
        (self.switch.select if cfg.get("replay_enabled", True) else self.switch.deselect)()
        mode = str(cfg.get("monitor_mode", "0"))
        self.mon_replay.select(mode)
        self.mon_rec.select(str(cfg.get("rec_monitor_mode") or mode))
        self.q_replay.select(match_preset(cfg, PRESETS, "")[0])
        self.q_rec.select(match_preset(cfg, REC_PRESETS, "rec_")[0])
        self.q_replay_note.configure(text=quality_caption(cfg, PRESETS, ""))
        self.q_rec_note.configure(text=quality_caption(cfg, REC_PRESETS, "rec_"))
        sec = int(cfg.get("clip_seconds", 30))
        self.len_row.set(sec)
        disk = int(cfg.get("bitrate_kbps", 8000)) * (sec + 4) / 8000
        ram = (sec + 30) * 0.384  # два источника звука, 48 кГц, стерео, 16 бит
        self.len_note.configure(
            text=f"Буфер: ~{fmt_mb(disk)} на диске и ~{fmt_mb(ram)} памяти",
            text_color=WARN if ram > 500 or disk > 2000 else MUTED)
        self.mic.set(int(cfg.get("mic_volume", 100)))
        self.game.set(int(cfg.get("system_volume", 100)))
        self.beep.set(int(cfg.get("save_sound_volume", 70)))
        self.refresh_rec()

    def refresh_rec(self):
        r = self.app.recorder
        state = r.state
        secs = int(r.elapsed())
        clock = f"{secs // 3600}:{secs % 3600 // 60:02d}:{secs % 60:02d}"
        if state == rec.RECORDING:
            text, color = f"● Идёт запись  {clock}", ERROR
        elif state == rec.PAUSED:
            text, color = f"⏸ Пауза  (записано {clock})", WARN
        elif r.finalizing:
            text, color = "Сохраняю запись...", MUTED
        else:
            text, color = "Запись не идёт", MUTED
        self.rec_state.configure(text=text, text_color=color)
        idle = state == rec.IDLE
        self.btn_start.configure(state="normal" if idle else "disabled")
        self.btn_pause.configure(state="disabled" if idle else "normal",
                                 text="▶ Дальше" if state == rec.PAUSED else "⏸ Пауза")
        self.btn_stop.configure(state="disabled" if idle else "normal")
        if state != rec.IDLE:
            self.status.configure(text="идёт запись" if state == rec.RECORDING else "пауза",
                                  text_color=ERROR if state == rec.RECORDING else WARN)
        elif self.app.cfg.get("replay_enabled", True):
            capture = self.app.tray_status().get("capture")
            captions = {"starting": ("готовлю буфер", MUTED), "restarting": ("восстановление", WARN),
                        "error": ("ошибка захвата", ERROR), "recording": ("повтор работает", TEXT)}
            caption, color = captions.get(capture, ("повтор ожидает", MUTED))
            self.status.configure(text=caption, text_color=color)
        else:
            self.status.configure(text="повтор выключен", text_color=MUTED)

    # ---------- показ и закрытие ----------
    def toggle(self, x, y):
        """Правый клик по значку: открыть или закрыть окошко."""
        if self.visible:
            self.close()
        elif time.time() - self.closed_at > 0.35:  # клик мимо только что закрыл окно - не открываем снова
            self.open(x, y)

    def place(self):
        w = self.win
        w.update_idletasks()
        width, height = w.winfo_reqwidth(), w.winfo_reqheight()
        px, py = self.anchor
        left, top, right, bottom = work_area(px, py)
        m = 8
        if py >= bottom:            # панель задач снизу
            x, y = px - width // 2, bottom - height - m
        elif py <= top:             # панель задач сверху
            x, y = px - width // 2, top + m
        elif px >= right:           # панель задач справа
            x, y = right - width - m, py - height
        elif px <= left:            # панель задач слева
            x, y = left + m, py - height
        else:
            x, y = px - width // 2, py - height - m
        x = max(left + m, min(x, right - width - m))
        y = max(top + m, min(y, bottom - height - m))
        w.geometry(f"{width}x{height}+{x}+{y}")

    def open(self, x, y):
        self.build()
        self.anchor = (x, y)
        self.refresh()
        name = "Запись" if self.app.recorder.state != rec.IDLE else self.tab_name
        self.tabs.set(name)
        self.show_tab(name)
        self.place()
        self.win.deiconify()
        self.win.lift()
        self.win.attributes("-topmost", True)
        try:
            self.win.focus_force()
        except tk.TclError:
            pass
        self.visible = True
        self.opened_at = time.time()
        self._prev_down = mouse_down()
        self._poll()
        self._tick()

    def close(self):
        if not self.visible:
            return
        self.visible = False
        self.closed_at = time.time()
        for row in self.rows:   # не теряем то, что тянули в последний момент
            try:
                row.flush()
            except Exception:
                pass
        for job in (self._poll_job, self._tick_job):
            if job is not None:
                try:
                    self.root.after_cancel(job)
                except Exception:
                    pass
        self._poll_job = self._tick_job = None
        try:
            self.win.withdraw()
        except tk.TclError:
            pass

    def _poll(self):
        """Клик мышью вне окошка закрывает его."""
        if not self.visible:
            return
        down = mouse_down()
        if down and not self._prev_down and time.time() - self.opened_at > 0.25:
            pt = wt.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            w = self.win
            x0, y0 = w.winfo_rootx(), w.winfo_rooty()
            if not (x0 <= pt.x < x0 + w.winfo_width() and y0 <= pt.y < y0 + w.winfo_height()):
                self.close()
                return
        self._prev_down = down
        self._poll_job = self.root.after(30, self._poll)

    def _tick(self):
        """Пока окошко открыто, значения подтягиваются из настроек (например, время записи)."""
        if not self.visible:
            return
        try:
            self.refresh()
        except tk.TclError:
            return
        self._tick_job = self.root.after(500, self._tick)
