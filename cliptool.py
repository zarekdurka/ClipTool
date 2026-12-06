r"""
ClipTool, часть 3: ядро + звук.
- ffmpeg (ddagrab + h264_nvenc/h264_amf/h264_qsv/libx264 - смотря что есть на ПК)
  постоянно пишет короткие сегменты по 1 секунде во временную папку
- audio_buffer.py параллельно держит в памяти микрофон и системный звук
- по хоткею сегменты склеиваются в mp4, затем к нему приклеивается звук (видео не перекодируется)
- клип кладётся в <папка сохранения>\<название игры>\ДД.ММ.ГГГГ ЧЧ-ММ-СС.mp4
Настройки пока в config.json (окно настроек будет в следующей части).
"""
import csv
import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import winsound
from datetime import datetime
from pathlib import Path

from audio_buffer import AudioBuffer, probe_duration

FROZEN = getattr(sys, "frozen", False)  # True, когда запущен собранный ClipTool.exe
if FROZEN:
    BASE = Path(sys.executable).resolve().parent  # папка с ClipTool.exe
    # настройки и логи лежат в профиле, туда можно писать всегда
    DATA = Path(os.environ.get("APPDATA") or Path.home()) / "ClipTool"
else:
    BASE = Path(__file__).resolve().parent
    DATA = BASE
DATA.mkdir(parents=True, exist_ok=True)
CONFIG_PATH = DATA / "config.json"
LOG_PATH = DATA / "ffmpeg.log"
# Буфер лежит во временной папке, НЕ в OneDrive, чтобы облако не синхронизировало сегменты
SEG_SECONDS = 1
SEGMENT_STALL_SECONDS = 8

# Кодировщики видео по порядку предпочтения: сначала аппаратные (быстрее, не грузят
# процессор), в конце программный libx264, который работает вообще на любом ПК.
# Recorder сам пробует их по очереди при старте (см. Recorder.keeper) и запоминает
# рабочий вариант в config.json, чтобы не перебирать заново при следующем запуске.
ENCODER_CANDIDATES = [
    ("h264_nvenc", ["-preset", "p4", "-rc", "cbr", "-forced-idr", "1"]),   # NVIDIA
    ("h264_amf", ["-quality", "speed", "-usage", "lowlatency", "-rc", "cbr"]),  # AMD
    ("h264_qsv", ["-preset", "veryfast", "-rc", "cbr", "-look_ahead", "0"]),  # Intel
    ("libx264", ["-preset", "veryfast", "-tune", "zerolatency"]),  # CPU, запасной вариант
]

DEFAULTS = {
    "clip_seconds": 30,
    "height": 1080,
    "fps": 60,
    "bitrate_kbps": 15000,
    "hotkey": "alt+`",
    "save_dir": str(Path.home() / "Videos" / "ClipTool"),
    "unknown_game_folder": "Рабочий стол",
    "monitor_index": 0,  # совместимость со старым config.json
    "monitor_mode": "0",
    "replay_enabled": True,
    "draw_mouse": False,
    "beep_on_save": True,
    # True: следующий клип начинается с конца предыдущего (без повторов)
    "continue_from_last_clip": True,
    # имя процесса (без .exe, мелкими буквами) -> название папки
    "games": {"cs2": "Counter-Strike 2"},
    # громкость в процентах: 100 как есть, 50 тише, 150 громче
    "mic_device": "",
    "system_device": "",
    "mic_volume": 100,
    "system_volume": 100,
    # сдвиг звука в миллисекундах, если расходится с картинкой
    "audio_offset_ms": 0,
}

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [
    wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]



def _monitor_edid_name(device_id):
    """Читает маркетинговое имя монитора из EDID в реестре Windows."""
    try:
        import winreg
        parts = device_id.split("\\")
        if len(parts) < 3 or parts[0].upper() != "MONITOR":
            return ""
        key_path = (
            "SYSTEM\\CurrentControlSet\\Enum\\DISPLAY\\" + parts[1] + "\\" +
            parts[2] + r"\Device Parameters"
        )
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
            try:
                friendly, _ = winreg.QueryValueEx(key, "FriendlyName")
                if friendly and not str(friendly).lower().startswith("generic"):
                    return str(friendly).strip()
            except OSError:
                pass
            try:
                edid, _ = winreg.QueryValueEx(key, "EDID")
            except OSError:
                return ""
        # EDID содержит до четырёх 18-байтовых дескрипторов.
        for offset in (54, 72, 90, 108):
            block = edid[offset:offset + 18]
            if len(block) == 18 and block[:5] == b"\x00\x00\x00\xfc\x00":
                value = block[5:18].split(b"\x0a", 1)[0]
                name = value.decode("ascii", errors="ignore").strip(" \x00\r\n")
                if name:
                    return name
    except Exception:
        pass
    return ""


