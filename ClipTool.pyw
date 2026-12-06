r"""
ClipTool, часть 6: запуск без чёрного окна, значок в трее, автозапуск, тёмно-фиолетовый дизайн.
Запуск: двойной щелчок по этому файлу.
Использует cliptool_app.py, cliptool.py и audio_buffer.py из той же папки.
"""
import ctypes
import os
import queue
import sys
import time
import traceback
import winreg
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)  # True, когда запущен собранный ClipTool.exe
if FROZEN:
    DATA = Path(os.environ.get("APPDATA") or Path.home()) / "ClipTool"
else:
    DATA = Path(__file__).resolve().parent
DATA.mkdir(parents=True, exist_ok=True)
APP_LOG = DATA / "cliptool.log"
ICON_PATH = DATA / "cliptool.ico"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "ClipTool"

ACCENT = "#8b5cf6"
PANEL = "#1e1a2b"
TEXT = "#ece8f5"

events = queue.Queue()  # сообщения из других потоков в окно


class Log:
    """Всё, что раньше печаталось в чёрное окно, пишется в cliptool.log."""

    def __init__(self, path):
        self.file = open(path, "w", encoding="utf-8", errors="replace", buffering=1)

    def write(self, text):
        self.file.write(text)
        if text.startswith("[!]"):
            events.put(("error", text[3:].strip()))
        elif text.startswith("[ok]"):
            events.put(("saved", None))
        return len(text)

    def flush(self):
        self.file.flush()


def error_box(text):
    ctypes.windll.user32.MessageBoxW(None, text, "ClipTool", 0x10 | 0x40000)


def autostart_command():
    if FROZEN:
        return f'"{Path(sys.executable).resolve()}" --tray'
    exe = Path(sys.executable)
    windowless = exe.with_name("pythonw.exe")
    if windowless.exists():
        exe = windowless
    return f'"{exe}" "{Path(__file__).resolve()}" --tray'


def autostart_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, RUN_NAME)
        return True
    except OSError:
        return False


def set_autostart(on):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if on:
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, autostart_command())
        elif autostart_enabled():
            winreg.DeleteValue(key, RUN_NAME)


def make_icon_image():
    """Значок: тёмный круг с фиолетовой точкой."""
    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((2, 2, 62, 62), fill=(30, 26, 43, 255))
    draw.ellipse((16, 16, 48, 48), fill=(139, 92, 246, 255))
    return image


def show_toast(root, text="Клип сохранён", ms=2000):
    """Маленькое окошко справа сверху. Не забирает фокус и пропускает клики сквозь себя."""
    import tkinter as tk

    user32 = ctypes.windll.user32
    before = user32.GetForegroundWindow()
    win = tk.Toplevel(root)
    win.withdraw()
    win.overrideredirect(True)
    win.attributes("-topmost", True)
    win.attributes("-alpha", 0.94)
    win.configure(bg=PANEL)
    tk.Frame(win, bg=ACCENT, width=5).pack(side="left", fill="y")
    tk.Label(win, text=text, font=("Segoe UI", 12, "bold"), fg=TEXT, bg=PANEL,
             padx=16, pady=10).pack(side="left")
    win.update_idletasks()
    x = win.winfo_screenwidth() - win.winfo_reqwidth() - 20
    win.geometry(f"+{x}+20")
    hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
    style = user32.GetWindowLongW(hwnd, -20)
    # не активировать, пропускать клики, не показывать на панели задач
    user32.SetWindowLongW(hwnd, -20, style | 0x08000000 | 0x80000 | 0x20 | 0x80)
    win.deiconify()
    if before and user32.GetForegroundWindow() != before:
        user32.SetForegroundWindow(before)
    win.after(ms, win.destroy)


