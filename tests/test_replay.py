import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import numpy as np

from audio_buffer import AudioBuffer, _Source, probe_duration
import cliptool
from cliptool_library import FrameWorker


class ReplayTests(unittest.TestCase):
    def test_audio_uses_capture_time_and_keeps_real_gaps(self):
        source = _Source("test", 10)
        source.rate, source.channels = 100, 1
        data = np.ones(10, dtype=np.int16).tobytes()
        with patch("audio_buffer.time.monotonic", side_effect=[100.0, 100.3]):
            source.add(data, {"input_buffer_adc_time": 50.0, "current_time": 50.2})
            source.add(data, {"input_buffer_adc_time": 50.3, "current_time": 50.5}, status=1)
        result = source.render(99.8, 100.3).ravel()
        self.assertTrue(result[0:10].all())
        self.assertFalse(result[10:30].any())
        self.assertTrue(result[30:40].all())

    def test_missing_selected_audio_source_stays_off(self):
        audio = AudioBuffer()
        with patch("audio_buffer.pyaudio.PyAudio") as factory, patch.object(
            audio, "_devices", return_value=([], [])
        ), patch.object(audio, "_open") as start:
            audio.start("unplugged", "unplugged")
            start.assert_not_called()
            self.assertFalse(audio.has_system or audio.has_mic)
            audio.stop()
            factory.return_value.terminate.assert_called_once()

    @unittest.skipUnless(os.environ.get("CLIPTOOL_TEST_FFMPEG"), "set CLIPTOOL_TEST_FFMPEG")
    def test_segments_export_without_gaps_and_preview(self):
        import subprocess

        ffmpeg = os.environ["CLIPTOOL_TEST_FFMPEG"]
        with tempfile.TemporaryDirectory(prefix="ClipTool test O'Brien ") as folder:
            root = Path(folder)
            cfg = dict(cliptool.DEFAULTS, save_dir=folder, beep_on_save=False, clip_seconds=5)
            rec = cliptool.Recorder(cfg, ffmpeg, AudioBuffer())
            rec.buffer = root / "segments"
            rec.buffer.mkdir()
            subprocess.run(
                [ffmpeg, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=128x72:rate=30",
                 "-t", "4", "-c:v", "libx264", "-bf", "0", "-force_key_frames", "0,0.7,1.8,2.4,3.3",
                 "-f", "segment", "-segment_times", "0.7,1.8,2.4,3.3",
                 "-segment_list", str(rec.buffer / "segments.csv"),
                 str(rec.buffer / "seg_%06d.ts")],
                check=True, capture_output=True, timeout=30,
            )
            ignored = rec.buffer / "seg_999999.ts"
            ignored.write_bytes(b"unfinished")
            self.assertNotIn(ignored, [p for p, _, _ in rec.closed_segments()])
            rec.status = "recording"
            rec.media_origin = time.monotonic()
            rec.save_clip("First", rec.media_origin + 1.2)
            rec.save_clip("Second", rec.media_origin + 2.0)
            first, = (root / "First").glob("*.mp4")
            second, = (root / "Second").glob("*.mp4")
            self.assertAlmostEqual(probe_duration(str(first), ffmpeg=ffmpeg), 1.8, delta=0.08)
            self.assertAlmostEqual(probe_duration(str(second), ffmpeg=ffmpeg), 0.6, delta=0.08)
            self.assertEqual(rec.last_index, 2)

            cfg["continue_from_last_clip"] = False
            rec.save_clip("Overlap", rec.media_origin + 1.2)
            overlap, = (root / "Overlap").glob("*.mp4")
            self.assertAlmostEqual(probe_duration(str(overlap), ffmpeg=ffmpeg), 1.2, delta=0.08)

            ready = threading.Event()
            worker = FrameWorker(lambda path, frame: ready.set())
            worker.start()
            try:
                worker.request(first, 0)
                self.assertTrue(ready.wait(3))
                ready.clear()
                worker.request(first, 1 / 15, playing=True)
                self.assertTrue(ready.wait(3))
                worker.release()
            finally:
                worker.stop()
                worker.join(3)
            self.assertFalse(worker.is_alive())


if __name__ == "__main__":
    unittest.main()