class _DEVMODEW(ctypes.Structure):
    # Нам нужны только dmSize/dmFields и позиция/разрешение монитора,
    # но структура DEVMODEW читается Windows целиком, поэтому поля идут по порядку.
    _fields_ = [
        ("dmDeviceName", wt.WCHAR * 32),
        ("dmSpecVersion", wt.WORD),
        ("dmDriverVersion", wt.WORD),
        ("dmSize", wt.WORD),
        ("dmDriverExtra", wt.WORD),
        ("dmFields", wt.DWORD),
        ("dmPositionX", wt.LONG),
        ("dmPositionY", wt.LONG),
        ("dmDisplayOrientation", wt.DWORD),
        ("dmDisplayFixedOutput", wt.DWORD),
        ("dmColor", ctypes.c_short),
        ("dmDuplex", ctypes.c_short),
        ("dmYResolution", ctypes.c_short),
        ("dmTTOption", ctypes.c_short),
        ("dmCollate", ctypes.c_short),
        ("dmFormName", wt.WCHAR * 32),
        ("dmLogPixels", wt.WORD),
        ("dmBitsPerPel", wt.DWORD),
        ("dmPelsWidth", wt.DWORD),
        ("dmPelsHeight", wt.DWORD),
        ("dmDisplayFlags", wt.DWORD),
        ("dmDisplayFrequency", wt.DWORD),
        ("dmICMMethod", wt.DWORD), ("dmICMIntent", wt.DWORD),
        ("dmMediaType", wt.DWORD), ("dmDitherType", wt.DWORD),
        ("dmReserved1", wt.DWORD), ("dmReserved2", wt.DWORD),
        ("dmPanningWidth", wt.DWORD), ("dmPanningHeight", wt.DWORD),
    ]


user32.EnumDisplaySettingsW.argtypes = [wt.LPCWSTR, wt.DWORD, ctypes.POINTER(_DEVMODEW)]
user32.EnumDisplaySettingsW.restype = wt.BOOL
_ENUM_CURRENT_SETTINGS = 0xFFFFFFFF  # -1 как DWORD


def _adapter_rect(device_name):
    """Реальные координаты и размер монитора на виртуальном рабочем столе Windows."""
    try:
        dm = _DEVMODEW()
        dm.dmSize = ctypes.sizeof(_DEVMODEW)
        if not user32.EnumDisplaySettingsW(device_name, _ENUM_CURRENT_SETTINGS, ctypes.byref(dm)):
            return None
        return (dm.dmPositionX, dm.dmPositionY, dm.dmPelsWidth, dm.dmPelsHeight)
    except Exception:
        return None


def _enumerate_monitors():
    """Названия физических мониторов + индексы ddagrab + их реальные координаты."""
    # Некоторые мониторы отдают Windows только код EDID вместо названия модели.
    # Для известных кодов используем нормальные пользовательские названия.
    friendly_models = {
        "XMI24B1": "Xiaomi G24i",
        "GSM5B55": "LG Full HD",
    }
    class DISPLAY_DEVICE(ctypes.Structure):
        _fields_ = [
            ("cb", wt.DWORD), ("DeviceName", wt.WCHAR * 32),
            ("DeviceString", wt.WCHAR * 128), ("StateFlags", wt.DWORD),
            ("DeviceID", wt.WCHAR * 128), ("DeviceKey", wt.WCHAR * 128),
        ]

    attached = 0x1
    result = []
    try:
        adapter_index = 0
        while True:
            adapter = DISPLAY_DEVICE()
            adapter.cb = ctypes.sizeof(adapter)
            if not user32.EnumDisplayDevicesW(None, adapter_index, ctypes.byref(adapter), 0):
                break
            if adapter.StateFlags & attached:
                rect = _adapter_rect(adapter.DeviceName)
                child_index = 0
                while True:
                    monitor = DISPLAY_DEVICE()
                    monitor.cb = ctypes.sizeof(monitor)
                    if not user32.EnumDisplayDevicesW(
                            adapter.DeviceName, child_index, ctypes.byref(monitor), 0):
                        break
                    if monitor.StateFlags & attached:
                        # Сначала пробуем известное маркетинговое имя по EDID-коду.
                        device_parts = monitor.DeviceID.split("\\")
                        model_code = device_parts[1].upper() if len(device_parts) > 1 else ""
                        name = friendly_models.get(model_code, "")
                        # Для остальных устройств читаем FriendlyName / имя из EDID.
                        if not name:
                            name = _monitor_edid_name(monitor.DeviceID)
                        if not name:
                            candidate = (monitor.DeviceString or "").strip()
                            if candidate and candidate.lower() not in (
                                    "generic pnp monitor", "универсальный монитор pnp"):
                                name = candidate
                        if not name:
                            parts = monitor.DeviceID.split("\\")
                            name = parts[1] if len(parts) > 1 else "Монитор"
                        result.append((name, len(result), rect))
                    child_index += 1
            adapter_index += 1
    except Exception:
        pass
    return result or [("Монитор 1", 0, None)]


