from __future__ import annotations

import json
import math
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Optional

from PIL import Image, ImageDraw, ImageFont

PROJECT_DIR = Path(__file__).resolve().parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

import brand  # noqa: E402

WORKSPACE_ROOT = brand.get_runtime_root()
_SKILL_SCRIPTS = brand.get_skill_dir() / "scripts"
SCRIPTS_DIR = _SKILL_SCRIPTS if _SKILL_SCRIPTS.is_dir() else PROJECT_DIR
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import labguide_engine  # noqa: E402
import presenter_engine  # noqa: E402
import session_manager  # noqa: E402
import tts_engine  # noqa: E402


def _load_caption_font(size: int = 24) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for fp in (Path(r"C:\Windows\Fonts\segoeuib.ttf"), Path(r"C:\Windows\Fonts\arialbd.ttf")):
        if fp.is_file():
            try:
                return ImageFont.truetype(str(fp), size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _compute_caption_box_width(out_w: int, presenter_mode: str) -> int:
    """Compute caption pill width with guaranteed clearance from bottom-right 280x280 PiP."""
    if presenter_mode == "pip":
        return max(360, min(out_w - 368, 1020))
    return max(420, min(out_w - 80, 1140))


def _build_timed_caption_cues(
    caption_text: str,
    dur_audio: float,
    total_dur: float,
    max_chars: int = 84,
) -> list[tuple[float, float, str]]:
    """Split caption text into complete, monotonically timed cues spanning [0, total_dur]."""
    chunks = tts_engine._wrap_caption_chunks(caption_text, max_chars=max_chars)
    if not chunks:
        return [(0.0, max(0.5, total_dur), "")]
    active_dur = max(0.5, min(dur_audio, total_dur))
    total_chars = max(1, sum(len(c) for c in chunks))
    cues: list[tuple[float, float, str]] = []
    cursor = 0.0
    for idx, chunk in enumerate(chunks):
        if idx == len(chunks) - 1:
            end = max(cursor + 0.35, total_dur)
        else:
            slice_dur = active_dur * (len(chunk) / total_chars)
            end = min(active_dur, cursor + max(0.4, slice_dur))
        cues.append((round(cursor, 3), round(end, 3), chunk))
        cursor = end
    return cues


def _build_caption_overlay_png(
    text: str,
    max_w: int,
    out_png: Path,
    badge_text: str = "",
) -> tuple[int, int]:
    """Render a crisp translucent dark caption bar PNG for CPU FFmpeg overlay."""
    clean = tts_engine.strip_pause_tags(text)
    font = _load_caption_font(23)
    badge_font = _load_caption_font(14)
    dummy = Image.new("RGBA", (max_w, 160), (0, 0, 0, 0))
    d = ImageDraw.Draw(dummy)

    words = clean.split()
    lines: list[str] = []
    cur: list[str] = []
    for w in words:
        cand = " ".join([*cur, w])
        bbox = d.textbbox((0, 0), cand, font=font)
        if bbox[2] - bbox[0] <= max_w - 56 or not cur:
            cur.append(w)
        else:
            lines.append(" ".join(cur))
            cur = [w]
    if cur:
        lines.append(" ".join(cur))
    lines = lines[:2]
    if not lines:
        lines = [""]

    top_pad = 34 if badge_text else 14
    h = top_pad + 12 + len(lines) * 32
    overlay = Image.new("RGBA", (max_w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rounded_rectangle(
        (0, 0, max_w - 1, h - 1),
        radius=12,
        fill=(11, 17, 32, 232),
        outline=(56, 189, 248, 225),
        width=2,
    )
    od.rounded_rectangle((0, 6, 6, h - 7), radius=3, fill=(56, 189, 248, 255))
    if badge_text:
        od.text((22, 10), badge_text.upper(), fill=(56, 189, 248, 255), font=badge_font)
    for idx, line in enumerate(lines):
        od.text((22, top_pad + idx * 31), line, fill=(248, 250, 252, 255), font=font)
    overlay.save(out_png, "PNG")
    return max_w, h


def _render_single_segment(
    step: dict[str, Any],
    session_dir: Path,
    seg_path: Path,
    ffmpeg_exe: Path,
    voice: str,
    speed: float,
    presenter_mode: str,
    avatar_id: str,
    consent_confirmed: bool,
    zoom_to_click: bool,
    burn_captions: bool,
    enable_gpu_pip: bool = False,
    min_free_vram_mb: int = presenter_engine.HEADROOM_FLOOR_MB,
) -> dict[str, Any]:
    num = int(step["step_num"])
    uia = json.loads(step.get("uia_json") or "{}")
    narration = (
        str(uia.get("narration_script") or "").strip()
        or f"Step {num}: {step.get('step_title') or ''}. {step.get('step_instruction') or ''} {step.get('step_note') or ''}".strip()
    )
    caption_text = str(uia.get("caption_script") or "").strip() or narration

    mp3_path = session_dir / "assets" / "audio" / f"step_{num:03d}.mp3"
    tts_res = tts_engine.synthesize_text_to_audio(
        text=narration,
        mp3_path=mp3_path,
        voice=voice,
        speed=speed,
        allow_download=False,
    )
    dur_audio = float(tts_res["duration_sec"])
    total_dur = max(1.5, round(dur_audio + 0.50, 2))

    full_img_path = session_dir / str(step["full_image"])
    with Image.open(full_img_path) as im:
        w, h = im.size
    # Ensure even H.264 dimensions
    out_w = w - (w % 2)
    out_h = h - (h % 2)
    total_frames = max(30, int(math.ceil(total_dur * 30.0)))

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        inputs = ["-loop", "1", "-i", str(full_img_path), "-i", str(mp3_path)]

        # Base video stream: 2x supersampled smooth cosine zoom-to-click via FFmpeg zoompan
        mon = uia.get("monitor") or {"left": 0, "top": 0}
        rel_x = int(step.get("x") or out_w // 2) - int(mon.get("left", 0))
        rel_y = int(step.get("y") or out_h // 2) - int(mon.get("top", 0))
        nx = max(0.18, min(0.82, rel_x / float(max(1, out_w))))
        ny = max(0.18, min(0.82, rel_y / float(max(1, out_h))))

        if zoom_to_click and step.get("event_type") != "slide":
            base_v = (
                f"[0:v]scale={out_w * 2}:{out_h * 2}:flags=lanczos,"
                f"zoompan=z='1+0.12*0.5*(1-cos(PI*min(1,on/{total_frames})))':"
                f"x='max(0,min(iw-iw/zoom,iw*{nx:.3f}-iw/zoom/2))':"
                f"y='max(0,min(ih-ih/zoom,ih*{ny:.3f}-ih/zoom/2))':"
                f"d={total_frames}:s={out_w}x{out_h}:fps=30[vbase]"
            )
        else:
            base_v = f"[0:v]scale={out_w}:{out_h}:flags=lanczos,fps=30[vbase]"

        filters = [base_v]
        cur_label = "vbase"
        next_input_idx = 2

        if burn_captions:
            cap_w = _compute_caption_box_width(out_w, presenter_mode)
            cues = _build_timed_caption_cues(caption_text, dur_audio, total_dur)
            for c_idx, (c_start, c_end, c_text) in enumerate(cues):
                cap_png = tmp_dir / f"cap_{c_idx:02d}.png"
                _build_caption_overlay_png(c_text, cap_w, cap_png, badge_text=f"Step {num}")
                inputs.extend(["-loop", "1", "-i", str(cap_png)])
                next_label = f"vcap{c_idx}"
                filters.append(
                    f"[{cur_label}][{next_input_idx}:v]overlay=28:H-h-28:shortest=1:"
                    f"enable='between(t,{c_start:.3f},{c_end:.3f})'[{next_label}]"
                )
                cur_label = next_label
                next_input_idx += 1

        presenter_preflight_info: Optional[dict[str, Any]] = None
        if presenter_mode == "pip":
            pip_mp4 = tmp_dir / "pip.mp4"
            _, presenter_preflight = presenter_engine.render_pip_avatar_video_with_preflight(
                avatar_id=avatar_id,
                envelope_30fps=tts_res["envelope_30fps"],
                duration_sec=total_dur,
                out_mp4=pip_mp4,
                ffmpeg_exe=ffmpeg_exe,
                consent_confirmed=consent_confirmed,
                enable_gpu_pip=enable_gpu_pip,
                min_free_vram_mb=min_free_vram_mb,
            )
            presenter_preflight_info = presenter_preflight.to_dict()
            inputs.extend(["-i", str(pip_mp4)])
            filters.append(f"[{cur_label}][{next_input_idx}:v]overlay=W-w-24:H-h-24:shortest=1[vout]")
            cur_label = "vout"
            next_input_idx += 1

        filters.append("[1:a]apad[aout]")
        filter_complex = ";".join(filters)

        seg_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            str(ffmpeg_exe),
            "-y",
            *inputs,
            "-filter_complex",
            filter_complex,
            "-map",
            f"[{cur_label}]",
            "-map",
            "[aout]",
            "-r",
            "30",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "22",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-ar",
            "44100",
            "-ac",
            "2",
            "-b:a",
            "128k",
            "-t",
            str(total_dur),
            str(seg_path),
        ]
        subprocess.run(cmd, check=True, capture_output=True, text=True)

    return {
        "step_num": num,
        "segment_kind": "step",
        "text": caption_text,
        "narration": narration,
        "duration_sec": total_dur,
        "tts_engine": tts_res["engine"],
        "voice": tts_res["voice"],
        "presenter_preflight": presenter_preflight_info,
    }


def _render_brand_card_image(
    kind: str,
    out_w: int,
    out_h: int,
    title: str,
    subtitle: str,
    pills: list[str],
    out_png: Path,
) -> Path:
    """Render a branded 16:10 dark-mode intro or outro card using Jesse in the Lab assets."""
    assets_dir = PROJECT_DIR / "assets" / "brand"
    bg_path = assets_dir / "jesse_lab_bg.jpg"
    logo_path = assets_dir / "jesse_lab_logo.png"

    if bg_path.is_file():
        with Image.open(bg_path) as bg_im:
            bg_rgb = bg_im.convert("RGB")
            scale = max(out_w / bg_rgb.width, out_h / bg_rgb.height)
            rw, rh = int(round(bg_rgb.width * scale)), int(round(bg_rgb.height * scale))
            bg_resized = bg_rgb.resize((rw, rh), Image.Resampling.LANCZOS)
            left = max(0, (rw - out_w) // 2)
            top = max(0, (rh - out_h) // 2)
            canvas = bg_resized.crop((left, top, left + out_w, top + out_h)).convert("RGBA")
    else:
        canvas = Image.new("RGBA", (out_w, out_h), (11, 17, 32, 255))

    scrim = Image.new("RGBA", (out_w, out_h), (11, 17, 32, 212))
    canvas = Image.alpha_composite(canvas, scrim)
    d = ImageDraw.Draw(canvas)

    # Subtle cyan border frame
    d.rounded_rectangle((36, 36, out_w - 37, out_h - 37), radius=24, outline=(56, 189, 248, 95), width=2)

    center_x = out_w // 2
    y_cursor = 110

    if logo_path.is_file():
        logo_sz = 160
        with Image.open(logo_path) as lim:
            logo_rgba = lim.convert("RGBA").resize((logo_sz, logo_sz), Image.Resampling.LANCZOS)
        d.ellipse(
            (center_x - logo_sz // 2 - 6, y_cursor - 6, center_x + logo_sz // 2 + 6, y_cursor + logo_sz + 6),
            outline=(56, 189, 248, 220),
            width=4,
        )
        canvas.paste(logo_rgba, (center_x - logo_sz // 2, y_cursor), logo_rgba)
        y_cursor += logo_sz + 32
    else:
        y_cursor += 60

    f_eyebrow = _load_caption_font(18)
    f_title = _load_caption_font(46)
    f_sub = _load_caption_font(24)
    f_pill = _load_caption_font(18)

    eyebrow = "JESSE IN THE LAB  ·  OPEN SOURCE" if kind == "intro" else "READY TO RECORD  ·  MIT LICENSE"
    eb_box = d.textbbox((0, 0), eyebrow, font=f_eyebrow)
    d.text((center_x - (eb_box[2] - eb_box[0]) // 2, y_cursor), eyebrow, fill=(56, 189, 248, 255), font=f_eyebrow)
    y_cursor += 38

    t_box = d.textbbox((0, 0), title, font=f_title)
    d.text((center_x - (t_box[2] - t_box[0]) // 2, y_cursor), title, fill=(248, 250, 252, 255), font=f_title)
    y_cursor += 66

    s_box = d.textbbox((0, 0), subtitle, font=f_sub)
    d.text((center_x - (s_box[2] - s_box[0]) // 2, y_cursor), subtitle, fill=(203, 213, 225, 255), font=f_sub)
    y_cursor += 58

    if pills:
        pill_widths = []
        for p in pills[:3]:
            pb = d.textbbox((0, 0), p, font=f_pill)
            pill_widths.append((p, (pb[2] - pb[0]) + 44))
        gap = 18
        total_pw = sum(w for _, w in pill_widths) + gap * (len(pill_widths) - 1)
        px = center_x - total_pw // 2
        for p_text, pw in pill_widths:
            d.rounded_rectangle(
                (px, y_cursor, px + pw, y_cursor + 44),
                radius=22,
                fill=(30, 41, 59, 230),
                outline=(56, 189, 248, 175),
                width=2,
            )
            pb = d.textbbox((0, 0), p_text, font=f_pill)
            d.text((px + (pw - (pb[2] - pb[0])) // 2, y_cursor + 11), p_text, fill=(241, 245, 249, 255), font=f_pill)
            px += pw + gap

    out_png.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_png, "PNG")
    return out_png


def _render_brand_card_segment(
    kind: str,
    session_dir: Path,
    seg_path: Path,
    ffmpeg_exe: Path,
    out_w: int,
    out_h: int,
    voice: str,
    speed: float,
    narration: str,
    caption_text: str,
    burn_captions: bool,
) -> dict[str, Any]:
    """Render an intro hook or closing summary segment with Kokoro TTS and synced captions."""
    mp3_path = session_dir / "assets" / "audio" / f"{kind}.mp3"
    tts_res = tts_engine.synthesize_text_to_audio(
        text=narration,
        mp3_path=mp3_path,
        voice=voice,
        speed=speed,
        allow_download=False,
    )
    dur_audio = float(tts_res["duration_sec"])
    total_dur = max(3.5, round(dur_audio + 0.65, 2))
    total_frames = max(30, int(math.ceil(total_dur * 30.0)))

    title = "LabGuide Studio v3.0" if kind == "intro" else "100% Local. Zero Cloud."
    subtitle = (
        "Private Windows 11 Workflow Recorder & AI SOP Studio"
        if kind == "intro"
        else "Gemma 4 E4B Vision  ·  Kokoro CPU TTS  ·  1-Click Exports"
    )
    pills = (
        ["0 Cloud Uploads", "8 GB VRAM Safe", "Kokoro CPU TTS"]
        if kind == "intro"
        else ["Standalone HTML & DOCX", "Manual PII Redaction", "replay.py Automation"]
    )
    badge = "Jesse in the Lab" if kind == "intro" else "Summary"

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        card_png = tmp_dir / f"{kind}_card.png"
        _render_brand_card_image(kind, out_w, out_h, title, subtitle, pills, card_png)

        inputs = ["-loop", "1", "-i", str(card_png), "-i", str(mp3_path)]
        if kind == "intro":
            zoom_expr = f"1+0.06*0.5*(1-cos(PI*min(1,on/{total_frames})))"
            fade_tail = ""
        else:
            zoom_expr = f"1.06-0.06*0.5*(1-cos(PI*min(1,on/{total_frames})))"
            fade_start = max(0.2, total_dur - 0.55)
            fade_tail = f",fade=t=out:st={fade_start:.2f}:d=0.55"

        base_v = (
            f"[0:v]scale={out_w * 2}:{out_h * 2}:flags=lanczos,"
            f"zoompan=z='{zoom_expr}':"
            f"x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':"
            f"d={total_frames}:s={out_w}x{out_h}:fps=30{fade_tail}[vbase]"
        )
        filters = [base_v]
        cur_label = "vbase"
        next_input_idx = 2

        if burn_captions:
            cap_w = _compute_caption_box_width(out_w, "none")
            cues = _build_timed_caption_cues(caption_text, dur_audio, total_dur, max_chars=88)
            for c_idx, (c_start, c_end, c_text) in enumerate(cues):
                cap_png = tmp_dir / f"{kind}_cap_{c_idx:02d}.png"
                _build_caption_overlay_png(c_text, cap_w, cap_png, badge_text=badge)
                inputs.extend(["-loop", "1", "-i", str(cap_png)])
                next_label = f"vcap{c_idx}"
                filters.append(
                    f"[{cur_label}][{next_input_idx}:v]overlay=(W-w)/2:H-h-28:shortest=1:"
                    f"enable='between(t,{c_start:.3f},{c_end:.3f})'[{next_label}]"
                )
                cur_label = next_label
                next_input_idx += 1

        filters.append("[1:a]apad[aout]")
        filter_complex = ";".join(filters)

        seg_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            str(ffmpeg_exe),
            "-y",
            *inputs,
            "-filter_complex",
            filter_complex,
            "-map",
            f"[{cur_label}]",
            "-map",
            "[aout]",
            "-r",
            "30",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "22",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-ar",
            "44100",
            "-ac",
            "2",
            "-b:a",
            "128k",
            "-t",
            str(total_dur),
            str(seg_path),
        ]
        subprocess.run(cmd, check=True, capture_output=True, text=True)

    return {
        "step_num": 0 if kind == "intro" else 999,
        "segment_kind": kind,
        "text": caption_text,
        "narration": narration,
        "duration_sec": total_dur,
        "tts_engine": tts_res["engine"],
        "voice": tts_res["voice"],
        "presenter_preflight": presenter_preflight_info,
    }


def _concat_segments(seg_paths: list[Path], out_mp4: Path, ffmpeg_exe: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        concat_file = Path(tmp) / "concat.txt"
        concat_file.write_text(
            "\n".join(f"file '{p.as_posix()}'" for p in seg_paths),
            encoding="utf-8",
        )
        subprocess.run(
            [
                str(ffmpeg_exe),
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_file),
                "-c",
                "copy",
                str(out_mp4),
            ],
            check=True,
            capture_output=True,
            text=True,
        )


def render_session_video_sop(
    session_dir: Path,
    voice: str = "af_heart",
    speed: float = 1.0,
    presenter_mode: str = "none",
    avatar_id: str = "aria_architect",
    consent_confirmed: bool = False,
    zoom_to_click: bool = True,
    burn_captions: bool = True,
    include_intro_outro: bool = False,
    intro_narration: Optional[str] = None,
    intro_caption: Optional[str] = None,
    outro_narration: Optional[str] = None,
    outro_caption: Optional[str] = None,
    enable_gpu_pip: bool = False,
    min_free_vram_mb: int = presenter_engine.HEADROOM_FLOOR_MB,
) -> dict[str, Any]:
    """Render full CPU-only video SOP (Kokoro TTS + zoom-to-click + optional legal PiP + SRT)."""
    if presenter_mode not in {"none", "pip"}:
        raise ValueError("presenter_mode must be 'none' or 'pip'.")
    if presenter_mode == "pip" and not consent_confirmed:
        raise ValueError(
            "Explicit ownership/consent confirmation is required to render an AI Presenter PiP."
        )

    resolved = session_manager.resolve_safe_session_dir(session_dir)
    ffmpeg_exe = tts_engine.find_ffmpeg_executable()

    with labguide_engine.connect_sqlite(resolved / "session.db") as conn:
        conn.row_factory = sqlite3.Row
        steps = [dict(r) for r in conn.execute("SELECT * FROM steps ORDER BY step_num ASC").fetchall()]
    if not steps:
        raise ValueError("Cannot render video for a session with 0 steps.")

    first_img = resolved / str(steps[0]["full_image"])
    with Image.open(first_img) as im:
        out_w = im.width - (im.width % 2)
        out_h = im.height - (im.height % 2)

    cache_dir = resolved / ".video_cache"
    if cache_dir.exists():
        shutil.rmtree(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)

    timings: list[dict[str, Any]] = []
    seg_paths: list[Path] = []
    cursor_sec = 0.0
    used_engine = "sapi"

    if include_intro_outro:
        intro_narr = intro_narration or (
            "Welcome to LabGuide Studio by Jesse in the Lab. "
            "Turn Windows workflows into private, AI-narrated guides in minutes."
        )
        intro_cap = intro_caption or intro_narr
        intro_seg = cache_dir / "intro_seg.mp4"
        intro_info = _render_brand_card_segment(
            kind="intro",
            session_dir=resolved,
            seg_path=intro_seg,
            ffmpeg_exe=ffmpeg_exe,
            out_w=out_w,
            out_h=out_h,
            voice=voice,
            speed=speed,
            narration=intro_narr,
            caption_text=intro_cap,
            burn_captions=burn_captions,
        )
        used_engine = intro_info["tts_engine"]
        intro_info["start_sec"] = round(cursor_sec, 3)
        cursor_sec += float(intro_info["duration_sec"])
        timings.append(intro_info)
        seg_paths.append(intro_seg)

    for step in steps:
        num = int(step["step_num"])
        seg_path = cache_dir / f"seg_{num:03d}.mp4"
        info = _render_single_segment(
            step=step,
            session_dir=resolved,
            seg_path=seg_path,
            ffmpeg_exe=ffmpeg_exe,
            voice=voice,
            speed=speed,
            presenter_mode=presenter_mode,
            avatar_id=avatar_id,
            consent_confirmed=consent_confirmed,
            zoom_to_click=zoom_to_click,
            burn_captions=burn_captions,
            enable_gpu_pip=enable_gpu_pip,
            min_free_vram_mb=min_free_vram_mb,
        )
        used_engine = info["tts_engine"]
        info["start_sec"] = round(cursor_sec, 3)
        cursor_sec += float(info["duration_sec"])
        timings.append(info)
        seg_paths.append(seg_path)

    if include_intro_outro:
        outro_narr = outro_narration or (
            "That is LabGuide Studio version three: zero cloud uploads, local Gemma 4 E4B, "
            "and one-click exports. Built by Jesse in the Lab."
        )
        outro_cap = outro_caption or outro_narr
        outro_seg = cache_dir / "outro_seg.mp4"
        outro_info = _render_brand_card_segment(
            kind="outro",
            session_dir=resolved,
            seg_path=outro_seg,
            ffmpeg_exe=ffmpeg_exe,
            out_w=out_w,
            out_h=out_h,
            voice=voice,
            speed=speed,
            narration=outro_narr,
            caption_text=outro_cap,
            burn_captions=burn_captions,
        )
        used_engine = outro_info["tts_engine"]
        outro_info["start_sec"] = round(cursor_sec, 3)
        cursor_sec += float(outro_info["duration_sec"])
        timings.append(outro_info)
        seg_paths.append(outro_seg)

    out_mp4 = resolved / "walkthrough.mp4"
    _concat_segments(seg_paths, out_mp4, ffmpeg_exe)

    srt_text = tts_engine.build_srt_subtitles(timings)
    (resolved / "walkthrough.srt").write_text(srt_text, encoding="utf-8")

    render_meta = {
        "voice": voice,
        "speed": speed,
        "presenter_mode": presenter_mode,
        "avatar_id": avatar_id,
        "consent_confirmed": consent_confirmed,
        "zoom_to_click": zoom_to_click,
        "burn_captions": burn_captions,
        "include_intro_outro": include_intro_outro,
        "timings": timings,
    }
    (cache_dir / "render_config.json").write_text(json.dumps(render_meta, indent=2), encoding="utf-8")

    engine = labguide_engine.LabGuideEngine(
        session_dir=resolved,
        title=None,
        redact_pii=False,
        session_status=None,
    )
    engine.compile_guide(use_ollama=False)

    return {
        "detail": session_manager.get_session_detail(resolved),
        "tts_engine": used_engine,
        "duration_sec": round(cursor_sec, 2),
        "video_path": str(out_mp4),
    }


def rerender_single_step(
    session_dir: Path,
    step_num: int,
    voice: Optional[str] = None,
    speed: Optional[float] = None,
    presenter_mode: Optional[str] = None,
    avatar_id: Optional[str] = None,
    consent_confirmed: Optional[bool] = None,
    zoom_to_click: Optional[bool] = None,
    burn_captions: Optional[bool] = None,
) -> dict[str, Any]:
    """Re-render only one changed step segment and re-concatenate walkthrough.mp4."""
    resolved = session_manager.resolve_safe_session_dir(session_dir)
    cache_dir = resolved / ".video_cache"
    cfg_path = cache_dir / "render_config.json"
    if not cfg_path.is_file():
        return render_session_video_sop(
            resolved,
            voice=voice or "af_heart",
            speed=speed or 1.0,
            presenter_mode=presenter_mode or "none",
            avatar_id=avatar_id or "aria_architect",
            consent_confirmed=bool(consent_confirmed),
            zoom_to_click=True if zoom_to_click is None else zoom_to_click,
            burn_captions=True if burn_captions is None else burn_captions,
        )

    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    v_voice = voice or cfg.get("voice", "af_heart")
    v_speed = float(speed if speed is not None else cfg.get("speed", 1.0))
    v_mode = presenter_mode or cfg.get("presenter_mode", "none")
    v_avatar = avatar_id or cfg.get("avatar_id", "aria_architect")
    v_consent = bool(consent_confirmed if consent_confirmed is not None else cfg.get("consent_confirmed", False))
    v_zoom = bool(zoom_to_click if zoom_to_click is not None else cfg.get("zoom_to_click", True))
    v_burn = bool(burn_captions if burn_captions is not None else cfg.get("burn_captions", True))

    if v_mode == "pip" and not v_consent:
        raise ValueError("Explicit consent confirmation is required for Presenter PiP.")

    with labguide_engine.connect_sqlite(resolved / "session.db") as conn:
        conn.row_factory = sqlite3.Row
        steps = [dict(r) for r in conn.execute("SELECT * FROM steps ORDER BY step_num ASC").fetchall()]

    target_step = next((s for s in steps if int(s["step_num"]) == int(step_num)), None)
    if not target_step:
        raise ValueError(f"Step {step_num} not found.")

    ffmpeg_exe = tts_engine.find_ffmpeg_executable()
    seg_path = cache_dir / f"seg_{int(step_num):03d}.mp4"
    updated_info = _render_single_segment(
        step=target_step,
        session_dir=resolved,
        seg_path=seg_path,
        ffmpeg_exe=ffmpeg_exe,
        voice=v_voice,
        speed=v_speed,
        presenter_mode=v_mode,
        avatar_id=v_avatar,
        consent_confirmed=v_consent,
        zoom_to_click=v_zoom,
        burn_captions=v_burn,
    )

    old_timings = {int(t["step_num"]): t for t in cfg.get("timings", [])}
    old_timings[int(step_num)] = updated_info

    seg_paths: list[Path] = []
    new_timings: list[dict[str, Any]] = []
    cursor = 0.0
    intro_seg = cache_dir / "intro_seg.mp4"
    if cfg.get("include_intro_outro") and intro_seg.is_file():
        intro_info = dict(old_timings.get(0) or {"step_num": 0, "segment_kind": "intro", "text": "", "duration_sec": 4.0})
        intro_info["start_sec"] = round(cursor, 3)
        cursor += float(intro_info["duration_sec"])
        new_timings.append(intro_info)
        seg_paths.append(intro_seg)

    for s in steps:
        num = int(s["step_num"])
        sp = cache_dir / f"seg_{num:03d}.mp4"
        if not sp.is_file():
            info = _render_single_segment(
                step=s,
                session_dir=resolved,
                seg_path=sp,
                ffmpeg_exe=ffmpeg_exe,
                voice=v_voice,
                speed=v_speed,
                presenter_mode=v_mode,
                avatar_id=v_avatar,
                consent_confirmed=v_consent,
                zoom_to_click=v_zoom,
                burn_captions=v_burn,
            )
        else:
            info = dict(old_timings.get(num) or {"step_num": num, "text": s.get("step_instruction", ""), "duration_sec": 3.0})
        info["start_sec"] = round(cursor, 3)
        cursor += float(info["duration_sec"])
        new_timings.append(info)
        seg_paths.append(sp)

    outro_seg = cache_dir / "outro_seg.mp4"
    if cfg.get("include_intro_outro") and outro_seg.is_file():
        outro_info = dict(old_timings.get(999) or {"step_num": 999, "segment_kind": "outro", "text": "", "duration_sec": 5.0})
        outro_info["start_sec"] = round(cursor, 3)
        cursor += float(outro_info["duration_sec"])
        new_timings.append(outro_info)
        seg_paths.append(outro_seg)

    out_mp4 = resolved / "walkthrough.mp4"
    _concat_segments(seg_paths, out_mp4, ffmpeg_exe)
    (resolved / "walkthrough.srt").write_text(tts_engine.build_srt_subtitles(new_timings), encoding="utf-8")
    cfg["timings"] = new_timings
    cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")

    engine = labguide_engine.LabGuideEngine(
        session_dir=resolved,
        title=None,
        redact_pii=False,
        session_status=None,
    )
    engine.compile_guide(use_ollama=False)
    return {
        "detail": session_manager.get_session_detail(resolved),
        "rerendered_step": int(step_num),
        "duration_sec": round(cursor, 2),
    }
