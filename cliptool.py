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
import stat
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from datetime import datetime
from functools import lru_cache
from itertools import chain
from pathlib import Path

import hotkeys
from audio_buffer import AudioBuffer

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
# ffmpeg сам записывает сюда строку «файл,начало,конец» каждый раз, когда сегмент ЗАКРЫТ и
# готов к склейке. Клип собирается только из таких сегментов (не из недописанного).
SEG_LIST = BUF / "segments.csv"
# если ffmpeg жив, но столько секунд не закрывает ни одного сегмента - он завис, перезапускаем
SEGMENT_STALL_SECONDS = 8
CAPTURE_STARTUP_SECONDS = 18
SEGMENT_LIST_GRACE_SECONDS = 3
MAX_CLIP_POST_ROLL_MS = 5000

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

# Кодировщики, принимающие D3D11-кадры напрямую, без преобразования в другой GPU-формат.
GPU_FRAME_ENCODERS = ("h264_nvenc", "h264_amf")
CAPTURE_FFMPEG_DIR = "ffmpeg-gpu"
MULTI_GPU_FFMPEG_DIR = "ffmpeg-multi-gpu"
CAPTURE_FILTER_ROW = re.compile(r"^\s*[TSC.]{2,3}\s+(\w+)\s+[AVN|]+->[AVN|]+(?:\s|$)", re.M)

VIDEO_OPTIONS = {
    'height': [240, 360, 480, 720, 1080, 1440, 2160],
    'fps': [10, 15, 24, 25, 30, 48, 50, 60, 90, 120, 144, 165, 180, 240, 300, 360, 500],
    'bitrate_kbps': [500, 1000, 2000, 3000, 5000, 6000, 8000, 10000, 12000, 15000, 16000, 20000, 25000, 30000, 40000, 50000, 60000, 80000],
    'clip_seconds': [5, 10, 15, 20, 30, 45, 60, 90, 120, 150, 180, 240, 300, 420, 600, 900, 1200, 1800],
}

DEFAULTS = {
    "clip_seconds": 30,
    "clip_post_roll_ms": 0,
    "height": 1080,
    "fps": 60,
    "bitrate_kbps": 15000,
    "hotkey": "alt+`",
    "save_dir": str(Path.home() / "Videos" / "ClipTool"),
    "unknown_game_folder": "Рабочий стол",
    "monitor_index": 0,  # совместимость со старым config.json
    "monitor_mode": "0",
    "replay_enabled": True,
    "auto_update_check": True,
    "draw_mouse": False,
    # True: следующий клип начинается с конца предыдущего (без повторов)
    "continue_from_last_clip": True,
    # имя процесса (без .exe, мелкими буквами) -> название папки
    "games": {"cs2": "Counter-Strike 2"},
    # громкость в процентах: 100 как есть, 50 тише, 150 громче
    "mic_volume": 100,
    "system_volume": 100,
    "separate_audio_tracks": False,
    # "" = использовать то, что в Windows стоит по умолчанию
    "mic_device": "",
    "speaker_device": "",
    # сдвиг звука в миллисекундах, если расходится с картинкой
    "audio_offset_ms": 0,
    # что показывать при сохранении клипа: "popup" (окошко), "sound" (звук), "both"
    "save_notify": "both",
    # на каком мониторе показывать окошки: индекс монитора ("0", "1"...) или "both"
    "popup_monitor": "both",
    "save_sound_volume": 70,       # громкость сигнала, 0-100 %
    "save_sound_custom": "",       # имя своего файла (пусто = стандартный applepay.mp3)
    "save_sound_mute_in_clips": True,  # вырезать сигнал из системного звука следующих клипов
    # полная запись экрана (отдельно от мгновенного повтора)
    "rec_height": 1080,
    "rec_fps": 30,
    "rec_bitrate_kbps": 12000,
    "rec_dir": "",                 # пусто = <папка клипов>\Записи
    "rec_monitor_mode": "",        # пусто = как у повтора, иначе "0", "1" или "both"
    "rec_hotkey_start": "alt+f9",
    "rec_hotkey_stop": "alt+f10",
    "rec_hotkey_pause": "alt+f11",
    "toggle_replay_hotkey": "alt+f8",
    "show_replay_indicator": True,
    "indicator_corner": "bottom_right",
    "indicator_monitor": "0",
    "indicator_size": 34,
    "indicator_transparency": 0,
    "indicator_locked": False,
    "indicator_color": "white",
    "indicator_custom_x": 900,
    "indicator_custom_y": 900,
    # True: ffmpeg получает приоритет «ниже обычного», игре достаётся больше процессора
    "ffmpeg_low_priority": True,
    "trim_hardware_encode": False,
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


def _enumerate_monitors(*, include_identity=False):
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
                        entry = (name, len(result), rect)
                        if include_identity:
                            interface = DISPLAY_DEVICE()
                            interface.cb = ctypes.sizeof(interface)
                            # EDD_GET_DEVICE_INTERFACE_NAME includes the PnP instance.
                            has_interface = user32.EnumDisplayDevicesW(
                                adapter.DeviceName, child_index, ctypes.byref(interface), 1)
                            identity = (interface.DeviceID if has_interface else '') or monitor.DeviceID
                            entry += (identity.casefold(),)
                        result.append(entry)
                    child_index += 1
            adapter_index += 1
    except Exception:
        pass
    return result or [("Монитор 1", 0, None, "") if include_identity else ("Монитор 1", 0, None)]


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
    """Legacy single-monitor options retained for popup placement and old configs."""
    devices = get_monitors()
    options = []
    for name, idx in devices:
        duplicate = sum(1 for other, _ in devices if other == name) > 1
        label_text = f"{name} (экран {idx + 1})" if duplicate else name
        options.append((label_text, str(idx)))
    return options + [("Оба монитора", "both")]


def parse_monitor_selection(value):
    """Parse old single/both values and the new comma-separated multi selection."""
    value = str(value or "0").strip()
    if value in ("Первый", "Второй"):
        value = "0" if value == "Первый" else "1"
    if value == "both":
        value = "0,1"
    result = []
    for part in value.split(","):
        part = part.strip()
        if part.isdigit() and int(part) not in result:
            result.append(int(part))
    available = {idx for _name, idx in get_monitors()}
    result = [idx for idx in result if idx in available]
    return result or [0]


def capture_height_options(monitor_mode):
    selected = parse_monitor_selection(monitor_mode)
    rects = monitor_rects()
    options = tuple(VIDEO_OPTIONS["height"])
    if any(idx not in rects for idx in selected):
        return options
    # The multi-monitor layout scales from the tallest selected desktop.
    height = max(rects[idx][3] for idx in selected)
    if any(rects[i][2] * 3 == rects[i][3] * 4 for i in selected):
        height = max(height, 1080)
    return tuple(value for value in options if value <= height) or options[:1]


def monitor_selection_label(value):
    names = {idx: name for name, idx in get_monitors()}
    indices = parse_monitor_selection(value)
    return ", ".join(f"{names.get(i, 'Монитор')} (экран {i + 1})" for i in indices)

@lru_cache(maxsize=4)
def _ffmpeg_encoders(ffmpeg):
    return subprocess.run(
        [ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True,
        creationflags=0x08000000, timeout=10, check=True).stdout


def usable_encoders(ffmpeg):
    """Кодировщики видео, которые умеет эта сборка ffmpeg (ещё не значит, что железо есть).

    Это только проверка сборки ffmpeg (`ffmpeg -encoders`), а не реального железа:
    если видеокарты для выбранного кодировщика нет, ffmpeg упадёт при старте, и
    Recorder.keeper переключится на следующий по списку.
    """
    try:
        out = _ffmpeg_encoders(os.fspath(ffmpeg))
    except (OSError, subprocess.SubprocessError, UnicodeError):
        out = ""
    usable = [(name, args) for name, args in ENCODER_CANDIDATES if name in out]
    # libx264 оставляем в любом случае: это последний надёжный вариант, он есть
    # почти в любой сборке ffmpeg, а если его правда нет - ниже всё равно есть
    # полный список как отказоустойчивый резерв.
    if not any(name == "libx264" for name, _ in usable):
        usable.append(ENCODER_CANDIDATES[-1])
    return usable or list(ENCODER_CANDIDATES)


def capture_encoder_index(encoders, saved):
    # A previous software fallback should not permanently hide NVENC after
    # installation of a newer driver or capture binary.
    if saved == "libx264" and os.name == "nt":
        try:
            dll = "nvEncodeAPI64.dll" if ctypes.sizeof(ctypes.c_void_p) == 8 else "nvEncodeAPI.dll"
            ctypes.WinDLL(dll, winmode=0x00000800)  # search only System32
        except OSError:
            pass
        else:
            saved = "h264_nvenc" if any(name == "h264_nvenc" for name, _ in encoders) else saved
    return next((i for i, (name, _) in enumerate(encoders) if name == saved), 0)


def _aligned_cut(ffmpeg, source, start_ms, flags):
    """Only copy when demuxer seek lands exactly on a non-reordered keyframe."""
    probe = [ffmpeg, "-loglevel", "error", "-ss", f"{start_ms/1000:.3f}", "-copyts",
             "-i", str(source), "-map", "0:v:0", "-c", "copy", "-frames:v", "2",
             "-f", "framecrc", "-"]
    try:
        result = subprocess.run(probe, capture_output=True, timeout=5, creationflags=flags)
        lines = result.stdout.decode("ascii", "replace").splitlines()
        if result.returncode or not any(line in ("#codec_id 0: h264", "#codec_id 0: hevc") for line in lines):
            return False
        tb = next(line for line in lines if line.startswith("#tb 0:"))
        num, den = map(int, tb.split()[-1].split("/"))
        packets = [line.split(",") for line in lines if line.startswith("0,")]
        # framecrc omits the flags field only for a normal key packet (flags == 1).
        if len(packets) != 2 or len(packets[0]) != 6:
            return False
        dts, pts = map(int, packets[0][1:3])
        return (dts == pts and pts * num * 1000 == start_ms * den
                and int(packets[1][1]) == int(packets[1][2]) > pts)
    except (OSError, ValueError, IndexError, StopIteration, subprocess.TimeoutExpired):
        return False


def _run_trim(cmd, flags, stall_seconds=90):
    # Progress is emitted while encoding even when the muxer buffers output.
    with tempfile.TemporaryFile() as errors:
        args = [cmd[0], "-nostdin", "-progress", "pipe:1", "-stats_period", "2", *cmd[1:]]
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=errors, creationflags=flags) as proc:
            last = time.monotonic()
            def monitor():
                nonlocal last
                values = {}
                for line in proc.stdout:
                    key, _, value = line.partition(b"=")
                    if key in (b"frame", b"out_time_us", b"total_size") and values.get(key) != value:
                        values[key] = value
                        last = time.monotonic()
            reader = threading.Thread(target=monitor, daemon=True)
            reader.start()
            while proc.poll() is None:
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    if time.monotonic() - last >= stall_seconds:
                        proc.kill()
                        proc.wait()
                        reader.join()
                        return subprocess.CompletedProcess(args, -1, "", "FFmpeg timeout")
            reader.join()
            errors.seek(0)
            return subprocess.CompletedProcess(args, proc.returncode, "", errors.read().decode("utf-8", "replace"))


def encode_trim(input_args, output, flags, *, hardware="", audio_args=(), copy_start_ms=None):
    """Encode the edit, retrying with the standard CPU path on GPU failure."""
    cpu = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
    gpu = {
        "h264_nvenc": ["-preset", "p4", "-rc", "constqp", "-qp", "19", "-pix_fmt", "yuv420p"],
        "h264_amf": ["-quality", "quality", "-rc", "cqp", "-qp_i", "18", "-qp_p", "20",
                     "-pix_fmt", "nv12"],
        "h264_qsv": ["-preset", "medium", "-global_quality", "19", "-pix_fmt", "nv12"],
    }.get(hardware)
    options = (["-c:v", hardware, *gpu], cpu) if gpu else (cpu,)
    if copy_start_ms is not None and _aligned_cut(
            input_args[0], input_args[input_args.index("-i") + 1], copy_start_ms, flags):
        options = (["-c:v", "copy"], *options)
    for video_args in options:
        result = _run_trim([*input_args, *video_args, *audio_args, "-f", "mp4", str(output)], flags)
        if result.returncode == -1:
            break
        if result.returncode == 0 and output.is_file() and output.stat().st_size > 0:
            break
    return result


_config_lock = threading.RLock()


def write_config(data):
    """Serialize snapshots and replace only after a complete write."""
    with _config_lock:
        text = json.dumps(dict(data), ensure_ascii=False, indent=2)
        tmp = CONFIG_PATH.with_name(CONFIG_PATH.name + ".tmp")
        try:
            tmp.write_text(text, encoding="utf-8")
            for attempt in range(5):
                try:
                    os.replace(tmp, CONFIG_PATH)
                    return
                except PermissionError:
                    if attempt == 4:
                        raise
                    time.sleep(0.08)
        finally:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass


def save_encoder_choice(name, cfg):
    """Запоминает рабочий кодировщик в config.json, чтобы не перебирать заново."""
    try:
        with _config_lock:
            cfg["video_encoder"] = name
            write_config(cfg)
    except OSError as exc:
        print(f"[!] Не удалось запомнить кодировщик: {exc}")


def find_ffmpeg():
    """Находит FFmpeg внутри onefile-сборки, рядом с исходниками или в PATH."""
    if FROZEN:
        bundled = Path(getattr(sys, "_MEIPASS", BASE)) / "ffmpeg.exe"
        if bundled.is_file():
            return str(bundled)
    for local in (BASE / "ffmpeg" / "ffmpeg.exe", BASE / "ffmpeg.exe"):
        if local.is_file():
            return str(local)
    return shutil.which("ffmpeg.exe") or shutil.which("ffmpeg")


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", wt.LONG), ("dwFlags", wt.DWORD), ("szExeFile", wt.WCHAR * 260),
    ]


