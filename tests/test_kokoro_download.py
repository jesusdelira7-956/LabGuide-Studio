from __future__ import annotations

import hashlib
import io
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import numpy as np

WORKTREE_ROOT = Path(__file__).resolve().parents[1]
if str(WORKTREE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKTREE_ROOT))

import launcher  # noqa: E402
import tts_engine  # noqa: E402
import web_server  # noqa: E402


class _FakeResponse:
    def __init__(self, payload: bytes, fail_midstream: bool = False) -> None:
        self._buf = io.BytesIO(payload)
        self._fail_midstream = fail_midstream
        self._calls = 0
        self.headers = {"Content-Length": str(len(payload))}

    def read(self, size: int = -1) -> bytes:
        self._calls += 1
        if self._fail_midstream and self._calls >= 2:
            raise OSError("Simulated mid-stream network drop")
        return self._buf.read(size)

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self._buf.close()


class KokoroDownloadTests(unittest.TestCase):
    def setUp(self) -> None:
        with tts_engine._DOWNLOAD_LOCK:
            tts_engine._DOWNLOAD_STATE.update(
                {
                    "in_progress": False,
                    "state": "idle",
                    "progress_pct": 0,
                    "current_file": "",
                    "message": "",
                    "error": "",
                }
            )

    def test_kokoro_status_missing_makes_no_network_calls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch("urllib.request.urlopen", side_effect=AssertionError("Network must not be called")):
                status = tts_engine.get_kokoro_status(Path(tmp))
            self.assertEqual(status["state"], "missing")
            self.assertFalse(status["kokoro_ready"])
            self.assertEqual(status["vram_mb"], 0)
            self.assertEqual(status["execution_provider"], "CPUExecutionProvider")

    def test_download_kokoro_models_atomic_and_manifest(self) -> None:
        model_bytes = b"M" * 1_100_000
        voices_bytes = b"V" * 150_000
        expected_model_sha = hashlib.sha256(model_bytes).hexdigest()
        expected_voices_sha = hashlib.sha256(voices_bytes).hexdigest()

        def _fake_urlopen(req, timeout=180):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            if "voices" in url:
                return _FakeResponse(voices_bytes)
            return _FakeResponse(model_bytes)

        with tempfile.TemporaryDirectory() as tmp:
            models_dir = Path(tmp)
            with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
                res = tts_engine.download_kokoro_models(models_dir=models_dir, force=True)

            self.assertTrue((models_dir / "kokoro-v1.0.int8.onnx").is_file())
            self.assertTrue((models_dir / "voices-v1.0.bin").is_file())
            self.assertEqual(list(models_dir.glob("*.part")), [])
            manifest = json.loads((models_dir / "kokoro_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["execution_provider"], "CPUExecutionProvider")
            self.assertEqual(manifest["vram_mb"], 0)
            self.assertEqual(manifest["files"]["kokoro-v1.0.int8.onnx"]["sha256"], expected_model_sha)
            self.assertEqual(manifest["files"]["voices-v1.0.bin"]["sha256"], expected_voices_sha)
            self.assertTrue(res["model_present"])
            self.assertTrue(res["voices_present"])

    def test_download_kokoro_models_cleans_part_files_on_failure(self) -> None:
        payload = b"X" * 600_000

        def _failing_urlopen(req, timeout=180):
            return _FakeResponse(payload, fail_midstream=True)

        with tempfile.TemporaryDirectory() as tmp:
            models_dir = Path(tmp)
            with patch("urllib.request.urlopen", side_effect=_failing_urlopen):
                with self.assertRaises(RuntimeError):
                    tts_engine.download_kokoro_models(models_dir=models_dir, force=True)
            self.assertEqual(list(models_dir.glob("*.part")), [])
            self.assertFalse((models_dir / "kokoro-v1.0.int8.onnx").exists())

    def test_synthesize_falls_back_to_sapi_without_silent_download(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            models_dir = tmp_dir / "models"
            mp3_out = tmp_dir / "out.mp3"

            def _fake_ffmpeg(cmd, check=True, capture_output=True, text=True):
                Path(cmd[-1]).write_bytes(b"ID3" + b"\x00" * 64)
                return None

            with (
                patch.object(tts_engine, "_download_file", side_effect=AssertionError("Must not auto-download")),
                patch.object(tts_engine, "_synth_with_sapi", return_value=(np.zeros(2400, dtype=np.float32), 24000)),
                patch.object(tts_engine, "find_ffmpeg_executable", return_value=Path("ffmpeg")),
                patch("subprocess.run", side_effect=_fake_ffmpeg),
            ):
                res = tts_engine.synthesize_text_to_audio(
                    "Hello LabGuide Studio.",
                    mp3_out,
                    voice="af_heart",
                    models_dir=models_dir,
                    allow_download=False,
                )
            self.assertEqual(res["engine"], "sapi")
            self.assertEqual(res["voice"], "sapi_zira")
            self.assertTrue(mp3_out.is_file())

    def test_web_server_kokoro_status_and_download_endpoints(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), web_server.LabGuideHTTPHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/tts/kokoro/status", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertIn("state", data)
                self.assertEqual(data["vram_mb"], 0)

            with patch.object(
                tts_engine,
                "start_kokoro_download_async",
                return_value={"state": "downloading", "progress_pct": 5, "vram_mb": 0},
            ):
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/tts/kokoro/download",
                    data=b"{}",
                    method="POST",
                    headers={"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"},
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    dl_data = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(dl_data["state"], "downloading")

            bad_req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/tts/kokoro/download",
                data=b"{}",
                method="POST",
                headers={"Content-Type": "application/json", "Origin": "https://evil.example"},
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(bad_req, timeout=5)
            self.assertEqual(ctx.exception.code, 403)
            ctx.exception.close()
        finally:
            server.shutdown()
            server.server_close()

    def test_launcher_download_kokoro_cli_flag(self) -> None:
        with patch.object(
            tts_engine,
            "download_kokoro_models",
            return_value={
                "model_file": "kokoro-v1.0.int8.onnx",
                "model_size_mb": 88.0,
                "voices_file": "voices-v1.0.bin",
                "voices_size_mb": 27.0,
                "execution_provider": "CPUExecutionProvider",
                "vram_mb": 0,
            },
        ):
            rc = launcher.main(["--download-kokoro"])
        self.assertEqual(rc, 0)

    def test_release_artifacts_present_and_clean_brand(self) -> None:
        for fname in ("RELEASE_NOTES_v3.0.0.md", "CHANGELOG.md", "install.ps1", "Install.cmd"):
            p = WORKTREE_ROOT / fname
            self.assertTrue(p.is_file(), f"Missing release artifact: {fname}")
            txt = p.read_text(encoding="utf-8")
            self.assertNotIn("Scr" + "ibe", txt)


if __name__ == "__main__":
    unittest.main()
