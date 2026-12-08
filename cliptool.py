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
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

import hotkeys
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
# ffmpeg сам записывает сюда строку «файл,начало,конец» каждый раз, когда сегмент ЗАКРЫТ и
# готов к склейке. Клип собирается только из таких сегментов (не из недописанного).
SEG_LIST = BUF / "segments.csv"
# если ffmpeg жив, но столько секунд не закрывает ни одного сегмента - он завис, перезапускаем
SEGMENT_STALL_SECONDS = 8
END_CUT = 0.55  # было 1.55, срезало слишком много с конца - уменьшено на 1 секунду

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

# Кодировщики, которым можно отдавать кадр прямо из видеопамяти (без скачивания на процессор).
# NVENC и AMF принимают такие кадры, а libx264 и QSV - нет (у них нужен hwdownload).
GPU_FRAME_ENCODERS = ("h264_nvenc", "h264_amf")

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
    # True: следующий клип начинается с конца предыдущего (без повторов)
    "continue_from_last_clip": True,
    # имя процесса (без .exe, мелкими буквами) -> название папки
    "games": {"cs2": "Counter-Strike 2"},
    # громкость в процентах: 100 как есть, 50 тише, 150 громче
    "mic_volume": 100,
    "system_volume": 100,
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
    "indicator_color": "white",
    "indicator_custom_x": 900,
    "indicator_custom_y": 900,
    # True: ffmpeg получает приоритет «ниже обычного», игре достаётся больше процессора
    "ffmpeg_low_priority": True,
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
        return [0, 1]
    result = []
    for part in value.split(","):
        part = part.strip()
        if part.isdigit() and int(part) not in result:
            result.append(int(part))
    available = {idx for _name, idx in get_monitors()}
    result = [idx for idx in result if idx in available]
    return result or [0]


def monitor_selection_label(value):
    names = {idx: name for name, idx in get_monitors()}
    indices = parse_monitor_selection(value)
    return ", ".join(f"{names.get(i, 'Монитор')} (экран {i + 1})" for i in indices)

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


