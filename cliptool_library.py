r"""
ClipTool: библиотека клипов.

Окно, где можно бегать по папкам с клипами, смотреть их (с кнопкой Play и громкостью),
обрезать края одним ползунком с двумя ручками, переименовывать клипы и перетаскивать
файл прямо в Телеграм/Дискорд.

Открывается из трея ("Библиотека клипов") или кнопкой в окне настроек. При открытии
главное окно прячется, кнопка "Главное меню" (или крестик) возвращает его.

Зависимости (новых нет):
- opencv-python-headless - кадры видео для превью и воспроизведения (numpy ставится вместе с ним)
- tkinterdnd2 - перетаскивание файла из окна в другое окно Windows
Звук в окне играет через встроенный в Windows winsound, ничего ставить не нужно.

Если какого-то пакета нет, окно всё равно открывается, просто без соответствующей части.
Громкость в этом окне влияет только на то, что слышишь ты здесь. В сохранённый
или обрезанный файл она не попадает.
"""
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cliptool import safe_name

import customtkinter as ctk
from tkinter import messagebox

try:
    import cv2
except ImportError:
    cv2 = None

try:
    import numpy as np
except ImportError:
    np = None

try:
    from PIL import Image, ImageTk
except ImportError:
    Image = ImageTk = None

try:
    import winsound  # есть только на Windows
except ImportError:
    winsound = None

try:
    from tkinterdnd2 import TkinterDnD, DND_FILES, COPY
except ImportError:
    TkinterDnD = DND_FILES = COPY = None

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

FONT = "Segoe UI"
BG = "#14111c"
CARD = "#1e1a2b"
FIELD = "#2a2438"
FIELD_HOVER = "#3a3250"
TILE_SEL = "#4a3b78"   # фон выбранной превьюшки
ACCENT = "#8b5cf6"
ACCENT_HOVER = "#7c3aed"
TEXT = "#ece8f5"
MUTED = "#9a92b0"
OK = "#4ade80"
HEAD_COLOR = "#ffffff"   # палочка текущей позиции в редакторе (белая)
ERROR = "#f87171"

VIDEO_EXT = ".mp4"
PREVIEW_W, PREVIEW_H = 480, 270
THUMB_W, THUMB_H = 128, 72
MAX_TILES = 100          # сколько превьюшек обрезанных клипов помнит нижняя полоса
FULL_MAX_W, FULL_MAX_H = 1600, 900   # потолок размера кадра в полноэкранном режиме (скорость)
SAMPLE_RATE = 44100
MIN_CUT = 0.3  # минимальная длина обрезанного куска, сек
CUT_SUFFIX = "_обрезан"

_dnd_ready = False
# Превьюшки обрезанных клипов живут, пока работает программа (в том числе когда окно
# библиотеки закрыли и открыли снова). После закрытия процесса (трей, диспетчер задач)
# или перезагрузки ПК они сбрасываются. На диск ничего не пишется.
_SESSION_STRIP = []
_legacy_cleaned = False


def _ensure_dnd(root):
    """Подключает перетаскивание файлов к текущему Tk-приложению (один раз)."""
    global _dnd_ready
    if _dnd_ready or TkinterDnD is None:
        return
    try:
        TkinterDnD._require(root)
        _dnd_ready = True
    except Exception:
        pass  # перетаскивание не заработает - останется запасная кнопка


def strip_file():
    """Старый файл со списком превьюшек (прошлая версия сохраняла его на диск). Теперь только
    удаляется, чтобы старые превьюшки не всплывали."""
    base = os.environ.get("APPDATA")
    folder = Path(base) / "ClipTool" if base else Path.home() / ".cliptool"
    return folder / "library_strip.json"


def short_name(stem, limit=18):
    return stem if len(stem) <= limit else stem[: limit - 1] + "…"


def find_icon():
    """Ищет cliptool.ico: рядом с программой, в папке сборки PyInstaller, в текущей папке."""
    dirs = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        dirs.append(Path(meipass))
    dirs += [Path(__file__).resolve().parent, Path(sys.executable).resolve().parent, Path.cwd()]
    for d in dirs:
        p = d / "cliptool.ico"
        if p.exists():
            return p
    return None


def apply_window_icon(win):
    """Ставит окну иконку ClipTool вместо синей иконки CustomTkinter по умолчанию.

    CustomTkinter через ~200 мс после создания окна сам подставляет свою иконку,
    поэтому ставим свою сразу и ещё раз чуть позже.
    """
    ico = find_icon()

    def from_file():
        win.iconbitmap(str(ico))

    def from_exe():
        # собранный ClipTool.exe: берём иконку прямо из самого exe
        import ctypes
        shell32, user32 = ctypes.windll.shell32, ctypes.windll.user32
        shell32.ExtractIconW.restype = ctypes.c_void_p
        shell32.ExtractIconW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint]
        user32.GetParent.restype = ctypes.c_void_p
        user32.GetParent.argtypes = [ctypes.c_void_p]
        user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p,
                                        ctypes.c_void_p]
        hicon = shell32.ExtractIconW(None, sys.executable, 0)
        if not hicon or hicon == 1:
            return
        hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
        user32.SendMessageW(hwnd, 0x0080, 0, hicon)  # WM_SETICON, маленькая
        user32.SendMessageW(hwnd, 0x0080, 1, hicon)  # WM_SETICON, большая (панель задач)

    def apply():
        try:
            if ico is not None:
                from_file()
            elif getattr(sys, "frozen", False) and sys.platform == "win32":
                from_exe()
        except Exception:
            pass

    apply()
    try:
        win.after(300, apply)
        win.after(900, apply)
    except Exception:
        pass


def probe_duration(path, ffmpeg):
    """Длительность видео в секундах (через ffmpeg -i, без ffprobe)."""
    try:
        out = subprocess.run(
            [ffmpeg, "-hide_banner", "-i", str(path)],
            capture_output=True, text=True, errors="replace", creationflags=NO_WINDOW, timeout=15)
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", out.stderr)
        if m:
            return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    except Exception:
        pass
    return 0.0


def fmt(t):
    return f"{t:.1f} сек"


def alive(widget):
    """Жив ли виджет (его могли уничтожить при обновлении списка)."""
    try:
        return widget is not None and bool(widget.winfo_exists())
    except Exception:
        return False


def paint(widget, color):
    if alive(widget):
        try:
            widget.configure(fg_color=color)
        except Exception:
            pass


def clean_name(text):
    """Имя файла без запрещённых в Windows символов и без .mp4 на конце."""
    text = re.sub(r'[\\/:*?"<>|]', "", text or "").strip().strip(".").strip()
    if text.lower().endswith(VIDEO_EXT):
        text = text[: -len(VIDEO_EXT)].rstrip().rstrip(".")
    return safe_name(text) if text else ""


def default_cut_name(path):
    """Имя для обрезанного клипа по умолчанию: без повторного '_обрезан_обрезан'."""
    base = re.sub(rf"{CUT_SUFFIX}\d*$", "", path.stem)
    return base + CUT_SUFFIX


def small_rgb(frame_bgr, max_w, max_h, view=None):
    """Кадр opencv (BGR) -> RGB-массив, влезающий в max_w x max_h.

    view = (приближение, центр_x, центр_y) - центр в долях кадра (0..1); приближение 1 = весь кадр."""
    h, w = frame_bgr.shape[:2]
    if view is not None and view[0] > 1.001:
        zoom, cx, cy = view
        cw, ch = max(int(w / zoom), 2), max(int(h / zoom), 2)
        x0 = min(max(int(cx * w - cw / 2), 0), w - cw)
        y0 = min(max(int(cy * h - ch / 2), 0), h - ch)
        frame_bgr = frame_bgr[y0:y0 + ch, x0:x0 + cw].copy()
        h, w = ch, cw
    scale = min(max_w / w, max_h / h)
    size = (max(int(w * scale), 1), max(int(h * scale), 1))
    frame_bgr = cv2.resize(frame_bgr, size,
                           interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
    return cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)


