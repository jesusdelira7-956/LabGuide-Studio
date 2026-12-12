# LabGuide Studio — Shared State

- **Repo & Path:** `https://github.com/jesusdelira7-956/LabGuide-Studio` | `C:\Antigravity_BluePrint_Doc\projects\labguide_studio`
- **Release Baseline:** `v3.0.0` (published on GitHub; `main` includes `feat/v3-1-vram-preflight` `2c969ba`)
- **Workstation (`DeLira`):** AMD Ryzen 5 5500, 32.0 GB RAM (`31.9 GB` usable), AMD Radeon RX 6650 XT (8 GB VRAM), ~1.16 TB free of 1.84 TB storage
- **Active Phase:** `v3.1` (`SPRINT-03-VRAM-PREFLIGHT` merged into `main`)
- **Locked Guardrails:**
  - 100% local execution, zero telemetry or cloud dependencies, loopback `127.0.0.1` only
  - Always maintain `>= 1200 MB` free VRAM headroom (`HEADROOM_FLOOR_MB = 1200`); keep default presenter, Kokoro-82M TTS, RapidOCR, Pillow slides, and FFmpeg on CPU (`0 MB` VRAM)
  - Pass `keep_alive="0"` on Ollama calls before sequential GPU steps; enforce `try ... finally` GPU teardown and automatic fallback to `0 MB` VRAM CPU presenter
  - Strict warning-free unit tests (`-W error::DeprecationWarning -W error::ResourceWarning`) and clean-room brand compliance (`Hits: 0 []`)

## Latest State Delta Summary
- **Sprint 3 (`SPRINT-03-VRAM-PREFLIGHT`, commit `2c969ba`):** Added `PreflightDecision`, `HEADROOM_FLOOR_MB = 1200`, `probe_free_vram_mb()`, `check_vram_preflight()`, `release_gpu_resources()`, and `render_pip_avatar_video_with_preflight()` in `presenter_engine.py`, wired `enable_gpu_pip=False` and `min_free_vram_mb=1200` through `video_studio.py`, and added 8 unit tests in `tests/test_presenter_vram_preflight.py`.
- **Verification:** `40/40` unit tests passed under `-W error::DeprecationWarning -W error::ResourceWarning` (`10.623s`, zero warnings), clean-room brand check returned `Hits: 0 []`, and `asset_verifier.py` exited `0`.

## Next Action
- Kick off the next `v3.1` item (workflow search/tags or 1-click sanitized diagnostics export).
