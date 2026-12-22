from array import array
import bisect
import collections
import math
import os
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import time
import wave

import pyaudiowpatch as pyaudio

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class _Spool:
    """Копия звука на диске для длинной записи экрана.

    Обычный буфер держит в памяти только последние секунды, а полная запись может идти
    часами, поэтому для неё звук пишется на диск «сырым» PCM вместе с индексом
    (когда пришёл кусок и где он лежит в файле). Потом нужный отрезок собирается по времени
    тем же способом, что и для клипов. Если диск переполнился, запись звука молча
    прекращается (видео при этом продолжает писаться)."""

    # Small buffered timestamp log for recovering PCM after a crash. A missing
    # index must never interrupt the normal in-memory recording path.
    _HEADER = struct.Struct("<4sII")
    _PACKET = struct.Struct("<dI")

    def _init_offsets(self):
        # Match the <dI timestamps and counts on disk. A long recording can
        # exceed 32 bits of frame offsets even on a 32-bit Windows build.
        self.ts = array("d")
        self.pos = array("Q")
        self.cnt = array("I")
        self.frames = 0

    def __init__(self, path, rate, channels):
        self.path = str(path)
        self.rate = rate
        self.channels = channels
        self.f = open(self.path, "wb", buffering=16384)
        self.index = None
        try:
            self.index = open(self.path + ".idx", "wb", buffering=128)
            self.index.write(self._HEADER.pack(b"CTA1", rate, channels))
            self.index.flush()
        except OSError:
            self._close_index()
        self._init_offsets()
        self.paused = False
        self.failed = False
        self.lock = threading.Lock()

    def _close_index(self):
        index, self.index = self.index, None
        if index is not None:
            try:
                index.close()
            except OSError:
                pass

    @classmethod
    def from_disk(cls, path):
        """Read only complete packets, ignoring a torn tail in either file."""
        path = str(path)
        size = os.path.getsize(path)
        with open(path + ".idx", "rb") as index:
            header = index.read(cls._HEADER.size)
            if len(header) != cls._HEADER.size:
                raise ValueError("Нет заголовка звуковой дорожки")
            magic, rate, channels = cls._HEADER.unpack(header)
            if magic != b"CTA1" or not 8000 <= rate <= 384000 or not 1 <= channels <= 32:
                raise ValueError("Повреждён заголовок звуковой дорожки")
            sp = cls.__new__(cls)
            sp.path, sp.rate, sp.channels = path, rate, channels
            sp.f = sp.index = None
            sp.lock = threading.Lock()
            sp.paused = sp.failed = False
            sp._init_offsets()
            limit = size // (2 * channels)
            while sp.frames < limit:
                packet = index.read(cls._PACKET.size)
                if len(packet) != cls._PACKET.size:
                    break
                stamp, count = cls._PACKET.unpack(packet)
                if (not math.isfinite(stamp) or not 0 < count <= rate
                        or (sp.ts and stamp < sp.ts[-1])):
                    break
                sp.ts.append(stamp)
                sp.pos.append(sp.frames)
                sp.cnt.append(min(count, limit - sp.frames))
                sp.frames += sp.cnt[-1]
            sp.failed = sp.frames < limit
            return sp

    def write(self, t0, pcm, count):
        if self.paused or self.failed or self.f is None:
            return
        try:
            with self.lock:
                if self.f is None:
                    return
                self.f.write(pcm)
                self.ts.append(t0)
                self.pos.append(self.frames)
                self.cnt.append(count)
                self.frames += count
                if self.index is not None:
                    try:
                        self.index.write(self._PACKET.pack(t0, count))
                    except OSError:
                        self._close_index()
        except (OSError, ValueError):
            self.failed = True

    def close(self):
        with self.lock:
            self._close_index()
            if self.f is not None:
                try:
                    self.f.close()
                except OSError:
                    self.failed = True
                self.f = None

    def read(self, start, n):
        """n кадров, начиная с момента start (там, где звука не было, тишина)."""
        import numpy as np

        out = np.zeros((max(n, 0), self.channels), dtype=np.int16)
        if n <= 0:
            return out
        end = start + n / self.rate
        with self.lock:
            if self.f is not None:
                self.f.flush()
            i = bisect.bisect_left(self.ts, start - 0.5)
            j = bisect.bisect_left(self.ts, end)
            if i >= j:
                return out
            items = zip(self.ts[i:j], self.pos[i:j], self.cnt[i:j])
        with open(self.path, "rb") as rf:
            for t0, pos, cnt in items:
                i0 = int(round((t0 - start) * self.rate))
                s = max(0, -i0)
                e = min(cnt, n - i0)
                if e > s:
                    rf.seek((pos + s) * self.channels * 2)
                    buf = rf.read((e - s) * self.channels * 2)
                    got = len(buf) // (self.channels * 2)
                    if got:
                        out[i0 + s:i0 + s + got] = np.frombuffer(
                            buf[:got * self.channels * 2], dtype=np.int16
                        ).reshape(-1, self.channels)
        return out