class FrameWorker(threading.Thread):
    """Достаёт кадры для перемотки в отдельном потоке.

    Из-за этого интерфейс (зелёная палочка и ручки) больше не тормозит: он сразу
    рисуется, а картинка подтягивается следом. Если запросов много, обрабатывается
    только самый свежий - старые выбрасываются.
    """

    def __init__(self, deliver):
        super().__init__(daemon=True)
        self.deliver = deliver          # deliver(path, rgb_array) - вызывается из потока
        self.cond = threading.Condition()
        self.req = None
        self.stop_flag = False
        self.cap_lock = threading.Lock()
        self.cap = None
        self.cap_path = None
        self.fps = 30.0
        self.size = (PREVIEW_W, PREVIEW_H)   # во сколько уменьшать кадр (в полноэкране больше)
        self.view = (1.0, 0.5, 0.5)           # приближение: (масштаб, центр_x, центр_y)

    def request(self, path, t):
        with self.cond:
            self.req = (path, t)
            self.cond.notify()

    def release(self):
        """Закрывает файл (перед удалением/переименованием - Windows не даст иначе)."""
        with self.cond:
            self.req = None
        with self.cap_lock:
            self._close()

    def stop(self):
        with self.cond:
            self.stop_flag = True
            self.req = None
            self.cond.notify()

    def _close(self):
        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass
        self.cap = None
        self.cap_path = None

    def run(self):
        while True:
            with self.cond:
                while self.req is None and not self.stop_flag:
                    self.cond.wait()
                if self.stop_flag:
                    break
                path, t = self.req
                self.req = None
            arr = None
            with self.cap_lock:
                try:
                    if self.cap_path != path:
                        self._close()
                        self.cap = cv2.VideoCapture(str(path))
                        self.cap_path = path
                        fps = self.cap.get(cv2.CAP_PROP_FPS)
                        self.fps = fps if fps and 1 < fps < 241 else 30.0
                    if self.cap.isOpened():
                        self.cap.set(cv2.CAP_PROP_POS_FRAMES, max(int(t * self.fps), 0))
                        ok, frame = self.cap.read()
                        if ok:
                            arr = small_rgb(frame, *self.size, view=self.view)
                except Exception:
                    arr = None
            if arr is not None:
                self.deliver(path, arr)
        with self.cap_lock:
            self._close()


class RangeSlider(tk.Canvas):
    """Один ползунок с двумя ручками (начало и конец) и маркером текущей позиции.

    - тянешь левую ручку - двигается начало обрезки
    - тянешь правую - конец
    - клик/перетаскивание по полосе между ручками - перемотка просмотра
    """
    PAD = 14
    HEIGHT = 48
    GRAB = 14  # на каком расстоянии от ручки в пикселях её можно "схватить"

    def __init__(self, master, on_change=None, on_seek=None, on_release=None):
        super().__init__(master, height=self.HEIGHT, bg=CARD, highlightthickness=0, bd=0)
        self.on_change = on_change     # (какая_ручка, время)
        self.on_seek = on_seek         # (время)
        self.on_release = on_release   # () - отпустили мышь
        self.duration = 1.0
        self.start = 0.0
        self.end = 1.0
        self.head = 0.0
        self.enabled = False
        self.drag = None
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", self._motion)
        self.bind("<ButtonRelease-1>", self._release)

    def setup(self, duration, start=None, end=None):
        self.duration = max(duration, 0.5)
        self.start = 0.0 if start is None else min(max(start, 0.0), self.duration - MIN_CUT)
        self.end = self.duration if end is None else min(max(end, self.start + MIN_CUT),
                                                         self.duration)
        self.head = self.start
        self.enabled = True
        self.redraw()

    def disable(self):
        self.enabled = False
        self.redraw()

    def set_head(self, t):
        self.head = min(max(t, 0.0), self.duration)
        self.redraw()

    def _x(self, t):
        w = max(self.winfo_width(), 2 * self.PAD + 10)
        return self.PAD + (t / self.duration) * (w - 2 * self.PAD)

    def _t(self, x):
        w = max(self.winfo_width(), 2 * self.PAD + 10)
        frac = (x - self.PAD) / (w - 2 * self.PAD)
        return min(max(frac, 0.0), 1.0) * self.duration

    def redraw(self):
        self.delete("all")
        w = max(self.winfo_width(), 2 * self.PAD + 10)
        cy = self.HEIGHT / 2
        self.create_line(self.PAD, cy, w - self.PAD, cy, width=8, fill=FIELD_HOVER,
                         capstyle="round")
        if not self.enabled:
            return
        xs, xe = self._x(self.start), self._x(self.end)
        self.create_line(xs, cy, xe, cy, width=8, fill=ACCENT, capstyle="round")
        xh = self._x(self.head)
        self.create_line(xh, 6, xh, self.HEIGHT - 6, width=2, fill=HEAD_COLOR)
        for x in (xs, xe):
            self.create_rectangle(x - 6, cy - 17, x + 6, cy + 17, fill=TEXT, outline=ACCENT, width=2)
            self.create_line(x, cy - 8, x, cy + 8, fill=ACCENT, width=2)

    def _press(self, e):
        if not self.enabled:
            return
        xs, xe = self._x(self.start), self._x(self.end)
        ds, de = abs(e.x - xs), abs(e.x - xe)
        if min(ds, de) <= self.GRAB:
            if ds == de:
                self.drag = "start" if e.x <= xs else "end"
            else:
                self.drag = "start" if ds < de else "end"
        else:
            self.drag = "seek"
        self._motion(e)

    def _motion(self, e):
        if not self.enabled or self.drag is None:
            return
        t = self._t(e.x)
        if self.drag == "start":
            t = min(t, self.end - MIN_CUT)
            self.start = max(t, 0.0)
            self.head = self.start
            if self.on_change:
                self.on_change("start", self.start)
        elif self.drag == "end":
            t = max(t, self.start + MIN_CUT)
            self.end = min(t, self.duration)
            self.head = self.end
            if self.on_change:
                self.on_change("end", self.end)
        else:
            self.head = min(max(t, self.start), self.end)
            if self.on_seek:
                self.on_seek(self.head)
        self.redraw()

    def _release(self, e):
        was = self.drag
        self.drag = None
        if was == "seek" and self.on_release:
            self.on_release()


