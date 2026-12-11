"""Звук «клип сохранён».

- Стандартный звук лежит рядом с программой (applepay.mp3), свой пользователь выбирает
  в настройках: любой файл, который понимает встроенный ffmpeg (mp3, wav, ogg, flac, m4a...).
  Выбранный файл один раз превращается в короткий wav внутри папки настроек, поэтому
  потом он работает, даже если исходник удалили или переименовали.
- Играет на динамиках, выбранных в настройках (иначе на системных по умолчанию),
  с собственной громкостью. Если устройство не открылось, пробуем обычный звук Windows.
- Ни одна ошибка здесь не должна ломать запись: все исключения гасятся и пишутся в лог.
"""
import io
import subprocess
import threading
import time
import wave
from pathlib import Path


NO_WINDOW = 0x08000000
RATE = 48000
MAX_SECONDS = 10          # длиннее обрезаем: это короткий сигнал, а не музыка
MAX_FILE_MB = 100         # огромные файлы даже не пытаемся разбирать
LEAD_SECONDS = 0.05       # небольшой запас на открытие потока перед началом сигнала
TAIL_SECONDS = 0.35       # тишина после, чтобы конец не обрезало при закрытии потока
FILE_TYPES = [("Звуковые файлы", "*.mp3 *.wav *.ogg *.flac *.m4a *.aac *.opus *.wma"),
              ("Все файлы", "*.*")]


class SoundError(Exception):
    """Понятная человеку причина, почему звук не удалось подготовить."""


def convert_to_wav(ffmpeg, src, dst, max_seconds=MAX_SECONDS):
    """Любой звуковой файл -> wav 48 кГц стерео 16 бит, не длиннее max_seconds."""
    src, dst = Path(src), Path(dst)
    if not src.is_file():
        raise SoundError("файл не найден")
    if src.stat().st_size > MAX_FILE_MB * 1024 * 1024:
        raise SoundError(f"файл больше {MAX_FILE_MB} МБ")
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".tmp.wav")
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(src),
           "-vn", "-sn", "-t", str(max_seconds), "-ar", str(RATE), "-ac", "2",
           "-c:a", "pcm_s16le", "-f", "wav", str(tmp)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30,
                           creationflags=NO_WINDOW, encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired) as e:
        raise SoundError(f"не получилось запустить ffmpeg ({e})")
    if r.returncode != 0 or not tmp.is_file() or tmp.stat().st_size < 1000:
        tmp.unlink(missing_ok=True)
        raise SoundError("это не звуковой файл или формат не поддерживается")
    tmp.replace(dst)
    return dst


def read_wav(path):
    """wav (48 кГц, 16 бит, стерео) -> массив int16 формы (кадры, 2)."""
    import numpy as np
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2:
            raise SoundError("неподдерживаемый wav")
        ch = w.getnchannels()
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    if ch == 1:
        data = np.repeat(data, 2)
    elif ch != 2:
        data = data.reshape(-1, ch)[:, :2].reshape(-1)
    return data.reshape(-1, 2)


def _resample(data, src_rate, dst_rate):
    import numpy as np
    if src_rate == dst_rate or len(data) == 0:
        return data
    n = max(1, int(round(len(data) * dst_rate / src_rate)))
    x_old = np.linspace(0.0, 1.0, num=len(data), endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=n, endpoint=False)
    out = np.empty((n, data.shape[1]), dtype=np.float32)
    for c in range(data.shape[1]):
        out[:, c] = np.interp(x_new, x_old, data[:, c].astype(np.float32))
    return out


def prepare_samples(data, volume, src_rate, dst_rate, dst_channels):
    """Громкость + частота + число каналов устройства -> int16 (кадры, каналы)."""
    import numpy as np
    x = data.astype(np.float32) * float(volume)
    x = _resample(x, src_rate, dst_rate)
    x = np.asarray(x, dtype=np.float32)
    if dst_channels == 1:
        x = x.mean(axis=1, keepdims=True)
    elif dst_channels > 2:
        pad = np.zeros((len(x), dst_channels - 2), dtype=np.float32)
        x = np.concatenate([x, pad], axis=1)
    lead = np.zeros((int(dst_rate * LEAD_SECONDS), x.shape[1]), dtype=np.float32)
    tail = np.zeros((int(dst_rate * TAIL_SECONDS), x.shape[1]), dtype=np.float32)
    x = np.concatenate([lead, x, tail], axis=0)
    return np.clip(x, -32768, 32767).astype(np.int16)


