r"""
ClipTool, часть 3: ядро + звук.
- ffmpeg (ddagrab + h264_nvenc/h264_amf/h264_qsv/libx264 - смотря что есть на ПК)
  постоянно пишет короткие сегменты по 1 секунде во временную папку
- audio_buffer.py параллельно держит в памяти микрофон и системный звук
- по хоткею сегменты склеиваются в mp4, затем к нему приклеивается звук (видео не перекодируется)
- клип кладётся в <папка сохранения>\<название игры>\ДД.ММ.ГГГГ ЧЧ-ММ-СС.mp4
Настройки пока в config.json (окно настроек будет в следующей части).
"""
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
BUF = Path(tempfile.gettempdir()) / "ClipTool_buffer"
SEG_SECONDS = 1
END_CUT = 0.55  # сколько срезать с конца: чем меньше, тем позже кончается клип
BOTH_EXTRA = 0.4  # на сколько секунд позже кончается клип с двух мониторов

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


def monitor_rects():
    """{индекс ddagrab -> (x, y, ширина, высота)} по реальным координатам Windows.

    Координаты — в системе виртуального рабочего стола (могут быть отрицательными
    для мониторов слева/сверху от главного). Монитор, для которого Windows не
    отдала координаты, в словарь не попадает.
    """
    try:
        return {idx: rect for _name, idx, rect in _enumerate_monitors() if rect}
    except Exception:
        return {}

def monitor_options():
    devices = get_monitors()
    options = []
    for name, idx in devices:
        # Добавляем номер только если Windows вернула одинаковые названия.
        duplicate = sum(1 for other, _ in devices if other == name) > 1
        label_text = f"{name} (экран {idx + 1})" if duplicate else name
        options.append((label_text, str(idx)))
    return options + [("Оба монитора", "both")]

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
    # libx264 оставляем в любом случае: это последний надёжный вариант, он есть
    # почти в любой сборке ffmpeg, а если его правда нет - ниже всё равно есть
    # полный список как отказоустойчивый резерв.
    if not any(name == "libx264" for name, _ in usable):
        usable.append(ENCODER_CANDIDATES[-1])
    return usable or list(ENCODER_CANDIDATES)


def save_encoder_choice(name):
    """Запоминает рабочий кодировщик в config.json, чтобы не перебирать заново."""
    try:
        data = {}
        if CONFIG_PATH.exists():
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        data["video_encoder"] = name
        CONFIG_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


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


