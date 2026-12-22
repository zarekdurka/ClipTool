"""Полная запись экрана (отдельно от мгновенного повтора).

Как это устроено:
- видео пишет отдельный ffmpeg в один файл-кусок (mpegts: он переживает аварийное закрытие,
  в отличие от mp4); та же функция захвата и тот же подбор кодировщика, что у повтора;
- пауза = ffmpeg останавливается, продолжение = новый кусок; в конце куски склеиваются
  без перекодирования;
- звук (микрофон и системный) всё это время пишется на диск (см. _Spool в audio_buffer.py)
  и в конце приклеивается к каждому куску по времени - так же, как к клипам;
- итоговое сохранение идёт в фоновом потоке, поэтому можно сразу снова включить повтор.
Пока идёт запись, мгновенный повтор не работает (это решает окно настроек, см. App).
"""
import shutil
import math
import subprocess
import tempfile
import threading
import time
from datetime import datetime
from contextlib import nullcontext
from pathlib import Path

import cliptool as core
import cliptool_recovery as recovery
from audio_buffer import AudioBuffer, probe_duration

REC_TMP = Path(tempfile.gettempdir()) / "ClipTool_rec"
NO_WINDOW = 0x08000000

IDLE, RECORDING, PAUSED = "idle", "recording", "paused"


def recordings_dir(cfg):
    """Папка для записей: заданная вручную или <папка клипов>\\Записи."""
    custom = str(cfg.get("rec_dir") or "").strip()
    return Path(custom) if custom else Path(cfg["save_dir"]) / "Записи"


def capture_settings(cfg):
    """Настройки захвата для записи: свои качество и FPS, остальное как у повтора."""
    return {
        "height": int(cfg.get("rec_height", 1080)),
        "fps": int(cfg.get("rec_fps", 30)),
        "bitrate_kbps": int(cfg.get("rec_bitrate_kbps", 12000)),
        "monitor_mode": cfg.get("rec_monitor_mode") or cfg.get("monitor_mode", "0"),
        "draw_mouse": cfg.get("draw_mouse", False),
    }