def run():
    # защита от второй копии: она стёрла бы буфер первой
    ctypes.windll.kernel32.CreateMutexW(None, False, "ClipTool_single_instance")
    if ctypes.windll.kernel32.GetLastError() == 183:
        error_box("ClipTool уже запущен. Ищите значок возле часов.")
        return

    sys.stdout = sys.stderr = Log(APP_LOG)

    import customtkinter as ctk
    import pystray

    import cliptool as core
    import cliptool_app

    ffmpeg = core.find_ffmpeg()
    if not ffmpeg:
        error_box("Встроенный FFmpeg не найден. Пересоберите ClipTool через build.bat.")
        return

    from_autostart = "--tray" in sys.argv
    if from_autostart:
        time.sleep(10)  # даём Windows загрузить звук и видеодрайвер

    ctk.set_appearance_mode("dark")
    root = ctk.CTk()
    if from_autostart:
        # CustomTkinter может показать окно через 0,2 сек после создания,
        # поэтому сначала делаем его невидимым, а прячем чуть позже
        root.attributes("-alpha", 0)

        def hide():
            root.withdraw()
            root.attributes("-alpha", 1)

        root.after(1000, hide)

    def callback_error(*exc):
        text = "".join(traceback.format_exception(*exc))
        print(text)
        error_box(text[-1500:])

    root.report_callback_exception = callback_error

    image = make_icon_image()
    try:
        image.save(ICON_PATH, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
        root.after(300, lambda: root.iconbitmap(str(ICON_PATH)))
    except Exception:
        print(traceback.format_exc())

    app = cliptool_app.App(root, core.load_config(), ffmpeg,
                           autostart=(autostart_enabled, set_autostart))
    if autostart_enabled():
        set_autostart(True)  # обновляем путь, если папку или Python переместили

    def tray_toggle_replay(icon_obj=None, item=None):
        events.put(("toggle_replay", None))

    def tray_monitor(mode):
        return lambda icon_obj=None, item=None: events.put(("monitor", mode))

    def tray_preset(name):
        return lambda icon_obj=None, item=None: events.put(("preset", name))

    def tray_volume(name, value):
        return lambda icon_obj=None, item=None: events.put(("volume", (name, value)))

    def build_tray_menu():
        import cliptool_app as app_module
        monitor_items = [
            pystray.MenuItem(
                label_text, tray_monitor(value),
                checked=lambda item, v=value: str(app.cfg.get("monitor_mode", "0")) == v,
                radio=True)
            for label_text, value in core.monitor_options()
        ]
        def current_quality():
            try:
                current = (
                    int(app.cfg["height"]),
                    int(app.cfg["fps"]),
                    int(app.cfg["bitrate_kbps"]),
                )
            except (KeyError, TypeError, ValueError):
                current = None

            selected = next(
                (name for name, values in app_module.PRESETS.items()
                 if values == current),
                None,
            )
            if selected:
                return selected
            if current:
                height, fps, bitrate = current
                return f"Свои параметры: {height}p, {fps} fps, {bitrate} кбит/с"
            return "Параметры не определены"

        graphics_items = [
            pystray.MenuItem(
                name,
                tray_preset(name),
                checked=lambda item, preset=name: current_quality() == preset,
                radio=True,
            )
            for name in app_module.PRESETS
        ]
        graphics_items.append(pystray.MenuItem(
            lambda item: f"Свои настройки... (выбрано: {current_quality()})",
            lambda icon_obj=None, item=None: events.put(("show", None)),
            checked=lambda item: current_quality().startswith("Свои параметры:"),
            radio=True,
        ))
        mic_items = [pystray.MenuItem(f"{v}%", tray_volume("mic_volume", v),
                                      checked=lambda item, x=v: app.cfg.get("mic_volume", 100) == x,
                                      radio=True) for v in (50, 75, 100, 125, 150, 200)]
        system_items = [pystray.MenuItem(f"{v}%", tray_volume("system_volume", v),
                                         checked=lambda item, x=v: app.cfg.get("system_volume", 100) == x,
                                         radio=True) for v in (50, 75, 100, 125, 150, 200)]
        return pystray.Menu(
            pystray.MenuItem(
                "Мгновенный повтор",
                tray_toggle_replay,
                checked=lambda item: bool(app.cfg.get("replay_enabled", True))),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Монитор", pystray.Menu(*monitor_items)),
            pystray.MenuItem("Графика / качество", pystray.Menu(*graphics_items)),
            pystray.MenuItem("Громкость микрофона", pystray.Menu(*mic_items)),
            pystray.MenuItem("Громкость системы", pystray.Menu(*system_items)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Открыть папку клипов",
                             lambda: events.put(("folder", None))),
            pystray.MenuItem("Библиотека клипов",
                             lambda: events.put(("library", None))),
            pystray.MenuItem("Все настройки...", lambda: events.put(("show", None)), default=True),
            pystray.MenuItem("Выход", lambda: events.put(("quit", None))),
        )

    icon = pystray.Icon("ClipTool", image, "ClipTool", menu=build_tray_menu())
    icon.run_detached()

    def show():
        root.deiconify()
        root.lift()
        root.focus_force()

    def poll():
        title = {
            "off": "ClipTool — запись выключена",
            "starting": "ClipTool — подготовка буфера",
            "recording": "ClipTool — идёт запись",
            "restarting": "ClipTool — восстановление записи",
            "error": "ClipTool — ошибка записи",
        }[app.get_capture_state()]
        if icon.title != title:
            icon.title = title
        while not events.empty():
            kind, text = events.get()
            if kind == "show":
                show()
            elif kind == "save":
                app.save_replay()
            elif kind == "toggle_replay":
                app.replay_enabled.set(not app.cfg.get("replay_enabled", True))
                app.toggle_replay()
                icon.update_menu()
            elif kind == "monitor":
                app.apply_tray_monitor(text)
                icon.update_menu()
            elif kind == "preset":
                app.apply_tray_preset(text)
                icon.update_menu()
            elif kind == "volume":
                app.apply_tray_volume(*text)
                icon.update_menu()
            elif kind == "folder":
                import subprocess
                folder = app.cfg.get("save_dir", str(Path.home() / "Videos"))
                folder = Path(folder).expanduser()
                folder.mkdir(parents=True, exist_ok=True)
                os.startfile(folder)
            elif kind == "library":
                show()  # окно настроек тоже показываем - библиотека открывается поверх него
                app.open_library()
            elif kind == "saved":
                try:
                    if not app.cfg["beep_on_save"]:
                        show_toast(root)
                except Exception:
                    print(traceback.format_exc())
            elif kind == "error":
                try:
                    icon.notify(text[:250], "ClipTool: ошибка")
                except Exception:
                    pass
            elif kind == "quit":
                app.close()  # останавливает запись и закрывает окно
                return
        root.after(200, poll)

    root.protocol("WM_DELETE_WINDOW", root.withdraw)  # крестик только прячет окно
    if not (app.hotkey and app.hotkey.ok):
        show()  # хоткей занят: показываем окно с объяснением
    root.after(200, poll)
    try:
        root.mainloop()
    finally:
        app.engine.stop()
        icon.stop()


if __name__ == "__main__":
    try:
        run()
    except Exception:
        details = traceback.format_exc()
        try:
            with open(APP_LOG, "a", encoding="utf-8") as f:
                f.write(details)
        except OSError:
            pass
        error_box("ClipTool не запустился:\n\n" + details[-1500:])
