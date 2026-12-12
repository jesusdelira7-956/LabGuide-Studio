# LabGuide Studio — Shared State

- **Repo & Path:** `https://github.com/jesusdelira7-956/LabGuide-Studio` | `C:\Antigravity_BluePrint_Doc\projects\labguide_studio`
- **Active Branch / Baseline:** `main` at `b2c7d62` (merged `fix/ci-windows-paths-and-node24` `72b0d90` and `feat/video-walkthrough-polish` `4ae39be`), with Sprint 2 completed on `feat/kokoro-oneclick-and-v3-release` (`566fecf`) in worktree `C:\Antigravity_BluePrint_Doc\worktrees\labguide_studio-s2-kokoro-v3`.
- **Current / Next Sprint:** `SPRINT-02-KOKORO-V3-RELEASE` (`P1`) completed; next is merging `feat/kokoro-oneclick-and-v3-release` into `main`, pushing to GitHub, verifying green `windows-latest` CI, tagging `v3.0.0`, and queuing `SPRINT-03` (`P2` v3.1: workflow search/tags, sanitized diagnostics bundle, optional GPU lip-sync benchmark).
- **Locked Guardrails:** 100% local execution (`127.0.0.1`), zero telemetry, RX 6650 XT (`8 GB` VRAM) with `>= 1200 MB` free VRAM headroom, `keep_alive="0"` on Ollama, Kokoro-82M CPU-only (`0 MB` VRAM) with Windows SAPI fallback, non-blocking `pynput`/UIA, clean `with` resource closing, strict warning-free unit tests (`-W error::DeprecationWarning -W error::ResourceWarning`), zero legacy trademark strings.

## Last State Delta Summary
- **Sprint 1 (`SPRINT-01-CI-GREEN`, `72b0d90`):** Passed `21/21` strict tests with `NO_PROXY=127.0.0.1,localhost`; switched liveness probe to `/api/status` with `ProxyHandler({})`, resolved Windows 8.3 short paths, and bumped CI actions to Node 24 (`@v7`).
- **Walkthrough (`VID-IMPROVE-LABGUIDE-V3`, `4ae39be`):** Repolished `00_how_to_use_labguide_studio` (`118.65s` Kokoro CPU render, `0 MB` VRAM, timed non-overlapping captions, Jesse in the Lab intro/outro cards, 2x Lanczos `zoompan`).
- **Sprint 2 (`SPRINT-02-KOKORO-V3-RELEASE`, `566fecf`):** Added user-triggered 1-click Kokoro-82M CPU downloader (`tts_engine.py`, `launcher.py --download-kokoro`, `/api/tts/kokoro/status` & `/download`, Web UI Studio/Readiness cards, `Install.cmd`, `install.ps1`, `RELEASE_NOTES_v3.0.0.md`, `CHANGELOG.md`); `32/32` strict unit tests passing and `install.ps1` AST verified.

## Next Action
- Merge `feat/kokoro-oneclick-and-v3-release` into `main`, push to GitHub, verify green `windows-latest` CI, and tag `v3.0.0`.
