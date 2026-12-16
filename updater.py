"""
Обновление ClipTool через GitHub Releases (репозиторий zarekdurka/ClipTool).

Как работает: узнаём последнюю версию -> качаем ClipTool-Setup.exe из релиза ->
программа закрывается, установщик ставится поверх старой версии в тихом режиме
и ClipTool запускается снова.

ВАЖНО: при выпуске новой версии поднимай APP_VERSION ниже (и тег релиза на GitHub
должен быть таким же, например v1.2).
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

APP_VERSION = "2.11"
REPO = "zarekdurka/ClipTool"
ASSET_NAME = "ClipTool-Setup.exe"
API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
HEADERS = {"User-Agent": f"ClipTool/{APP_VERSION}", "Accept": "application/vnd.github+json"}


class UpdateError(Exception):
    pass


def parse_version(text):
    nums = [int(n) for n in re.findall(r"\d+", str(text))[:4]]
    return tuple(nums + [0] * (4 - len(nums)))


def check(timeout=10):
    """None, если стоит последняя версия; иначе словарь с данными новой."""
    try:
        req = urllib.request.Request(API_URL, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        raise UpdateError(f"нет связи с GitHub: {e}")
    tag = data.get("tag_name", "")
    if parse_version(tag) <= parse_version(APP_VERSION):
        return None
    asset = next((a for a in data.get("assets", []) if a.get("name") == ASSET_NAME), None)
    if not asset:
        raise UpdateError(f"в релизе {tag} нет файла {ASSET_NAME}")
    digest = (asset.get("digest") or "")
    return {
        "version": tag.lstrip("vV"),
        "url": asset["browser_download_url"],
        "size": int(asset.get("size") or 0),
        "sha256": digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else "",
        "page": data.get("html_url", ""),
    }


def download(info, progress=None, timeout=30):
    """Качает установщик во временную папку. progress(доля 0..1)."""
    folder = Path(tempfile.gettempdir()) / "ClipTool-update"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / ASSET_NAME
    part = folder / (ASSET_NAME + ".part")
    sha = hashlib.sha256()
    done = 0
    try:
        req = urllib.request.Request(info["url"], headers=HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as r, open(part, "wb") as out:
            total = int(r.headers.get("Content-Length") or info["size"] or 0)
            last = -1
            while True:
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                sha.update(chunk)
                done += len(chunk)
                if progress and total:
                    pct = int(done * 100 / total)
                    if pct != last:  # не чаще раза на процент
                        last = pct
                        progress(done / total)
    except Exception as e:
        part.unlink(missing_ok=True)
        raise UpdateError(f"не удалось скачать: {e}")
    if info["size"] and done != info["size"]:
        part.unlink(missing_ok=True)
        raise UpdateError("файл скачался не полностью, попробуйте ещё раз")
    if info["sha256"] and sha.hexdigest() != info["sha256"]:
        part.unlink(missing_ok=True)
        raise UpdateError("контрольная сумма не совпала, файл повреждён")
    target.unlink(missing_ok=True)
    part.rename(target)
    return target


def needs_admin():
    """True, если ClipTool установлен «для всех» и Windows спросит разрешение."""
    if not getattr(sys, "frozen", False):
        return False
    try:
        import winreg
        key = (r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
               r"\{6F1C1E2B-6C62-4B9B-9B9A-D2C1A1C10007}_is1")
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key, 0,
                                       winreg.KEY_READ | winreg.KEY_WOW64_64KEY))
        return True
    except OSError:
        return False


def install(setup_path):
    """Запускает отдельный скрипт: он дождётся выхода ClipTool, поставит обновление
    в тихом режиме и откроет программу снова. После вызова программа должна закрыться."""
    esc = lambda p: str(p).replace("%", "%%")
    lines = [
        "@echo off",
        "chcp 65001 >nul",
        "ping -n 4 127.0.0.1 >nul",  # пауза ~3 с: ClipTool успевает закрыться
        f'start /wait "" "{esc(setup_path)}" /SILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS',
    ]
    if getattr(sys, "frozen", False):
        # установщик сам запускает новую версию; если установка не началась
        # (например, отказ в окне UAC), поднимаем прежнюю
        lines.append(f'if errorlevel 1 start "" "{esc(sys.executable)}"')
    lines.append(f'del "{esc(setup_path)}"')  # скачанный установщик больше не нужен
    lines.append('del "%~f0"')
    bat = Path(tempfile.gettempdir()) / "ClipTool-update" / "apply_update.bat"
    bat.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
    # ВАЖНО: DETACHED_PROCESS нельзя сочетать с CREATE_NO_WINDOW - он отменяет его,
    # и cmd.exe открывает свою видимую консоль. Поэтому только CREATE_NO_WINDOW
    # (скрытая консоль, переживает закрытие ClipTool) + скрытое окно в STARTUPINFO.
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0  # SW_HIDE
    subprocess.Popen(
        ["cmd.exe", "/c", str(bat)],
        creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
        startupinfo=si,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        close_fds=True,
    )
