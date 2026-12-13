"""Discover unfinished ClipTool sessions without opening audio devices or decoding video."""
import json
import os
import re
import stat
from pathlib import Path
from dataclasses import dataclass
from datetime import datetime

_SESSION = re.compile(r"\d{8}-\d{6}-[a-z0-9_]{8}")
_PART = re.compile(r"part_(\d{3,})\.ts")
_KNOWN = re.compile(r"part_\d{3,}\.ts|(?:mic|system)(?:\.pcm(?:\.idx)?|_out\.wav)|"
                    r"mux_\d{3,}\.mp4|list\.txt|session\.json(?:\.tmp)?|restored\.txt")
_LEVELS = ("mic_volume", "system_volume")


def bind_encoder(proc):
    """Stop only this recording's FFmpeg if ClipTool exits unexpectedly.

    Windows closes the unnamed job handle on process exit. If the host forbids
    nested jobs, leave the encoder running under its existing supervision.
    """
    if os.name != "nt" or not hasattr(proc, "_handle"):
        return
    import ctypes as ct
    import weakref
    from ctypes import wintypes as wt

    class Limits(ct.Structure):
        _fields_ = [("process_time", ct.c_longlong), ("job_time", ct.c_longlong),
                    ("flags", wt.DWORD), ("min_set", ct.c_size_t), ("max_set", ct.c_size_t),
                    ("processes", wt.DWORD), ("affinity", ct.c_size_t),
                    ("priority", wt.DWORD), ("scheduling", wt.DWORD)]

    class Extended(ct.Structure):
        _fields_ = [("basic", Limits), ("io", ct.c_ulonglong * 6), ("memory", ct.c_size_t * 4)]

    kernel = ct.WinDLL("kernel32")
    create = kernel.CreateJobObjectW
    create.restype = wt.HANDLE
    job = create(None, None)
    if not job:
        return
    handle = wt.HANDLE(job)
    limits = Extended()
    limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if (kernel.SetInformationJobObject(handle, 9, ct.byref(limits), ct.sizeof(limits))
            and kernel.AssignProcessToJobObject(handle, wt.HANDLE(int(proc._handle)))):
        weakref.finalize(proc, kernel.CloseHandle, handle)
    else:
        kernel.CloseHandle(handle)


def checkpoint(folder, game, cfg):
    """Only store the settings needed to rebuild this session, never output paths."""
    data = {"game": game, "separate_audio_tracks": bool(cfg.get("separate_audio_tracks"))}
    for key in (*_LEVELS, "audio_offset_ms"):
        data[key] = cfg.get(key, 0)
    tmp = folder / "session.json.tmp"
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(folder / "session.json")
    except (OSError, ValueError, TypeError):
        # Even without the manifest, the MPEG-TS files can be rescued.
        return False
    return True


def _plain(path, directory=False):
    st = path.lstat()
    test = stat.S_ISDIR if directory else stat.S_ISREG
    reparse = getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    return test(st.st_mode) and not reparse and (directory or st.st_nlink == 1)


@dataclass(frozen=True)
class Session:
    folder: Path
    game: str
    began: datetime
    parts: tuple
    settings: dict
    has_index: bool

    @property
    def size(self):
        return sum(size for _, size, _ in self.parts)

    def validate(self, root):
        if self.folder.parent != root or not _plain(root, True) or inspect_session(self.folder) != self:
            raise OSError("Временные файлы изменились. Повторите попытку после перезапуска ClipTool.")
        # An orphaned encoder or another process may still be writing the last part.
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes as wt
            kernel = ctypes.WinDLL("kernel32")
            create = kernel.CreateFileW
            create.restype = wt.HANDLE
            create.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.LPVOID, wt.DWORD, wt.DWORD, wt.HANDLE]
            handle = create(str(self.parts[-1][0]), 0x80000000, 1, None, 3, 0, None)
            if handle == wt.HANDLE(-1).value:
                raise OSError("Файл записи ещё занят. Закройте его и перезапустите ClipTool.")
            kernel.CloseHandle(wt.HANDLE(handle))


def inspect_session(folder):
    if not _SESSION.fullmatch(folder.name) or not _plain(folder, True):
        return None
    if (folder / "restored.txt").exists():
        return None
    began = datetime.strptime(folder.name[:15], "%Y%m%d-%H%M%S")
    parts = []
    for path in folder.iterdir():
        if not _KNOWN.fullmatch(path.name) or not _plain(path):
            return None
        match = _PART.fullmatch(path.name)
        if match:
            st = path.stat()
            if st.st_size:
                parts.append((path, st.st_size, st.st_mtime))
    if not parts:
        return None
    parts.sort(key=lambda item: int(_PART.fullmatch(item[0].name)[1]))
    data = {}
    manifest = folder / "session.json"
    try:
        if manifest.is_file() and manifest.stat().st_size <= 8192:
            raw = json.loads(manifest.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                data = raw
    except (ValueError, OSError):
        pass
    game = data.get("game")
    if (not isinstance(game, str) or not game or len(game) > 160 or game.endswith((".", " "))
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', game) or re.fullmatch(
                r"(?i)(?:aux|con|prn|nul|com[0-9]|lpt[0-9])(?:\..*)?", game)):
        game = "Восстановленные"
    settings = {}
    for key in (*_LEVELS, "audio_offset_ms"):
        value = data.get(key)
        lo, hi = (0, 200) if key in _LEVELS else (-60000, 60000)
        if type(value) is int and lo <= value <= hi:
            settings[key] = value
    settings["separate_audio_tracks"] = data.get("separate_audio_tracks") is True
    indexed = all(not (folder / (name + ".pcm")).exists() or
                  (folder / (name + ".pcm.idx")).is_file() for name in ("mic", "system"))
    return Session(folder, game, began, tuple(parts), settings, indexed)


def pending(root):
    try:
        if not _plain(root, True):
            return []
        folders = list(root.iterdir())
    except OSError:
        return []
    found = []
    for folder in folders:
        try:
            session = inspect_session(folder)
            if session:
                found.append(session)
        except (ValueError, OSError):
            continue
    return sorted(found, key=lambda s: s.began, reverse=True)
