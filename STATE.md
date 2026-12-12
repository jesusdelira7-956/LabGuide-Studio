# LabGuide Studio — Shared State

- **Repo & Path:** `https://github.com/jesusdelira7-956/LabGuide-Studio` | `C:\Antigravity_BluePrint_Doc\projects\labguide_studio`
- **Active Branch / Baseline:** `main` (`f55d3fc` + `v3.0.0` release docs), green `windows-latest` CI (`49004758290`), tagged `v3.0.0`.
- **Current / Next Sprint:** `v3.0.0` shipped; next is `SPRINT-03` (`P2` v3.1: workflow search/tags, sanitized diagnostics bundle, optional GPU lip-sync benchmark under `>= 1200 MB` free VRAM).
- **Locked Guardrails:** 100% local execution (`127.0.0.1`), zero telemetry, RX 6650 XT (`8 GB` VRAM) with `>= 1200 MB` free VRAM headroom, `keep_alive="0"` on Ollama, Kokoro-82M CPU-only (`0 MB` VRAM) with Windows SAPI fallback, non-blocking `pynput`/UIA, clean `with` resource closing, strict warning-free unit tests (`-W error::DeprecationWarning -W error::ResourceWarning`), zero legacy trademark strings.

## Last State Delta Summary
- **Sprint 1 (`SPRINT-01-CI-GREEN`, `72b0d90`):** Passed `21/21` strict tests with `NO_PROXY=127.0.0.1,localhost`; switched liveness probe to `/api/status` with `ProxyHandler({})`, resolved Windows 8.3 short paths, and bumped CI actions to Node 24 (`@v7`).
- **Walkthrough (`VID-IMPROVE-LABGUIDE-V3`, `4ae39be`):** Repolished `00_how_to_use_labguide_studio` (`118.65s` Kokoro CPU render, `0 MB` VRAM, timed non-overlapping captions, Jesse in the Lab intro/outro cards, 2x Lanczos `zoompan`).
- **Sprint 2 (`SPRINT-02-KOKORO-V3-RELEASE`, `566fecf` -> `f55d3fc`):** Added user-triggered 1-click Kokoro-82M CPU downloader (`tts_engine.py`, `launcher.py --download-kokoro`, `/api/tts/kokoro/status` & `/download`, Web UI Studio/Readiness cards, `Install.cmd`, `install.ps1`, `RELEASE_NOTES_v3.0.0.md`, `CHANGELOG.md`); `32/32` strict unit tests passing, green `windows-latest` CI (`49004758290`), and `v3.0.0` tagged on `origin`.
- **Sprint 3 (`SPRINT-03-VRAM-PREFLIGHT`, `feat/v3-1-vram-preflight`):** Added deterministic VRAM preflight gate (`PreflightDecision`, `check_vram_preflight`, `probe_free_vram_mb`, `release_gpu_resources`, `render_pip_avatar_video_with_preflight`) in `presenter_engine.py` with `HEADROOM_FLOOR_MB = 1200`, `try ... finally` GPU teardown, `0 MB` VRAM CPU fallback, `video_studio.py` plumbing, and `8` offline unit tests (`40/40` strict tests passing).

## Next Action
- Queue `SPRINT-03` (`P2` v3.1): workflow search/tags, 1-click sanitized diagnostics bundle, and optional GPU lip-sync benchmark (`>= 1200 MB` free VRAM).