class SoundPlayer:
    def __init__(self, ffmpeg, data_dir, default_source, log=print):
        self.ffmpeg = ffmpeg
        self.dir = Path(data_dir) / "sounds"
        self.default_source = Path(default_source) if default_source else None
        self.log = log
        self._cache = (None, None)  # (ключ, массив)
        self._cache_lock = threading.Lock()
        self.last_error = ""  # почему последний play() ничего не сыграл (для окна настроек)

    # ---- файлы ----
    @property
    def custom_path(self):
        return self.dir / "custom.wav"

    @property
    def default_path(self):
        return self.dir / "default.wav"

    def set_custom(self, src):
        """Пользователь выбрал свой файл. Бросает SoundError, если он не подошёл."""
        convert_to_wav(self.ffmpeg, src, self.custom_path)
        self._cache = (None, None)

    def clear_custom(self):
        self.custom_path.unlink(missing_ok=True)
        self._cache = (None, None)

    def _default_wav(self):
        src = self.default_source
        if not src or not src.is_file():
            return None
        dst = self.default_path
        try:
            if not dst.is_file() or dst.stat().st_mtime < src.stat().st_mtime:
                convert_to_wav(self.ffmpeg, src, dst)
            return dst
        except SoundError as e:
            self.log(f"звук по умолчанию не подготовлен: {e}")
            return None

    def active_wav(self, cfg):
        """wav, который сейчас должен играть: свой, если выбран и цел, иначе стандартный."""
        if cfg.get("save_sound_custom") and self.custom_path.is_file():
            return self.custom_path
        return self._default_wav()

    def samples(self, cfg):
        path = self.active_wav(cfg)
        if path is None:
            return None
        key = (str(path), path.stat().st_mtime)
        if self._cache[0] != key:
            self._cache = (key, read_wav(path))
        return self._cache[1]

    # ---- воспроизведение ----
    def warm_up(self, cfg):
        try:
            with self._cache_lock:
                self.samples(cfg)
        except Exception as exc:
            self.log(f"звук не подготовлен: {exc}")

    def play(self, cfg):
        """Запускает звук в отдельном потоке. Возвращает (t_начала, t_конца) - «окно»,
        которое надо вырезать из записи системного звука, либо None, если играть нечего
        (причина в self.last_error). Сигналы можно запускать сколько угодно раз подряд:
        каждый играет в своём потоке и накладывается на предыдущие."""
        self.last_error = ""
        try:
            with self._cache_lock:
                data = self.samples(cfg)
        except Exception as e:
            self.log(f"звук не прочитан: {e}")
            self.last_error = "звуковой файл не читается"
            return None
        if data is None or len(data) == 0:
            self.last_error = "звуковой файл не найден"
            return None
        volume = max(0.0, min(float(cfg.get("save_sound_volume", 70)) / 100.0, 1.5))
        if volume <= 0:
            self.last_error = "громкость сигнала 0"
            return None
        device = cfg.get("speaker_device") or ""
        t0 = time.time()
        threading.Thread(target=self._worker, args=(data, volume, device), daemon=True).start()
        return t0, t0 + LEAD_SECONDS + len(data) / RATE + 0.7

    def _worker(self, data, volume, device):
        try:
            try:
                self._play_wasapi(data, volume, device)
            except Exception as e:
                self.log(f"звук: не открылось выбранное устройство ({e}), играю через Windows")
                self._play_winsound(data, volume)
        except Exception as e:
            self.log(f"звук не воспроизвёлся: {e}")

    @staticmethod
    def _find_output(p, wasapi, name):
        if name:
            for i in range(p.get_device_count()):
                try:
                    d = p.get_device_info_by_index(i)
                except Exception:
                    continue
                if (d.get("hostApi") == wasapi["index"] and not d.get("isLoopbackDevice")
                        and d.get("maxOutputChannels", 0) > 0 and d.get("name") == name):
                    return d
        return p.get_device_info_by_index(wasapi["defaultOutputDevice"])

    def _play_wasapi(self, data, volume, device):
        import pyaudiowpatch as pyaudio
        p = pyaudio.PyAudio()
        try:
            wasapi = p.get_host_api_info_by_type(pyaudio.paWASAPI)
            dev = self._find_output(p, wasapi, device)
            rate = int(dev["defaultSampleRate"])
            channels = max(1, min(int(dev["maxOutputChannels"]), 8))
            pcm = prepare_samples(data, volume, RATE, rate, channels)
            stream = p.open(format=pyaudio.paInt16, channels=channels, rate=rate,
                            output=True, output_device_index=dev["index"])
            try:
                raw = pcm.tobytes()
                step = 2048 * channels * 2
                for i in range(0, len(raw), step):
                    stream.write(raw[i:i + step])
            finally:
                stream.stop_stream()
                stream.close()
        finally:
            p.terminate()

    @staticmethod
    def _play_winsound(data, volume):
        import winsound
        pcm = prepare_samples(data, volume, RATE, RATE, 2)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(pcm.tobytes())
        winsound.PlaySound(buf.getvalue(), winsound.SND_MEMORY)  # синхронно, мы уже в потоке
