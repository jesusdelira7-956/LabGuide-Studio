# LabGuide Studio v3.0.0 — Release Notes

**Publisher:** Jesse in the Lab  
**License:** MIT License  
**Release Date:** 2026-12-12  

---

## Highlights

### 1. 1-Click Kokoro-82M CPU Neural Voice Downloader (0 MB VRAM)
- **Explicit User-Triggered Download:** Install the `~115–310 MB` Kokoro-82M ONNX weights (`kokoro-v1.0.int8.onnx` + `voices-v1.0.bin`) directly from:
  - **Web UI:** *Electronic & Video Studio* tab or *System Readiness* tab (`Download Kokoro-82M Voices (CPU)`).
  - **Installer:** `Install.cmd --with-kokoro` (or interactive prompt) and `install.ps1 -WithKokoro`.
  - **CLI:** `python launcher.py --download-kokoro`.
- **Atomic & Verified:** Downloads to `.part` temporary files, verifies minimum size and SHA-256 digests (`kokoro_manifest.json`), and cleans up partial files on any network error.
- **Zero Silent Downloads & Offline Fallback:** Never downloads silently on startup. When weights are absent, LabGuide Studio falls back cleanly to Windows SAPI (`Microsoft Zira Desktop`) with `0 MB` GPU VRAM usage.

### 2. Polished Official Walkthrough & Video Studio Upgrades
- **Timed Non-Overlapping Captions:** Multi-cue caption pills synchronized with `walkthrough.srt`, sized with a guaranteed clearance gap from the bottom-right `280x280` PiP presenter bubble.
- **Branded Intro & Outro Cards:** Automated Jesse in the Lab opening hook and closing summary card with uniform `1440x900`, `30 fps`, `aac 44100 Hz` stereo encoding.
- **Smooth 2x Lanczos Zoom-to-Click:** Supersampled cosine ease-in-out camera motion (`1.00 -> 1.12`) focused on each step's UIA target coordinates.

### 3. Windows 11 CI & Path Hardening
- **Fast Liveness Probe:** `launcher.is_http_alive()` probes `/api/about` instead of blocking on external Ollama checks.
- **Windows 8.3 Short-Path Canonicalization:** Consistent `.resolve()` normalization across `session_manager.py` and `tests/test_web_server.py`.
- **Node 24 GitHub Actions:** Updated `.github/workflows/ci.yml` to `actions/checkout@v5` and `actions/setup-python@v6`.

---

## Privacy, Security & Hardware Invariants
- **100% Local Execution:** Zero cloud APIs, zero telemetry.
- **Loopback Only:** Web UI binds strictly to `127.0.0.1:8897` with origin checks on `POST` endpoints.
- **GPU Headroom:** Kokoro-82M, RapidOCR, Pillow, and FFmpeg `libx264` run strictly on CPU (`0 MB` VRAM). Local Ollama calls use `keep_alive="0"` to preserve `>= 1,200 MB` free VRAM on 8 GB GPUs (e.g., RX 6650 XT).

---

## Quick Install (Windows 11)
```powershell
# PowerShell Bootstrapper
.\install.ps1 -WithKokoro

# Or Batch Installer
Install.cmd --with-kokoro
```
