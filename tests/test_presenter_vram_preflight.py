from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

WORKTREE_ROOT = Path(__file__).resolve().parents[1]
if str(WORKTREE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKTREE_ROOT))

import presenter_engine  # noqa: E402


class PresenterVramPreflightTests(unittest.TestCase):
    def test_skip_cpu_default_does_not_probe_vram(self) -> None:
        called = {"count": 0}

        def _probe():
            called["count"] += 1
            return (8000, "mock")

        decision = presenter_engine.check_vram_preflight(
            enable_gpu_pip=False,
            vram_probe=_probe,
        )
        self.assertEqual(decision.status, presenter_engine.DECISION_SKIP_CPU_DEFAULT)
        self.assertFalse(decision.use_gpu)
        self.assertEqual(called["count"], 0)
        self.assertEqual(decision.min_free_vram_mb, 1200)

    def test_headroom_floor_boundary_1199_vs_1200_and_peak_budget(self) -> None:
        low = presenter_engine.check_vram_preflight(
            enable_gpu_pip=True,
            min_free_vram_mb=1200,
            estimated_pip_vram_mb=0,
            vram_probe=lambda: (1199, "rocm_smi"),
        )
        self.assertEqual(low.status, presenter_engine.DECISION_FALLBACK_LOW_VRAM)
        self.assertFalse(low.use_gpu)

        ok = presenter_engine.check_vram_preflight(
            enable_gpu_pip=True,
            min_free_vram_mb=1200,
            estimated_pip_vram_mb=0,
            vram_probe=lambda: (1200, "rocm_smi"),
        )
        self.assertEqual(ok.status, presenter_engine.DECISION_PASS_GPU)
        self.assertTrue(ok.use_gpu)

        peak_low = presenter_engine.check_vram_preflight(
            enable_gpu_pip=True,
            min_free_vram_mb=1200,
            estimated_pip_vram_mb=4096,
            vram_probe=lambda: (5295, "rocm_smi"),
        )
        self.assertEqual(peak_low.status, presenter_engine.DECISION_FALLBACK_LOW_VRAM)
        self.assertFalse(peak_low.use_gpu)

        peak_ok = presenter_engine.check_vram_preflight(
            enable_gpu_pip=True,
            min_free_vram_mb=1200,
            estimated_pip_vram_mb=4096,
            vram_probe=lambda: (5296, "rocm_smi"),
        )
        self.assertEqual(peak_ok.status, presenter_engine.DECISION_PASS_GPU)
        self.assertTrue(peak_ok.use_gpu)

        # Floor clamp: requesting < 1200 still enforces 1200 MB floor
        clamped = presenter_engine.check_vram_preflight(
            enable_gpu_pip=True,
            min_free_vram_mb=400,
            estimated_pip_vram_mb=0,
            vram_probe=lambda: (1199, "rocm_smi"),
        )
        self.assertEqual(clamped.min_free_vram_mb, 1200)
        self.assertEqual(clamped.status, presenter_engine.DECISION_FALLBACK_LOW_VRAM)

    def test_probe_unavailable_or_error_returns_fallback_unavailable(self) -> None:
        none_dec = presenter_engine.check_vram_preflight(
            enable_gpu_pip=True,
            vram_probe=lambda: (None, "unavailable"),
        )
        self.assertEqual(none_dec.status, presenter_engine.DECISION_FALLBACK_UNAVAILABLE)
        self.assertFalse(none_dec.use_gpu)

        neg_dec = presenter_engine.check_vram_preflight(
            enable_gpu_pip=True,
            vram_probe=lambda: (-50, "mock"),
        )
        self.assertEqual(neg_dec.status, presenter_engine.DECISION_FALLBACK_UNAVAILABLE)
        self.assertFalse(neg_dec.use_gpu)

        def _boom():
            raise RuntimeError("probe failed")

        err_dec = presenter_engine.check_vram_preflight(
            enable_gpu_pip=True,
            vram_probe=_boom,
        )
        self.assertEqual(err_dec.status, presenter_engine.DECISION_FALLBACK_UNAVAILABLE)
        self.assertFalse(err_dec.use_gpu)

    def test_render_with_preflight_pass_gpu_executes_gpu_and_teardown(self) -> None:
        events: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            out_mp4 = Path(tmp) / "pip.mp4"

            def _gpu_render(**kwargs):
                events.append("gpu_render")
                kwargs["out_mp4"].write_bytes(b"gpu")
                return kwargs["out_mp4"]

            def _cleanup():
                events.append("cleanup")

            with patch.object(presenter_engine, "render_pip_avatar_video", side_effect=AssertionError("CPU fallback should not run")):
                path, decision = presenter_engine.render_pip_avatar_video_with_preflight(
                    avatar_id="aria_architect",
                    envelope_30fps=[0.1] * 30,
                    duration_sec=1.0,
                    out_mp4=out_mp4,
                    ffmpeg_exe=Path("ffmpeg"),
                    consent_confirmed=True,
                    enable_gpu_pip=True,
                    vram_probe=lambda: (6000, "rocm_smi"),
                    gpu_renderer=_gpu_render,
                    gpu_cleanup_hook=_cleanup,
                )
            self.assertEqual(path, out_mp4)
            self.assertEqual(decision.status, presenter_engine.DECISION_PASS_GPU)
            self.assertEqual(events, ["gpu_render", "cleanup"])

    def test_render_with_preflight_low_vram_falls_back_to_cpu_without_gpu_call(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_mp4 = Path(tmp) / "pip.mp4"
            with patch.object(presenter_engine, "render_pip_avatar_video", return_value=out_mp4) as cpu_mock:
                path, decision = presenter_engine.render_pip_avatar_video_with_preflight(
                    avatar_id="aria_architect",
                    envelope_30fps=[0.1] * 30,
                    duration_sec=1.0,
                    out_mp4=out_mp4,
                    ffmpeg_exe=Path("ffmpeg"),
                    consent_confirmed=True,
                    enable_gpu_pip=True,
                    estimated_pip_vram_mb=4096,
                    vram_probe=lambda: (2500, "rocm_smi"),
                    gpu_renderer=lambda **kwargs: (_ for _ in ()).throw(AssertionError("GPU should not run")),
                )
            self.assertEqual(path, out_mp4)
            self.assertEqual(decision.status, presenter_engine.DECISION_FALLBACK_LOW_VRAM)
            cpu_mock.assert_called_once()

    def test_render_with_preflight_gpu_exception_falls_back_to_cpu_and_runs_teardown(self) -> None:
        events: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            out_mp4 = Path(tmp) / "pip.mp4"

            def _failing_gpu(**kwargs):
                events.append("gpu_fail")
                raise RuntimeError("simulated GPU OOM")

            def _cleanup():
                events.append("cleanup")

            with patch.object(presenter_engine, "render_pip_avatar_video", return_value=out_mp4) as cpu_mock:
                path, decision = presenter_engine.render_pip_avatar_video_with_preflight(
                    avatar_id="aria_architect",
                    envelope_30fps=[0.1] * 30,
                    duration_sec=1.0,
                    out_mp4=out_mp4,
                    ffmpeg_exe=Path("ffmpeg"),
                    consent_confirmed=True,
                    enable_gpu_pip=True,
                    vram_probe=lambda: (6000, "rocm_smi"),
                    gpu_renderer=_failing_gpu,
                    gpu_cleanup_hook=_cleanup,
                )
            self.assertEqual(path, out_mp4)
            self.assertEqual(decision.status, presenter_engine.DECISION_FALLBACK_UNAVAILABLE)
            self.assertIn("simulated GPU OOM", decision.reason)
            self.assertEqual(events, ["gpu_fail", "cleanup"])
            cpu_mock.assert_called_once()

    def test_render_with_preflight_no_gpu_renderer_falls_back_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_mp4 = Path(tmp) / "pip.mp4"
            with patch.object(presenter_engine, "render_pip_avatar_video", return_value=out_mp4) as cpu_mock:
                path, decision = presenter_engine.render_pip_avatar_video_with_preflight(
                    avatar_id="aria_architect",
                    envelope_30fps=[0.1] * 30,
                    duration_sec=1.0,
                    out_mp4=out_mp4,
                    ffmpeg_exe=Path("ffmpeg"),
                    consent_confirmed=True,
                    enable_gpu_pip=True,
                    vram_probe=lambda: (6000, "rocm_smi"),
                    gpu_renderer=None,
                )
            self.assertEqual(path, out_mp4)
            self.assertEqual(decision.status, presenter_engine.DECISION_FALLBACK_UNAVAILABLE)
            cpu_mock.assert_called_once()

    def test_render_with_preflight_requires_consent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                presenter_engine.render_pip_avatar_video_with_preflight(
                    avatar_id="aria_architect",
                    envelope_30fps=[0.1] * 30,
                    duration_sec=1.0,
                    out_mp4=Path(tmp) / "pip.mp4",
                    ffmpeg_exe=Path("ffmpeg"),
                    consent_confirmed=False,
                )


if __name__ == "__main__":
    unittest.main()
