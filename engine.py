"""
ClipTool: движок записи (звук + видео мгновенного повтора), хоткеи и пресеты.
Вынесено из старого окна на CustomTkinter; используется ClipTool_Qt.pyw.
"""
import ctypes
import ctypes.wintypes as wt
import itertools
import os
import threading
import time

import cliptool as core
import hotkeys
from audio_buffer import AudioBuffer

# при изменении этих настроек перезапускается звук (и видео повтора вместе с ним)
AUDIO_RESTART_KEYS = ("clip_seconds", "mic_device", "speaker_device")
# при изменении этих - только видео мгновенного повтора
VIDEO_RESTART_KEYS = ("height", "fps", "bitrate_kbps", "monitor_mode", "draw_mouse")
DEFAULT_DEVICE = "Системное по умолчанию"
# все горячие клавиши программы: ключ в config.json -> действие
HOTKEY_KEYS = ("hotkey", "toggle_replay_hotkey", "rec_hotkey_start", "rec_hotkey_stop", "rec_hotkey_pause")
HOTKEY_TITLES = {
    "hotkey": "Сохранить клип (мгновенный повтор)",
    "rec_hotkey_start": "Начать запись экрана",
    "rec_hotkey_stop": "Остановить и сохранить запись",
    "rec_hotkey_pause": "Пауза / продолжить запись",
    "toggle_replay_hotkey": "Включить / выключить мгновенный повтор",
}

CUSTOM = "Свои настройки"
PRESETS = {
    "Экономный: 720p, 30 fps": (720, 30, 6000),
    "Стандарт: 1080p, 30 fps": (1080, 30, 10000),
    "Плавный: 1080p, 60 fps": (1080, 60, 15000),
    "Максимум: 1080p, 60 fps, 20 Мбит/с": (1080, 60, 20000),
}
# свои пресеты для полной записи экрана (битрейт выше, FPS обычно ниже)
REC_PRESETS = {
    "Экономный: 720p, 30 fps": (720, 30, 6000),
    "Стандарт: 1080p, 30 fps": (1080, 30, 12000),
    "Плавный: 1080p, 60 fps": (1080, 60, 16000),
    "Максимум: 1440p, 60 fps, 25 Мбит/с": (1440, 60, 25000),
}



def mask_menu_key():
    """Alt+хоткей, нажатый когда активно ОКНО ClipTool: Windows видит «Alt нажали-отпустили»
    и входит в меню окна (модальный режим) - Tk замирает, пока не кликнешь мимо. Лишняя
    «пустая» клавиша между ними (как делает AutoHotkey) этот режим не даёт включиться."""
    try:
        u = ctypes.windll.user32
        pid = wt.DWORD(0)
        u.GetWindowThreadProcessId(u.GetForegroundWindow(), ctypes.byref(pid))
        if pid.value == os.getpid():
            u.keybd_event(0xFF, 0, 0, 0)
            u.keybd_event(0xFF, 0, 2, 0)
    except Exception:
        pass


class Hotkey:
    """Хоткей живёт в своём потоке, чтобы окно не перехватывало его сообщения."""
    _ids = itertools.count(1)

    def __init__(self, text, callback):
        self.keys = hotkeys.parse_keys(text)  # ValueError, если строка непонятная
        if not self.keys or hotkeys.check_keys(self.keys):
            raise ValueError(f"нельзя назначить: {text}")
        self.native = hotkeys.native_hotkey(self.keys)
        self.callback = callback
        self.id = next(Hotkey._ids)
        self.ok = False
        self.ready = threading.Event()
        self.quit = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()
        self.ready.wait(2)

    def run(self):
        user32 = core.user32
        if self.native is None:
            return self.poll(user32)
        mods, vk = self.native
        self.ok = bool(user32.RegisterHotKey(None, self.id, mods | 0x4000, vk))
        self.ready.set()
        if not self.ok:
            return
        msg = wt.MSG()
        fired = False
        was_down = True  # don't trigger the fallback for a chord held at registration
        try:
            while not self.quit.is_set():
                received = False
                while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    if msg.message == 0x0312 and msg.wParam == self.id:  # WM_HOTKEY
                        received = True

                active_mods = 0
                for name, bit in hotkeys.MOD_BITS.items():
                    keys = (0x5B, 0x5C) if name == "win" else (hotkeys.MOD_VK[name],)
                    if any(user32.GetAsyncKeyState(key) & 0x8000 for key in keys):
                        active_mods |= bit
                down = bool(user32.GetAsyncKeyState(vk) & 0x8000) and (active_mods & mods) == mods
                # Some focused games suppress WM_HOTKEY. Match the same modifier
                # set and share the latch so late messages don't repeat the action.
                fallback = down and not was_down and active_mods == mods
                if (received or fallback) and not fired:
                    self.fire()
                    fired = True
                if not down:
                    fired = False
                was_down = down
                self.quit.wait(0.015)
        finally:
            user32.UnregisterHotKey(None, self.id)

    def poll(self, user32):
        """Любые 1-3 клавиши: смотрим, зажаты ли они. Нажатия при этом не перехватываются,
        игра и другие программы получают их как обычно."""
        self.ok = True
        self.ready.set()
        was_down = True  # уже зажатые в момент назначения не считаются
        while not self.quit.is_set():
            down = all(user32.GetAsyncKeyState(vk) & 0x8000 for vk in self.keys)
            if down and not was_down:
                self.fire()
            was_down = down
            time.sleep(0.015)

    def fire(self):
        mask_menu_key()
        try:
            self.callback()
        except Exception as e:
            print(f"[!] ошибка в обработчике горячей клавиши: {e}")

    def stop(self):
        self.quit.set()
        self.thread.join(2)