class ClipLibrary(ctk.CTkToplevel):
    def __init__(self, master, cfg, ffmpeg, on_close=None):
        super().__init__(master)
        self.cfg = cfg
        self.ffmpeg = ffmpeg
        self.on_back = on_close
        self.current_path = None
        self.current_folder = None
        self.current_duration = 0.0
        self.folder_buttons = []
        self.folder_paths = []
        self.clip_buttons = []
        self.selected_folder_btn = None
        self.selected_clip_btn = None

        # воспроизведение
        self.cap = None            # для просмотра (Play); перемотка идёт через FrameWorker
        self.fps = 30.0
        self.next_idx = 0
        self.playing = False
        self.resume_after = False  # играли, пока тянули палочку - продолжить после отпускания
        self.pos = 0.0
        self.wall0 = 0.0
        self.pos0 = 0.0
        self.audio = None
        self.volume = 0.7
        self.muted = False
        self.wav_files = []
        self.wav_n = 0
        self.tick_job = None
        self.vol_job = None
        self.restore = None        # (путь, начало, конец) - вернуть ручки после обновления списка
        self.tiles = []            # превьюшки обрезанных клипов внизу: {"path", "label", "photo"}
        self.trims = []            # история обрезок для кнопки "Вернуть"
        self.closed = False
        self.media_loader = ThreadPoolExecutor(max_workers=1, thread_name_prefix="clip-preview")
        self.media_job = None
        self.fullscreen = False
        self.preview_size = (PREVIEW_W, PREVIEW_H)
        self.resize_job = None
        self.view_state = (1.0, 0.5, 0.5)   # приближение в полноэкране: (масштаб, центр_x, центр_y)
        self.img_size = (PREVIEW_W, PREVIEW_H)
        self.pan_start = None

        self.worker = None
        if cv2 is not None and Image is not None:
            self.worker = FrameWorker(self._deliver_frame)
            self.worker.start()

        self.title("Библиотека клипов")
        self.geometry("1080x870")
        self.minsize(1000, 800)
        self.resizable(False, False)   # обычное окно не растягивается
        self.normal_geometry = None
        self.configure(fg_color=BG)
        _ensure_dnd(self)
        apply_window_icon(self)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=14, pady=(12, 0))
        self.top_widgets = [(header, dict(fill="x", padx=14, pady=(12, 0)))]
        ctk.CTkButton(header, text="←  Главное меню", command=self.on_close, height=32,
                      fg_color=FIELD, hover_color=FIELD_HOVER, text_color=TEXT,
                      font=ctk.CTkFont(FONT, 13)).pack(side="left")

        # верхняя панель полноэкрана с крестиком (показывается только в полноэкране)
        self.fs_bar = tk.Frame(self, bg=BG)
        zoom_box = tk.Frame(self.fs_bar, bg=BG)
        zoom_box.pack(side="left", padx=12, pady=8)
        for txt, cmd in (("−", lambda: self.zoom_by(1 / 1.25)), ("+", lambda: self.zoom_by(1.25))):
            ctk.CTkButton(zoom_box, text=txt, width=36, height=34, command=cmd, fg_color=FIELD,
                          hover_color=FIELD_HOVER, text_color=TEXT,
                          font=ctk.CTkFont(FONT, 18, "bold")).pack(side="left", padx=(0, 6))
        self.zoom_label = ctk.CTkLabel(zoom_box, text="100%", text_color=MUTED, width=52,
                                       font=ctk.CTkFont(FONT, 12))
        self.zoom_label.pack(side="left")
        ctk.CTkButton(zoom_box, text="Сбросить", width=84, height=34, command=self.zoom_reset,
                      fg_color=FIELD, hover_color=FIELD_HOVER, text_color=TEXT,
                      font=ctk.CTkFont(FONT, 12)).pack(side="left", padx=(6, 0))
        ctk.CTkLabel(zoom_box, text="колесо мыши - приблизить, правая кнопка - двигать",
                     text_color=MUTED, font=ctk.CTkFont(FONT, 11)).pack(side="left", padx=(12, 0))
        ctk.CTkButton(self.fs_bar, text="✕", width=44, height=34, command=self.close_fullscreen,
                      fg_color=FIELD, hover_color="#dc2626", text_color=TEXT,
                      font=ctk.CTkFont(FONT, 16, "bold")).pack(side="right", padx=12, pady=8)

        notes = []
        if cv2 is None or Image is None:
            notes.append(("Для превью и просмотра нужен пакет opencv-python-headless - "
                          "без него картинки не будет.", ERROR))
        if winsound is None or np is None:
            notes.append(("Звук в окне недоступен (нужен Windows и пакет numpy).", MUTED))
        if TkinterDnD is None:
            notes.append(("Для перетаскивания нужен пакет tkinterdnd2 - без него работает "
                          "кнопка «Показать в проводнике».", MUTED))
        for text, color in notes:
            note = ctk.CTkLabel(self, text=text, text_color=color, wraplength=900, justify="left",
                                font=ctk.CTkFont(FONT, 12))
            note.pack(fill="x", padx=16, pady=(6, 0))
            self.top_widgets.append((note, dict(fill="x", padx=16, pady=(6, 0))))

        body = self.body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=14, pady=(10, 14))
        body.columnconfigure(2, weight=1)
        body.rowconfigure(0, weight=1)

        # ---- папки ----
        folders_card = self.folders_card = ctk.CTkFrame(body, fg_color=CARD, corner_radius=12,
                                                       width=190)
        folders_card.grid(row=0, column=0, sticky="ns", padx=(0, 10))
        folders_card.grid_propagate(False)
        ctk.CTkLabel(folders_card, text="Папки", text_color=MUTED,
                     font=ctk.CTkFont(FONT, 12, "bold")).pack(anchor="w", padx=12, pady=(12, 4))
        self.folders_frame = ctk.CTkScrollableFrame(folders_card, fg_color="transparent")
        self.folders_frame.pack(fill="both", expand=True, padx=4, pady=(0, 8))

        # ---- клипы в выбранной папке ----
        clips_card = self.clips_card = ctk.CTkFrame(body, fg_color=CARD, corner_radius=12,
                                                   width=270)
        clips_card.grid(row=0, column=1, sticky="ns", padx=(0, 10))
        clips_card.grid_propagate(False)
        ctk.CTkLabel(clips_card, text="Клипы", text_color=MUTED,
                     font=ctk.CTkFont(FONT, 12, "bold")).pack(anchor="w", padx=12, pady=(12, 4))
        self.clips_frame = ctk.CTkScrollableFrame(clips_card, fg_color="transparent")
        self.clips_frame.pack(fill="both", expand=True, padx=4, pady=(0, 8))

        # ---- просмотр и обрезка ----
        right = ctk.CTkFrame(body, fg_color=CARD, corner_radius=12)
        right.grid(row=0, column=2, sticky="nsew")
        self.name_label = ctk.CTkLabel(right, text="Выбери клип слева", text_color=TEXT,
                                       font=ctk.CTkFont(FONT, 15, "bold"))
        self.name_label.pack(anchor="w", padx=16, pady=(14, 6))

        pv = self.pv = tk.Frame(right, width=PREVIEW_W, height=PREVIEW_H, bg=FIELD)
        pv.pack_propagate(False)
        pv.pack(padx=16, pady=(0, 8))
        pv.bind("<Configure>", self._on_pv_configure)
        self.preview = tk.Label(pv, text="нет превью", fg=MUTED, bg=FIELD,
                                font=(FONT, 11), bd=0)
        self.preview.pack(fill="both", expand=True)
        self.preview.bind("<ButtonRelease-1>", self._on_preview_click)
        self.preview.bind("<MouseWheel>", self._on_zoom_wheel)
        for b in ("<ButtonPress-3>", "<ButtonPress-2>"):
            self.preview.bind(b, self._pan_press)
        for b in ("<B3-Motion>", "<B2-Motion>"):
            self.preview.bind(b, self._pan_move)
        self._make_drag_source(self.preview, lambda: self.current_path)

        # единый ползунок с двумя краями
        self.slider = RangeSlider(right, on_change=self.on_edge, on_seek=self.on_seek,
                                  on_release=self.on_release)
        self.slider.pack(fill="x", padx=16)

        times = ctk.CTkFrame(right, fg_color="transparent")
        times.pack(fill="x", padx=16, pady=(0, 2))
        times.columnconfigure(1, weight=1)
        self.start_label = ctk.CTkLabel(times, text="Начало: 0.0 сек", text_color=TEXT,
                                        font=ctk.CTkFont(FONT, 12))
        self.start_label.grid(row=0, column=0, sticky="w")
        self.len_label = ctk.CTkLabel(times, text="", text_color=MUTED,
                                      font=ctk.CTkFont(FONT, 12))
        self.len_label.grid(row=0, column=1)
        self.end_label = ctk.CTkLabel(times, text="Конец: 0.0 сек", text_color=TEXT,
                                      font=ctk.CTkFont(FONT, 12))
        self.end_label.grid(row=0, column=2, sticky="e")

        # проигрыватель: кнопка, время, громкость
        player = ctk.CTkFrame(right, fg_color="transparent")
        player.pack(fill="x", padx=16, pady=(8, 0))
        self.play_btn = ctk.CTkButton(
            player, text="▶", width=48, height=34, command=self.toggle_play,
            fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#ffffff",
            font=ctk.CTkFont(FONT, 16, "bold"))
        self.play_btn.pack(side="left")
        self.time_label = ctk.CTkLabel(player, text="0.0 / 0.0 сек", text_color=MUTED,
                                       font=ctk.CTkFont(FONT, 12))
        self.time_label.pack(side="left", padx=(10, 0))
        self.fs_btn = ctk.CTkButton(
            player, text="⛶", width=36, height=34, command=self.toggle_fullscreen,
            fg_color=FIELD, hover_color=FIELD_HOVER, text_color=TEXT,
            font=ctk.CTkFont(FONT, 16))
        self.fs_btn.pack(side="right", padx=(10, 0))
        self.vol_label = ctk.CTkLabel(player, text="70%", text_color=MUTED, width=40,
                                      font=ctk.CTkFont(FONT, 12))
        self.vol_label.pack(side="right")
        self.vol_slider = ctk.CTkSlider(
            player, from_=0, to=100, number_of_steps=50, width=120,
            progress_color=ACCENT, button_color=TEXT, button_hover_color="#ffffff",
            fg_color=FIELD, command=self.on_volume)
        self.vol_slider.set(self.volume * 100)
        self.vol_slider.pack(side="right", padx=(6, 4))
        self.mute_btn = ctk.CTkButton(
            player, text="🔊", width=36, height=34, command=self.toggle_mute,
            fg_color=FIELD, hover_color=FIELD_HOVER, text_color=TEXT,
            font=ctk.CTkFont(FONT, 14))
        self.mute_btn.pack(side="right")
        ctk.CTkLabel(right, text="Громкость только для просмотра.",
                     text_color=MUTED, font=ctk.CTkFont(FONT, 11)).pack(
            anchor="e", padx=16, pady=(2, 0))

        # имя нового клипа + обрезка
        cut_row = ctk.CTkFrame(right, fg_color="transparent")
        cut_row.pack(fill="x", padx=16, pady=(10, 0))
        cut_row.columnconfigure(1, weight=1)
        ctk.CTkLabel(cut_row, text="Имя клипа", text_color=MUTED,
                     font=ctk.CTkFont(FONT, 12)).grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.name_var = tk.StringVar()
        ctk.CTkEntry(cut_row, textvariable=self.name_var, fg_color=FIELD, border_color=FIELD,
                     text_color=TEXT, height=32, font=ctk.CTkFont(FONT, 13)).grid(
            row=0, column=1, sticky="ew", padx=(0, 8))
        self.trim_btn = ctk.CTkButton(cut_row, text="✂ Обрезать", command=self.trim_clip,
                                      width=110, height=32, fg_color=ACCENT,
                                      hover_color=ACCENT_HOVER, text_color="#ffffff",
                                      font=ctk.CTkFont(FONT, 13, "bold"))
        self.trim_btn.grid(row=0, column=2)

        buttons = ctk.CTkFrame(right, fg_color="transparent")
        buttons.pack(fill="x", padx=16, pady=(8, 0))
        self.undo_btn = ctk.CTkButton(
            buttons, text="↩ Вернуть обрезку", command=self.undo_trim, state="disabled",
            fg_color=FIELD, hover_color=FIELD_HOVER, text_color=TEXT, height=32,
            font=ctk.CTkFont(FONT, 13))
        self.undo_btn.pack(side="left")
        ctk.CTkButton(
            buttons, text="✏ Переименовать", command=self.rename_clip, height=32,
            fg_color=FIELD, hover_color=FIELD_HOVER, text_color=TEXT,
            font=ctk.CTkFont(FONT, 13)).pack(side="left", padx=(8, 0))

        # нижняя полоса: превьюшки обрезанных клипов (их можно перетащить в Телеграм/Дискорд)
        self.strip_holder = tk.Frame(right, bg=FIELD)
        self.strip_canvas = tk.Canvas(self.strip_holder, bg=FIELD, height=THUMB_H + 54,
                                      highlightthickness=0, bd=0)
        self.strip_scroll = ctk.CTkScrollbar(
            self.strip_holder, orientation="horizontal", command=self.strip_canvas.xview,
            height=12, fg_color=FIELD, button_color="#ffffff", button_hover_color="#d4d4d8")
        self.strip_canvas.configure(xscrollcommand=self.strip_scroll.set)
        self.strip_canvas.pack(fill="x")
        self.strip_scroll.pack(fill="x", padx=6, pady=(0, 6))
        self.strip = tk.Frame(self.strip_canvas, bg=FIELD)
        self.strip_canvas.create_window(0, 0, window=self.strip, anchor="nw")
        self.strip.bind("<Configure>", lambda e: self.strip_canvas.configure(
            scrollregion=self.strip_canvas.bbox("all")))
        self.strip_canvas.bind("<MouseWheel>", self._strip_wheel)
        self.strip.bind("<MouseWheel>", self._strip_wheel)
        self.strip_holder.pack(fill="x", padx=16, pady=(10, 6))

        self.status = ctk.CTkLabel(right, text="", text_color=MUTED, wraplength=PREVIEW_W,
                                   justify="left", font=ctk.CTkFont(FONT, 12))
        self.status.pack(anchor="w", padx=16, pady=(0, 8))

        self.bind("<space>", self._on_space)
        self.bind("<Escape>", self._on_escape)
        for key, delta in (("plus", 1.25), ("equal", 1.25), ("KP_Add", 1.25),
                           ("minus", 1 / 1.25), ("KP_Subtract", 1 / 1.25)):
            self.bind(f"<Key-{key}>", lambda e, d=delta: None if self._typing() else self.zoom_by(d))
        self.bind("<Key-0>", lambda e: None if self._typing() else self.zoom_reset())
        for key in ("F11", "f", "F", "Cyrillic_a", "Cyrillic_A"):
            try:
                self.bind(f"<Key-{key}>", self._on_fs_key)
            except Exception:
                pass
        self.load_folders()
        self.load_strip()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ---------- папки / клипы ----------
    def root_dir(self):
        return Path(self.cfg.get("save_dir", "")).expanduser()

    def load_folders(self):
        for b in self.folder_buttons:
            b.destroy()
        self.folder_buttons = []
        self.folder_paths = []
        self.selected_folder_btn = None
        root = self.root_dir()
        if not root.exists():
            ctk.CTkLabel(self.folders_frame, text="папка не найдена", text_color=MUTED,
                         font=ctk.CTkFont(FONT, 12)).pack(pady=10)
            return
        folders = sorted((p for p in root.iterdir() if p.is_dir()),
                         key=lambda p: p.stat().st_mtime, reverse=True)
        for folder in folders:
            btn = ctk.CTkButton(
                self.folders_frame, text=folder.name, anchor="w",
                fg_color="transparent", hover_color=FIELD_HOVER, text_color=TEXT,
                font=ctk.CTkFont(FONT, 13))
            btn.configure(command=lambda f=folder, b=btn: self.select_folder(f, b))
            btn.bind("<Double-Button-1>", lambda e, f=folder: self.reveal_folder(f))
            btn.pack(fill="x", pady=2)
            self.folder_buttons.append(btn)
            self.folder_paths.append(folder)
        if folders:
            self.select_folder(folders[0], self.folder_buttons[0])

    def select_folder(self, folder, btn=None):
        paint(self.selected_folder_btn, "transparent")
        self.selected_folder_btn = None
        if btn is not None and alive(btn):
            paint(btn, FIELD_HOVER)
            self.selected_folder_btn = btn
        self.current_folder = folder
        self.fill_clips(folder)

    def fill_clips(self, folder, select=None):
        """Перерисовывает список клипов папки. select - какой клип выбрать (иначе самый новый)."""
        # старые кнопки сейчас будут уничтожены - забываем ссылку на выбранную,
        # иначе потом код попробует перекрасить уже несуществующую кнопку
        self.selected_clip_btn = None
        for b in self.clip_buttons:
            b.destroy()
        self.clip_buttons = []
        try:
            clips = sorted(folder.glob(f"*{VIDEO_EXT}"), key=lambda p: p.stat().st_mtime,
                           reverse=True)
        except OSError:
            clips = []
        chosen = None
        for clip in clips:
            b = ctk.CTkButton(
                self.clips_frame, text=clip.stem, anchor="w",
                fg_color="transparent", hover_color=FIELD_HOVER, text_color=TEXT,
                font=ctk.CTkFont(FONT, 12))
            b.configure(command=lambda c=clip, bb=b: self.select_clip(c, bb))
            b.bind("<Double-Button-1>", lambda e, c=clip: self.reveal_file(c))
            b.pack(fill="x", pady=2)
            self.clip_buttons.append(b)
            if select is not None and clip == select:
                chosen = (clip, b)
        if clips:
            self.select_clip(*(chosen or (clips[0], self.clip_buttons[0])))
        else:
            self.reset_player()
            self.name_label.configure(text="В этой папке пока нет клипов")

    def select_clip(self, path, btn=None):
        self.pause()
        self.slider.disable()
        self.resume_after = False
        paint(self.selected_clip_btn, "transparent")
        self.selected_clip_btn = None
        if btn is not None and alive(btn):
            paint(btn, FIELD_HOVER)
            self.selected_clip_btn = btn
        self.close_capture()
        self.current_path = path
        self.audio = None
        self.name_label.configure(text=path.name)
        self.name_var.set(path.stem)
        self.status.configure(text="", text_color=MUTED)
        self.highlight_tiles()
        self._queue_media(self._load_duration, path)

    def reset_player(self):
        self.pause()
        self.current_path = None
        self.highlight_tiles()
        self.audio = None
        self.close_capture()
        self.slider.disable()
        self.preview.configure(image="", text="нет превью")
        self.preview.image = None
        self.name_var.set("")
        self.start_label.configure(text="Начало: 0.0 сек")
        self.end_label.configure(text="Конец: 0.0 сек")
        self.len_label.configure(text="")
        self.time_label.configure(text="0.0 / 0.0 сек")

    # ---------- загрузка клипа ----------
    def _call_later(self, fn):
        try:
            self.after(0, fn)
        except Exception:
            pass  # окно уже закрыто

    def _queue_media(self, load, path):
        if self.media_job is not None:
            self.media_job.cancel()
        self.media_job = self.media_loader.submit(load, path)

    def _load_duration(self, path):
        dur = probe_duration(path, self.ffmpeg)
        self._call_later(lambda: self._on_duration(path, dur))

    def _on_duration(self, path, dur):
        if self.closed or path != self.current_path:
            return  # пока считали, выбрали другой клип
        if dur <= 0:
            self.status.configure(text="Не удалось прочитать видео", text_color=ERROR)
            return
        self.current_duration = dur
        start = end = None
        if self.restore and self.restore[0] == path:
            start, end = self.restore[1], self.restore[2]
        self.restore = None
        self.slider.setup(self.current_duration, start, end)
        self.pos = self.slider.start
        self.update_labels()
        self.request_frame(self.pos)
        if winsound is not None and np is not None:
            self._queue_media(self._load_audio, path)

    def _load_audio(self, path):
        data = None
        try:
            r = subprocess.run(
                [self.ffmpeg, "-v", "error", "-i", str(path), "-vn", "-ac", "2",
                 "-ar", str(SAMPLE_RATE), "-f", "s16le", "-"],
                capture_output=True, creationflags=NO_WINDOW, timeout=30)
            raw = r.stdout
            raw = raw[: len(raw) // 4 * 4]
            if r.returncode == 0 and raw:
                data = np.frombuffer(raw, dtype=np.int16)
        except Exception:
            data = None
        self._call_later(lambda: self._on_audio(path, data))

    def _on_audio(self, path, data):
        if self.closed or path != self.current_path:
            return
        self.audio = data
        if self.playing:  # нажали Play раньше, чем звук подготовился
            self.start_audio(self.current_time())

    # ---------- кадры ----------
    def request_frame(self, t):
        """Показать кадр на позиции t. Декодирует отдельный поток, интерфейс не тормозит."""
        if self.worker is not None and self.current_path is not None:
            self.worker.request(self.current_path, t)

    def _deliver_frame(self, path, arr):
        self._call_later(lambda: self._show_image(path, arr))

    def _show_image(self, path, arr):
        if self.closed or path != self.current_path or self.playing:
            return
        try:
            photo = ImageTk.PhotoImage(Image.fromarray(arr))
            self.img_size = (arr.shape[1], arr.shape[0])
            self.preview.configure(image=photo, text="")
            self.preview.image = photo  # держим ссылку, иначе картинку удалит сборщик мусора
        except Exception:
            pass

    def open_capture(self, path):
        self.close_capture()
        if cv2 is not None:
            try:
                self.cap = cv2.VideoCapture(str(path))
                fps = self.cap.get(cv2.CAP_PROP_FPS)
                self.fps = fps if fps and 1 < fps < 241 else 30.0
                self.next_idx = 0
            except Exception:
                self.cap = None

    def close_capture(self):
        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None

    def seek_video(self, t):
        if self.cap is None or not self.cap.isOpened():
            return
        idx = max(int(t * self.fps), 0)
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        self.next_idx = idx

    def display(self, frame):
        arr = small_rgb(frame, *self.preview_size, view=self.view_state)
        self.img_size = (arr.shape[1], arr.shape[0])
        photo = ImageTk.PhotoImage(Image.fromarray(arr))
        self.preview.configure(image=photo, text="")
        self.preview.image = photo

    # ---------- ручки и перемотка ----------
    def update_labels(self):
        s, e = self.slider.start, self.slider.end
        self.start_label.configure(text=f"Начало: {fmt(s)}")
        self.end_label.configure(text=f"Конец: {fmt(e)}")
        self.len_label.configure(text=f"останется {fmt(e - s)}")
        self.time_label.configure(text=f"{self.pos:.1f} / {self.current_duration:.1f} сек")

    def on_edge(self, which, t):
        """Двигают левую или правую ручку."""
        self.resume_after = False
        self.pause()
        self.pos = t
        self.update_labels()
        self.request_frame(t)

    def on_seek(self, t):
        """Тянут зелёную палочку по полосе между ручками."""
        if self.playing:
            self.resume_after = True  # пока тянем - пауза, отпустили - продолжаем
            self.pause()
        self.pos = t
        self.update_labels()
        self.request_frame(t)

    def on_release(self):
        if self.resume_after:
            self.resume_after = False
            self.play()

    # ---------- воспроизведение ----------
    def current_time(self):
        return self.pos0 + (time.perf_counter() - self.wall0)

    def begin_clock(self, t):
        self.pos0 = t
        self.wall0 = time.perf_counter()

    def _typing(self):
        """Печатает ли пользователь сейчас в поле ввода (тогда горячие клавиши не трогаем)."""
        try:
            return isinstance(self.focus_get(), (tk.Entry, tk.Text))
        except Exception:
            return False

    def _on_space(self, event):
        if self._typing():
            return
        self.toggle_play()

    def _on_escape(self, event):
        if self.fullscreen:
            self.set_fullscreen(False)

    def _on_fs_key(self, event):
        if self._typing():
            return
        self.toggle_fullscreen()

    # ---------- полноэкранный режим ----------
    def toggle_fullscreen(self):
        self.set_fullscreen(not self.fullscreen)

    def close_fullscreen(self):
        self.set_fullscreen(False)

    def set_fullscreen(self, on):
        """Полноэкран - режим этого же окна: прячем списки, превью занимает всё место,
        ручки обрезки, Play и громкость остаются на месте. Сверху крестик для выхода."""
        if on == self.fullscreen or self.closed:
            return
        self.fullscreen = on
        if on:
            self.normal_geometry = self.geometry()
            for w, _kw in self.top_widgets:
                w.pack_forget()
            self.fs_bar.pack(fill="x", before=self.body)
            self.folders_card.grid_remove()
            self.clips_card.grid_remove()
            self.strip_holder.pack_forget()
            self.body.pack_configure(padx=10, pady=(0, 10))
            self.pv.pack_configure(fill="both", expand=True)
            self.pv.configure(bg="#000000")
            self.preview.configure(bg="#000000")
            self.fs_btn.configure(text="🗗")
            self.view_state = (1.0, 0.5, 0.5)
            self._push_view()
            self.resizable(True, True)
            self.attributes("-fullscreen", True)
        else:
            # на время перестройки окно делаем невидимым, иначе Windows показывает белое окно,
            # которое по кусочкам перерисовывается
            try:
                self.attributes("-alpha", 0.0)
            except Exception:
                pass
            self.attributes("-fullscreen", False)
            self.fs_bar.pack_forget()
            for w, kw in self.top_widgets:
                w.pack(before=self.body, **kw)
            self.folders_card.grid()
            self.clips_card.grid()
            self.body.pack_configure(padx=14, pady=(10, 14))
            self.pv.pack_configure(fill="none", expand=False)
            self.pv.configure(bg=FIELD, width=PREVIEW_W, height=PREVIEW_H)
            self.preview.configure(bg=FIELD)
            self.strip_holder.pack(fill="x", padx=16, pady=(10, 6), before=self.status)
            self.fs_btn.configure(text="⛶")
            self.view_state = (1.0, 0.5, 0.5)
            self._push_view()
            self.status.configure(text="", text_color=MUTED)
            self._set_preview_size((PREVIEW_W, PREVIEW_H))
            self.update_idletasks()
            self.after(80, self._back_to_window)

    def _back_to_window(self):
        """Возвращает обычное окно: прежний размер и положение, без растягивания."""
        if self.closed:
            return
        if self.fullscreen:  # успели снова войти в полноэкран - окно показываем как есть
            self._show_window()
            return
        try:
            if self.normal_geometry:
                self.geometry(self.normal_geometry)
            self.resizable(False, False)
            self.update_idletasks()
        except Exception:
            pass
        self.after(150, self._show_window)

    def _show_window(self):
        if self.closed:
            return
        try:
            self.attributes("-alpha", 1.0)
        except Exception:
            pass
        if not self.fullscreen:
            self.after(50, self._refresh_frame)

    # ---------- приближение (только в полноэкране) ----------
    ZOOM_MAX = 6.0

    def _push_view(self):
        zoom, cx, cy = self.view_state
        zoom = min(max(zoom, 1.0), self.ZOOM_MAX)
        half = 0.5 / zoom
        cx, cy = min(max(cx, half), 1 - half), min(max(cy, half), 1 - half)
        self.view_state = (zoom, cx, cy)
        if self.worker is not None:
            self.worker.view = self.view_state
        self.zoom_label.configure(text=f"{int(round(zoom * 100))}%")
        if not self.playing:  # на паузе кадр надо перерисовать; при просмотре он обновится сам
            self.request_frame(self.pos)

    def zoom_by(self, factor, ax=0.5, ay=0.5):
        """Приблизить/отдалить. (ax, ay) - точка внутри картинки (0..1), которая остаётся на месте."""
        if not self.fullscreen:
            return
        zoom, cx, cy = self.view_state
        new = min(max(zoom * factor, 1.0), self.ZOOM_MAX)
        if new <= 1.001:
            self.view_state = (1.0, 0.5, 0.5)
        else:
            sx = cx + (ax - 0.5) / zoom   # какая точка кадра под курсором сейчас
            sy = cy + (ay - 0.5) / zoom
            self.view_state = (new, sx - (ax - 0.5) / new, sy - (ay - 0.5) / new)
        self._push_view()

    def zoom_reset(self):
        self.view_state = (1.0, 0.5, 0.5)
        self._push_view()

    def _on_zoom_wheel(self, event):
        if not self.fullscreen:
            return
        iw, ih = self.img_size
        lw, lh = max(self.preview.winfo_width(), 1), max(self.preview.winfo_height(), 1)
        ax = min(max((event.x - (lw - iw) / 2) / max(iw, 1), 0.0), 1.0)
        ay = min(max((event.y - (lh - ih) / 2) / max(ih, 1), 0.0), 1.0)
        self.zoom_by(1.25 if event.delta > 0 else 1 / 1.25, ax, ay)

    def _pan_press(self, event):
        self.pan_start = (event.x, event.y, self.view_state)

    def _pan_move(self, event):
        if not self.fullscreen or self.pan_start is None or self.view_state[0] <= 1.001:
            return
        x0, y0, (zoom, cx, cy) = self.pan_start
        iw, ih = self.img_size
        self.view_state = (zoom, cx - (event.x - x0) / (max(iw, 1) * zoom),
                           cy - (event.y - y0) / (max(ih, 1) * zoom))
        self._push_view()

    def _set_preview_size(self, size):
        self.preview_size = size
        if self.worker is not None:
            self.worker.size = size

    def _on_pv_configure(self, event):
        if not self.fullscreen or self.closed:
            return
        size = (max(min(event.width, FULL_MAX_W), 2), max(min(event.height, FULL_MAX_H), 2))
        if size == self.preview_size:
            return
        self._set_preview_size(size)
        if self.resize_job is not None:
            try:
                self.after_cancel(self.resize_job)
            except Exception:
                pass
        self.resize_job = self.after(120, self._refresh_frame)

    def _refresh_frame(self):
        self.resize_job = None
        if self.closed or self.playing or self.current_path is None or not self.slider.enabled:
            return
        self.request_frame(self.pos)

    def _on_preview_click(self, event):
        # клик по картинке - Play/Pause (но не когда отпустили мышь за пределами картинки)
        if 0 <= event.x <= self.preview.winfo_width() and 0 <= event.y <= self.preview.winfo_height():
            self.toggle_play()

    def toggle_play(self):
        if self.playing:
            self.pause()
        else:
            self.play()

    def play(self):
        if not self.current_path or not self.slider.enabled:
            return
        s, e = self.slider.start, self.slider.end
        if self.pos < s or self.pos >= e - 0.05:
            self.pos = s
        if self.cap is None:
            self.open_capture(self.current_path)
        self.playing = True
        self.play_btn.configure(text="⏸")
        self.seek_video(self.pos)
        self.start_audio(self.pos)
        self.begin_clock(self.pos)
        self.tick()

    def pause(self):
        was = self.playing
        self.playing = False
        if self.tick_job is not None:
            try:
                self.after_cancel(self.tick_job)
            except Exception:
                pass
            self.tick_job = None
        if was:
            self.pos = min(max(self.current_time(), 0.0), self.current_duration)
            self.stop_audio()
        if not self.closed:
            self.play_btn.configure(text="▶")

    def tick(self):
        self.tick_job = None
        if not self.playing or self.closed:
            return
        t = self.current_time()
        if t >= self.slider.end:
            self.pause()
            self.pos = self.slider.start
            self.slider.set_head(self.pos)
            self.update_labels()
            self.request_frame(self.pos)
            return
        self.advance_video(t)
        self.pos = t
        self.slider.set_head(t)
        self.time_label.configure(text=f"{t:.1f} / {self.current_duration:.1f} сек")
        self.tick_job = self.after(8, self.tick)

    def advance_video(self, t):
        if cv2 is None or Image is None or self.cap is None or not self.cap.isOpened():
            return
        try:
            target = int(t * self.fps)
            if target < self.next_idx:
                return  # новый кадр ещё не нужен
            if target - self.next_idx > self.fps * 0.7:
                self.seek_video(t)  # сильно отстали - проще перепрыгнуть
            else:
                while self.next_idx < target:
                    self.cap.grab()
                    self.next_idx += 1
            ok, frame = self.cap.read()
            self.next_idx += 1
            if ok:
                self.display(frame)
        except Exception:
            pass

    # ---------- звук (только для тебя, в файл не попадает) ----------
    def gain(self):
        return 0.0 if self.muted else self.volume

    def start_audio(self, t):
        self.stop_audio()
        if winsound is None or np is None or self.audio is None:
            return
        gain = self.gain()
        if gain <= 0:
            return
        begin = int(t * SAMPLE_RATE) * 2
        last = int(self.slider.end * SAMPLE_RATE) * 2 + SAMPLE_RATE  # с запасом в секунду
        seg = self.audio[begin:last]
        if seg.size == 0:
            return
        try:
            if gain < 0.999:
                seg = (seg.astype(np.float32) * gain).astype(np.int16)
            self.wav_n += 1
            path = Path(tempfile.gettempdir()) / f"cliptool_preview_{os.getpid()}_{self.wav_n}.wav"
            with wave.open(str(path), "wb") as w:
                w.setnchannels(2)
                w.setsampwidth(2)
                w.setframerate(SAMPLE_RATE)
                w.writeframes(seg.tobytes())
            self.wav_files.append(path)
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
        except Exception:
            pass  # звук не получился - видео всё равно играет

    def stop_audio(self):
        if winsound is not None:
            try:
                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass
        for p in self.wav_files:
            try:
                p.unlink()
            except OSError:
                pass
        self.wav_files = []

    def on_volume(self, value):
        self.volume = float(value) / 100
        if self.muted and self.volume > 0:
            self.muted = False
        self.refresh_volume_ui()
        # звук считается заранее с нужной громкостью, поэтому при изменении
        # во время просмотра перезапускаем его с текущего места (с небольшой паузой,
        # чтобы не перезапускать на каждый пиксель движения ползунка)
        if self.playing:
            if self.vol_job is not None:
                self.after_cancel(self.vol_job)
            self.vol_job = self.after(150, self._restart_audio)

    def _restart_audio(self):
        self.vol_job = None
        if self.playing and not self.closed:
            self.start_audio(self.current_time())

    def toggle_mute(self):
        self.muted = not self.muted
        self.refresh_volume_ui()
        if self.playing:
            self.start_audio(self.current_time())

    def refresh_volume_ui(self):
        silent = self.muted or self.volume <= 0
        self.mute_btn.configure(text="🔇" if silent else "🔊")
        self.vol_label.configure(text="выкл" if self.muted else f"{int(round(self.volume * 100))}%")

    # ---------- перетаскивание ----------
    def _make_drag_source(self, widget, get_path):
        """Делает виджет источником перетаскивания файла. Только обычные tk-виджеты."""
        if TkinterDnD is None or DND_FILES is None or not _dnd_ready:
            return
        try:
            widget.drag_source_register(1, DND_FILES)

            def drag_init(event):
                p = get_path()
                if p is None:
                    return None
                # путь отдаём как элемент кортежа: так имена с пробелами не разваливаются
                return (COPY, DND_FILES, (str(p),))

            widget.dnd_bind("<<DragInitCmd>>", drag_init)
        except Exception:
            pass

    # ---------- превьюшки обрезанных клипов ----------
    def _make_thumb(self, path):
        if cv2 is None or Image is None:
            return None
        cap = None
        try:
            cap = cv2.VideoCapture(str(path))
            ok, frame = cap.read()
            if not ok:
                return None
            arr = small_rgb(frame, THUMB_W, THUMB_H)
            canvas = Image.new("RGB", (THUMB_W, THUMB_H), FIELD)
            img = Image.fromarray(arr)
            canvas.paste(img, ((THUMB_W - img.width) // 2, (THUMB_H - img.height) // 2))
            return ImageTk.PhotoImage(canvas)
        except Exception:
            return None
        finally:
            if cap is not None:
                cap.release()

    def _strip_wheel(self, event):
        self.strip_canvas.xview_scroll(-1 if event.delta > 0 else 1, "units")

    def add_tile(self, path, save=True):
        """Добавляет превьюшку в начало полосы (новые слева). Под кадром - название клипа."""
        photo = self._make_thumb(path)
        frame = tk.Frame(self.strip, bg=FIELD, highlightthickness=2,
                         highlightbackground=FIELD, highlightcolor=FIELD)
        label = tk.Label(frame, bg=FIELD, bd=0, cursor="hand2")
        if photo is not None:
            label.configure(image=photo)
        else:
            label.configure(text="нет кадра", fg=MUTED, width=THUMB_W // 7, height=4,
                            font=(FONT, 9))
        label.pack(pady=(10, 2))
        name = tk.Label(frame, text=short_name(path.stem), fg=TEXT, bg=FIELD, bd=0,
                        font=(FONT, 9), cursor="hand2")
        name.pack(pady=(0, 6))
        tile = {"path": path, "frame": frame, "label": label, "name": name, "photo": photo}
        if self.tiles:
            frame.pack(side="left", padx=(10, 0), before=self.tiles[0]["frame"])
        else:
            frame.pack(side="left", padx=(10, 0))
        for w in (frame, label, name):
            w.bind("<MouseWheel>", self._strip_wheel)
            w.bind("<Button-3>", lambda e, t=tile: self._tile_menu(e, t))
        for w in (frame, label, name):
            w.bind("<Button-1>", lambda e, t=tile: self.select_tile(t), add="+")
        for w in (label, name):
            self._make_drag_source(w, lambda t=tile: t["path"])
            w.bind("<Double-Button-1>", lambda e, t=tile: self.reveal_file(t["path"]))
        self.tiles.insert(0, tile)
        while len(self.tiles) > MAX_TILES:  # самые старые уходят из полосы (файлы остаются)
            old = self.tiles.pop()
            old["frame"].destroy()
            for t in self.trims:
                if t["tile"] is old:
                    t["tile"] = None
        self.strip_canvas.xview_moveto(0)
        self.highlight_tiles()
        if save:
            self.save_strip()
        return tile

    def highlight_tiles(self):
        """Подсвечивает превьюшку того клипа, который сейчас выбран."""
        for t in self.tiles:
            if not alive(t["frame"]):
                continue
            sel = self.current_path is not None and t["path"] == self.current_path
            bg = TILE_SEL if sel else FIELD
            try:
                t["frame"].configure(bg=bg, highlightbackground=ACCENT if sel else FIELD,
                                     highlightcolor=ACCENT if sel else FIELD)
                t["label"].configure(bg=bg)
                t["name"].configure(bg=bg)
            except Exception:
                pass

    def select_tile(self, tile):
        """Клик по превьюшке: клип выбирается (подсвечивается) - можно переименовать или резать."""
        path = tile["path"]
        if not Path(path).exists():
            self.flash_status("Этого файла уже нет на месте", ERROR)
            return
        if self.current_path == path:
            self.highlight_tiles()
            return
        parent = path.parent
        if self.current_folder != parent:  # перейти в папку этого клипа
            paint(self.selected_folder_btn, "transparent")
            self.selected_folder_btn = None
            for f, b in zip(self.folder_paths, self.folder_buttons):
                if f == parent and alive(b):
                    paint(b, FIELD_HOVER)
                    self.selected_folder_btn = b
            self.current_folder = parent
        self.fill_clips(parent, select=path)

    def remove_tile(self, tile):
        if tile is None:
            return
        if tile in self.tiles:
            self.tiles.remove(tile)
        if alive(tile["frame"]):
            tile["frame"].destroy()
        self.save_strip()

    def _tile_menu(self, event, tile):
        m = tk.Menu(self, tearoff=0, bg=FIELD, fg=TEXT, activebackground=ACCENT,
                    activeforeground="#ffffff", bd=0, font=(FONT, 10))
        m.add_command(label="Показать в проводнике", command=lambda: self.reveal_file(tile["path"]))
        m.add_command(label="Убрать из полосы (файл останется)",
                      command=lambda: self.remove_tile(tile))
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()

    def save_strip(self):
        """Запоминает превьюшки в памяти программы (не на диске)."""
        _SESSION_STRIP[:] = [t["path"] for t in self.tiles]

    def load_strip(self):
        """Восстанавливает превьюшки после повторного открытия окна (в рамках одного запуска)."""
        global _legacy_cleaned
        if not _legacy_cleaned:
            _legacy_cleaned = True
            try:
                strip_file().unlink()
            except Exception:
                pass
        paths = [p for p in _SESSION_STRIP if Path(p).exists()]
        for p in reversed(paths[:MAX_TILES]):  # с конца, чтобы порядок сохранился
            self.add_tile(Path(p), save=False)
        if len(paths) != len(_SESSION_STRIP):
            self.save_strip()

    # ---------- действия ----------
    def open_folder(self):
        """Кнопка «Проводник»: просто открывает папку, в которой лежат клипы."""
        folder = self.current_folder or (self.current_path.parent if self.current_path else None)
        if folder is None:
            folder = self.root_dir()
        try:
            os.startfile(str(folder))
        except Exception as e:
            messagebox.showerror("ClipTool", f"Не удалось открыть проводник: {e}")

    def reveal_folder(self, folder):
        """Двойной клик по названию папки: открывает эту папку в проводнике."""
        try:
            if not Path(folder).exists():
                messagebox.showerror("ClipTool", "Этой папки уже нет на месте")
                return
            os.startfile(str(folder))
        except Exception as e:
            messagebox.showerror("ClipTool", f"Не удалось открыть проводник: {e}")

    def reveal_file(self, path):
        """Двойной клик по превьюшке: открывает проводник сразу на этом файле (он выделен)."""
        try:
            if not Path(path).exists():
                messagebox.showerror("ClipTool", "Этого файла уже нет на месте")
                return
            subprocess.Popen(f'explorer /select,"{path}"')
        except Exception as e:
            messagebox.showerror("ClipTool", f"Не удалось открыть проводник: {e}")

    def release_files(self):
        """Закрывает все открытые нами файлы (иначе Windows не даст переименовать/удалить)."""
        self.pause()
        self.close_capture()
        if self.worker is not None:
            self.worker.release()

    def update_undo_btn(self):
        self.undo_btn.configure(state="normal" if self.trims else "disabled")

    def trim_clip(self):
        if not self.current_path or not self.slider.enabled:
            return
        start, end = self.slider.start, self.slider.end
        if end - start < MIN_CUT:
            messagebox.showerror("ClipTool", f"Слишком короткий отрезок - минимум {MIN_CUT} секунды")
            return
        if start < 0.05 and end > self.current_duration - 0.05:
            messagebox.showinfo("ClipTool", "Ручки стоят на концах клипа - обрезать нечего. "
                                            "Сдвинь левую или правую ручку.")
            return
        src = self.current_path
        stem = clean_name(self.name_var.get())
        if not stem or stem == src.stem:  # имя не меняли - "<имя>_обрезан"
            stem = default_cut_name(src)
        out = src.with_name(f"{stem}{VIDEO_EXT}")
        i = 2
        while out.exists():
            out = src.with_name(f"{stem} {i}{VIDEO_EXT}")
            i += 1
        self.pause()
        self.trim_btn.configure(state="disabled", text="Режу...")
        self.status.configure(text="Обрезаю...", text_color=MUTED)
        threading.Thread(target=self._trim_worker, args=(src, out, start, end),
                         daemon=True).start()

    def _trim_worker(self, src, out, start, end):
        # обрезаем с перекодированием (а не -c copy), чтобы концы попадали ровно
        # туда, куда поставлены ручки, а не на ближайший опорный кадр
        cmd = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
               "-ss", f"{start:.3f}", "-i", str(src), "-t", f"{end - start:.3f}",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
               "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart"]
        err = ""
        ok = False
        try:
            with tempfile.TemporaryDirectory(prefix=".cliptool-", dir=out.parent) as folder:
                pending = Path(folder) / "trim.mp4"
                r = subprocess.run([*cmd, str(pending)], capture_output=True, text=True,
                                   errors="replace", creationflags=NO_WINDOW, timeout=300)
                err = r.stderr.strip()
                if r.returncode == 0 and pending.stat().st_size:
                    pending.rename(out)
                    ok = True
        except Exception as e:
            err = str(e)
        self._call_later(lambda: self._on_trim_done(ok, src, out, start, end, err))

    def _on_trim_done(self, ok, src, out, start, end, err):
        if self.closed:
            return
        self.trim_btn.configure(state="normal", text="✂ Обрезать")
        if not ok:
            self.status.configure(text="Не получилось обрезать", text_color=ERROR)
            messagebox.showerror("ClipTool", f"Ошибка ffmpeg:\n{err[-500:]}")
            return
        self.status.configure(text=f"Обрезано: {out.name}" if self.fullscreen else "",
                              text_color=TEXT)
        tile = self.add_tile(out)
        self.trims.append({"src": src, "start": start, "end": end, "tile": tile, "out": out})
        self.update_undo_btn()
        # показать новый файл в списке; редактор остаётся на исходном клипе с теми же ручками
        if self.current_folder == out.parent:
            if self.current_path == src:
                self.restore = (src, start, end)
            self.fill_clips(out.parent, select=self.current_path)

    def undo_trim(self):
        """Откатывает последнюю обрезку: удаляет полученный файл (оригинал не менялся)."""
        if not self.trims:
            return
        t = self.trims[-1]
        out = t["tile"]["path"] if t["tile"] is not None else t["out"]
        self.release_files()
        deleted = False
        for _ in range(6):
            try:
                out.unlink()
                deleted = True
                break
            except FileNotFoundError:
                deleted = True
                break
            except OSError:
                time.sleep(0.2)
        if not deleted:
            messagebox.showerror("ClipTool", "Не удалось удалить обрезанный файл - он занят "
                                             "другой программой (Телеграм, плеер?). Закрой её и "
                                             "попробуй ещё раз.")
            return
        self.trims.pop()
        self.remove_tile(t["tile"])
        self.update_undo_btn()
        src = t["src"]
        if self.current_folder == out.parent:
            if src.exists():
                self.restore = (src, t["start"], t["end"])
            self.fill_clips(out.parent, select=src if src.exists() else None)

    def flash_status(self, text, color, ms=2500):
        """Короткое сообщение под кнопками; само пропадает."""
        self.status.configure(text=text, text_color=color)

        def clear():
            if not self.closed and self.status.cget("text") == text:
                self.status.configure(text="")
        self.after(ms, clear)

    def rename_clip(self):
        """Кнопка «Переименовать»: берёт имя из поля и переименовывает выбранный клип.
        Без окон; результат - галочка под кнопками. В нижнюю полосу клип не попадает."""
        if not self.current_path:
            return
        old = self.current_path
        stem = clean_name(self.name_var.get())
        if not stem:
            self.flash_status("Имя не может быть пустым", ERROR)
            return
        new = old.with_name(stem + old.suffix)
        if new == old:
            self.flash_status("Имя не изменилось", MUTED)
            return
        if new.exists():
            self.flash_status("Файл с таким именем уже есть", ERROR)
            return
        keep = (self.slider.start, self.slider.end) if self.slider.enabled else None
        self.release_files()
        try:
            old.rename(new)
        except OSError:
            self.flash_status("Не удалось переименовать: файл занят другой программой", ERROR, 5000)
            return
        for tile in self.tiles:  # если клип уже есть внизу - обновляем путь и подпись
            if tile["path"] == old:
                tile["path"] = new
                if alive(tile["name"]):
                    tile["name"].configure(text=short_name(new.stem))
        self.save_strip()
        for t in self.trims:
            if t["src"] == old:
                t["src"] = new
            if t["out"] == old:
                t["out"] = new
        if self.current_folder == old.parent:
            if keep and self.current_path == old:
                self.restore = (new, keep[0], keep[1])
            self.fill_clips(old.parent, select=new)
        self.flash_status("✓ Переименовано", "#c4b5fd")

    def on_close(self):
        if self.closed:
            return
        self.closed = True
        self.media_loader.shutdown(wait=False, cancel_futures=True)
        self.pause()
        self.stop_audio()
        for job in (self.vol_job,):
            if job is not None:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
        self.close_capture()
        if self.worker is not None:
            self.worker.stop()
        try:
            self.destroy()
        finally:
            if self.on_back:
                try:
                    self.on_back()  # вернуть главное окно
                except Exception:
                    pass


def open_library(master, cfg, ffmpeg, on_close=None):
    win = ClipLibrary(master, cfg, ffmpeg, on_close=on_close)
    win.lift()
    win.focus_force()
    return win
