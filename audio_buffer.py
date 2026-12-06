import collections
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import wave

import numpy as np
import pyaudiowpatch as pyaudio

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class _Source:
    def __init__(self, name, keep_seconds):
        self.name = name
        self.keep = keep_seconds
        self.chunks = collections.deque()
        self.lock = threading.Lock()
        self.rate = 48000
        self.channels = 2
        self.last_end = 0.0
        self.stream = None

    def add(self, data):
        a = np.frombuffer(data, dtype=np.int16).reshape(-1, self.channels).copy()
        dur = len(a) / self.rate
        now = time.time()
        t0 = now - dur
        if abs(t0 - self.last_end) < 0.05:  # убираем дрожание таймера
            t0 = self.last_end
        self.last_end = t0 + dur
        with self.lock:
            self.chunks.append((t0, a))
            limit = now - self.keep
            while self.chunks and self.chunks[0][0] < limit:
                self.chunks.popleft()

    def render(self, start, end):
        n = max(int((end - start) * self.rate), 0)
        out = np.zeros((n, self.channels), dtype=np.int16)
        with self.lock:
            items = list(self.chunks)
        for t0, a in items:
            i0 = int(round((t0 - start) * self.rate))
            s = max(0, -i0)
            e = min(len(a), n - i0)
            if e > s:
                out[i0 + s:i0 + e] = a[s:e]
        return out


class AudioBuffer:
    def __init__(self, keep_seconds=90):
        self.p = None
        self.system = _Source("system", keep_seconds)
        self.mic = _Source("mic", keep_seconds)
        self.has_system = False
        self.has_mic = False

    def _open(self, src, dev):
        src.rate = int(dev["defaultSampleRate"])
        src.channels = int(dev["maxInputChannels"])

        def cb(in_data, frame_count, time_info, status):
            src.add(in_data)
            return (None, pyaudio.paContinue)

        src.stream = self.p.open(
            format=pyaudio.paInt16,
            channels=src.channels,
            rate=src.rate,
            input=True,
            input_device_index=dev["index"],
            frames_per_buffer=1024,
            stream_callback=cb,
        )

    def start(self):
        self.p = pyaudio.PyAudio()
        wasapi = self.p.get_host_api_info_by_type(pyaudio.paWASAPI)
        try:  # системный звук (то, что играет в колонках/наушниках)
            spk = self.p.get_device_info_by_index(wasapi["defaultOutputDevice"])
            if not spk.get("isLoopbackDevice"):
                for lb in self.p.get_loopback_device_info_generator():
                    if spk["name"] in lb["name"]:
                        spk = lb
                        break
            self._open(self.system, spk)
            self.has_system = True
        except Exception as e:
            print("Системный звук не запустился:", e)
        try:  # микрофон по умолчанию
            mic = self.p.get_device_info_by_index(wasapi["defaultInputDevice"])
            self._open(self.mic, mic)
            self.has_mic = True
        except Exception as e:
            print("Микрофон не запустился:", e)

    def stop(self):
        for s in (self.system, self.mic):
            if s.stream:
                try:
                    s.stream.close()
                except Exception as e:
                    print(f"[!] Не удалось закрыть аудиопоток {s.name}: {e}")
                finally:
                    s.stream = None
        if self.p:
            try:
                self.p.terminate()
            except Exception as e:
                print(f"[!] Не удалось закрыть аудиоустройства: {e}")
            finally:
                self.p = None

    @staticmethod
    def _write_wav(path, arr, rate):
        with wave.open(path, "wb") as w:
            w.setnchannels(arr.shape[1])
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(arr.tobytes())

    def dump_wavs(self, folder, start, end):
        """Сохраняет отрезок звука в wav-файлы (для проверки и для склейки)."""
        res = []
        if self.has_system:
            p = os.path.join(folder, "system.wav")
            self._write_wav(p, self.system.render(start, end), self.system.rate)
            res.append(("system", p))
        if self.has_mic:
            p = os.path.join(folder, "mic.wav")
            self._write_wav(p, self.mic.render(start, end), self.mic.rate)
            res.append(("mic", p))
        return res

    def mux(self, video_in, video_out, clip_start, clip_end,
            mic_volume=1.0, system_volume=1.0, offset_ms=0, ffmpeg="ffmpeg"):
        """Берёт видео без звука + звук за [clip_start, clip_end] -> готовый клип."""
        off = offset_ms / 1000.0
        tmp = tempfile.mkdtemp(prefix="cliptool_")
        try:
            tracks = []
            for name, path in self.dump_wavs(tmp, clip_start + off, clip_end + off):
                vol = mic_volume if name == "mic" else system_volume
                tracks.append((path, vol))
            if not tracks:
                shutil.copyfile(video_in, video_out)
                return
            cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", video_in]
            for path, _ in tracks:
                cmd += ["-i", path]
            parts = []
            for i, (_, vol) in enumerate(tracks, start=1):
                parts.append(
                    f"[{i}:a]aresample=48000,"
                    f"aformat=sample_fmts=fltp:channel_layouts=stereo,"
                    f"volume={vol}[a{i}]"
                )
            if len(tracks) == 1:
                parts.append("[a1]alimiter=limit=0.95:level=0:latency=1[aout]")
            else:
                ins = "".join(f"[a{i}]" for i in range(1, len(tracks) + 1))
                parts.append(f"{ins}amix=inputs={len(tracks)}:normalize=0[mixed];[mixed]alimiter=limit=0.95:level=0:latency=1[aout]")
            cmd += ["-filter_complex", ";".join(parts),
                    "-map", "0:v", "-map", "[aout]",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                    "-shortest", "-movflags", "+faststart", video_out]
            result = subprocess.run(cmd, capture_output=True, text=True, errors="replace",
                                    creationflags=NO_WINDOW, timeout=90)
            if result.returncode:
                raise ValueError(result.stderr.strip()[-1000:])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


def probe_duration(path, ffprobe="ffprobe", ffmpeg=None):
    """Длительность файла в секундах. Если ffprobe нет, читает её из вывода ffmpeg."""
    try:
        out = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", path],
            capture_output=True, text=True, creationflags=NO_WINDOW, timeout=15)
        return float(out.stdout.strip())
    except (FileNotFoundError, ValueError):
        if not ffmpeg:
            raise
    out = subprocess.run([ffmpeg, "-hide_banner", "-i", path],
                         capture_output=True, text=True, encoding="utf-8",
                         errors="replace", creationflags=NO_WINDOW, timeout=15)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", out.stderr)
    if not m:
        raise ValueError("не удалось узнать длительность")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


if __name__ == "__main__":
    # Самопроверка: пишем 8 секунд и сохраняем mic.wav и system.wav
    ab = AudioBuffer()
    ab.start()
    print("Говори в микрофон и включи что-нибудь на ПК. Запись 8 секунд...")
    time.sleep(8)
    now = time.time()
    folder = os.path.dirname(os.path.abspath(__file__))
    for name, p in ab.dump_wavs(folder, now - 7, now - 0.5):
        print("Сохранено:", p)
    ab.stop()