class Engine:
    """Запись звука и видео мгновенного повтора. Звук и видео включаются отдельно:
    когда повтор выключен и запись экрана не идёт, не работает ни то, ни другое."""

    def __init__(self, cfg, ffmpeg):
        self.cfg = cfg
        self.ffmpeg = ffmpeg
        self.rec = None
        self.audio = None
        self.keeper = None
        self.audio_status = ""

    def start(self, video=True, audio=True):
        if audio or video:  # видео без звука не бывает: клип собирается вместе со звуком
            self.start_audio()
        if video:
            self.start_video()

    def start_audio(self):
        if self.audio is not None:
            return
        self.audio = AudioBuffer(keep_seconds=self.cfg["clip_seconds"] + 30)
        try:
            self.audio.start(mic_name=self.cfg.get("mic_device") or None,
                             speaker_name=self.cfg.get("speaker_device") or None)
        except Exception as e:
            print(f"[!] звук не запустился: {e}")
        self.audio_status = (f"микрофон {'да' if self.audio.has_mic else 'НЕТ'}, "
                             f"звук системы {'да' if self.audio.has_system else 'НЕТ'}")

    def stop_audio(self):
        audio, self.audio = self.audio, None
        if audio is None:
            return
        try:
            audio.stop()
        except Exception as e:
            print(f"[!] ошибка при остановке звука: {e}")
        self.audio_status = "выключен"

    def start_video(self):
        if self.rec is not None:
            return
        self.start_audio()
        self.rec = core.Recorder(self.cfg, self.ffmpeg, self.audio)
        self.rec.start_ffmpeg()
        if self.rec.stop_flag:
            return
        self.keeper = threading.Thread(target=self.rec.keeper, daemon=True)
        self.keeper.start()

    def stop_video(self):
        rec = self.rec
        if rec is None:
            return
        with rec.save_lock:  # дождаться, если сейчас сохраняется клип
            rec.stop()
        if self.keeper:
            self.keeper.join(6)
        self.rec = None
        self.keeper = None

    def stop(self):
        self.stop_video()
        self.stop_audio()

    @property
    def video_running(self):
        return self.rec is not None and not self.rec.stop_flag

    def capture_state(self):
        """off / starting / recording / restarting / error - для окна и значка в трее."""
        rec = self.rec
        return "off" if rec is None else rec.capture_state

    def can_save(self):
        rec = self.rec
        return bool(rec and not rec.stop_flag and not rec.save_lock.locked())

    def save(self, on_start=None):
        """Запускает сохранение клипа. Замок берётся здесь же, до запуска потока, поэтому два
        нажатия хоткея подряд никогда не запустят два экспорта. False - сохранять нечего или
        экспорт уже идёт (тогда ничего не показываем и не проигрываем)."""
        rec = self.rec
        if not rec or rec.stop_flag:
            return False
        if not rec.save_lock.acquire(blocking=False):
            return False
        try:
            game = core.foreground_game(self.cfg)
            if on_start:
                on_start()  # тост «Сохраняю клип...», сигнал и т.п.
            threading.Thread(target=rec.save_clip, args=(game, True), daemon=True).start()
        except Exception:
            rec.save_lock.release()
            raise
        return True