class FullRecorder:
    def __init__(self, cfg, ffmpeg, audio, on_state=None, log=print):
        self.cfg = cfg
        self.ffmpeg = ffmpeg
        self.audio = audio
        self.on_state = on_state or (lambda state, info=None: None)
        self.log = log
        self.lock = threading.RLock()
        self.state = IDLE
        self.finalizing = 0          # сколько записей сейчас досохраняется в фоне
        self.start_error = ""
        self.encoders = core.usable_encoders(ffmpeg)
        self.enc_i = core.capture_encoder_index(self.encoders, cfg.get("video_encoder"))
        self._encoder_geometry = None
        self._reset_session()

    # ---------- состояние ----------
    def _reset_session(self):
        self.session = None
        self.capture_monitor_mode = None
        self.parts = []              # [(путь, момент окончания)]
        self.spools = {}
        self._release_replay_pending = False
        self.proc = None
        self.part_path = None
        self.part_started = 0.0
        self.gpu_path = None
        self.part_progress = 0.0
        self.part_bytes = 0
        self.active_total = 0.0      # сколько секунд запись реально шла (без пауз)
        self.active_since = 0.0
        self.quick_fails = 0
        self.confirmed = False
        self.game = ""
        self.began = None

    def elapsed(self):
        with self.lock:
            extra = time.time() - self.active_since if self.state == RECORDING else 0.0
            return self.active_total + extra

    def _emit(self, state, info=None):
        try:
            self.on_state(state, info or {})
        except Exception as e:
            self.log(f"[rec] ошибка обработчика состояния: {e}")

    # ---------- запуск, пауза, остановка ----------
    def start(self, game):
        with self.lock:
            if self.state != IDLE or self.finalizing:
                return False
            self.start_error = ""
            self._reset_session()
            core.retry_temporary_gpu_paths()
            settings = capture_settings(self.cfg)
            self.capture_monitor_mode = settings["monitor_mode"]
            geometry = settings["height"], self.capture_monitor_mode
            if (self._encoder_geometry is not None and geometry != self._encoder_geometry
                    and self.encoders[self.enc_i][0] == "libx264"):
                self.enc_i = 0
            self._encoder_geometry = geometry
            self.game = game
            self.began = datetime.now()
            try:
                REC_TMP.mkdir(parents=True, exist_ok=True)
                core.require_space(REC_TMP)
                self.session = Path(tempfile.mkdtemp(prefix=self.began.strftime("%Y%m%d-%H%M%S-"),
                                                     dir=REC_TMP))
            except OSError as e:
                self.start_error = str(e)
                self.log(f"[!] не удалось создать временную папку записи: {e}")
                self._reset_session()
                return False
            recovery.checkpoint(self.session, game, self.cfg)
            if self.audio is not None:
                self.spools = self.audio.start_spool(self.session)
                self._release_replay_pending = bool(self.spools)
            if not self._start_part():
                self._discard_session()
                return False
            self.state = RECORDING
            threading.Thread(target=self._watch, args=(self.session,), daemon=True).start()
        self.log(f"[rec] запись началась: {self.game}, {self.encoders[self.enc_i][0]}")
        self._emit(RECORDING)
        return True

    def checkpoint_audio(self):
        with self.lock:
            if self.session and self.state in (RECORDING, PAUSED):
                recovery.checkpoint(self.session, self.game, self.cfg)

    def pause(self):
        with self.lock:
            if self.state != RECORDING:
                return False
            self._finish_part()
            self._spool_paused(True)
            self.state = PAUSED
        self.log("[rec] пауза")
        self._emit(PAUSED)
        return True

    def resume(self):
        with self.lock:
            if self.state != PAUSED:
                return False
            try:
                core.require_space(self.session)
            except OSError as exc:
                self.start_error = str(exc)
                return False
            self.start_error = ""
            self._spool_paused(False)
            if not self._start_part():
                self.log("[!] не удалось продолжить запись после паузы")
                self._spool_paused(True)
                return False
            self.state = RECORDING
        self.log("[rec] продолжение")
        self._emit(RECORDING)
        return True

    def toggle_pause(self):
        return self.pause() if self.state == RECORDING else self.resume()

    def stop(self, *, session_id=None, warning=""):
        """Останавливает запись и в фоне собирает файл. Возвращает поток сохранения или None."""
        with self.lock:
            if self.state == IDLE or (session_id is not None and self.session != session_id):
                return None
            if self.state == RECORDING:
                self._finish_part()
            session, parts, spools = self.session, list(self.parts), self.spools
            game, began, active, audio = self.game, self.began, self.active_total, self.audio
            cfg = dict(self.cfg)
            recovery.checkpoint(session, game, cfg)
            if self.audio is not None:
                self.audio.detach_spool()
            self.state = IDLE
            self.finalizing += 1
            self._reset_session()
        self._emit(IDLE, {"saving": True, "warning": warning})
        t = threading.Thread(target=self._finalize,
                             args=(session, parts, spools, game, began, active, audio, warning, cfg), daemon=True)
        t.start()
        return t

    # ---------- ffmpeg ----------
    def _cmd(self, path):
        name, args = self.encoders[self.enc_i]
        settings = capture_settings(self.cfg)
        if self.capture_monitor_mode is not None:
            settings["monitor_mode"] = self.capture_monitor_mode
        output = ["-f", "mpegts", str(path)]
        cmd, self.gpu_path = core.build_gpu_capture_cmd(self.ffmpeg, settings, name, args, output)
        return cmd or core.build_capture_cmd(self.ffmpeg, settings, name, args, output)

    def _start_part(self):
        path = self.session / f"part_{len(self.parts) + 1:03d}.ts"
        try:
            log_path = core.DATA / "ffmpeg_rec.log"
            big = log_path.exists() and log_path.stat().st_size > 2_000_000
            with open(log_path, "wb" if big else "ab") as log:
                while True:
                    cmd = self._cmd(path)
                    diagnostic = core.capture_log_line(cmd, self.gpu_path)
                    log.write(f"\n--- {datetime.now():%H:%M:%S} {diagnostic} ---\n".encode("utf-8"))
                    log.flush()
                    try:
                        self.proc = core.launch_capture(cmd, log, self.cfg)
                    except OSError as exc:
                        if self.gpu_path is None:
                            raise
                        log.write(f"Не удалось запустить FFmpeg: {exc}\n".encode("utf-8"))
                        core.disable_gpu_capture(self.gpu_path, self.log)
                    else:
                        break
        except OSError as e:
            self.log(f"[!] ffmpeg для записи не запустился: {e}")
            self.proc = None
            return False
        recovery.bind_encoder(self.proc)
        self.part_path = path
        self.part_started = self.active_since = time.time()
        self.part_progress = time.monotonic()
        self.part_bytes = 0
        return True

    def _stop_proc(self):
        proc = self.proc
        if proc is None:
            return
        if proc.poll() is None:
            try:
                proc.stdin.write(b"q")
                proc.stdin.flush()
                proc.wait(timeout=10)
            except Exception:
                try:
                    proc.kill()
                    proc.wait(timeout=5)
                except Exception:
                    pass
        try:
            proc.stdin.close()
        except Exception:
            pass

    def _finish_part(self):
        """Останавливает текущий ffmpeg и запоминает его файл с моментом окончания."""
        if self.proc is None and self.part_path is None:
            return
        self._stop_proc()
        self.proc = None
        self.active_total += max(time.time() - self.active_since, 0.0)
        path = self.part_path
        if path is not None:
            try:
                stat = path.stat()
            except FileNotFoundError:
                pass
            except OSError:
                # Preserve the session if a temporary I/O error persists at export.
                self.parts.append((path, time.time()))
            else:
                if stat.st_size > 0:
                    self.parts.append((path, stat.st_mtime))
        self.part_path = None

    def _spool_paused(self, flag):
        for sp in self.spools.values():
            sp.paused = flag

    def _gpu_part_stalled(self):
        try:
            size = self.part_path.stat().st_size
        except OSError:
            size = 0
        now = time.monotonic()
        if size > self.part_bytes:
            self.part_bytes = size
            self.part_progress = now
        timeout = core.SEGMENT_STALL_SECONDS if self.part_bytes else core.CAPTURE_STARTUP_SECONDS
        return now - self.part_progress > timeout

    def _watch(self, session):
        """Следит за ffmpeg: если он упал, пробует другой кодировщик или перезапускается."""
        next_check = time.monotonic() + 5
        warning = "Захват прервался раньше времени."
        release = None
        while True:
            if release is not None:
                # A long replay can hold hundreds of MiB. Keep pause/stop
                # responsive and check spool identity if the session changed.
                audio, spools = release
                release = None
                audio.release_replay_history(spools)
            time.sleep(0.5)
            with self.lock:
                if self.session != session or self.state == IDLE:
                    return
                if self.state != RECORDING or self.proc is None:
                    continue
                code = self.proc.poll()
                if code is not None or time.monotonic() >= next_check:
                    next_check = time.monotonic() + 5
                    try:
                        core.require_space(session)
                    except OSError:
                        warning = "Запись остановлена. Мало места на диске."
                        break
                stalled = False
                if code is None and (self.gpu_path or self._release_replay_pending):
                    # The same size probe confirms startup even on the CPU path.
                    stalled = self._gpu_part_stalled() and self.gpu_path is not None
                    if self._release_replay_pending and self.part_bytes:
                        self._release_replay_pending = False
                        release = self.audio, self.spools
                if code is None and not stalled:
                    if not self.confirmed and time.time() - self.part_started > 10:
                        self.confirmed = True  # стабильно работает - запоминаем для повтора и записи
                        name = self.encoders[self.enc_i][0]
                        if self.cfg.get("video_encoder") != name:
                            core.save_encoder_choice(name, self.cfg)
                    continue
                lived = time.time() - self.part_started
                if stalled:
                    self.log("[rec] GPU-захват перестал выдавать кадры")
                    try:
                        self.proc.kill()
                    except OSError:
                        pass
                else:
                    self.log(f"[rec] ffmpeg остановился сам (код {code}) через {lived:.0f} с")
                self._finish_part()
                if self.gpu_path:
                    core.disable_gpu_capture(self.gpu_path, self.log, failure_log=core.DATA / "ffmpeg_rec.log")
                    if self._start_part():
                        continue
                    self.log("[!] запись остановилась: ffmpeg не удалось перезапустить")
                    break
                self.quick_fails = self.quick_fails + 1 if lived < 8 else 0
                if self.quick_fails >= 2:
                    if self.enc_i + 1 < len(self.encoders):
                        self.enc_i += 1
                        self.quick_fails = 0
                        self.confirmed = False
                        self.log(f"[rec] пробую кодировщик {self.encoders[self.enc_i][0]}")
                    else:
                        self.log("[!] запись остановилась: ни один способ кодирования не "
                                 f"заработал, подробности в {core.DATA / 'ffmpeg_rec.log'}")
                        broken = True
                        break
                broken = not self._start_part()
                if broken:
                    self.log("[!] запись остановилась: ffmpeg не удалось перезапустить")
                    break
        # аварийное завершение: сохраняем то, что успели записать
        self.stop(session_id=session, warning=warning)

    # ---------- сохранение ----------
    def _discard_session(self):
        if self.audio is not None:
            self.audio.detach_spool()
        session = self.session
        self._reset_session()
        if session:
            shutil.rmtree(session, ignore_errors=True)

    def restore(self, item):
        """Reserve the existing finalization slot before doing disk I/O off the UI thread."""
        with self.lock:
            if self.state != IDLE or self.finalizing or item.folder == self.session:
                return False
            self.finalizing += 1
        cfg = {**self.cfg, **item.settings}
        parts = [(path, mtime) for path, _, mtime in item.parts]
        worker = threading.Thread(target=self._finalize, daemon=True,
                                  args=(item.folder, parts, {}, item.game, item.began, 0,
                                        AudioBuffer(), "", cfg, item))
        try:
            worker.start()
        except RuntimeError:
            with self.lock:
                self.finalizing -= 1
            raise
        return True

    def _mux_part(self, part, out, start, end, spools, session, audio, cfg):
        """Один кусок видео + звук за его время -> mp4 (видео не перекодируется)."""
        if spools and audio is not None:
            off = -float(cfg.get("audio_offset_ms", 0)) / 1000.0
            tracks = []
            try:
                for name, wav in audio.dump_wavs_from_spool(
                        str(session), spools, start + off, end + off):
                    vol = (cfg["mic_volume"] if name == "mic"
                           else cfg["system_volume"]) / 100
                    tracks.append((wav, vol))
                if tracks:
                    AudioBuffer.run_mux(str(part), str(out), tracks, self.ffmpeg,
                                        faststart=True, separate=cfg.get("separate_audio_tracks", False))
                    return True
            except Exception as e:
                self.log(f"[rec] звук не приклеился ({e}), сохраняю этот кусок без звука")
        subprocess.run([self.ffmpeg, "-y", "-i", str(part), "-c", "copy",
                        "-movflags", "+faststart", str(out)],
                       check=True, creationflags=NO_WINDOW,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return False

    def _finalize(self, session, parts, spools, game, began, active, audio, warning="",
                  cfg=None, restoring=None):
        cfg = dict(self.cfg) if cfg is None else cfg
        result = {}
        keep_session = False
        try:
            if restoring:
                restoring.validate(REC_TMP)
                spools, missing = AudioBuffer.recover_spools(session)
                if missing:
                    warning = "Часть звука недоступна. Исходные файлы оставлены на диске."
                    keep_session = True
            if not parts:
                raise RuntimeError("ffmpeg не успел записать ни одного кадра")
            root = recordings_dir(cfg)
            route = core._ClipFolderName(game, "recording:" + str(game))
            out_dir, folder_key, routes = core._clip_folder_route(root, route)
            out_dir.mkdir(parents=True, exist_ok=True)
            out = out_dir / (began.strftime("%d.%m.%Y %H-%M-%S") + ".mp4")
            if restoring:
                out = out.with_stem(out.stem + " (восстановлено)")
            video_bytes = sum(path.stat().st_size for path, _ in parts)
            core.require_space(out_dir, video_bytes)
            if len(parts) > 1:
                core.require_space(session, video_bytes)
            sound_warning = audio.warning(cfg, spools) if audio is not None and not restoring else ""
            scratch = (tempfile.TemporaryDirectory(prefix="restore-", dir=REC_TMP)
                       if restoring else nullcontext(session))
            with scratch as work, tempfile.TemporaryDirectory(prefix=".cliptool-export-", dir=out_dir) as staging:
                work = Path(work)
                pending = Path(staging) / "recording.mp4"
                muxed = []
                for i, (part, end_ts) in enumerate(parts):
                    try:
                        dur = probe_duration(str(part), ffmpeg=self.ffmpeg)
                        if not math.isfinite(dur) or dur <= 0:
                            raise ValueError("Повреждён фрагмент записи")
                    except ValueError:
                        if not restoring:
                            raise
                        keep_session = True
                        warning = "Не все фрагменты удалось прочитать. Исходные файлы сохранены."
                        continue
                    if restoring:
                        active += dur
                    target = pending if len(parts) == 1 else work / f"mux_{i:03d}.mp4"
                    if spools:
                        core.require_space(session, int(dur * sum(
                            sp.rate * sp.channels * 2 for sp in spools.values())))
                    ok = self._mux_part(part, target, end_ts - dur, end_ts, spools, work, audio, cfg)
                    if spools and not ok:
                        sound_warning = "Не удалось добавить звук к части записи."
                        keep_session = True
                    muxed.append(target)
                if not muxed:
                    raise ValueError("Не найдено целых фрагментов видео")
                if len(muxed) == 1 and muxed[0] != pending:
                    shutil.copyfile(muxed[0], pending)
                if len(muxed) > 1:
                    core.require_space(out_dir, sum(m.stat().st_size for m in muxed))
                    lst = work / "list.txt"
                    lst.write_text("".join(f"file '{m.name}'\n" for m in muxed), encoding="utf-8")
                    subprocess.run([self.ffmpeg, "-y", "-f", "concat", "-safe", "1",
                                    "-i", str(lst), "-map", "0:v:0", "-map", "0:a?",
                                    "-c", "copy", "-movflags", "+faststart",
                                    str(pending)],
                                   check=True, creationflags=NO_WINDOW,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if restoring:
                    duration = probe_duration(str(pending), ffmpeg=self.ffmpeg)
                    if not pending.stat().st_size or not math.isfinite(duration) or duration <= 0:
                        raise ValueError("Не удалось проверить восстановленный файл")
                    if duration < active - max(0.25, 0.02 * active):
                        warning = "Запись восстановлена частично. Исходные файлы оставлены на диске."
                        keep_session = True
                out = core.publish_video(pending, out)
                core._remember_clip_folder(out_dir, folder_key, routes)
            result = {"path": str(out), "seconds": active}
            if restoring:
                try:
                    # Any change during recovery prevents automatic removal of the raw session.
                    restoring.validate(REC_TMP)
                    (session / "restored.txt").write_text(out.name, encoding="utf-8")
                except (OSError, ValueError):
                    keep_session = True
            if warning or sound_warning:
                result["warning"] = " ".join(filter(None, (warning, sound_warning)))
            if keep_session:
                result["recovery"] = str(session)
            self.log(f"[rec] запись сохранена ({active:.0f} с): {out}")
        except Exception as e:
            keep_session = bool(parts) or bool(restoring)
            where = f" Необработанные куски лежат тут: {session}" if keep_session else ""
            self.log(f"[!] запись не удалось сохранить: {e}.{where}")
            result = {"error": str(e)}
            if keep_session:
                result["recovery"] = str(session)
        finally:
            for sp in spools.values():
                sp.close()
            if not keep_session:
                shutil.rmtree(session, ignore_errors=True)
            with self.lock:
                self.finalizing = max(self.finalizing - 1, 0)
            if restoring:
                result["restored"] = True
            self._emit(IDLE, result)

    def shutdown(self, timeout=300):
        """При закрытии программы: остановить запись и дождаться сохранения файла."""
        t = self.stop()
        if t is not None:
            t.join(timeout)
        end = time.time() + timeout
        while self.finalizing and time.time() < end:
            time.sleep(0.2)