def get_monitors():
    """Возвращает понятные названия физических мониторов и индексы ddagrab."""
    return [(name, idx) for name, idx, _rect in _enumerate_monitors()]


def monitor_options():
    devices = get_monitors()
    options = []
    for name, idx in devices:
        # Добавляем номер только если Windows вернула одинаковые названия.
        duplicate = sum(1 for other, _ in devices if other == name) > 1
        label_text = f"{name} (экран {idx + 1})" if duplicate else name
        options.append((label_text, str(idx)))
    return options + ([("Оба монитора", "both")] if len(devices) >= 2 else [])

def usable_encoders(ffmpeg):
    """Кодировщики видео, которые умеет эта сборка ffmpeg (ещё не значит, что железо есть).

    Это только проверка сборки ffmpeg (`ffmpeg -encoders`), а не реального железа:
    если видеокарты для выбранного кодировщика нет, ffmpeg упадёт при старте, и
    Recorder.keeper переключится на следующий по списку.
    """
    try:
        out = subprocess.run(
            [ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True,
            creationflags=0x08000000, timeout=10).stdout
    except Exception:
        out = ""
    usable = [(name, args) for name, args in ENCODER_CANDIDATES if name in out]
    return usable or list(ENCODER_CANDIDATES)


def find_ffmpeg():
    """Находит FFmpeg внутри onefile-сборки, рядом с исходниками или в PATH."""
    if FROZEN:
        bundled = Path(getattr(sys, "_MEIPASS", BASE)) / "ffmpeg.exe"
        if bundled.is_file():
            return str(bundled)
    local = BASE / "ffmpeg.exe"
    if local.is_file():
        return str(local)
    return shutil.which("ffmpeg.exe") or shutil.which("ffmpeg")


NUMBER_LIMITS = {
    "height": (240, 2160), "fps": (10, 180), "bitrate_kbps": (500, 50000),
    "clip_seconds": (5, 300), "mic_volume": (0, 200), "system_volume": (0, 200),
    "audio_offset_ms": (-5000, 5000),
}


def save_config(cfg):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=CONFIG_PATH.parent,
                                     delete=False) as file:
        path = Path(file.name)
        try:
            json.dump(cfg, file, ensure_ascii=False, indent=2)
            file.close()
            path.replace(CONFIG_PATH)
        finally:
            file.close()
            path.unlink(missing_ok=True)


def load_config():
    cfg = dict(DEFAULTS)
    if not CONFIG_PATH.exists():
        return cfg
    try:
        saved = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if not isinstance(saved, dict):
            raise ValueError("ожидался объект JSON")
    except (OSError, ValueError) as e:
        print(f"[!] Не удалось прочитать config.json ({e}). Используются настройки по умолчанию")
        return cfg
    for key, default in DEFAULTS.items():
        value = saved.get(key, default)
        if type(value) is not type(default):
            continue
        if key in NUMBER_LIMITS:
            low, high = NUMBER_LIMITS[key]
            if not low <= value <= high or (key == "height" and value % 2):
                continue
        if key == "games" and not all(isinstance(v, str) for v in value.values()):
            continue
        if isinstance(value, str) and not value.strip():
            continue
        cfg[key] = value
    mode = str(saved.get("monitor_mode", cfg["monitor_index"]))
    cfg["monitor_mode"] = {"Первый": "0", "Второй": "1", "Оба": "both"}.get(mode, mode)
    try:
        parse_hotkey(cfg["hotkey"])
    except ValueError:
        cfg["hotkey"] = DEFAULTS["hotkey"]
    encoder = saved.get("video_encoder")
    if any(encoder == name for name, _ in ENCODER_CANDIDATES):
        cfg["video_encoder"] = encoder
    return cfg