def _ffmpeg_running():
    """Есть ли в системе хоть один ffmpeg.exe (занимает миллисекунды, без PowerShell).
    При любой ошибке отвечает True: тогда всё работает как раньше, просто чуть медленнее."""
    try:
        k = kernel32
        k.CreateToolhelp32Snapshot.restype = wt.HANDLE
        k.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
        k.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
        k.Process32FirstW.restype = wt.BOOL
        k.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
        k.Process32NextW.restype = wt.BOOL
        snap = k.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
        if not snap or snap == ctypes.c_void_p(-1).value:
            return True
        try:
            entry = _PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(entry)
            ok = k.Process32FirstW(snap, ctypes.byref(entry))
            for _ in range(20000):  # запас от бесконечного цикла, процессов столько не бывает
                if not ok:
                    return False
                if entry.szExeFile.lower() in ("ffmpeg.exe","cliptoolcapture.exe"):
                    return True
                ok = k.Process32NextW(snap, ctypes.byref(entry))
            return True
        finally:
            k.CloseHandle(snap)
    except Exception:
        return True


def kill_old_ffmpeg():
    """Закрывает только свои зависшие ffmpeg (те, что пишут в буфер ClipTool)."""
    if not _ffmpeg_running():
        return  # ffmpeg нет вообще - PowerShell (1-3 секунды) не нужен
    script = ("Get-CimInstance Win32_Process -Filter \"Name='ffmpeg.exe' OR Name='ClipToolCapture.exe'\" | "
              "Where-Object { $_.CommandLine -like '*ClipTool_buffer*' } | "
              "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                       capture_output=True, creationflags=0x08000000, timeout=15)
    except Exception:
        pass


def kill_old_rec_ffmpeg():
    """При старте закрывает ffmpeg полной записи, оставшийся от аварийно закрытой программы."""
    if not _ffmpeg_running():
        return
    script = ("Get-CimInstance Win32_Process -Filter \"Name='ffmpeg.exe' OR Name='ClipToolCapture.exe'\" | "
              "Where-Object { $_.CommandLine -like '*ClipTool_rec*' -and "
              "($_.CommandLine -like '*cliptool_wgc*' -or $_.CommandLine -like '*ddagrab*' -or $_.CommandLine -like '*gfxcapture*') } | "
              "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                       capture_output=True, creationflags=0x08000000, timeout=15)
    except Exception:
        pass


def capture_flags(cfg):
    """CREATE_NO_WINDOW + (по настройке) BELOW_NORMAL_PRIORITY_CLASS для процесса записи."""
    flags = 0x08000000
    if cfg.get("ffmpeg_low_priority", True):
        flags |= 0x00004000
    return flags


def _read_config(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("в файле не настройки")
    return data


def closest_video_option(value, options):
    return min(options, key=lambda option: abs(option - value))


def load_config():
    cfg = dict(DEFAULTS)
    bak = CONFIG_PATH.with_name(CONFIG_PATH.name + ".bak")  # последняя копия, которая читалась
    saved, from_main = None, False
    if CONFIG_PATH.exists():
        try:
            saved, from_main = _read_config(CONFIG_PATH), True
        except Exception as e:
            print(f"[!] config.json повреждён ({e}), пробую копию config.json.bak")
            try:  # битый файл не затираем, а откладываем в сторону
                CONFIG_PATH.replace(CONFIG_PATH.with_name(CONFIG_PATH.name + ".broken"))
            except OSError:
                pass
            if bak.exists():
                try:
                    saved = _read_config(bak)
                    print("[~] настройки восстановлены из config.json.bak")
                except Exception:
                    saved = None
            if saved is None:
                print("[!] копии нет, беру настройки по умолчанию (битый файл: config.json.broken)")
    if saved is not None:
        cfg.update(saved)
        # Поддержка старого config.json, где был только числовой monitor_index.
        try:
            if "monitor_mode" not in saved:
                cfg["monitor_mode"] = str(int(saved.get("monitor_index", 0)))
            elif saved.get("monitor_mode") == "Первый":
                cfg["monitor_mode"] = "0"
            elif saved.get("monitor_mode") == "Второй":
                cfg["monitor_mode"] = "1"
            elif saved.get("monitor_mode") == "Оба":
                cfg["monitor_mode"] = "both"
        except (TypeError, ValueError):
            cfg["monitor_mode"] = "0"
    for key, low, high in (
            ("clip_seconds", 5, 1800), ("clip_post_roll_ms", 0, MAX_CLIP_POST_ROLL_MS),
            ("indicator_size", 20, 64), ("indicator_transparency", 0, 90),
            ("indicator_custom_x", 0, 1000), ("indicator_custom_y", 0, 1000),
            ("mic_volume", 0, 200), ("system_volume", 0, 200), ("save_sound_volume", 0, 100)):
        try:
            cfg[key] = max(low, min(high, int(cfg[key])))
        except (TypeError, ValueError, OverflowError):
            cfg[key] = DEFAULTS[key]
    for key, default in DEFAULTS.items():
        if isinstance(default, bool) and not isinstance(cfg[key], bool):
            cfg[key] = {"true": True, "false": False, "1": True, "0": False}.get(
                str(cfg[key]).strip().lower(), default)
    for prefix in ("", "rec_"):
        for name in ("height", "fps", "bitrate_kbps"):
            key = prefix + name
            options = VIDEO_OPTIONS[name]
            if name == "height":
                mode = cfg.get(prefix + "monitor_mode") or cfg["monitor_mode"]
                options = capture_height_options(mode)
            if key == "bitrate_kbps":
                options = [n for n in options if n <= 50000]
            try:
                value = int(cfg[key])
            except (TypeError, ValueError, OverflowError):
                value = DEFAULTS[key]
            cfg[key] = closest_video_option(value, options)
    if not str(cfg.get("save_dir") or "").strip():
        cfg["save_dir"] = DEFAULTS["save_dir"]
    if from_main:  # файл прочитался нормально - запоминаем его как последнюю хорошую копию
        try:
            shutil.copyfile(CONFIG_PATH, bak)
        except OSError:
            pass
    if not from_main or cfg != saved:  # файла нет или он восстановлен - создаём; иначе зря не переписываем
        try:
            write_config(cfg)
        except OSError as exc:
            print(f"[!] Не удалось записать настройки при запуске: {exc}")
    return cfg


def clip_end_at(cfg, pressed_at):
    """Момент конца клипа по часам, которые использует буфер."""
    try:
        delay_ms = int(cfg.get("clip_post_roll_ms", 0))
    except (TypeError, ValueError, OverflowError):
        delay_ms = 0
    return pressed_at + max(0, min(delay_ms, MAX_CLIP_POST_ROLL_MS)) / 1000


def safe_name(name):
    return re.sub(r'[<>:"/\\|?*]', "_", name).strip() or "noname"


class _ClipFolderName(str):
    """The detected title plus its executable identity, only for replay clips."""

    def __new__(cls, title, process):
        obj = super().__new__(cls, title)
        obj.process = os.path.normcase(str(process))
        return obj


def _clip_dir_id(folder):
    try:
        info = folder.stat(follow_symlinks=False)
        if (stat.S_ISDIR(info.st_mode) and info.st_ino
                and not (getattr(info, "st_file_attributes", 0)
                         & stat.FILE_ATTRIBUTE_REPARSE_POINT)):
            return [info.st_dev, info.st_ino, getattr(info, "st_birthtime_ns", 0)]
    except OSError:
        pass
    return None


def _clip_folder_route(root, game):
    """Find a previously used directory, even if its name was changed."""
    default = root / game
    if not isinstance(game, _ClipFolderName):
        return default, None, {}
    prefix = os.path.normcase(str(root.absolute())) + "|"
    key = prefix + game.process
    routes = _read_clip_routes(DATA)
    if key not in routes and not FROZEN and os.environ.get("APPDATA"):
        # A source run may share the same clip library with the installed app.
        saved = _read_clip_routes(Path(os.environ["APPDATA"]) / "ClipTool")
        if key in saved:
            routes[key] = saved[key]
    entry = routes.get(key)
    if entry is None and Path(game.process).stem in DEFAULTS["games"]:
        # Moving a Steam installation can change the full executable path.
        matches = [route for path, route in routes.items()
                   if path.startswith(prefix) and Path(path[len(prefix):]).name == Path(game.process).name]
        if len(matches) == 1:
            entry = matches[0]
    if isinstance(entry, dict):
        name, identity = entry.get("name"), entry.get("id")
        if (isinstance(name, str) and name not in ("", ".", "..")
                and Path(name).name == name and isinstance(identity, list)
                and len(identity) == 3 and all(type(value) is int for value in identity)
                and identity[1] > 0):
            previous = root / name
            if _clip_dir_id(previous) == identity:
                return previous, key, routes
            try:
                for candidate in root.iterdir():
                    if _clip_dir_id(candidate) == identity:
                        return candidate, key, routes
            except OSError:
                pass
    return default, key, routes


def _read_clip_routes(directory):
    try:
        routes = json.loads((directory / "clip-folders.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return routes if isinstance(routes, dict) else {}


def _remember_clip_folder(folder, key, routes):
    if key is None:
        return
    identity = _clip_dir_id(folder)
    if identity is None:
        return
    entry = {"name": folder.name, "id": identity}
    if routes.get(key) == entry:
        return
    routes[key] = entry
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                         dir=DATA, prefix=".clip-folders-",
                                         suffix=".tmp", delete=False) as file:
            temp = Path(file.name)
            json.dump(routes, file, ensure_ascii=False)
        os.replace(temp, DATA / "clip-folders.json")
    except OSError as exc:
        print(f"[!] Не удалось запомнить папку клипа: {exc}")
    finally:
        if temp is not None:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass


def foreground_game(cfg, *, for_clip=False):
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
        def identified(name):
            title = safe_name(name)
            return _ClipFolderName(title, path) if for_clip else title

        if exe in cfg["games"]:
            return identified(cfg["games"][exe])
        parts = path.parts
        low = [p.lower() for p in parts]
        if "steamapps" in low and "common" in low:
            i = low.index("common")
            if i + 1 < len(parts):
                return identified(parts[i + 1])
        return unknown
    except Exception:
        return unknown


def seg_index(path):
    return int(path.stem.split("_")[1])


def single_capture_size(native_width, native_height, height):
    if native_width * 3 == native_height * 4:
        # Match fullscreen 4:3 stretched to a widescreen display.
        return 2 * round(height * 8 / 9), height
    target_h = height if height < 1080 else min(height, native_height) // 2 * 2
    target_w = max(2, 2 * ((native_width * target_h + native_height) // (2 * native_height)))
    return target_w, target_h


def _multi_layout(selected, rects, height):
    # Keep each display's aspect ratio and relative desktop arrangement.
    valid_rects = [rects.get(i) for i in selected]
    if all(valid_rects):
        mixed_orientation = len({w < h for _, _, w, h in valid_rects}) > 1
        if mixed_orientation or any(w * 3 == h * 4 for _, _, w, h in valid_rects):
            # Size each tile independently. Repack along the desktop axis so
            # old offsets cannot leave gaps or overlap a stretched display.
            sizes = [single_capture_size(w, h, height) for _, _, w, h in valid_rects]
            positions = [[0, 0] for _ in sizes]
            for axis in (0, 1):
                order = sorted(range(len(sizes)), key=lambda i: valid_rects[i][axis])
                for n, i in enumerate(order):
                    start = valid_rects[i][axis]
                    positions[i][axis] = max((positions[j][axis] + sizes[j][axis]
                        for j in order[:n] if valid_rects[j][axis] + valid_rects[j][axis+2] <= start),
                        default=0)
            positions = list(map(tuple, positions))
            return sizes, positions
        max_h = max(r[3] for r in valid_rects)
        scale_factor = height / max_h
        def scaled(value):
            return round(value * scale_factor / 2) * 2

        lefts = {r[0] for r in valid_rects}
        tops = {r[1] for r in valid_rects}
        min_x, min_y = min(lefts), min(tops)
        sizes, positions = [], []
        for x, y, w, h in valid_rects:
            left, top = scaled(x - min_x), scaled(y - min_y)
            # Round shared edges just once. Independently rounding each width
            # can introduce a gap or overlap and force an unnecessary black fill.
            sw = scaled(x + w - min_x) - left if x + w in lefts else scaled(w)
            sh = scaled(y + h - min_y) - top if y + h in tops else scaled(h)
            sizes.append((max(2, sw), max(2, sh)))
            positions.append((left, top))
    else:
        sizes = [(0, height) for _ in selected]
        positions = None  # Use FFmpeg's dynamic output-width expressions.

    return sizes, positions


def _multi_encoder(enc_name, sizes, positions):
    """Use NVENC HEVC for canvases that exceed the NVENC H.264 dimension limit."""
    if enc_name == "h264_nvenc" and positions is not None:
        width = max(x + w for (x, _), (w, _) in zip(positions, sizes))
        height = max(y + h for (_, y), (_, h) in zip(positions, sizes))
        if max(width, height) > 4096:
            return "hevc_nvenc"
    return enc_name


def _multi_capture_inputs(selected, rects, fps, height, draw_mouse, *, wgc_monitors=None, dup_frames=False,
                          shared_device=False, tile_format="yuv420p"):
    sizes, positions = _multi_layout(selected, rects, height)
    filters = []
    layout_parts = []
    compact_graph = shared_device and height <= 720
    for n, idx in enumerate(selected):
        sw, sh = sizes[n]
        if wgc_monitors is not None:
            grab = _wgc_grab(wgc_monitors[n], draw_mouse, fps, sw, sh)
            if dup_frames:
                grab += ":dup_frames=1"
            convert = "hwdownload,format=bgra"
            if tile_format == "nv12":
                # The preferred path disables automatic pixel-format conversions.
                convert += ",scale=iw:ih"
            convert += f",format={tile_format}"
            if not compact_graph:
                convert += f",fps={fps}"
        else:
            grab = f"ddagrab=output_idx={idx}:framerate={fps}:draw_mouse={draw_mouse}"
            scale = f"scale={sw}:{sh}" if sw > 0 else f"scale=-2:{height}"
            convert = f"hwdownload,format=bgra,{scale},format=yuv420p"
        filters.append(f"{grab},{convert},setsar=1[v{n}]")
        if positions is not None:
            layout_parts.append(f"{positions[n][0]}_{positions[n][1]}")
        elif n == 0:
            layout_parts.append("0_0")
        else:
            layout_parts.append("+".join(f"w{i}" for i in range(n)) + "_0")
    order = range(len(selected))
    contiguous = positions is not None and _is_contiguous_strip(sizes, positions)
    if tile_format == "nv12" and contiguous:
        horizontal = all(y == positions[0][1] for _, y in positions)
        axis = 0 if horizontal else 1
        order = sorted(order, key=lambda i: positions[i][axis])
        stack = f"{'hstack' if horizontal else 'vstack'}=inputs={len(selected)}"
    else:
        layout = "|".join(layout_parts)
        fill = "" if contiguous else ":fill=black"
        stack = f"xstack=inputs={len(selected)}:layout={layout}{fill}"
    labels = "".join(f"[v{i}]" for i in order)
    cadence = f",fps={fps}" if compact_graph else ""
    filters.append(f"{labels}{stack}{cadence}[vout]")
    # Only the scaled tiles reach the compositor. There are no demuxer queues for raw frames.
    return ["-filter_complex_threads", "1" if compact_graph else "2",
            "-filter_complex", ";".join(filters), "-map", "[vout]"]


def _is_contiguous_strip(sizes, positions):
    """Cover the output exactly with a horizontal or vertical strip."""
    for axis in (0, 1):
        across = 1 - axis
        if any(pos[across] != 0 or size[across] != sizes[0][across]
               for pos, size in zip(positions, sizes)):
            continue
        end = 0
        for offset, length in sorted((pos[axis], size[axis])
                                     for pos, size in zip(positions, sizes)):
            if offset != end:
                break
            end += length
        else:
            return True
    return False


def build_capture_cmd(ffmpeg, c, enc_name, enc_args, output_args):
    """Build FFmpeg capture command for one or more selected displays."""
    mode = str(c.get("monitor_mode", "0"))
    selected = parse_monitor_selection(mode)
    draw_mouse = 1 if c.get("draw_mouse") else 0
    fps, height = int(c["fps"]), int(c["height"])

    if len(selected) > 1:
        rects = monitor_rects()
        enc_name = _multi_encoder(enc_name, *_multi_layout(selected, rects, height))
        inputs = _multi_capture_inputs(selected, rects, fps, height, draw_mouse)
    else:
        output_idx = selected[0]
        grab = f"ddagrab=output_idx={output_idx}:framerate={fps}:draw_mouse={draw_mouse}"
        # Кадр прямо из видеопамяти (быстро, без нагрузки на процессор) годится, пока монитор
        # не больше нужной высоты. Если монитор больше (1440p, 4K), кадр масштабируется,
        # иначе настройка «высота» не работала бы. Размер неизвестен - ведём себя как раньше.
        native = monitor_rects().get(output_idx)
        native_h = native[3] if native else 0
        direct_failed = any(_direct_capture_key(binary, enc_name, output_idx, native, height, fps, draw_mouse)
                            in _failed_gpu_paths for binary in _capture_binaries(ffmpeg))
        if native and native[2] * 3 == native_h * 4:
            sw, sh = single_capture_size(*native[2:], height)
            vf = f"{grab},hwdownload,format=bgra,scale={sw}:{sh},setsar=1,format=nv12"
        elif height >= 1080 and enc_name in GPU_FRAME_ENCODERS and native_h <= height and not direct_failed:
            vf = grab
        elif height >= 1080:
            vf = (f"{grab},hwdownload,format=bgra,"
                  f"scale=-2:trunc(min(ih\\,{height})/2)*2,format=nv12")
        else:
            vf = f"{grab},hwdownload,format=bgra,scale=-2:{height},format=nv12"
        inputs = ["-f", "lavfi", "-i", vf]

    return _capture_command(ffmpeg, c, enc_name, enc_args, inputs, output_args)


def _capture_command(ffmpeg, c, enc_name, enc_args, inputs, output_args):
    fps = str(int(c["fps"]))
    br = int(c["bitrate_kbps"])
    return [ffmpeg, "-hide_banner", "-loglevel", "warning", "-y", *inputs,
            "-c:v", enc_name, *enc_args,
            "-b:v", f"{br}k", "-maxrate", f"{br}k", "-bufsize", f"{br * 2}k",
            "-r", fps, "-fps_mode:v", "cfr", "-g", fps, "-bf", "0", *output_args]


@lru_cache(maxsize=8)
def _capture_filters(ffmpeg):
    try:
        result = subprocess.run([ffmpeg, "-hide_banner", "-filters"],
                                capture_output=True, text=True, errors="replace",
                                timeout=3, creationflags=0x08000000)
        if result.returncode == 0:
            return set(CAPTURE_FILTER_ROW.findall(result.stdout))
    except (OSError, subprocess.SubprocessError):
        pass
    return set()


@lru_cache(maxsize=8)
def _wgc_supports_dup_frames(ffmpeg):
    try:
        result = subprocess.run([ffmpeg, "-hide_banner", "-h", "filter=gfxcapture"],
                                capture_output=True, text=True, errors="replace",
                                timeout=3, creationflags=0x08000000)
        return bool(re.search(r"^\s*dup_frames\s+<", result.stdout, re.M))
    except (OSError, subprocess.SubprocessError):
        return False


# A single capture may try several paths. Never re-enable one in its retry loop.
# Permanent driver/filter errors are skipped for the lifetime of the process.
_failed_gpu_paths = {}
_gpu_failure_lock = threading.Lock()
_GPU_RETRY_DELAY = 10.0


def _replay_desktop_ready():
    """Only probe when starting/recovering. Never switch to a protected desktop."""
    api = ctypes.WinDLL("user32", use_last_error=True)
    api.OpenInputDesktop.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    api.OpenInputDesktop.restype = wt.HANDLE
    api.CloseDesktop.argtypes = [wt.HANDLE]
    desktop = api.OpenInputDesktop(0, False, 0x0001)  # DESKTOP_READOBJECTS
    if not desktop:
        return ctypes.get_last_error() != 5  # Only wait on ERROR_ACCESS_DENIED.
    api.CloseDesktop(desktop)
    return True


def _temporary_capture_failure(path):
    if path is None:
        return False
    try:
        with open(path, "rb") as stream:
            size = stream.seek(0, os.SEEK_END)
            stream.seek(max(0, size - 16384))
            # Logs may contain several runs. Inspect only the last FFmpeg run.
            tail = stream.read()
            _, header, output = tail.rpartition(b"\n--- ")
    except OSError:
        return False
    if not header and size <= len(tail):
        return False
    errors = (output.partition(b"\n")[2] if header else tail).lower()
    return any(marker in errors for marker in (
        b"desktop duplication access denied", b"dxgi_error_access_lost",
        b"dxgi_error_session_disconnected", b"dxgi_error_not_currently_available",
        b"0x80070005", b"first frame timeout", b"display disconnected", b"display resized",
        b"clock discontinuity", b"887a0026", b"887a0028", b"887a0022",
        b"dxgi_error_device_removed", b"dxgi_error_device_reset", b"dxgi_error_device_hung",
        b"887a0005", b"887a0006", b"887a0007", b"monitor geometry failed",
    ))


def retry_temporary_gpu_paths():
    """Reconsider expired paths on a fresh session or a recovery after downtime."""
    with _gpu_failure_lock:
        now = time.monotonic()
        for key, retry_at in list(_failed_gpu_paths.items()):
            if retry_at is not None and now >= retry_at:
                del _failed_gpu_paths[key]


def _capture_binaries(ffmpeg):
    bundled = BASE / CAPTURE_FFMPEG_DIR / "ffmpeg.exe"
    if bundled.is_file() and str(bundled) != str(ffmpeg):
        return ffmpeg, str(bundled)
    return (ffmpeg,)


def _direct_capture_key(binary, enc_name, idx, native, height, fps, draw):
    return str(binary), enc_name, idx, native, height, fps, draw, "DXGI/D3D11 direct"


def _monitor_handle(rect):
    """Match the selected physical monitor without assuming WGC and DXGI share indices."""
    x, y, width, height = rect
    try:
        monitor_from_point = user32.MonitorFromPoint
        monitor_from_point.argtypes = [wt.POINT, wt.DWORD]
        monitor_from_point.restype = wt.HMONITOR
        monitor = monitor_from_point(wt.POINT(x + width // 2, y + height // 2), 0)
        if not monitor:
            return None

        class MonitorInfo(ctypes.Structure):
            _fields_ = [("size", wt.DWORD), ("monitor", wt.RECT),
                        ("work", wt.RECT), ("flags", wt.DWORD)]

        info = MonitorInfo()
        info.size = ctypes.sizeof(info)
        get_monitor_info = user32.GetMonitorInfoW
        get_monitor_info.argtypes = [wt.HMONITOR, ctypes.POINTER(MonitorInfo)]
        get_monitor_info.restype = wt.BOOL
        if get_monitor_info(monitor, ctypes.byref(info)):
            actual = info.monitor
            if (actual.left, actual.top, actual.right, actual.bottom) == (x, y, x + width, y + height):
                return monitor
    except (AttributeError, OSError):
        pass
    return None


def _wgc_grab(monitor, draw, fps, width, height):
    return (f"gfxcapture=hmonitor={monitor}:capture_cursor={draw}:display_border=0:"
            f"max_framerate={fps}:width={width}:height={height}:"
            "resize_mode=scale:scale_mode=bicubic")


def _multi_gpu_inputs(selected, sizes, positions, fps, draw):
    # The GPU compositor copies full-size tiles and cannot rescale them.
    if len(selected) != 2 or positions is None:
        return None
    (x0, y0), (x1, y1) = positions
    (w0, h0), (w1, h1) = sizes
    if x0 < x1 + w1 and x1 < x0 + w0 and y0 < y1 + h1 and y1 < y0 + h0:
        return None
    if max(x0 + w0, x1 + w1, y0 + h0, y1 + h1) > 16384:
        return None
    # DXGI sources in this graph are polled in turn. At high FPS the two waits
    # can leave the encoder with mostly duplicates. A 1 ms polling interval
    # avoids those waits while the output cadence stays at the requested FPS.
    poll_fps = 1000 if fps > 60 else fps
    sources = [f"ddagrab=output_idx={idx}:framerate={poll_fps}:draw_mouse={draw}:output_fmt=bgra[m{i}]"
               for i, idx in enumerate(selected)]
    composite = f"[m0][m1]cliptool_d3d11_stack=x0={x0}:y0={y0}:x1={x1}:y1={y1}[vout]"
    return ["-init_hw_device", "d3d11va=cliptool_multi", "-filter_hw_device", "cliptool_multi",
            "-filter_complex", ";".join([*sources, composite]), "-map", "[vout]"]


def _build_multi_capture_cmd(ffmpeg, cfg, enc_name, enc_args, output, selected):
    rects = monitor_rects()
    geometry = tuple(rects.get(idx) for idx in selected)
    height, fps = int(cfg["height"]), int(cfg["fps"])
    draw = int(bool(cfg.get("draw_mouse")))
    binary = BASE / MULTI_GPU_FFMPEG_DIR / "ffmpeg.exe"
    sizes, positions = _multi_layout(selected, rects, height)
    enc_name = _multi_encoder(enc_name, sizes, positions)
    if (len(selected) == 2 and enc_name in GPU_FRAME_ENCODERS and binary.is_file()
            and all(rect is not None and size == rect[2:]
                    for size, rect in zip(sizes, geometry))):
        # A screen with no recent desktop change can delay the initial probe.
        # Retry once with the sources opened in the opposite order; keep tile positions.
        for reverse in (False, True):
            order = slice(None, None, -1 if reverse else 1)
            route = "DXGI/D3D11 GPU stack" + (" (alternate startup order)" if reverse else "")
            key = str(binary), enc_name, tuple(selected[order]), geometry[order], height, fps, draw, route
            if key not in _failed_gpu_paths:
                inputs = _multi_gpu_inputs(selected[order], sizes[order], positions[order], fps, draw)
                if inputs is not None:
                    return _capture_command(str(binary), cfg, enc_name, enc_args, inputs, output), key

    if (positions is not None and any(size != rect[2:] for size, rect in zip(sizes, geometry))
            and os.environ.get("CLIPTOOL_CAPTURE_BACKEND", "").lower() != "dxgi"
            and "gfxcapture" in _capture_filters(ffmpeg)):
        monitors = tuple(_monitor_handle(rect) for rect in geometry)
        if all(monitors):
            # Reuse the driver's device and allocations across WGC sources.
            # Separate devices still work when a shared device cannot capture every output.
            shared_device = ["-init_hw_device", "d3d11va=cliptool_scaled",
                             "-filter_hw_device", "cliptool_scaled"]
            routes = [
                (shared_device, "yuv420p", "WGC multi / shared D3D11 scale + YUV420 stack"),
                ([], "yuv420p", "WGC multi / D3D11 scale + YUV420 stack"),
            ]
            if height == 720 and enc_name in ("h264_nvenc", "hevc_nvenc"):
                routes.insert(0, (shared_device, "nv12", "WGC multi / shared D3D11 scale + NV12 stack"))
            for device, tile_format, route in routes:
                key = str(ffmpeg), enc_name, tuple(selected), geometry, height, fps, draw, route
                if key not in _failed_gpu_paths:
                    inputs = _multi_capture_inputs(selected, rects, fps, height, draw,
                                                   wgc_monitors=monitors,
                                                   dup_frames=_wgc_supports_dup_frames(ffmpeg),
                                                   shared_device=bool(device), tile_format=tile_format)
                    pixel_format = ["-pix_fmt", "+nv12"] if tile_format == "nv12" else []
                    return _capture_command(ffmpeg, cfg, enc_name, enc_args + pixel_format,
                                            device + inputs, output), key

    return None, None


def build_gpu_capture_cmd(ffmpeg, c, enc_name, enc_args, output_args):
    """Select a GPU path and provide a key for trying the next route on failure."""
    if os.environ.get("CLIPTOOL_GPU_CAPTURE") == "0":
        return None, None
    import capture_wgc
    try:
        candidate, key = capture_wgc.build(sys.modules[__name__], c, enc_name, enc_args, output_args)
        if candidate:
            return candidate, key
    except (OSError, ValueError, TypeError, IndexError, KeyError, ArithmeticError):
        pass
    selected = parse_monitor_selection(str(c.get("monitor_mode", "0")))
    if len(selected) > 1:
        return _build_multi_capture_cmd(ffmpeg, c, enc_name, enc_args, output_args, selected)
    if enc_name not in (*GPU_FRAME_ENCODERS, "h264_qsv"):
        return None, None
    idx = selected[0]
    native = monitor_rects().get(idx)
    if not native or min(native[2:]) < 2:
        return None, None

    height, fps = int(c["height"]), int(c["fps"])
    draw = int(bool(c.get("draw_mouse")))
    binaries = _capture_binaries(ffmpeg)
    native_width, native_height = native[2:]
    target_w, target_h = single_capture_size(native_width, native_height, height)
    grab = f"ddagrab=output_idx={idx}:framerate={fps}:draw_mouse={draw}"

    direct = enc_name in GPU_FRAME_ENCODERS and (target_w, target_h) == (native_width, native_height)
    if direct:
        compact = BASE / MULTI_GPU_FFMPEG_DIR / "ffmpeg.exe"
        route = "DXGI/D3D11 direct (compact FFmpeg)"
        key = (str(compact), enc_name, idx, native, height, fps, draw, route)
        if compact.is_file() and key not in _failed_gpu_paths:
            inputs = ["-init_hw_device", "d3d11va=cliptool_single", "-filter_hw_device", "cliptool_single",
                      "-filter_complex", f"{grab}:output_fmt=bgra[vout]", "-map", "[vout]"]
            return _capture_command(str(compact), c, enc_name, enc_args, inputs, output_args), key

    filters = {binary: _capture_filters(binary) for binary in binaries}
    candidates = []
    if direct:
        for binary in binaries:
            key = _direct_capture_key(binary, enc_name, idx, native, height, fps, draw)
            if "ddagrab" in filters[binary] and key not in _failed_gpu_paths:
                inputs = ["-f", "lavfi", "-i", grab]
                return _capture_command(binary, c, enc_name, enc_args, inputs, output_args), key
    if enc_name == "h264_qsv":
        graph = (f"{grab},hwmap=derive_device=qsv:mode=read+direct,format=qsv,"
                 f"vpp_qsv=w={target_w}:h={target_h}:format=nv12")
        candidates.append(("DXGI/QSV", {"ddagrab", "hwmap", "vpp_qsv"}, graph))
    else:
        if enc_name == "h264_nvenc" and any("gfxcapture" in f for f in filters.values()):
            monitor = _monitor_handle(native)
            if monitor:
                # The WGC source scales with D3D11 and passes hardware RGB frames
                # directly to NVENC. The fps filter normalizes capture timestamps.
                wgc = _wgc_grab(monitor, draw, fps, target_w, target_h)
                candidates.append(("WGC/D3D11", {"gfxcapture", "fps"}, wgc))
        scale = f"{grab},scale_d3d11=width={target_w}:height={target_h}:format=nv12"
        candidates.append(("DXGI/D3D11 NV12", {"ddagrab", "scale_d3d11"}, scale))
        if os.environ.get("CLIPTOOL_CAPTURE_BACKEND", "").lower() == "dxgi":
            candidates.reverse()

    for route, required, graph in candidates:
        for binary in binaries:
            if not required <= filters[binary]:
                continue
            key = (str(binary), enc_name, idx, native, height, fps, draw, route)
            if key not in _failed_gpu_paths:
                selected_graph = graph
                if route == "WGC/D3D11":
                    if _wgc_supports_dup_frames(binary):
                        selected_graph += ":dup_frames=1"
                    selected_graph += f",fps={fps}"
                if native_width * 3 == native_height * 4:
                    selected_graph += ",setsar=1"
                inputs = ["-filter_complex", f"{selected_graph}[vout]", "-map", "[vout]"]
                return _capture_command(binary, c, enc_name, enc_args, inputs, output_args), key
    return None, None


def _read_capture_progress(proc):
    """Drain FFmpeg's status pipe even when the diagnostics window is closed."""
    report = {}
    try:
        with proc.stdout as pipe:
            for raw in pipe:
                key, _, value = raw.decode("ascii", "ignore").strip().partition("=")
                if key == "progress":
                    # Replace the snapshot as one object. No history or log on disk.
                    proc.capture_report = (time.monotonic(), report)
                    report = {}
                elif key in ("fps", "frame", "dup_frames", "drop_frames"):
                    report[key] = value
    except (OSError, ValueError):
        pass


def launch_capture(cmd, log, cfg):
    """One bounded progress snapshot per second from the actual capture process."""
    proc = subprocess.Popen(
        [cmd[0], "-stats_period", "1", "-progress", "pipe:1", "-nostats", *cmd[1:]],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, creationflags=capture_flags(cfg))
    try:
        threading.Thread(target=_read_capture_progress, args=(proc,), daemon=True).start()
    except RuntimeError:
        # Never leave a running encoder blocked on a pipe without a reader.
        proc.kill()
        proc.wait()
        proc.stdout.close()
        proc.stdin.close()
        return subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=log, stderr=log,
                                creationflags=capture_flags(cfg))
    return proc


def capture_log_line(cmd, gpu_path):
    encoder = cmd[cmd.index("-c:v") + 1]
    if gpu_path is not None:
        route = gpu_path[-1]
    elif any("xstack=inputs=" in arg for arg in cmd):
        route = "DXGI multi / YUV420 stack"
    elif any("hwdownload" in arg for arg in cmd):
        route = "DXGI + CPU copy/scale"
    else:
        route = "DXGI/D3D11 direct"
    graph = " ; ".join(arg for arg in cmd if arg.startswith(("ddagrab=", "gfxcapture=", "cliptool_wgc=")))
    fps = cmd[cmd.index("-r") + 1]
    bitrate = cmd[cmd.index("-b:v") + 1]
    return f"{route} | {encoder} | {fps} fps, {bitrate} | {cmd[0]} | {graph}"


def disable_gpu_capture(key, log=print, *, failure_log=None):
    if key is not None:
        temporary = _temporary_capture_failure(failure_log)
        with _gpu_failure_lock:
            _failed_gpu_paths[key] = time.monotonic() + _GPU_RETRY_DELAY if temporary else None
        log(f"[~] {key[-1]} недоступен, пробую следующий тракт захвата")


def require_space(folder, needed=0):
    """Keep a small safety margin. Some network shares don't report free space."""
    try:
        free = shutil.disk_usage(folder).free
    except OSError:
        return
    mib = 1024 ** 2
    if free < needed + 128 * mib:
        raise OSError(f"Недостаточно места на диске {Path(folder).anchor} "
                      f"(свободно {free // mib} МБ, нужно около {128 + int(needed // mib)} МБ).")


def publish_video(pending, out):
    """Both paths are on the same volume. Windows rename never replaces an existing file."""
    destination = out
    suffix = 2
    while True:
        try:
            pending.rename(destination)
            return destination
        except FileExistsError:
            destination = out.with_stem(f"{out.stem} ({suffix})")
            suffix += 1


class Recorder:
    def __init__(self, cfg, ffmpeg, audio):
        self.cfg = cfg
        self.ffmpeg = ffmpeg
        self.audio = audio
        self.proc = None
        self.stop_flag = False
        self._stop_requested = threading.Event()
        self._retries = 0
        self._retried_encoders = False
        self.save_lock = threading.Lock()
        self.last_clip_end = None  # позиция первого ещё не сохранённого кадра
        self.last_save_warning = self.last_save_error = self.capture_error = ""
        self.started = 0.0
        self.quick_fails = 0
        self.encoders = usable_encoders(ffmpeg)
        self.enc_i = capture_encoder_index(self.encoders, cfg.get("video_encoder"))
        self.encoder_confirmed = False  # ещё не проверили, что текущий кодировщик реально работает
        # --- готовые сегменты (из списка, который пишет сам ffmpeg) ---
        self.list_lock = threading.Lock()
        self.finished = {}            # номер сегмента -> (путь, начало, конец, mtime)
        self.list_pos = 0             # сколько байт списка уже прочитано
        self.segment_scan_at = 0.0
        self.legacy_list = False      # список недоступен: считаем готовыми все, кроме новейшего
        self.offsets = deque(maxlen=10)  # (время файла - конец сегмента): привязка видео к часам
        self.progress_at = time.monotonic()  # время последнего закрытого сегмента
        self.had_segments = False
        self.stalled = False
        self.launches = 0
        self.gpu_path = None
        self.prune_at = 0.0
        self.latest_segment = -1
        self.next_cleanup_segment = 0
        self.cleanup_retry = set()
        self.keep_segments = max(1, int(cfg["clip_seconds"] / SEG_SECONDS)) + 4
        self.capture_fps = cfg["fps"]
        self.profile_buffer = os.environ.get("CLIPTOOL_PROFILE") == "1"
        self.pin_from = None          # сегменты с этого номера не удаляем: из них идёт склейка
        # waiting - нет доступа к рабочему столу, starting - готовлю буфер,
        # recording - пишется, restarting - восстановление,
        # error - рабочего способа записи нет, stopped - остановлено
        self.capture_state = "starting"

    def build_cmd(self):
        enc_name, enc_args = self.encoders[self.enc_i]
        output = self.segment_output_args()
        gpu_cmd, self.gpu_path = build_gpu_capture_cmd(
            self.ffmpeg, self.cfg, enc_name, enc_args, output)
        return gpu_cmd or build_capture_cmd(self.ffmpeg, self.cfg, enc_name, enc_args, output)

    @staticmethod
    def segment_output_args():
        return ["-f", "segment", "-segment_time", str(SEG_SECONDS),
                "-segment_format", "mpegts",
                "-segment_list", str(SEG_LIST), "-segment_list_type", "csv",
                "-segment_list_flags", "+live", str(BUF / "seg_%06d.ts")]

    def start_ffmpeg(self):
        try:
            self._start_ffmpeg()
        except OSError as exc:
            self.capture_error = str(exc)
            self.capture_state = "error"
            self.stop_flag = True
            print(f"[!] Не удалось запустить повтор: {exc}")

    def _start_ffmpeg(self):
        if self.stop_flag:
            return
        if not _replay_desktop_ready():
            self.capture_state = "waiting"
            return
        # На перезапуске уже дождались выхода своего процесса в keeper.
        if self.launches == 0:
            kill_old_ffmpeg()
        # буфер стираем только когда из него не собирается клип
        with self.save_lock:
            if self.stop_flag:
                return
            if self.launches == 0:
                retry_temporary_gpu_paths()
            self.last_clip_end = None
            self.started = time.time()
            self.capture_state = "starting" if self.launches == 0 else "restarting"
            self.launches += 1
            BUF.mkdir(parents=True, exist_ok=True)
            for f in BUF.glob("*"):
                try:
                    f.unlink()
                except Exception:
                    pass
            require_space(BUF)
            with self.list_lock:
                self.finished.clear()
                self.offsets.clear()
                self.list_pos = 0
                self.segment_scan_at = 0.0
                self.legacy_list = False
                self.latest_segment = -1
                self.next_cleanup_segment = 0
                self.cleanup_retry.clear()
            self.had_segments = False
            self.stalled = False
            try:
                bounded_log = LOG_PATH.stat().st_size < 2_000_000
            except OSError:
                bounded_log = False
            with open(LOG_PATH, "a" if bounded_log else "w", encoding="utf-8", errors="replace") as log:
                while True:
                    cmd = self.build_cmd()
                    diagnostic = capture_log_line(cmd, self.gpu_path)
                    log.write(f"\n--- {datetime.now():%Y-%m-%d %H:%M:%S} {diagnostic} ---\n")
                    log.flush()
                    try:
                        self.proc = launch_capture(cmd, log, self.cfg)
                        import cliptool_recovery
                        cliptool_recovery.bind_encoder(self.proc)
                    except OSError as exc:
                        if self.gpu_path is None:
                            raise
                        log.write(f"Не удалось запустить FFmpeg: {exc}\n")
                        disable_gpu_capture(self.gpu_path)
                    else:
                        break
            self.progress_at = time.monotonic()

    # ---- готовые сегменты ----
    def _register(self, idx, path, start, end, mtime):
        if idx <= self.latest_segment:
            return
        self.latest_segment = idx
        self.finished[idx] = (path, start, end, mtime)
        self.offsets.append(mtime - end)
        self.progress_at = time.monotonic()
        self.had_segments = True
        if idx >= 9:
            self._retries = 0
            self._retried_encoders = False
            self.quick_fails = 0
        if self.capture_state in ("starting", "restarting"):
            self.capture_state = "recording"
        while self.finished:
            oldest = next(iter(self.finished))
            if oldest > idx - self.keep_segments:
                break
            del self.finished[oldest]

    def poll_segments(self):
        """Читает новые строки списка ffmpeg: какие сегменты закрыты. Можно звать из любого потока."""
        with self.list_lock:
            try:
                with open(SEG_LIST, "rb") as f:
                    f.seek(self.list_pos)
                    data = f.read()
            except OSError:
                data = b""
            end = data.rfind(b"\n")
            if end >= 0:
                self.list_pos += end + 1
                text = data[:end + 1].decode("utf-8", errors="replace")
                for row in csv.reader(text.splitlines()):
                    try:
                        name = Path(row[0]).name
                        idx = int(re.search(r"seg_(\d+)\.ts$", name).group(1))
                        start, stop = float(row[1]), float(row[2])
                        path = BUF / name
                        self._register(idx, path, start, stop, path.stat().st_mtime)
                    except Exception:
                        continue  # битая строка или сегмент уже удалён
            now = time.monotonic()
            if now - self.progress_at < SEGMENT_LIST_GRACE_SECONDS or now < self.segment_scan_at:
                return
            self.segment_scan_at = now + SEG_SECONDS
            # A CSV can exist while its updates are delayed. A later TS file
            # confirms that FFmpeg closed earlier ones, even without that list.
            files = sorted((path for path in BUF.glob("seg_*.ts")
                            if re.fullmatch(r"seg_\d+\.ts", path.name)), key=seg_index)
            anchor = self.latest_segment
            base = self.finished[anchor][2] if anchor in self.finished else 0
            for path in files[:-1]:
                idx = seg_index(path)
                if idx <= self.latest_segment:
                    continue
                try:
                    stat = path.stat()
                except OSError:
                    continue
                if stat.st_size <= 0:
                    continue
                if not self.legacy_list:
                    self.legacy_list = True
                    print("[~] CSV сегментов задерживается, восстанавливаю закрытые файлы в буфере")
                end = base + (idx - anchor) * SEG_SECONDS
                self._register(idx, path, end - SEG_SECONDS, end, stat.st_mtime)

    def keeper(self):
        """Удаляет старые сегменты, переключает кодировщик видео, перезапускает ffmpeg,
        если он упал или завис (жив, но не закрывает сегменты)."""
        keep = self.keep_segments
        profile_started = time.monotonic()
        profile_seconds = 0.0
        profile_polls = profile_prunes = 0
        next_space_check = time.monotonic() + 5
        while not self.stop_flag:
            if self.capture_state == "waiting":
                # Do not burn through the encoder list while Windows is locked.
                if self._stop_requested.wait(1):
                    return
                if _replay_desktop_ready():
                    retry_temporary_gpu_paths()
                    self.start_ffmpeg()
                continue
            if time.monotonic() >= next_space_check:
                next_space_check = time.monotonic() + 5
                try:
                    require_space(BUF)
                except OSError as exc:
                    self.capture_error = str(exc)
                    self.capture_state = "error"
                    self.stop()
                    return
            measured_at = time.perf_counter() if self.profile_buffer else 0
            self.poll_segments()
            if self.profile_buffer:
                profile_seconds += time.perf_counter() - measured_at
                profile_polls += 1
            now = time.time()
            stall_limit = SEGMENT_STALL_SECONDS if self.had_segments else CAPTURE_STARTUP_SECONDS
            if self.proc and self.proc.poll() is not None:
                if self.stop_flag:
                    return
                if not _replay_desktop_ready():
                    self.capture_state = "waiting"
                    continue
                # A sleep, mode switch or driver reset invalidates even a working
                # D3D device. Rebuild it before demoting the route for the session.
                if self._retries < 2 and (self.had_segments or _temporary_capture_failure(LOG_PATH)):
                    self.capture_state = "restarting"
                    delay = (1, 3)[self._retries]
                    self._retries += 1
                    if self._stop_requested.wait(delay):
                        return
                    self.start_ffmpeg()
                    continue
                if self.gpu_path:
                    disable_gpu_capture(self.gpu_path, failure_log=LOG_PATH)
                    self.start_ffmpeg()
                    continue
                # ffmpeg падает сразу после запуска: чаще всего для текущего кодировщика
                # нет подходящей видеокарты - пробуем следующий по списку (AMD/Intel/CPU)
                fast = now - self.started < 8 or (self.stalled and not self.had_segments)
                self.quick_fails = self.quick_fails + 1 if fast else 0
                self.stalled = False
                self.capture_state = "restarting"
                if self.quick_fails >= 3:
                    if self.enc_i + 1 < len(self.encoders):
                        old_name = self.encoders[self.enc_i][0]
                        self.enc_i += 1
                        self.quick_fails = 0
                        self.encoder_confirmed = False
                        print(f"[!] {old_name} не заработал на этом ПК, пробую "
                              f"{self.encoders[self.enc_i][0]}")
                    elif self._retries and not self._retried_encoders:
                        # The desktop/driver may still have been returning while
                        # all encoders failed. Retry once after the GPU cooldown.
                        self._retried_encoders = True
                        if self._stop_requested.wait(_GPU_RETRY_DELAY):
                            return
                        retry_temporary_gpu_paths()
                        self.enc_i = capture_encoder_index(self.encoders, self.cfg.get("video_encoder"))
                        self.quick_fails = 0
                        self.encoder_confirmed = False
                    else:
                        tried = ", ".join(name for name, _ in self.encoders)
                        print(f"[!] Не нашёл рабочий способ кодирования видео (пробовал: {tried}). "
                              f"Подробности в файле {LOG_PATH}")
                        self.capture_state = "error"
                        self.stop_flag = True
                        return
                else:
                    print(f"[!] ffmpeg остановился (код {self.proc.returncode}), смотри {LOG_PATH.name}. Перезапуск через 3 сек")
                    if self._stop_requested.wait(3):
                        return
                if not self.stop_flag:
                    self.start_ffmpeg()
            elif self.proc and time.monotonic() - self.progress_at > stall_limit:
                stage = "первого" if not self.had_segments else "нового"
                message = f"[~] ffmpeg {stall_limit} с не закрывает {stage} сегмента, перезапускаю захват"
                print(message)
                try:
                    with LOG_PATH.open("a", encoding="utf-8") as log:
                        log.write(f"\n{datetime.now():%H:%M:%S} {message}\n")
                except OSError:
                    pass
                self.stalled = True
                self.capture_state = "restarting"
                try:
                    self.proc.kill()
                    self.proc.wait(3)
                except Exception:
                    pass
            elif not self.encoder_confirmed and self.had_segments and now - self.started > 10:
                # кодировщик стабильно работает 10 секунд - запоминаем его на следующий запуск
                self.encoder_confirmed = True
                name = self.encoders[self.enc_i][0]
                if self.cfg.get("video_encoder") != name:
                    save_encoder_choice(name, self.cfg)
            # Closed segments arrive once a second. Cleanup needn't enumerate the
            # entire cache on every watchdog tick, including when a clip pins files.
            monotonic_now = time.monotonic()
            if monotonic_now >= self.prune_at:
                measured_at = time.perf_counter() if self.profile_buffer else 0
                self.prune_at = monotonic_now + SEG_SECONDS
                self._prune_segments(keep)
                if self.profile_buffer:
                    profile_seconds += time.perf_counter() - measured_at
                    profile_prunes += 1
            if self.profile_buffer and monotonic_now - profile_started >= 60:
                print(f"[perf] буфер: {profile_seconds * 1000:.1f} мс за "
                      f"{monotonic_now - profile_started:.1f} с, "
                      f"чтений списка: {profile_polls}, чисток: {profile_prunes}")
                profile_started = monotonic_now
                profile_seconds = 0.0
                profile_polls = profile_prunes = 0
            time.sleep(0.5)

    def _prune_segments(self, keep):
        with self.list_lock:
            # FFmpeg numbers files sequentially. The CSV identifies the newest
            # closed file, so leave the file currently being written alone.
            end = self.latest_segment - keep
            if self.pin_from is not None:
                end = min(end, self.pin_from - 1)
            pending = range(self.next_cleanup_segment, end + 1)
            for index in chain(tuple(self.cleanup_retry), pending):
                if index > end:
                    continue
                try:
                    (BUF / f"seg_{index:06d}.ts").unlink(missing_ok=True)
                except OSError:
                    self.cleanup_retry.add(index)
                else:
                    self.cleanup_retry.discard(index)
            self.next_cleanup_segment = max(self.next_cleanup_segment, end + 1)

    def stop(self):
        self.stop_flag = True
        self._stop_requested.set()
        if self.capture_state != "error":
            self.capture_state = "stopped"
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.stdin.write(b"q")
                self.proc.stdin.flush()
                self.proc.wait(timeout=4)
            except Exception:
                self.proc.kill()

    def add_audio(self, silent, out, end_ts, dur, cfg):
        """Приклеивает звук. Если не вышло, сохраняет клип без звука."""
        try:
            self.audio.mux(
                str(silent), str(out), end_ts - dur, end_ts, ffmpeg=self.ffmpeg,
                mic_volume=cfg["mic_volume"] / 100,
                system_volume=cfg["system_volume"] / 100,
                offset_ms=-cfg["audio_offset_ms"], separate=cfg.get("separate_audio_tracks", False))
        except Exception as e:
            print(f"[!] звук не приклеился ({e}), сохраняю без звука")
            self.last_save_warning = "Не удалось добавить звук."
            try:
                subprocess.run(
                    [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(silent),
                     "-c", "copy", "-movflags", "+faststart", str(out)],
                    creationflags=0x08000000, capture_output=True, check=True)
            except (OSError, subprocess.SubprocessError):
                shutil.copyfile(silent, out)

    def save_clip(self, game, locked=False, *, return_path=False, end_at=None, on_export=None, settings=None):
        """Собирает клип из ГОТОВЫХ сегментов. locked=True: замок save_lock уже взят вызывающим
        (так два нажатия хоткея подряд не запустят два экспорта), а мы его отпускаем."""
        if not locked and not self.save_lock.acquire(blocking=False):
            return False
        self.last_save_warning = self.last_save_error = ""
        try:
            if self.capture_state == "waiting":
                self.last_save_error = "Ожидаю доступа к рабочему столу."
                return False
            cfg = dict(self.cfg if settings is None else settings, fps=self.capture_fps)
            if end_at is None:
                end_at = clip_end_at(cfg, time.time())
            output = self._save_clip(game, end_at, on_export, cfg)
            return output if return_path else bool(output)
        except Exception as e:
            self.last_save_error = str(e)
            print(f"[!] не удалось сохранить клип: {e}")
            return False
        finally:
            with self.list_lock:
                self.pin_from = None
            self.save_lock.release()

    def _clip_snapshot(self, end_at, cfg):
        """Prefer the requested end, retaining recent complete segments if capture stalls."""
        deadline = time.monotonic() + max(end_at - time.time(), 0) + 4
        previous = self.last_clip_end if cfg["continue_from_last_clip"] else None
        fps = cfg["fps"]
        while not self.stop_flag:
            self.poll_segments()
            expired = time.monotonic() >= deadline
            with self.list_lock:
                if self.finished and time.time() >= end_at:
                    offset = statistics.median(self.offsets)
                    latest_end = offset + self.finished[self.latest_segment][2]
                    stalled = self.proc is not None and self.proc.poll() is not None
                    if latest_end >= end_at or ((expired or stalled) and end_at - latest_end <= 4):
                        # Work in the capture timeline. Two clips may share one
                        # source segment while using disjoint ranges of frames.
                        # CSV timestamps have microsecond precision. Remove
                        # epoch subtraction noise before rounding half-frames.
                        end = min(round(round(end_at - offset, 6) * fps) / fps,
                                  self.finished[self.latest_segment][2])
                        start = max(end - cfg["clip_seconds"], previous or 0)
                        if end - start < 0.5 / fps:
                            return None
                        ready = []
                        for i in reversed(self.finished):
                            path, left, right, _ = self.finished[i]
                            if left >= end - 1e-5:
                                continue
                            if right <= start + 1e-5:
                                break
                            if ready and (i != ready[-1] - 1 or
                                          abs(right - self.finished[ready[-1]][1]) > 0.5 / fps):
                                break
                            if not path.exists():
                                break
                            ready.append(i)
                        if ready:
                            self.pin_from = ready[-1]
                            start = max(start, self.finished[ready[-1]][1])
                            return start, end, offset, [self.finished[i] for i in reversed(ready)]
                        break
            if expired:
                break
            time.sleep(0.05)
        return None

    def _save_clip(self, game, end_at, on_export, cfg):
        snapshot = self._clip_snapshot(end_at, cfg)
        if snapshot is None:
            print("[!] нет готового видео до запрошенного конца клипа")
            return False
        start, end, offset, segments = snapshot
        lead = start - segments[0][1]
        end_at = offset + end
        length = end - start
        if length <= 0:
            print("[!] конец клипа раньше доступных кадров")
            return False
        if on_export:
            on_export()
        out_dir, folder_key, folder_routes = _clip_folder_route(Path(cfg["save_dir"]), game)
        out_dir.mkdir(parents=True, exist_ok=True)
        video_bytes = sum(s[0].stat().st_size for s in segments)
        require_space(out_dir, video_bytes)
        out = out_dir / (datetime.now().strftime("%d.%m.%Y %H-%M-%S") + ".mp4")
        lst = BUF / f"list_{int(time.time())}.txt"
        # Without audio, remux once directly to the destination filesystem. With
        # audio, use the same frame interval for the WAV, even without ffprobe.
        has_audio = self.audio is not None and (
            getattr(self.audio, "has_mic", True) or getattr(self.audio, "has_system", True))
        if has_audio:
            require_space(BUF, video_bytes + self.audio.wav_bytes(length))
        if self.audio is not None:
            self.last_save_warning = self.audio.warning(cfg)
        # Keep keyframe preroll for decoding, with negative timestamps hidden
        # by the MP4 edit list. Input seeking would skip to the next keyframe.
        shift = ["-itsoffset", f"{-lead:.6f}"] if lead > 1e-5 else []
        packets = max(1, round((end - segments[0][1]) * cfg["fps"]))
        movflags = [] if has_audio else ["-movflags", "+faststart"]
        with tempfile.TemporaryDirectory(prefix=".cliptool-export-", dir=out_dir) as staging:
            pending = Path(staging) / "clip.mp4"
            silent = BUF / "silent.mp4" if has_audio else pending
            try:
                lst.write_text("".join(f"file '{path.name}'\nduration {right-left:.6f}\n"
                                       for path, left, right, _ in segments), encoding="utf-8")
                result = subprocess.run(
                    [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                     *shift, "-f", "concat", "-safe", "1", "-i", str(lst),
                     "-frames:v", str(packets), "-c", "copy", "-use_editlist", "1",
                     *movflags, str(silent)],
                    creationflags=0x08000000, capture_output=True, text=True)
                if result.returncode != 0:
                    print(f"[!] не удалось склеить клип: {result.stderr.strip()}")
                    return False
                if has_audio:
                    channels = 3 if cfg.get("separate_audio_tracks") else 1
                    require_space(out_dir, silent.stat().st_size + int(length * 21000 * channels))
                    self.add_audio(silent, pending, end_at, length, cfg)
                out = publish_video(pending, out)
            finally:
                for scratch in (lst, silent) if has_audio else (lst,):
                    try:
                        scratch.unlink(missing_ok=True)
                    except OSError as exc:
                        print(f"[!] Не удалось убрать временный файл: {exc}")
        _remember_clip_folder(out_dir, folder_key, folder_routes)
        self.last_clip_end = end
        print(f"[ok] клип сохранён ({length:.3f} сек): {out}")
        return out


def parse_hotkey(text):
    """Строка хоткея из конфига -> (маска модификаторов, код клавиши). См. hotkeys.py."""
    return hotkeys.parse_hotkey(text)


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
        audio.start(mic_name=cfg.get("mic_device") or None,
                    speaker_name=cfg.get("speaker_device") or None)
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
                    end_at = clip_end_at(cfg, time.time())
                    game = foreground_game(cfg, for_clip=True)
                    threading.Thread(target=rec.save_clip, args=(game,), kwargs={"end_at": end_at},
                                     daemon=True).start()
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
