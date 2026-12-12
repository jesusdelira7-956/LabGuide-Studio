# LabGuide Studio `v3.0.0`

**Release Highlights:** **LabGuide Studio `v3.0.0`** (by **Jesse in the Lab**) brings a 1-click ~300 MB CPU-only **Kokoro-82M** neural voice weight download option, a repolished official walkthrough (`00_how_to_use_labguide_studio`), and Windows CI/path reliability hardening—all while preserving 100% local execution, loopback-only (`127.0.0.1`) privacy, zero telemetry, and strict VRAM discipline (`0 MB` VRAM for CPU TTS/OCR/media steps, `>= 1200 MB` free VRAM headroom on 8 GB GPUs, and `keep_alive="0"` on Ollama).

---

### What's New in `v3.0.0`

#### 1. 1-Click ~300 MB CPU Kokoro-82M Voice Download
* **Explicit 1-Click Flow:** Added a user-triggered ~300 MB CPU Kokoro-82M voice weight download option in the **Web UI** and **`Install.cmd`** (rather than downloading silently on startup).
* **Zero VRAM Overhead & Clean Fallback:** Runs on CPU (`0 MB` VRAM) with clean failure/cleanup handling and automatic fallback to **Windows SAPI** when Kokoro weights are not installed.

#### 2. Repolished Official Walkthrough (`00_how_to_use_labguide_studio`)
* **Tighter Pacing & Technical Clarity:** Refactored step narration and captions into concise beats with separated narration and caption scripts (`Windows UAC`, `setting keep_alive to zero frees roughly 6.13 GB of VRAM`, `Gemma 4 E4B`, `sessions/_staging/`, `assets/raw/`, and `replay.py`), bringing the walkthrough runtime down from `230.91s` to `118.65s` on Kokoro CPU synthesis.
* **Visual & Caption Polish:** Added multi-cue timed captions with guaranteed clearance from the bottom-right `280x280` PiP presenter, 2x Lanczos supersampled ease-in-out zoom motion, branded intro/outro cards with **Jesse in the Lab** assets, and normalized `1440x900` @ `30fps` (`yuv420p`, `aac 44100 Hz` stereo) output.

#### 3. Windows CI & Path Hardening
* **Non-Blocking Loopback Liveness Checks:** Switched launcher liveness probing from `/api/preflight` to `/api/status` and bypassed system HTTP proxies on loopback (`127.0.0.1`) so offline runners and local proxy environments do not stall or fail probes.
* **Windows 8.3 Short-Path Normalization:** Canonicalized test/workspace paths with `.resolve()` so Windows 8.3 short paths (`RUNNER~1`) match expanded paths (`runneradmin`) reliably.
* **Node 24 Action Compatibility:** Updated `.github/workflows/ci.yml` to Node 24-compatible action majors (`actions/checkout@v7` and `actions/setup-python@v7`) to clear Node 20 deprecation warnings.

---

### Verification & Architecture Guardrails
* **Strict Unit Tests:** All `32/32` unit tests pass under `-W error::DeprecationWarning -W error::ResourceWarning`, with clean-room brand verification returning zero legacy hits.
* **Local-First & VRAM Safe:** 100% local execution on `127.0.0.1`, zero cloud dependencies or telemetry, `0 MB` VRAM on Kokoro CPU TTS/RapidOCR/FFmpeg steps, `keep_alive="0"` on Ollama calls, and `>= 1200 MB` free VRAM headroom on 8 GB GPUs.