def write_config(data):
    """Пишет config.json так, чтобы он не мог остаться обрезанным (сбой питания, вылет):
    сначала во временный файл, потом подмена. Если подмена не вышла (файл на секунду занят
    антивирусом или OneDrive), после нескольких попыток пишем напрямую, как раньше."""
    text = json.dumps(data, ensure_ascii=False, indent=2)
    tmp = CONFIG_PATH.with_name(CONFIG_PATH.name + ".tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        for _ in range(4):
            try:
                os.replace(tmp, CONFIG_PATH)
                return
            except PermissionError:
                time.sleep(0.1)
    except OSError:
        pass
    try:
        tmp.unlink(missing_ok=True)
    except OSError:
        pass
    CONFIG_PATH.write_text(text, encoding="utf-8")


def save_encoder_choice(name):
    """Запоминает рабочий кодировщик в config.json, чтобы не перебирать заново."""
    try:
        data = {}
        if CONFIG_PATH.exists():
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        data["video_encoder"] = name
        write_config(data)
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
                if entry.szExeFile.lower() == "ffmpeg.exe":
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
    script = ("Get-CimInstance Win32_Process -Filter \"Name='ffmpeg.exe'\" | "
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
    script = ("Get-CimInstance Win32_Process -Filter \"Name='ffmpeg.exe'\" | "
              "Where-Object { $_.CommandLine -like '*ClipTool_rec*' -and "
              "$_.CommandLine -like '*ddagrab*' } | "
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
    if not str(cfg.get("save_dir") or "").strip():
        cfg["save_dir"] = DEFAULTS["save_dir"]
    if from_main:  # файл прочитался нормально - запоминаем его как последнюю хорошую копию
        try:
            shutil.copyfile(CONFIG_PATH, bak)
        except OSError:
            pass
    if not from_main or cfg != saved:  # файла нет или он восстановлен - создаём; иначе зря не переписываем
        write_config(cfg)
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


def build_capture_cmd(ffmpeg, c, enc_name, enc_args, output_args):
    """Build FFmpeg capture command for one or more selected displays."""
    mode = str(c.get("monitor_mode", "0"))
    selected = parse_monitor_selection(mode)
    draw_mouse = 1 if c.get("draw_mouse") else 0
    fps, height = int(c["fps"]), int(c["height"])
    br = int(c["bitrate_kbps"])

    if len(selected) > 1:
        rects = monitor_rects()
        # Keep each display's aspect ratio and relative desktop arrangement.
        valid_rects = [rects.get(i) for i in selected]
        if all(valid_rects):
            max_h = max(r[3] for r in valid_rects)
            scale_factor = height / max_h
            sizes = []
            for x, y, w, h in valid_rects:
                sw = max(2, int(round(w * scale_factor / 2)) * 2)
                sh = max(2, int(round(h * scale_factor / 2)) * 2)
                sizes.append((sw, sh))
            min_x = min(r[0] for r in valid_rects)
            min_y = min(r[1] for r in valid_rects)
            positions = []
            for r in valid_rects:
                positions.append((int(round((r[0] - min_x) * scale_factor / 2)) * 2,
                                  int(round((r[1] - min_y) * scale_factor / 2)) * 2))
        else:
            sizes = [(0, height) for _ in selected]
            positions = None  # Use FFmpeg's dynamic output-width expressions.

        inputs = []
        filters = []
        layout_parts = []
        for n, idx in enumerate(selected):
            grab = (f"ddagrab=output_idx={idx}:framerate={fps}:draw_mouse={draw_mouse},"
                    f"hwdownload,format=bgra")
            if sizes[n][0] > 0:
                scale = f"scale={sizes[n][0]}:{sizes[n][1]}"
            else:
                scale = f"scale=-2:{height}"
            filters.append(f"[{n}:v]{scale},format=yuv420p[v{n}]")
            inputs.extend(["-f", "lavfi", "-i", grab])
            if positions is not None:
                layout_parts.append(f"{positions[n][0]}_{positions[n][1]}")
            elif n == 0:
                layout_parts.append("0_0")
            else:
                layout_parts.append("+".join(f"w{i}" for i in range(n)) + "_0")
        labels = "".join(f"[v{i}]" for i in range(len(selected)))
        layout = "|".join(layout_parts)
        filters.append(f"{labels}xstack=inputs={len(selected)}:layout={layout}:fill=black[vout]")
        inputs.extend(["-filter_complex", ";".join(filters), "-map", "[vout]"])
    else:
        output_idx = selected[0]
        grab = f"ddagrab=output_idx={output_idx}:framerate={fps}:draw_mouse={draw_mouse}"
        # Кадр прямо из видеопамяти (быстро, без нагрузки на процессор) годится, пока монитор
        # не больше нужной высоты. Если монитор больше (1440p, 4K), кадр масштабируется,
        # иначе настройка «высота» не работала бы. Размер неизвестен - ведём себя как раньше.
        native_h = (monitor_rects().get(output_idx) or (0, 0, 0, 0))[3]
        too_big = native_h > height
        if height >= 1080 and enc_name in GPU_FRAME_ENCODERS and not too_big:
            vf = grab
        elif height >= 1080:
            vf = (f"{grab},hwdownload,format=bgra,"
                  f"scale=-2:trunc(min(ih\\,{height})/2)*2,format=nv12")
        else:
            vf = f"{grab},hwdownload,format=bgra,scale=-2:{height},format=nv12"
        inputs = ["-f", "lavfi", "-i", vf]

    return [ffmpeg, "-hide_banner", "-loglevel", "warning", "-y", *inputs,
            "-c:v", enc_name, *enc_args,
            "-b:v", f"{br}k", "-maxrate", f"{br}k", "-bufsize", f"{br * 2}k",
            "-g", str(fps), "-bf", "0", *output_args]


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
        # --- готовые сегменты (из списка, который пишет сам ffmpeg) ---
        self.list_lock = threading.Lock()
        self.finished = {}            # номер сегмента -> (путь, начало, конец, mtime)
        self.list_pos = 0             # сколько байт списка уже прочитано
        self.list_misses = 0          # сколько раз подряд список не удалось прочитать
        self.legacy_list = False      # список недоступен: считаем готовыми все, кроме новейшего
        self.offsets = deque(maxlen=10)  # (время файла - конец сегмента): привязка видео к часам
        self.progress_at = time.time()   # когда в последний раз закрылся сегмент
        self.had_segments = False
        self.stalled = False
        self.launches = 0
        self.pin_from = None          # сегменты с этого номера не удаляем: из них идёт склейка
        # starting - готовлю буфер, recording - пишется, restarting - восстановление,
        # error - рабочего способа записи нет, stopped - остановлено
        self.capture_state = "starting"

    def build_cmd(self):
        enc_name, enc_args = self.encoders[self.enc_i]
        return build_capture_cmd(self.ffmpeg, self.cfg, enc_name, enc_args,
                                 self.segment_output_args())

    @staticmethod
    def segment_output_args():
        return ["-f", "segment", "-segment_time", str(SEG_SECONDS),
                "-segment_format", "mpegts",
                "-segment_list", str(SEG_LIST), "-segment_list_type", "csv",
                "-segment_list_flags", "+live", str(BUF / "seg_%06d.ts")]

    def start_ffmpeg(self):
        # закрываем свои зависшие ffmpeg от прошлых запусков, иначе они пишут в тот же буфер
        kill_old_ffmpeg()
        # буфер стираем только когда из него не собирается клип
        with self.save_lock:
            if self.stop_flag:
                return
            self.last_index = -1
            self.started = time.time()
            self.capture_state = "starting" if self.launches == 0 else "restarting"
            self.launches += 1
            BUF.mkdir(parents=True, exist_ok=True)
            for f in BUF.glob("*"):
                try:
                    f.unlink()
                except Exception:
                    pass
            with self.list_lock:
                self.finished.clear()
                self.offsets.clear()
                self.list_pos = 0
                self.list_misses = 0
                self.legacy_list = False
            self.had_segments = False
            self.stalled = False
            log = open(LOG_PATH, "w", encoding="utf-8", errors="replace")
            self.proc = subprocess.Popen(
                self.build_cmd(), stdin=subprocess.PIPE, stdout=log, stderr=log,
                creationflags=capture_flags(self.cfg))  # без окна, приоритет ниже обычного
            self.progress_at = time.time()

    # ---- готовые сегменты ----
    def _register(self, idx, path, start, end, mtime):
        self.finished[idx] = (path, start, end, mtime)
        self.offsets.append(mtime - end)
        self.progress_at = time.time()
        self.had_segments = True
        if self.capture_state in ("starting", "restarting"):
            self.capture_state = "recording"
        for old in [i for i in self.finished if i < idx - 400]:
            del self.finished[old]

    def poll_segments(self):
        """Читает новые строки списка ffmpeg: какие сегменты закрыты. Можно звать из любого потока."""
        with self.list_lock:
            try:
                with open(SEG_LIST, "rb") as f:
                    f.seek(self.list_pos)
                    data = f.read()
                self.list_misses = 0
            except OSError:
                data = b""
                self.list_misses += 1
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
            elif self.list_misses >= 20 and not self.legacy_list:
                # список так и не появился (несколько секунд): работаем по старой схеме,
                # «готовы» все сегменты, кроме новейшего (он ещё пишется)
                if len(list(BUF.glob("seg_*.ts"))) >= 3:
                    self.legacy_list = True
                    print("[~] список сегментов ffmpeg недоступен, работаю без него")
            if self.legacy_list:
                files = sorted(BUF.glob("seg_*.ts"))
                for f in files[:-1]:
                    idx = seg_index(f)
                    if idx not in self.finished:
                        try:
                            self._register(idx, f, idx * SEG_SECONDS, (idx + 1) * SEG_SECONDS,
                                           f.stat().st_mtime)
                        except OSError:
                            continue

    def wall_end(self, idx):
        """Когда (по часам компьютера) закончился сегмент: сглаженная привязка видео ко времени."""
        path, start, end, mtime = self.finished[idx]
        if not self.offsets:
            return mtime
        return statistics.median(self.offsets) + end

    def keeper(self):
        """Удаляет старые сегменты, переключает кодировщик видео, перезапускает ffmpeg,
        если он упал или завис (жив, но не закрывает сегменты)."""
        keep = int(self.cfg["clip_seconds"] / SEG_SECONDS) + 4
        while not self.stop_flag:
            self.poll_segments()
            now = time.time()
            if self.proc and self.proc.poll() is not None:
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
                    else:
                        tried = ", ".join(name for name, _ in self.encoders)
                        print(f"[!] Не нашёл рабочий способ кодирования видео (пробовал: {tried}). "
                              f"Подробности в файле {LOG_PATH}")
                        self.capture_state = "error"
                        self.stop_flag = True
                        return
                else:
                    print(f"[!] ffmpeg остановился (код {self.proc.returncode}), смотри {LOG_PATH.name}. Перезапуск через 3 сек")
                    time.sleep(3)
                if not self.stop_flag:
                    self.start_ffmpeg()
            elif self.proc and now - self.progress_at > SEGMENT_STALL_SECONDS:
                # ffmpeg жив, но уже несколько секунд не закрывает сегменты: завис
                print(f"[~] ffmpeg {SEGMENT_STALL_SECONDS} с не выдаёт видео, перезапускаю захват")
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
                    self.cfg["video_encoder"] = name
                    save_encoder_choice(name)
            old = sorted(BUF.glob("seg_*.ts"))[:-keep]
            for f in old:
                if self.pin_from is not None and seg_index(f) >= self.pin_from:
                    continue  # из этих сегментов сейчас собирается клип
                try:
                    f.unlink()
                except Exception:
                    pass
            time.sleep(0.5)

    def stop(self):
        self.stop_flag = True
        if self.capture_state != "error":
            self.capture_state = "stopped"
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
                offset_ms=-self.cfg["audio_offset_ms"])
        except Exception as e:
            print(f"[!] звук не приклеился ({e}), сохраняю без звука")
            shutil.copyfile(silent, out)

    def save_clip(self, game, locked=False, *, return_path=False):
        """Собирает клип из ГОТОВЫХ сегментов. locked=True: замок save_lock уже взят вызывающим
        (так два нажатия хоткея подряд не запустят два экспорта), а мы его отпускаем."""
        if not locked and not self.save_lock.acquire(blocking=False):
            return False
        try:
            output = self._save_clip(game)
            return output if return_path else bool(output)
        except Exception as e:
            print(f"[!] не удалось сохранить клип: {e}")
            return False
        finally:
            self.pin_from = None
            self.save_lock.release()

    def _save_clip(self, game):
        # ждём, пока закроется сегмент с моментом нажатия, чтобы конец не обрезался
        pressed = time.time()
        time.sleep(0.3)
        self.poll_segments()
        current = max((seg_index(f) for f in BUF.glob("seg_*.ts")), default=-1)
        deadline = time.time() + 3
        while time.time() < deadline and current >= 0 and current not in self.finished:
            time.sleep(0.05)
            self.poll_segments()
        with self.list_lock:  # «снимок»: только закрытые сегменты, файлы которых на месте
            ready = sorted(i for i in self.finished
                           if i <= current and self.finished[i][0].exists())
        if self.cfg["continue_from_last_clip"]:
            ready = [i for i in ready if i > self.last_index]
        ready = ready[-int(self.cfg["clip_seconds"] / SEG_SECONDS):]
        if not ready:
            print("[!] нет нового видео с момента прошлого клипа, подожди пару секунд")
            return False
        self.pin_from = ready[0]  # пока идёт склейка, эти сегменты не удаляем
        segs = [self.finished[i][0] for i in ready]
        total = sum(max(self.finished[i][2] - self.finished[i][1], 0.0) for i in ready)
        if total <= 0:
            total = len(ready) * SEG_SECONDS
        seg_end = self.wall_end(ready[-1])  # момент, где кончается последний кусок
        extra = max(seg_end - (pressed + 0.3) + END_CUT, 0)  # лишнее в конце
        end_ts = seg_end - extra
        length = max(total - extra, 0.5)
        print(f"замер: кусков {len(segs)}, после нажатия {seg_end - pressed:.2f}, "
              f"срезаю {extra:.2f}, длина {length:.2f}")
        out_dir = Path(self.cfg["save_dir"]) / game
        out_dir.mkdir(parents=True, exist_ok=True)
        out = out_dir / (datetime.now().strftime("%d.%m.%Y %H-%M-%S") + ".mp4")
        lst = BUF / f"list_{int(time.time())}.txt"
        # апостроф в пути (например, в имени пользователя) надо экранировать для ffmpeg
        lst.write_text("".join("file '{}'\n".format(s.as_posix().replace("'", "'\\''"))
                               for s in segs), encoding="utf-8")
        silent = BUF / "silent.mp4"
        r = subprocess.run(
            [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
             "-f", "concat", "-safe", "0", "-i", str(lst),
             "-t", f"{length:.3f}", "-c", "copy", "-movflags", "+faststart", str(silent)],
            creationflags=0x08000000, capture_output=True, text=True)
        lst.unlink(missing_ok=True)
        if r.returncode != 0:
            print(f"[!] не удалось склеить клип: {r.stderr.strip()}")
            return False
        self.add_audio(silent, out, end_ts)
        silent.unlink(missing_ok=True)
        self.last_index = ready[-1]
        print(f"[ok] клип сохранён ({len(segs)} сек): {out}")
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