def kill_old_ffmpeg():
    """Закрывает только свои зависшие ffmpeg (те, что пишут в буфер ClipTool)."""
    script = ("Get-CimInstance Win32_Process -Filter \"Name='ffmpeg.exe'\" | "
              "Where-Object { $_.CommandLine -like '*ClipTool_buffer*' } | "
              "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                       capture_output=True, creationflags=0x08000000, timeout=15)
    except Exception:
        pass


def load_config():
    cfg = dict(DEFAULTS)
    if CONFIG_PATH.exists():
        try:
            saved = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            cfg.update(saved)
            # Поддержка старого config.json, где был только числовой monitor_index.
            if "monitor_mode" not in saved:
                cfg["monitor_mode"] = str(int(saved.get("monitor_index", 0)))
            elif saved.get("monitor_mode") == "Первый":
                cfg["monitor_mode"] = "0"
            elif saved.get("monitor_mode") == "Второй":
                cfg["monitor_mode"] = "1"
            elif saved.get("monitor_mode") == "Оба":
                cfg["monitor_mode"] = "both"
        except Exception as e:
            print(f"[!] config.json повреждён ({e}), беру настройки по умолчанию")
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg


def safe_name(name):
    return re.sub(r'[<>:"/\\|?*]', "_", name).strip() or "noname"


def foreground_game(cfg):
    """Название игры по окну, которое сейчас активно."""
    unknown = cfg["unknown_game_folder"]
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
        self.stop_flag = False
        self.save_lock = threading.Lock()
        self.last_index = -1  # номер последнего сегмента, вошедшего в сохранённый клип
        self.started = 0.0
        self.quick_fails = 0
        self.encoders = usable_encoders(ffmpeg)
        saved_encoder = cfg.get("video_encoder")
        self.enc_i = next(
            (i for i, (name, _) in enumerate(self.encoders) if name == saved_encoder), 0)
        self.encoder_confirmed = False  # ещё не проверили, что текущий кодировщик реально работает

    def build_cmd(self):
        c = self.cfg
        mode = str(c.get("monitor_mode", "0"))
        if mode in ("Первый", "Второй"):  # совместимость со старой конфигурацией
            mode = "0" if mode == "Первый" else "1"
        draw_mouse = 1 if c["draw_mouse"] else 0
        if mode == "both":
            # Порядок и направление стыковки берём из реальных координат мониторов
            # в Windows (а не из порядка их обнаружения), чтобы в клипе экраны были
            # расположены так же, как на рабочем столе.
            rects = monitor_rects()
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
                widths = [rects[i][2] for i in (0, 1) if i in rects]
                target_w = min(widths) if widths else None
                scale = f"scale={target_w}:-2" if target_w else "scale=trunc(iw/2)*2:trunc(ih/2)*2"
                stack = "vstack"
            else:
                scale = f"scale=-2:{c['height']}"
                stack = "hstack"
            source0, source1 = source(first, scale), source(second, scale)
            inputs = ["-f", "lavfi", "-i", source0,
                      "-f", "lavfi", "-i", source1,
                      "-filter_complex", f"[0:v][1:v]{stack}=inputs=2[v]", "-map", "[v]"]
        else:
            output_idx = int(mode) if mode.isdigit() else 0
            vf = (f"ddagrab=output_idx={output_idx}:framerate={c['fps']}"
                  f":draw_mouse={draw_mouse},"
                  f"hwdownload,format=bgra,scale=-2:{c['height']},format=nv12")
            # кадры прямо из видеокарты отдаём только NVIDIA, остальным через память
            if c["height"] >= 1080 and self.encoders[self.enc_i][0] == "h264_nvenc":
                vf = vf.split(",")[0]  # для одного экрана сохраняем прежний быстрый путь
            inputs = ["-f", "lavfi", "-i", vf]
        enc_name, enc_args = self.encoders[self.enc_i]
        br = int(c["bitrate_kbps"])
        return [
            self.ffmpeg, "-hide_banner", "-loglevel", "warning", "-y",
            *inputs,
            "-c:v", enc_name, *enc_args,
            "-b:v", f"{br}k", "-maxrate", f"{br}k", "-bufsize", f"{br * 2}k",
            "-g", str(c["fps"]), "-bf", "0",
            "-f", "segment", "-segment_time", str(SEG_SECONDS),
            "-segment_format", "mpegts",
            str(BUF / "seg_%06d.ts"),
        ]

    def start_ffmpeg(self):
        self.last_index = -1
        # закрываем свои зависшие ffmpeg от прошлых запусков, иначе они пишут в тот же буфер
        kill_old_ffmpeg()
        self.started = time.time()
        BUF.mkdir(parents=True, exist_ok=True)
        for f in BUF.glob("*"):
            try:
                f.unlink()
            except Exception:
                pass
        log = open(LOG_PATH, "w", encoding="utf-8", errors="replace")
        self.proc = subprocess.Popen(
            self.build_cmd(), stdin=subprocess.PIPE, stdout=log, stderr=log,
            creationflags=0x08000000)  # CREATE_NO_WINDOW

    def keeper(self):
        """Удаляет старые сегменты, переключает кодировщик видео и перезапускает ffmpeg, если он упал."""
        keep = int(self.cfg["clip_seconds"] / SEG_SECONDS) + 4
        while not self.stop_flag:
            if self.proc and self.proc.poll() is not None:
                # ffmpeg падает сразу после запуска: чаще всего для текущего кодировщика
                # нет подходящей видеокарты - пробуем следующий по списку (AMD/Intel/CPU)
                self.quick_fails = self.quick_fails + 1 if time.time() - self.started < 8 else 0
                if self.quick_fails >= 3:
                    if self.enc_i + 1 < len(self.encoders):
                        old_name = self.encoders[self.enc_i][0]
                        self.enc_i += 1
                        self.quick_fails = 0
                        self.encoder_confirmed = False
                        print(f"[!] {old_name} не заработал на этом ПК, пробую "
                              f"{self.encoders[self.enc_i][0]}")
                    else:
                        tried = ", ".join(name for name, _ in self.encoders)
                        print(f"[!] Не нашёл рабочий способ кодирования видео (пробовал: {tried}). "
                              f"Подробности в файле {LOG_PATH}")
                        self.stop_flag = True
                        return
                else:
                    print(f"[!] ffmpeg остановился (код {self.proc.returncode}), смотри {LOG_PATH.name}. Перезапуск через 3 сек")
                    time.sleep(3)
                if not self.stop_flag:
                    self.start_ffmpeg()
            elif not self.encoder_confirmed and time.time() - self.started > 10:
                # кодировщик стабильно работает 10 секунд - запоминаем его на следующий запуск
                self.encoder_confirmed = True
                name = self.encoders[self.enc_i][0]
                if self.cfg.get("video_encoder") != name:
                    self.cfg["video_encoder"] = name
                    save_encoder_choice(name)
            segs = sorted(BUF.glob("seg_*.ts"))
            for f in segs[:-keep]:
                try:
                    f.unlink()
                except Exception:
                    pass
            time.sleep(1)

    def stop(self):
        self.stop_flag = True
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.stdin.write(b"q")
                self.proc.stdin.flush()
                self.proc.wait(timeout=4)
            except Exception:
                self.proc.kill()

    def add_audio(self, silent, out, end_ts):
        """Приклеивает звук. Если не вышло, сохраняет клип без звука."""
        try:
            dur = probe_duration(str(silent), ffmpeg=self.ffmpeg)
            self.audio.mux(
                str(silent), str(out), end_ts - dur, end_ts, ffmpeg=self.ffmpeg,
                mic_volume=self.cfg["mic_volume"] / 100,
                system_volume=self.cfg["system_volume"] / 100,
                offset_ms=self.cfg["audio_offset_ms"])
        except Exception as e:
            print(f"[!] звук не приклеился ({e}), сохраняю без звука")
            shutil.copyfile(silent, out)

    def save_clip(self, game):
        if not self.save_lock.acquire(blocking=False):
            return
        try:
            # ждём, пока допишется кусок с моментом нажатия, чтобы конец не обрезался
            pressed = time.time()
            print("[start]")
            time.sleep(0.3)
            current = max((seg_index(f) for f in BUF.glob("seg_*.ts")), default=-1)
            deadline = time.time() + 3
            while time.time() < deadline and not (BUF / f"seg_{current + 1:06d}.ts").exists():
                time.sleep(0.05)
            segs = [f for f in sorted(BUF.glob("seg_*.ts")) if seg_index(f) <= current]
            if self.cfg["continue_from_last_clip"]:
                segs = [f for f in segs if seg_index(f) > self.last_index]
            segs = segs[-int(self.cfg["clip_seconds"] / SEG_SECONDS):]
            if not segs:
                print("[!] нет нового видео с момента прошлого клипа, подожди пару секунд")
                return
            seg_end = segs[-1].stat().st_mtime  # момент, где кончается последний кусок
            end_cut = END_CUT
            if str(self.cfg.get("monitor_mode")) == "both":
                end_cut -= BOTH_EXTRA
            extra = max(seg_end - (pressed + 0.3) + end_cut, 0)  # лишнее в конце
            end_ts = seg_end - extra
            length = max(len(segs) * SEG_SECONDS - extra, 0.5)
            print(f"замер: кусков {len(segs)}, после нажатия {seg_end - pressed:.2f}, "
                  f"срезаю {extra:.2f}, длина {length:.2f}")
            out_dir = Path(self.cfg["save_dir"]) / game
            out_dir.mkdir(parents=True, exist_ok=True)
            out = out_dir / (datetime.now().strftime("%d.%m.%Y %H-%M-%S") + ".mp4")
            lst = BUF / f"list_{int(time.time())}.txt"
            lst.write_text("".join(f"file '{s.as_posix()}'\n" for s in segs), encoding="utf-8")
            silent = BUF / "silent.mp4"
            r = subprocess.run(
                [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                 "-f", "concat", "-safe", "0", "-i", str(lst),
                 "-t", f"{length:.3f}", "-c", "copy", "-movflags", "+faststart", str(silent)],
                creationflags=0x08000000, capture_output=True, text=True)
            lst.unlink(missing_ok=True)
            if r.returncode == 0:
                self.add_audio(silent, out, end_ts)
                silent.unlink(missing_ok=True)
                self.last_index = seg_index(segs[-1])
                print(f"[ok] клип сохранён ({len(segs)} сек): {out}")
                if self.cfg["beep_on_save"]:
                    winsound.Beep(1000, 120)
            else:
                print(f"[!] не удалось склеить клип: {r.stderr.strip()}")
        finally:
            self.save_lock.release()


def parse_hotkey(text):
    mods_map = {"alt": 0x1, "ctrl": 0x2, "shift": 0x4, "win": 0x8}
    mods, vk = 0, None
    for part in [p.strip().lower() for p in text.split("+")]:
        if part in mods_map:
            mods |= mods_map[part]
        elif part in ("`", "ё", "~"):
            vk = 0xC0  # физическая клавиша Ё/` в любой раскладке
        elif re.fullmatch(r"f([1-9]|1[0-9]|2[0-4])", part):
            vk = 0x70 + int(part[1:]) - 1
        elif len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
    if vk is None:
        raise ValueError(f"не понял хоткей: {text}")
    return mods, vk


def main():
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        print("[!] ffmpeg не найден")
        sys.exit(1)
    cfg = load_config()
    mods, vk = parse_hotkey(cfg["hotkey"])
    if not user32.RegisterHotKey(None, 1, mods | 0x4000, vk):  # 0x4000 = без автоповтора
        print("[!] не удалось занять хоткей, он уже используется другой программой")
        sys.exit(1)

    audio = AudioBuffer(keep_seconds=cfg["clip_seconds"] + 30)
    try:
        audio.start()
    except Exception as e:
        print(f"[!] звук не запустился: {e}")
    rec = Recorder(cfg, ffmpeg, audio)
    rec.start_ffmpeg()
    threading.Thread(target=rec.keeper, daemon=True).start()
    print(f"ClipTool работает. Хоткей: {cfg['hotkey']} | последние {cfg['clip_seconds']} сек | "
          f"{cfg['height']}p {cfg['fps']} fps {cfg['bitrate_kbps']} kbps | "
          f"кодировщик видео: {rec.encoders[rec.enc_i][0]}")
    print(f"Звук: микрофон {'да' if audio.has_mic else 'НЕТ'}, "
          f"система {'да' if audio.has_system else 'НЕТ'}")
    print(f"Папка клипов: {cfg['save_dir']}")
    print("Выход: Ctrl+C в этом окне")

    msg = wt.MSG()
    try:
        while True:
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
        print("Остановлено")


if __name__ == "__main__":
    main()