class _Source:
    def __init__(self, name, keep_seconds):
        self.name = name
        self.keep = keep_seconds
        self.chunks = collections.deque()
        self._buffered_bytes = 0
        self.lock = threading.Lock()
        self.rate = 48000
        self.channels = 2
        self.last_end = 0.0
        self.stream = None
        self.device = None
        self.spool = None  # _Spool, пока идёт полная запись
        self.pa_offsets = collections.deque(maxlen=100)  # времена в порядке прихода
        self.sorted_offsets = []

    def add(self, data, time_info=None):
        # PortAudio delivers immutable bytes, which both buffers can use directly.
        pcm = data if isinstance(data, bytes) else bytes(data)
        frames = len(pcm) // (2 * self.channels)
        if not frames:
            return
        dur = frames / self.rate
        now = time.time()
        adc = time_info.get("input_buffer_adc_time") if time_info else 0.0
        cur = time_info.get("current_time") if time_info else 0.0
        if adc and cur:
            # adc/current_time - метки по часам PortAudio (когда кусок реально пришёл с
            # устройства), а не по моменту, когда питоновский колбэк успел отработать (а это
            # может «дрожать», особенно пока ffmpeg грузит процессор). Расхождение между
            # часами PortAudio и часами Windows сглаживаем медианой по последним замерам -
            # так разовый всплеск задержки не сдвигает звук относительно видео.
            offset = now - cur
            if len(self.pa_offsets) == self.pa_offsets.maxlen:
                oldest = self.pa_offsets.popleft()
                self.sorted_offsets.pop(bisect.bisect_left(self.sorted_offsets, oldest))
            self.pa_offsets.append(offset)
            bisect.insort(self.sorted_offsets, offset)
            count = len(self.sorted_offsets)
            mid = count // 2
            median = self.sorted_offsets[mid]
            if count % 2 == 0:
                median = (self.sorted_offsets[mid - 1] + median) / 2
            t0 = adc + median
        else:
            # устройство/драйвер не отдаёт метки PortAudio - работаем по-старому
            t0 = now - dur
        # A discontinuity after sleep can put a packet far in the future.
        # One such packet at the head must not pin the entire replay history.
        if not now - self.keep <= t0 <= now + 0.05:
            t0 = now - dur
        if abs(t0 - self.last_end) < 0.05:  # убираем дрожание таймера
            t0 = self.last_end
        self.last_end = t0 + dur
        with self.lock:
            # Repeated packets (especially digital silence) share immutable bytes.
            # A full recording reads its own spool, with replay suspended.
            spool = self.spool
            if spool is None:
                if self.chunks and self.chunks[-1][1] == pcm:
                    pcm = self.chunks[-1][1]
                self.chunks.append((t0, pcm))
                self._buffered_bytes += len(pcm)
            limit = now - self.keep
            # Independent of the wall clock, allow one packet of rounding.
            max_bytes = self.keep * self.rate * self.channels * 2 + len(pcm)
            while self.chunks and (self.chunks[0][0] < limit or self._buffered_bytes > max_bytes):
                self._buffered_bytes -= len(self.chunks.popleft()[1])
        if spool is not None:
            spool.write(t0, pcm, frames)

    def render_blocks(self, start, end, block_frames):
        """Render consecutive blocks using one snapshot of the sample timestamps."""
        import numpy as np

        n = max(round((end - start) * self.rate), 0)
        if not n:
            return
        blocks = [[] for _ in range((n + block_frames - 1) // block_frames)]
        with self.lock:
            items = list(self.chunks)
        frame_bytes = self.channels * 2
        for t0, pcm in items:
            i0 = round((t0 - start) * self.rate)
            i1 = min(i0 + len(pcm) // frame_bytes, n)
            left = max(i0, 0)
            if left < i1:
                packet = i0, i1, pcm
                for block in range(left // block_frames, (i1 - 1) // block_frames + 1):
                    blocks[block].append(packet)
        del items
        for index, packets in enumerate(blocks):
            lo = index * block_frames
            hi = min(lo + block_frames, n)
            out = np.zeros((hi - lo, self.channels), dtype=np.int16)
            for i0, i1, pcm in packets:
                left, right = max(lo, i0), min(hi, i1)
                out[left-lo:right-lo] = np.frombuffer(
                    pcm, dtype=np.int16, count=(right-left) * self.channels,
                    offset=(left-i0) * frame_bytes).reshape(-1, self.channels)
            packets.clear()
            yield lo, out


def list_devices():
    """Названия микрофонов и динамиков для выпадающих списков в настройках.

    Возвращает (микрофоны, динамики) - два списка имён устройств, как их
    показывает Windows (микшер громкости). Открывает и сразу закрывает свой
    PyAudio, можно звать из окна настроек в любой момент, не мешая записи.
    """
    mics, speakers = [], []
    p = pyaudio.PyAudio()
    try:
        try:
            wasapi_index = p.get_host_api_info_by_type(pyaudio.paWASAPI)["index"]
        except Exception:
            wasapi_index = None
        seen_mics, seen_speakers = set(), set()
        for i in range(p.get_device_count()):
            try:
                d = p.get_device_info_by_index(i)
            except Exception:
                continue
            if wasapi_index is not None and d.get("hostApi") != wasapi_index:
                continue
            is_loopback = bool(d.get("isLoopbackDevice"))
            name = d.get("name")
            if not name:
                continue
            if is_loopback:
                continue  # это не настоящее устройство, его не показываем для выбора
            if d.get("maxInputChannels", 0) > 0 and name not in seen_mics:
                seen_mics.add(name)
                mics.append(name)
            if d.get("maxOutputChannels", 0) > 0 and name not in seen_speakers:
                seen_speakers.add(name)
                speakers.append(name)
    finally:
        p.terminate()
    return mics, speakers


class AudioBuffer:
    def __init__(self, keep_seconds=90):
        self.p = None
        self.system = _Source("system", keep_seconds)
        self.mic = _Source("mic", keep_seconds)
        self.has_system = False
        self.has_mic = False
        self.fallback = set()
        self._mute = []  # окна (с, по) в секундах, где системный звук вырезается из клипов

    def _open(self, src, dev):
        src.rate = int(dev["defaultSampleRate"])
        src.channels = int(dev["maxInputChannels"])

        def cb(in_data, frame_count, time_info, status):
            src.add(in_data, time_info)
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
        src.device = dict(dev)

    def _find_device(self, wasapi, name, want_input):
        """Устройство с таким именем (не loopback-копия). None, если не нашли -
        тогда start() сам возьмёт то, что в Windows стоит по умолчанию."""
        if not name:
            return None
        for i in range(self.p.get_device_count()):
            try:
                d = self.p.get_device_info_by_index(i)
            except Exception:
                continue
            if d.get("hostApi") != wasapi["index"] or d.get("isLoopbackDevice"):
                continue
            channels = d.get("maxInputChannels" if want_input else "maxOutputChannels", 0)
            if channels > 0 and d.get("name") == name:
                return d
        return None

    def start(self, mic_name=None, speaker_name=None):
        """mic_name/speaker_name - конкретное устройство по имени (как в Windows),
        либо None/"" - тогда берётся то, что в системе стоит по умолчанию, как и
        раньше. Если сохранённое устройство отключили (наушники вынули и т.п.),
        используем устройство по умолчанию и сообщаем о замене."""
        self.p = pyaudio.PyAudio()
        wasapi = self.p.get_host_api_info_by_type(pyaudio.paWASAPI)
        try:  # системный звук (то, что играет в колонках/наушниках)
            spk = self._find_device(wasapi, speaker_name, want_input=False)
            if spk is None:
                if speaker_name:
                    self.fallback.add("system")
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
        try:  # микрофон
            mic = self._find_device(wasapi, mic_name, want_input=True)
            if mic is None:
                if mic_name:
                    self.fallback.add("mic")
                mic = self.p.get_device_info_by_index(wasapi["defaultInputDevice"])
            self._open(self.mic, mic)
            self.has_mic = True
        except Exception as e:
            print("Микрофон не запустился:", e)

    @staticmethod
    def _active(src):
        try:
            return src.stream is not None and src.stream.is_active()
        except (OSError, ValueError, RuntimeError):
            return False

    @staticmethod
    def _close_stream(src):
        stream, src.stream = src.stream, None
        if stream is not None:
            for fn in (stream.stop_stream, stream.close):
                try:
                    fn()
                except (OSError, ValueError, RuntimeError):
                    pass

    def needs_recovery(self):
        return any(src.device and not self._active(src) for src in (self.mic, self.system))

    def recover_streams(self):
        # Keep buffered PCM and the other stream. Never switch to a different input.
        for src in (self.system, self.mic):
            if not src.device or self._active(src) or src.spool is not None:
                continue
            self._close_stream(src)
            try:
                dev = self.p.get_device_info_by_index(src.device["index"])
                if all(dev.get(k) == src.device.get(k) for k in (
                        "name", "hostApi", "defaultSampleRate", "maxInputChannels", "isLoopbackDevice")):
                    src.pa_offsets.clear()
                    src.sorted_offsets.clear()
                    self._open(src, dev)
            except (OSError, ValueError, RuntimeError):
                continue

    def stop(self):
        for src in (self.system, self.mic):
            self._close_stream(src)
        if self.p:
            self.p.terminate()

    def mute_system(self, start, end):
        """Вырезает отрезок из записи системного звука (чтобы в клип не попал писк ClipTool)."""
        now = time.time()
        self._mute = [w for w in self._mute if w[1] > now - max(300, self.system.keep)] + [(start, end)]

    def apply_mute(self, arr, start, rate, *, offset=0, total=None, windows=None):
        """Обнуляет в arr (кадры, каналы) отрезки из mute_system; края сглаживаем."""
        import numpy as np

        limit = offset + len(arr)
        total = limit if total is None else total
        for a, b in self._mute if windows is None else windows:
            i0 = max(int(round((a - start) * rate)), 0)
            i1 = min(int(round((b - start) * rate)), total)
            if i1 <= i0:
                continue
            fade = min(int(0.01 * rate), (i1 - i0) // 2)
            left, right = max(i0, offset), min(i1, limit)
            if left < right:
                arr[left-offset:right-offset] = 0
            left, right = max(i0 - fade, offset), min(i0, limit)
            if left < right:
                ramp = np.linspace(1.0, 0.0, fade, dtype=np.float32)[:, None]
                seg = arr[left-offset:right-offset]
                ramp_start = left - (i0 - fade)
                seg[:] = (seg.astype(np.float32) * ramp[ramp_start:ramp_start + len(seg)]).astype(np.int16)
        return arr

    # ---- запись на диск для полной записи экрана ----
    def wav_bytes(self, seconds):
        return int(seconds * 2 * sum(src.rate * src.channels for src in (self.mic, self.system)
                                     if getattr(self, "has_" + src.name)))

    def warning(self, cfg, spools=None):
        missing, changed = [], []
        for src, label in ((self.mic, "микрофон"), (self.system, "звук системы")):
            if not cfg.get(src.name + "_volume", 100):
                continue
            available = getattr(self, "has_" + src.name)
            if spools is not None:
                sp = spools.get(src.name)
                # WASAPI loopback may receive no packets on a quiet desktop.
                available = sp is not None and not sp.failed and (src is self.system or sp.frames > 0)
            elif available and src.stream is not None:
                try:
                    available = src.stream.is_active()
                except (OSError, ValueError, RuntimeError):
                    available = False
            if not available:
                missing.append(label)
            elif src.name in self.fallback:
                changed.append(label)
        if missing:
            return "Возможна потеря звука: " + ", ".join(missing)
        if changed:
            return "Устройство по умолчанию: " + ", ".join(changed)
        return ""

    @staticmethod
    def recover_spools(folder):
        spools = {}
        missing = []
        for name in ("system", "mic"):
            path = os.path.join(folder, name + ".pcm")
            if not os.path.isfile(path):
                continue
            try:
                sp = _Spool.from_disk(path)
                if sp.frames or name == "system":
                    spools[name] = sp
                if sp.failed or not sp.frames and name == "mic":
                    missing.append(name)
            except (OSError, ValueError):
                missing.append(name)
        return spools, missing

    def start_spool(self, folder):
        """Начинает писать звук на диск. Возвращает {"system": _Spool, "mic": _Spool}."""
        spools = {}
        for name, src, ok in (("system", self.system, self.has_system),
                              ("mic", self.mic, self.has_mic)):
            if ok:
                try:
                    sp = _Spool(os.path.join(folder, f"{name}.pcm"), src.rate, src.channels)
                except OSError:
                    continue
                with src.lock:
                    src.spool = sp
                spools[name] = sp
        return spools

    def release_replay_history(self, spools):
        """Drop only pre-recording packets, after video output is confirmed."""
        for src in (self.system, self.mic):
            sp = spools.get(src.name)
            with src.lock:
                if sp is None or src.spool is not sp or sp.failed or sp.f is None:
                    continue
                old, src.chunks = src.chunks, collections.deque()
                src._buffered_bytes = 0
            # A half-hour buffer can take several audio callbacks' worth of
            # time to free. Yield the GIL between batches outside the audio lock.
            batch = 2048
            while len(old) > batch:
                for _ in range(batch):
                    old.popleft()
                time.sleep(0.0005)
            del old

    def detach_spool(self):
        """Перестаёт писать на диск (уже записанное остаётся в самих _Spool)."""
        for src in (self.system, self.mic):
            with src.lock:
                sp, src.spool = src.spool, None
            if sp is not None:
                sp.close()

    def _write_wav_from_spool(self, name, spool, path, start, end, block_seconds=20):
        """Отрезок [start, end] из диска в wav кусками, чтобы не держать час звука в памяти."""
        total = max(round((end - start) * spool.rate), 0)
        block = int(block_seconds * spool.rate)
        with wave.open(path, "wb") as w:
            w.setnchannels(spool.channels)
            w.setsampwidth(2)
            w.setframerate(spool.rate)
            done = 0
            while done < total:
                n = min(block, total - done)
                t = start + done / spool.rate
                chunk = spool.read(t, n)
                if name == "system":
                    chunk = self.apply_mute(chunk, t, spool.rate)
                w.writeframes(chunk)
                done += n

    def dump_wavs_from_spool(self, folder, spools, start, end):
        res = []
        for name in ("system", "mic"):
            sp = spools.get(name)
            if sp is None:
                continue
            p = os.path.join(folder, f"{name}_out.wav")
            self._write_wav_from_spool(name, sp, p, start, end)
            res.append((name, p))
        return res

    def dump_wavs(self, folder, start, end):
        """Write replay audio in blocks so a long clip needs no full PCM array."""
        res = []
        windows = tuple(w for w in self._mute if w[1] > start and w[0] < end)
        for source, enabled in ((self.system, self.has_system), (self.mic, self.has_mic)):
            if not enabled:
                continue
            path = os.path.join(folder, f"{source.name}.wav")
            total = max(round((end - start) * source.rate), 0)
            with wave.open(path, "wb") as wav:
                wav.setnchannels(source.channels)
                wav.setsampwidth(2)
                wav.setframerate(source.rate)
                wav.setnframes(total)
                for offset, block in source.render_blocks(start, end, 5 * source.rate):
                    if source is self.system:
                        self.apply_mute(block, start, source.rate,
                                        offset=offset, total=total, windows=windows)
                    wav.writeframesraw(block)
            res.append((source.name, path))
        return res

    def mux(self, video_in, video_out, clip_start, clip_end,
            mic_volume=1.0, system_volume=1.0, offset_ms=0, ffmpeg="ffmpeg", separate=False):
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
            self.run_mux(video_in, video_out, tracks, ffmpeg, separate=separate)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    @staticmethod
    def run_mux(video_in, video_out, tracks, ffmpeg="ffmpeg", faststart=False, separate=False):
        """tracks: [(wav-файл, громкость)]. Видео копируется без перекодирования."""
        cmd = [ffmpeg, "-y", "-i", video_in]
        for path, _ in tracks:
            cmd += ["-i", path]
        # Both producers order the inputs as system, microphone. Split after
        # volume adjustment, so a muted track never leaks unmuted audio.
        separate = separate and len(tracks) == 2
        parts = []
        for i, (_, vol) in enumerate(tracks, start=1):
            parts.append(
                f"[{i}:a]aresample=48000,"
                f"aformat=sample_fmts=fltp:channel_layouts=stereo,"
                f"volume={vol}" + (f",asplit=2[a{i}][solo{i}]" if separate else f"[a{i}]")
            )
        if len(tracks) == 1:
            parts.append("[a1]anull[aout]")
        else:
            ins = "".join(f"[a{i}]" for i in range(1, len(tracks) + 1))
            parts.append(f"{ins}amix=inputs={len(tracks)}:normalize=0[aout]")
        # WAV tracks already cover the requested interval. -shortest can discard
        # the last video packet when the audio ends a fraction of a frame earlier.
        cmd += ["-filter_complex", ";".join(parts),
                "-map", "0:v", "-map", "[aout]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "160k"]
        if separate:
            cmd += ["-map", "[solo2]", "-map", "[solo1]"]
            for i, label in enumerate(("Общий звук", "Микрофон", "Игра и система")):
                cmd += [f"-metadata:s:a:{i}", "handler_name=" + label,
                        f"-disposition:a:{i}", "default" if i == 0 else "0"]
        if faststart:
            cmd += ["-movflags", "+faststart"]
        cmd += [video_out]
        subprocess.run(cmd, check=True, creationflags=NO_WINDOW,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def probe_duration(path, ffprobe="ffprobe", ffmpeg=None):
    """Длительность файла в секундах. Если ffprobe нет, читает её из вывода ffmpeg."""
    try:
        out = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", path],
            capture_output=True, text=True, creationflags=NO_WINDOW)
        return float(out.stdout.strip())
    except (FileNotFoundError, ValueError):
        if not ffmpeg:
            raise
    out = subprocess.run([ffmpeg, "-hide_banner", "-i", path],
                         capture_output=True, text=True, encoding="utf-8",
                         errors="replace", creationflags=NO_WINDOW)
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