def safe_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip().rstrip(". ")
    if not name:
        return "noname"
    if Path(name).is_reserved():
        return "_" + name
    return name


def foreground_game(cfg):
    """Название игры по окну, которое сейчас активно."""
    unknown = safe_name(cfg["unknown_game_folder"])
    try:
        hwnd = user32.GetForegroundWindow()
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        h = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return unknown
        buf = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(1024)
        ok = kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
        kernel32.CloseHandle(h)
        if not ok:
            return unknown
        path = Path(buf.value)
        exe = path.stem.lower()
        if exe in cfg["games"]:
            return safe_name(cfg["games"][exe])
        parts = path.parts
        low = [p.lower() for p in parts]
        if "steamapps" in low and "common" in low:
            i = low.index("common")
            if i + 1 < len(parts):
                return safe_name(parts[i + 1])
        return unknown
    except Exception:
        return unknown


def seg_index(path):
    return int(path.stem.split("_")[1])


class Recorder:
    def __init__(self, cfg, ffmpeg, audio):
        self.cfg = cfg
        self.ffmpeg = ffmpeg
        self.audio = audio
        self.proc = None
        self.stopped = threading.Event()
        self.buffer_lock = threading.Lock()
        self.buffer = None
        self.generation = 0
        self.media_origin = None
        self.progress_index = -1
        self.progress_at = 0.0
        self.status = "starting"
        self.save_lock = threading.Lock()
        self.last_index = -1  # номер последнего сегмента, вошедшего в сохранённый клип
        self.started = 0.0
        self.quick_fails = 0
        self.encoders = usable_encoders(ffmpeg)
        saved_encoder = cfg.get("video_encoder")
        self.enc_i = next(
            (i for i, (name, _) in enumerate(self.encoders) if name == saved_encoder), 0)
        self.encoders.insert(0, self.encoders.pop(self.enc_i))
        self.enc_i = 0
        self.encoder_confirmed = False  # ещё не проверили, что текущий кодировщик реально работает

    @property
    def stop_flag(self):
        return self.stopped.is_set()

    def build_cmd(self):
        c = self.cfg
        mode = str(c.get("monitor_mode", "0"))
        if mode in ("Первый", "Второй"):  # совместимость со старой конфигурацией
            mode = "0" if mode == "Первый" else "1"
        draw_mouse = 1 if c["draw_mouse"] else 0
        monitors = _enumerate_monitors()
        rects = {index: rect for _, index, rect in monitors}
        if mode == "both" and not {0, 1} <= rects.keys():
            mode = "0"
        enc_name, enc_args = self.encoders[self.enc_i]
        if mode == "both":
            # Порядок и направление стыковки берём из реальных координат мониторов
            # в Windows (а не из порядка их обнаружения), чтобы в клипе экраны были
            # расположены так же, как на рабочем столе.
            first, second, vertical = 0, 1, False
            ra, rb = rects.get(0), rects.get(1)
            if ra and rb:
                dx, dy = rb[0] - ra[0], rb[1] - ra[1]
                vertical = abs(dy) > abs(dx)
                if (dy if vertical else dx) < 0:
                    first, second = 1, 0
            # нет данных о координатах (старая Windows/виртуалка) — остаёмся
            # на прежнем поведении (0 потом 1), чтобы ничего не ломать

            def source(idx, scale):
                return (f"ddagrab=output_idx={idx}:framerate={c['fps']}:draw_mouse={draw_mouse},"
                        f"hwdownload,format=bgra,{scale},format=yuv420p")

            if vertical:
                # Мониторы стоят друг над другом: подгоняем под общую ширину
                # (берём меньшую из двух, чтобы не растягивать картинку).
                target_w = max(2, min(ra[2], rb[2]) // 2 * 2)
                scale = f"scale={target_w}:-2"
                stack = "vstack"
            else:
                scale = f"scale=-2:{c['height']}"
                stack = "hstack"
            source0, source1 = source(first, scale), source(second, scale)
            inputs = ["-f", "lavfi", "-i", source0,
                      "-f", "lavfi", "-i", source1,
                      "-filter_complex", f"[0:v][1:v]{stack}=inputs=2,scale=-2:{c['height']}[v]", "-map", "[v]"]
        else:
            output_idx = int(mode) if mode in {str(i) for i in rects} else 0
            vf = (f"ddagrab=output_idx={output_idx}:framerate={c['fps']}"
                  f":draw_mouse={draw_mouse}")
            rect = rects.get(output_idx)
            native_size = rect and rect[3] == c["height"] and rect[2] % 2 == 0
            if enc_name != "h264_nvenc" or not native_size:
                vf += f",hwdownload,format=bgra,scale=-2:{c['height']},format=nv12"
            inputs = ["-f", "lavfi", "-i", vf]
        br = int(c["bitrate_kbps"])
        return [
            self.ffmpeg, "-hide_banner", "-loglevel", "warning", "-y",
            *inputs,
            "-c:v", enc_name, *enc_args,
            "-b:v", f"{br}k", "-maxrate", f"{br}k", "-bufsize", f"{br * 2}k",
            "-g", str(c["fps"]), "-bf", "0",
            "-f", "segment", "-segment_time", str(SEG_SECONDS),
            "-segment_format", "mpegts",
            "-segment_list_type", "csv",
            "-segment_list_size", str(self.segment_limit),
            "-segment_list", str(self.buffer / "segments.csv"),
            str(self.buffer / "seg_%06d.ts"),
        ]

    @property
    def segment_limit(self):
        return self.cfg["clip_seconds"] // SEG_SECONDS + 4

    def closed_segments(self):
        try:
            rows = (self.buffer / "segments.csv").read_text(encoding="utf-8").splitlines()
        except (FileNotFoundError, PermissionError):
            return []
        segments = []
        for row in csv.reader(rows):
            try:
                name, first, last = row
                path = self.buffer / Path(name).name
                start, end = float(first), float(last)
                if start < end and path.is_file():
                    segments.append((path, start, end))
            except ValueError:
                continue
        return segments

    def start_ffmpeg(self):
        self.last_index = -1
        self.generation += 1
        self.status = "starting"
        self.started = time.monotonic()
        self.media_origin = None
        self.progress_index = -1
        self.progress_at = self.started
        if self.buffer is None:
            self.buffer = Path(tempfile.mkdtemp(prefix="ClipTool_buffer_"))
        (self.buffer / "segments.csv").unlink(missing_ok=True)
        for path in self.buffer.glob("seg_*.ts"):
            path.unlink(missing_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8", errors="replace") as log:
            log.write(f"\n--- {datetime.now()} / {self.encoders[self.enc_i][0]} ---\n")
            log.flush()
            self.proc = subprocess.Popen(
                self.build_cmd(), stdin=subprocess.PIPE, stdout=log, stderr=log,
                creationflags=0x08000000)

    def keeper(self):
        try:
            while not self.stop_flag:
                if self.proc.poll() is not None:
                    self.status = "restarting"
                    self.quick_fails += 1
                    if self.quick_fails >= 2:
                        if self.enc_i + 1 == len(self.encoders):
                            raise RuntimeError("Не удалось запустить ни один оставшийся кодировщик")
                        self.enc_i += 1
                        self.quick_fails = 0
                        self.encoder_confirmed = False
                    if self.stopped.wait(1):
                        return
                    with self.buffer_lock:
                        if not self.stop_flag:
                            self.proc.stdin.close()
                            self.start_ffmpeg()
                with self.buffer_lock:
                    if self.stop_flag:
                        return
                    now = time.monotonic()
                    segments = self.closed_segments()
                    if segments:
                        path, _, end = segments[-1]
                        index = seg_index(path)
                        if index != self.progress_index:
                            if self.media_origin is None:
                                self.media_origin = now - end
                            self.progress_at = now
                            self.progress_index = index
                            self.status = "recording"
                            # CSV holds a bounded rolling list. Only prune older files.
                            oldest = seg_index(segments[0][0])
                            for path in self.buffer.glob("seg_*.ts"):
                                if seg_index(path) < oldest:
                                    try:
                                        path.unlink(missing_ok=True)
                                    except OSError:
                                        pass
                        if now - self.started > 10 and now - self.progress_at < 2:
                            self.quick_fails = 0
                            if not self.encoder_confirmed:
                                self.encoder_confirmed = True
                                self.cfg["video_encoder"] = self.encoders[self.enc_i][0]
                    if now - self.progress_at > SEGMENT_STALL_SECONDS:
                        self.status = "restarting"
                        self.proc.kill()
                        self.proc.wait(timeout=3)
                self.stopped.wait(0.05 if self.media_origin is None else 0.25)
        except (OSError, RuntimeError, subprocess.SubprocessError) as e:
            self.status = "error"
            print(f"[!] Ошибка записи: {e}. Подробности: {LOG_PATH}")

    def stop(self):
        self.stopped.set()
        with self.buffer_lock:
            if self.proc:
                try:
                    if self.proc.poll() is None:
                        self.proc.stdin.write(b"q")
                        self.proc.stdin.flush()
                        self.proc.wait(timeout=3)
                except (OSError, subprocess.TimeoutExpired):
                    self.proc.kill()
                    self.proc.wait(timeout=3)
                finally:
                    self.proc.stdin.close()
            if self.buffer is not None:
                shutil.rmtree(self.buffer, ignore_errors=True)
                self.buffer = None

    def add_audio(self, silent, out, end_ts, cfg):
        """Приклеивает звук. Если не вышло, сохраняет клип без звука."""
        if not (self.audio.has_system or self.audio.has_mic):
            print("[!] Клип сохранён без звука: нет доступных аудиоисточников.")
            shutil.copyfile(silent, out)
            return
        try:
            dur = probe_duration(str(silent), ffmpeg=self.ffmpeg)
            self.audio.mux(
                str(silent), str(out), end_ts - dur, end_ts, ffmpeg=self.ffmpeg,
                mic_volume=cfg["mic_volume"] / 100,
                system_volume=cfg["system_volume"] / 100,
                offset_ms=cfg["audio_offset_ms"])
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            print(f"[!] Клип сохранится без звука: {e}")
            shutil.copyfile(silent, out)

    def save_clip(self, game, pressed=None):
        if pressed is None:
            pressed = time.monotonic()
        if not self.save_lock.acquire(blocking=False):
            return
        try:
            self._save_clip(game, pressed)
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            print(f"[!] Не удалось сохранить клип: {e}")
        finally:
            self.save_lock.release()

    def _save_clip(self, game, pressed):
        cfg = self.cfg.copy()
        with self.buffer_lock:
            if self.stop_flag or self.status != "recording" or self.media_origin is None:
                return
            generation = self.generation
            target = pressed - self.media_origin

        deadline = time.monotonic() + 2
        with tempfile.TemporaryDirectory(prefix="ClipTool_export_") as folder:
            temp = Path(folder)
            while True:
                with self.buffer_lock:
                    if self.stop_flag or generation != self.generation:
                        return
                    available = self.closed_segments()
                    if (available and available[-1][2] >= target) or time.monotonic() >= deadline:
                        break_at = next((i + 1 for i, (_, _, end) in enumerate(available)
                                         if end >= target), len(available))
                        contiguous = cfg["continue_from_last_clip"]
                        segs = [segment for segment in available[:break_at]
                                if not contiguous or seg_index(segment[0]) > self.last_index]
                        if not segs:
                            print("[!] Нет нового видео. Подождите пару секунд.")
                            return
                        # In contiguous mode, preserve the complete boundary segment.
                        # The next clip starts at the following segment without a gap.
                        end = segs[-1][2] if contiguous else min(target, segs[-1][2])
                        start_limit = end - cfg["clip_seconds"]
                        segs = [segment for segment in segs if segment[1] >= start_limit - 0.001]
                        if not segs:
                            raise ValueError("Нет завершённых сегментов в заданном интервале")
                        start = segs[0][1]
                        length = end - start
                        if length <= 0:
                            return
                        end_ts = self.media_origin + end
                        for path, _, _ in segs:
                            snapshot = temp / path.name
                            try:
                                os.link(path, snapshot)
                            except OSError:
                                shutil.copyfile(path, snapshot)
                        break
                self.stopped.wait(0.05)
            listing = temp / "list.txt"
            listing.write_text("".join(f"file {path.name}\nduration {end - start:.6f}\n"
                                       for path, start, end in segs), encoding="ascii")
            silent = temp / "silent.mp4"
            result = subprocess.run(
                [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "concat",
                 "-i", str(listing), "-t", f"{length:.3f}", "-c", "copy",
                 "-movflags", "+faststart", str(silent)],
                creationflags=0x08000000, capture_output=True, text=True,
                errors="replace", timeout=60)
            if result.returncode:
                raise ValueError(result.stderr.strip())
            out_dir = Path(cfg["save_dir"]).expanduser() / safe_name(game)
            out_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%d.%m.%Y %H-%M-%S")
            out = out_dir / f"{stamp} {uuid.uuid4().hex[:8]}.mp4"
            with tempfile.TemporaryDirectory(prefix=".cliptool-", dir=out_dir) as dest:
                pending = Path(dest) / "clip.mp4"
                self.add_audio(silent, pending, end_ts, cfg)
                if not pending.stat().st_size:
                    raise ValueError("FFmpeg создал пустой файл")
                pending.rename(out)
            with self.buffer_lock:
                if generation == self.generation:
                    self.last_index = seg_index(segs[-1][0])
            print(f"[ok] Клип сохранён: {out}")
            if cfg["beep_on_save"]:
                winsound.Beep(1000, 120)


def parse_hotkey(text):
    mods_map = {"alt": 0x1, "ctrl": 0x2, "shift": 0x4, "win": 0x8}
    mods, vk = 0, None
    for part in [p.strip().lower() for p in text.split("+")]:
        if part in mods_map:
            mods |= mods_map[part]
        elif vk is None and part in ("`", "ё", "~"):
            vk = 0xC0  # физическая клавиша Ё/` в любой раскладке
        elif vk is None and re.fullmatch(r"f([1-9]|1[0-9]|2[0-4])", part):
            vk = 0x70 + int(part[1:]) - 1
        elif vk is None and re.fullmatch(r"[a-z0-9]", part):
            vk = ord(part.upper())
        else:
            raise ValueError(f"не понял хоткей: {text}")
    if vk is None:
        raise ValueError(f"не понял хоткей: {text}")
    return mods, vk


def main():
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        print("[!] ffmpeg не найден")
        sys.exit(1)
    cfg = load_config()
    if not cfg["replay_enabled"]:
        print("Мгновенный повтор выключен в настройках.")
        return
    mods, vk = parse_hotkey(cfg["hotkey"])
    if not user32.RegisterHotKey(None, 1, mods | 0x4000, vk):  # 0x4000 = без автоповтора
        print("[!] не удалось занять хоткей, он уже используется другой программой")
        sys.exit(1)

    audio = AudioBuffer(keep_seconds=cfg["clip_seconds"] + 30)
    try:
        audio.start(cfg["system_device"], cfg["mic_device"])
    except Exception as e:
        print(f"[!] звук не запустился: {e}")
    rec = Recorder(cfg, ffmpeg, audio)
    try:
        rec.start_ffmpeg()
    except OSError as e:
        print(f"[!] Не удалось запустить FFmpeg: {e}")
        rec.stop()
        audio.stop()
        user32.UnregisterHotKey(None, 1)
        return
    keeper = threading.Thread(target=rec.keeper, daemon=True)
    keeper.start()
    print(f"ClipTool работает. Хоткей: {cfg['hotkey']} | последние {cfg['clip_seconds']} сек | "
          f"{cfg['height']}p {cfg['fps']} fps {cfg['bitrate_kbps']} kbps | "
          f"кодировщик видео: {rec.encoders[rec.enc_i][0]}")
    print(f"Звук: микрофон {'да' if audio.has_mic else 'НЕТ'}, "
          f"система {'да' if audio.has_system else 'НЕТ'}")
    print(f"Папка клипов: {cfg['save_dir']}")
    print("Выход: Ctrl+C в этом окне")

    msg = wt.MSG()
    try:
        while rec.status != "error":
            while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                if msg.message == 0x0312:  # WM_HOTKEY
                    game = foreground_game(cfg)
                    threading.Thread(target=rec.save_clip, args=(game,), daemon=True).start()
            time.sleep(0.03)
    except KeyboardInterrupt:
        pass
    finally:
        user32.UnregisterHotKey(None, 1)
        rec.stop()
        audio.stop()
        keeper.join()
        print("Остановлено")


if __name__ == "__main__":
    main()
