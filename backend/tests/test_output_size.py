import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from backend.pipeline.output_size import OUTPUT_SIZES, fit_output

FFMPEG = os.getenv("FFMPEG_PATH") or shutil.which("ffmpeg")


@unittest.skipUnless(FFMPEG, "FFmpeg required for export tests")
class OutputSizeTest(unittest.TestCase):
    def test_delivery_sizes_and_audio(self):
        expected = {"9:16": "1080x1920", "16:9": "1920x1080", "1:1": "1080x1080", "4:5": "1080x1350"}
        self.assertEqual(set(expected), set(OUTPUT_SIZES))
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.mp4"
            subprocess.run([
                FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=608x1080:rate=10",
                "-f", "lavfi", "-i", "sine=frequency=440", "-t", "0.5", "-c:v", "libx264",
                "-c:a", "aac", str(source),
            ], check=True)
            for ratio, size in expected.items():
                with self.subTest(ratio=ratio):
                    clip = Path(directory) / "export.mp4"
                    shutil.copyfile(source, clip)
                    fit_output(clip, ratio, FFMPEG)
                    probe = subprocess.run(
                        [FFMPEG, "-i", str(clip), "-f", "null", "-"],
                        capture_output=True, text=True, check=True,
                    ).stderr.split("Output #")[0]
                    self.assertIn(size, probe)
                    self.assertIn("Audio: aac", probe)
                    self.assertIn("SAR 1:1", probe)

    def test_failed_export_keeps_original(self):
        with tempfile.TemporaryDirectory() as directory:
            clip = Path(directory) / "invalid.mp4"
            clip.write_bytes(b"invalid")
            with self.assertRaises(RuntimeError):
                fit_output(clip, "1:1", FFMPEG)
            self.assertEqual(clip.read_bytes(), b"invalid")

    def test_native_portrait_preserves_decoded_frames_and_audio(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "native.mp4"
            subprocess.run([
                FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=10",
                "-f", "lavfi", "-i", "sine=frequency=440", "-t", "0.5", "-c:v", "libx264",
                "-pix_fmt", "yuv420p", "-c:a", "aac", str(path),
            ], check=True)

            def frames():
                return subprocess.check_output([
                    FFMPEG, "-v", "error", "-i", str(path), "-map", "0:v", "-map", "0:a",
                    "-f", "framemd5", "-",
                ])

            before = frames()
            fit_output(path, "9:16", FFMPEG)
            self.assertEqual(before, frames())
