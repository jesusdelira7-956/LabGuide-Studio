from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

WORKTREE_ROOT = Path(__file__).resolve().parents[1]
if str(WORKTREE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKTREE_ROOT))

import build_official_sop  # noqa: E402
import video_studio  # noqa: E402


class VideoPolishUnitTests(unittest.TestCase):
    def test_caption_box_width_clears_pip_avatar(self) -> None:
        for out_w in (1280, 1440, 1920):
            cap_w = video_studio._compute_caption_box_width(out_w, "pip")
            avatar_left = out_w - 280 - 24
            self.assertLessEqual(28 + cap_w + 36, avatar_left)

    def test_timed_caption_cues_cover_full_text_monotonically(self) -> None:
        text = (
            "Step 3: Expand Advanced Options for the Mini-HUD, self-click filter, "
            "and password-aware typing coalescer. Setting keep_alive to zero frees "
            "roughly 6.13 GB of VRAM immediately."
        )
        cues = video_studio._build_timed_caption_cues(text, dur_audio=9.5, total_dur=10.0, max_chars=84)
        self.assertGreaterEqual(len(cues), 2)
        self.assertEqual(cues[0][0], 0.0)
        self.assertAlmostEqual(cues[-1][1], 10.0, places=2)
        for idx in range(len(cues) - 1):
            self.assertLess(cues[idx][0], cues[idx][1])
            self.assertLessEqual(cues[idx][1], cues[idx + 1][0] + 1e-6)
        rejoined = " ".join(c[2] for c in cues)
        for token in ("Mini-HUD", "keep_alive", "6.13 GB of VRAM", "immediately."):
            self.assertIn(token, rejoined)

    def test_brand_card_image_renders_1440x900(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for kind in ("intro", "outro"):
                out_png = Path(tmp) / f"{kind}.png"
                video_studio._render_brand_card_image(
                    kind=kind,
                    out_w=1440,
                    out_h=900,
                    title="LabGuide Studio v3.0",
                    subtitle="Private Windows 11 Workflow Recorder",
                    pills=["0 Cloud Uploads", "8 GB VRAM Safe", "Kokoro CPU TTS"],
                    out_png=out_png,
                )
                self.assertTrue(out_png.is_file())
                with Image.open(out_png) as im:
                    self.assertEqual(im.size, (1440, 900))

    def test_official_steps_spec_terms_and_clean_brand(self) -> None:
        specs = build_official_sop.get_official_steps_spec()
        self.assertEqual(len(specs), 8)
        combined = " ".join(
            f"{s['step_title']} {s['step_instruction']} {s['step_note']} {s['voice_script']} {s['caption_script']}"
            for s in specs
        )
        for required in (
            "Windows UAC",
            "6.13 GB of VRAM",
            "Gemma 4 E4B",
            "sessions/_staging/",
            "assets/raw/",
            "replay.py",
        ):
            self.assertIn(required, combined)
        for forbidden in ("UIPI", "Windows UAP", "Scr" + "ibe"):
            self.assertNotIn(forbidden, combined)


if __name__ == "__main__":
    unittest.main()
