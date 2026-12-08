from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


class MediaAnalysisError(RuntimeError):
    pass


def _binary(name: str) -> str:
    value = shutil.which(name)
    if not value:
        raise MediaAnalysisError(
            f"{name} was not found on PATH. Install FFmpeg (ffmpeg and ffprobe) and restart the Studio."
        )
    return value


def _run(command: list[str], timeout: int, label: str) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise MediaAnalysisError(f"{label} timed out. Try a shorter reference video.") from exc
    except OSError as exc:
        raise MediaAnalysisError(f"Could not start {label}. Check the FFmpeg installation.") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()[-700:]
        raise MediaAnalysisError(f"{label} failed." + (f" {detail}" if detail else ""))
    return result


def _ratio(value: str | None) -> float | None:
    if not value or value in {"0/0", "N/A"}:
        return None
    try:
        numerator, denominator = value.split("/", 1)
        denominator_value = float(denominator)
        if denominator_value == 0:
            return None
        return float(numerator) / denominator_value
    except (ValueError, ZeroDivisionError):
        return None


def _parse_timecode(value: str) -> float | None:
    try:
        result = float(value)
        return result if math.isfinite(result) and result >= 0 else None
    except (TypeError, ValueError):
        return None


def _sample_frame(ffmpeg: str, path: Path, timestamp: float) -> bytes:
    try:
        result = subprocess.run(
            [
                ffmpeg, "-hide_banner", "-loglevel", "error",
                "-ss", f"{timestamp:.3f}", "-i", str(path),
                "-frames:v", "1", "-vf", "scale=640:640:force_original_aspect_ratio=decrease",
                "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1",
            ],
            capture_output=True,
            timeout=45,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise MediaAnalysisError("Reference frame extraction failed or timed out.") from exc
    if result.returncode != 0 or not result.stdout:
        raise MediaAnalysisError(f"Could not extract a representative frame at {timestamp:.1f}s.")
    return result.stdout


def select_reference_sample_times(
    duration_seconds: float,
    cut_times: list[float],
    max_samples: int = 12,
) -> list[float]:
    """Return representative shot midpoints, capped to control vision cost."""
    if not isinstance(duration_seconds, (int, float)) or isinstance(duration_seconds, bool) or not math.isfinite(duration_seconds) or duration_seconds <= 0:
        raise ValueError("Reference video duration must be positive.")
    if isinstance(max_samples, bool) or not isinstance(max_samples, int) or max_samples < 1:
        raise ValueError("Maximum reference frame count must be a positive integer.")
    valid_cuts = sorted({
        round(float(value), 3)
        for value in cut_times
        if isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and 0.05 < value < duration_seconds - 0.05
    })
    boundaries = [0.0]
    for timestamp in valid_cuts:
        if timestamp - boundaries[-1] > 0.15:
            boundaries.append(timestamp)
    boundaries.append(float(duration_seconds))
    intervals = [
        (boundaries[index], boundaries[index + 1])
        for index in range(len(boundaries) - 1)
        if boundaries[index + 1] - boundaries[index] > 0.04
    ]
    if not intervals:
        return [round(duration_seconds / 2, 3)]
    if len(intervals) == 1 and max_samples > 1:
        start, end = intervals[0]
        fractions = (0.2, 0.5, 0.8)[:max_samples]
        return sorted({round(start + (end - start) * fraction, 3) for fraction in fractions})
    if len(intervals) > max_samples:
        indices = sorted({
            round(index * (len(intervals) - 1) / max(1, max_samples - 1))
            for index in range(max_samples)
        })
        intervals = [intervals[index] for index in indices]
    return [round((start + end) / 2, 3) for start, end in intervals]


def analyze_reference_video(path: str | Path) -> dict[str, Any]:
    """Probe a local video and collect edit-relevant timing/audio/frame evidence.

    This is deterministic media analysis, not a claim to recover the original editor's
    timeline, plugin settings, or source project.
    """
    video_path = Path(path).resolve()
    if not video_path.is_file():
        raise MediaAnalysisError("Reference video file was not found.")
    ffprobe = _binary("ffprobe")
    ffmpeg = _binary("ffmpeg")

    probe = _run(
        [
            ffprobe, "-v", "error", "-show_entries",
            "format=duration,bit_rate,format_name:stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,sample_rate,channels",
            "-of", "json", str(video_path),
        ],
        timeout=30,
        label="Video metadata inspection",
    )
    try:
        data = json.loads(probe.stdout)
    except json.JSONDecodeError as exc:
        raise MediaAnalysisError("FFprobe returned invalid video metadata.") from exc

    streams = data.get("streams", []) if isinstance(data, dict) else []
    video_stream = next((item for item in streams if item.get("codec_type") == "video"), None)
    audio_stream = next((item for item in streams if item.get("codec_type") == "audio"), None)
    if not video_stream:
        raise MediaAnalysisError("The uploaded file does not contain a video stream.")

    format_info = data.get("format", {}) if isinstance(data, dict) else {}
    duration = _parse_timecode(format_info.get("duration"))
    if duration is None or duration <= 0:
        raise MediaAnalysisError("Could not determine the reference video's duration.")
    if duration > 900:
        raise MediaAnalysisError("Reference videos are limited to 15 minutes for analysis.")
    width = int(video_stream.get("width") or 0)
    height = int(video_stream.get("height") or 0)
    fps = _ratio(video_stream.get("avg_frame_rate")) or _ratio(video_stream.get("r_frame_rate"))
    if width <= 0 or height <= 0:
        raise MediaAnalysisError("The reference video has invalid frame dimensions.")

    cut_result = _run(
        [
            ffmpeg, "-hide_banner", "-i", str(video_path),
            "-vf", "select='gt(scene,0.28)',showinfo",
            "-an", "-f", "null", "-",
        ],
        timeout=180,
        label="Scene-change detection",
    )
    cut_times = []
    for match in re.finditer(r"pts_time:([0-9]+(?:\.[0-9]+)?)", cut_result.stderr):
        timestamp = _parse_timecode(match.group(1))
        if timestamp is not None and 0.05 < timestamp < duration - 0.05:
            if not cut_times or timestamp - cut_times[-1] > 0.15:
                cut_times.append(round(timestamp, 3))
        if len(cut_times) >= 500:
            break

    audio_report: dict[str, Any] = {
        "present": bool(audio_stream),
        "mean_volume_db": None,
        "silence_segments": [],
    }
    if audio_stream:
        audio_result = _run(
            [
                ffmpeg, "-hide_banner", "-i", str(video_path),
                "-vn", "-af", "silencedetect=noise=-38dB:d=0.35,volumedetect",
                "-f", "null", "-",
            ],
            timeout=180,
            label="Audio analysis",
        )
        mean_match = re.search(r"mean_volume:\s*(-?[0-9.]+)\s*dB", audio_result.stderr)
        if mean_match:
            audio_report["mean_volume_db"] = float(mean_match.group(1))
        silence_start = None
        for line in audio_result.stderr.splitlines():
            start_match = re.search(r"silence_start:\s*([0-9.]+)", line)
            end_match = re.search(r"silence_end:\s*([0-9.]+)", line)
            if start_match:
                silence_start = float(start_match.group(1))
            if end_match:
                end_time = float(end_match.group(1))
                if silence_start is not None and end_time > silence_start:
                    audio_report["silence_segments"].append({
                        "start_seconds": round(silence_start, 3),
                        "end_seconds": round(end_time, 3),
                        "duration_seconds": round(end_time - silence_start, 3),
                    })
                silence_start = None
        audio_report["silence_segments"] = audio_report["silence_segments"][:100]

    cut_intervals = [
        cut_times[index] - (cut_times[index - 1] if index else 0.0)
        for index in range(len(cut_times))
    ]
    if cut_times:
        last_interval = max(0.0, duration - cut_times[-1])
        cut_intervals.append(last_interval)
    average_shot = sum(cut_intervals) / len(cut_intervals) if cut_intervals else duration
    sorted_intervals = sorted(cut_intervals)
    median_shot = (
        sorted_intervals[len(sorted_intervals) // 2]
        if sorted_intervals else duration
    )

    sample_times = select_reference_sample_times(duration, cut_times, max_samples=12)
    frames = []
    for index, timestamp in enumerate(sample_times):
        frame_bytes = _sample_frame(ffmpeg, video_path, timestamp)
        import base64
        frames.append({
            "timestamp_seconds": timestamp,
            "label": f"Shot {index + 1} representative frame at {timestamp:.1f}s",
            "data_url": "data:image/jpeg;base64," + base64.b64encode(frame_bytes).decode("ascii"),
        })

    return {
        "metadata": {
            "duration_seconds": round(duration, 3),
            "width": width,
            "height": height,
            "fps": round(fps, 3) if fps else None,
            "video_codec": video_stream.get("codec_name"),
            "audio_codec": audio_stream.get("codec_name") if audio_stream else None,
            "bitrate": int(format_info.get("bit_rate")) if str(format_info.get("bit_rate", "")).isdigit() else None,
            "format": format_info.get("format_name"),
        },
        "cut_analysis": {
            "scene_change_count": len(cut_times),
            "scene_change_seconds": cut_times,
            "average_shot_seconds": round(average_shot, 3),
            "median_shot_seconds": round(median_shot, 3),
            "estimated_cuts_per_minute": round(len(cut_times) / max(duration, 1) * 60, 2),
            "threshold": 0.28,
        },
        "audio_analysis": audio_report,
        "frames": frames,
    }


def _extract_audio_waveform(path: str | Path, duration_seconds: float, max_bins: int = 48) -> list[float]:
    """Extract a compact RMS waveform; only the first five minutes are sampled."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return []
    import array
    import sys
    sample_duration = min(max(0.0, float(duration_seconds)), 300.0)
    if sample_duration <= 0:
        return []
    try:
        result = subprocess.run(
            [
                ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(Path(path).resolve()),
                "-map", "0:a:0", "-vn", "-t", f"{sample_duration:.3f}",
                "-ac", "1", "-ar", "4000", "-f", "s16le", "pipe:1",
            ],
            capture_output=True, timeout=90, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode != 0 or len(result.stdout) < 2:
        return []
    pcm = array.array("h")
    pcm.frombytes(result.stdout[:len(result.stdout) - (len(result.stdout) % 2)])
    if sys.byteorder != "little":
        pcm.byteswap()
    if not pcm:
        return []
    bin_count = min(max_bins, len(pcm))
    rms_values = []
    for index in range(bin_count):
        start = index * len(pcm) // bin_count
        end = max(start + 1, (index + 1) * len(pcm) // bin_count)
        energy = sum(float(sample) * float(sample) for sample in pcm[start:end]) / (end - start)
        rms_values.append(math.sqrt(energy))
    peak = max(rms_values) if rms_values else 0.0
    if peak <= 0:
        return [0.0] * len(rms_values)
    return [round(min(1.0, max(0.0, value / peak)), 3) for value in rms_values]
def probe_media_asset(path: str | Path) -> dict[str, Any]:
    """Read imported audio/video metadata with FFprobe without loading the media into memory."""
    media_path = Path(path).resolve()
    if not media_path.is_file():
        raise MediaAnalysisError("The imported media file could not be found.")
    ffprobe = _binary("ffprobe")
    result = _run(
        [
            ffprobe, "-v", "error", "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height,avg_frame_rate,r_frame_rate",
            "-of", "json", str(media_path),
        ],
        timeout=30,
        label="Imported media metadata inspection",
    )
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise MediaAnalysisError("FFprobe returned invalid imported-media metadata.") from exc
    if not isinstance(data, dict) or not isinstance(data.get("streams", []), list):
        raise MediaAnalysisError("FFprobe returned an unexpected imported-media response.")
    streams = data.get("streams", [])
    video = next((item for item in streams if isinstance(item, dict) and item.get("codec_type") == "video"), None)
    audio = next((item for item in streams if isinstance(item, dict) and item.get("codec_type") == "audio"), None)
    duration = _parse_timecode((data.get("format") or {}).get("duration"))
    if duration is None or duration <= 0:
        raise MediaAnalysisError("The imported media duration could not be determined.")
    fps = (_ratio(video.get("avg_frame_rate")) or _ratio(video.get("r_frame_rate"))) if video else None
    waveform_samples = _extract_audio_waveform(media_path, duration) if audio else []
    return {
        "duration_seconds": round(duration, 3),
        "waveform_samples": waveform_samples,
        "waveform_duration_seconds": round(min(duration, 300.0), 3) if waveform_samples else 0.0,
        "width": int(video.get("width") or 0) if video else None,
        "height": int(video.get("height") or 0) if video else None,
        "fps": round(fps, 3) if fps else None,
        "has_video": video is not None,
        "has_audio": audio is not None,
        "video_codec": video.get("codec_name") if video else None,
        "audio_codec": audio.get("codec_name") if audio else None,
    }


def inspect_rendered_video(
    path: str | Path,
    expected_duration: float | None = None,
    expected_width: int = 1080,
    expected_height: int = 1920,
) -> dict[str, Any]:
    """Check final MP4 structure and flag common black/silent-output problems."""
    video_path = Path(path).resolve()
    ffprobe = _binary("ffprobe")
    ffmpeg = _binary("ffmpeg")
    probe = _run(
        [
            ffprobe, "-v", "error", "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate",
            "-of", "json", str(video_path),
        ],
        timeout=30,
        label="Rendered video validation",
    )
    data = json.loads(probe.stdout)
    streams = data.get("streams", [])
    video_stream = next((item for item in streams if item.get("codec_type") == "video"), None)
    audio_stream = next((item for item in streams if item.get("codec_type") == "audio"), None)
    duration = _parse_timecode(data.get("format", {}).get("duration"))
    width = int(video_stream.get("width") or 0) if video_stream else 0
    height = int(video_stream.get("height") or 0) if video_stream else 0
    duration_matches = (
        expected_duration is None
        or (duration is not None and abs(duration - expected_duration) <= max(2.0, expected_duration * 0.08))
    )
    checks = {
        "file_exists": video_path.is_file(),
        "file_nonempty": video_path.is_file() and video_path.stat().st_size >= 1024,
        "video_stream": video_stream is not None,
        "positive_duration": duration is not None and duration > 0,
        "h264_video": bool(video_stream and video_stream.get("codec_name") == "h264"),
        "resolution_match": bool(width == expected_width and height == expected_height),
        "duration_match": duration_matches,
    }
    warnings = []
    if not audio_stream:
        warnings.append("No audio stream was detected in the rendered MP4.")
    if not duration_matches:
        warnings.append("Rendered duration differs noticeably from the planned duration.")
    if video_stream and not checks["resolution_match"]:
        warnings.append(f"Rendered dimensions are {width}×{height}; expected {expected_width}×{expected_height}.")

    black_segments = []
    black_result = _run(
        [
            ffmpeg, "-hide_banner", "-i", str(video_path),
            "-vf", "blackdetect=d=0.75:pix_th=0.10",
            "-an", "-f", "null", "-",
        ],
        timeout=180,
        label="Black-frame validation",
    )
    for match in re.finditer(
        r"black_start:([0-9.]+)\s+black_end:([0-9.]+)\s+black_duration:([0-9.]+)",
        black_result.stderr,
    ):
        black_segments.append({
            "start_seconds": float(match.group(1)),
            "end_seconds": float(match.group(2)),
            "duration_seconds": float(match.group(3)),
        })
    if black_segments:
        warnings.append(f"Detected {len(black_segments)} black segment(s) lasting at least 0.75 seconds.")

    audio_silence_segments = []
    mean_audio_volume_db = None
    if audio_stream:
        audio_result = _run(
            [
                ffmpeg, "-hide_banner", "-i", str(video_path),
                "-vn", "-af", "silencedetect=noise=-45dB:d=1.0,volumedetect",
                "-f", "null", "-",
            ],
            timeout=180,
            label="Rendered audio quality validation",
        )
        mean_match = re.search(r"mean_volume:\s*(-?[0-9.]+)\s*dB", audio_result.stderr)
        if mean_match:
            mean_audio_volume_db = float(mean_match.group(1))
        silence_start = None
        for line in audio_result.stderr.splitlines():
            start_match = re.search(r"silence_start:\s*([0-9.]+)", line)
            end_match = re.search(r"silence_end:\s*([0-9.]+)", line)
            if start_match:
                silence_start = float(start_match.group(1))
            if end_match and silence_start is not None:
                silence_end = float(end_match.group(1))
                if silence_end > silence_start:
                    audio_silence_segments.append({
                        "start_seconds": round(silence_start, 3),
                        "end_seconds": round(silence_end, 3),
                        "duration_seconds": round(silence_end - silence_start, 3),
                    })
                silence_start = None
        if silence_start is not None and duration is not None and duration > silence_start:
            audio_silence_segments.append({
                "start_seconds": round(silence_start, 3),
                "end_seconds": round(duration, 3),
                "duration_seconds": round(duration - silence_start, 3),
            })
        audio_silence_segments = audio_silence_segments[:100]
        if mean_audio_volume_db is not None and mean_audio_volume_db <= -55:
            warnings.append("The rendered audio track is extremely quiet; check voice and music levels.")
        long_silences = [segment for segment in audio_silence_segments if segment["duration_seconds"] >= 2.5]
        if long_silences:
            warnings.append(f"Detected {len(long_silences)} long silent audio section(s) of at least 2.5 seconds.")

    return {
        "ok": all(checks.values()),
        "checks": checks,
        "duration_seconds": round(duration, 3) if duration is not None else None,
        "width": width or None,
        "height": height or None,
        "aspect_ratio": round(width / height, 4) if height else None,
        "fps": _ratio(video_stream.get("r_frame_rate")) if video_stream else None,
        "audio_present": audio_stream is not None,
        "mean_audio_volume_db": mean_audio_volume_db,
        "audio_silence_segments": audio_silence_segments,
        "black_segments": black_segments[:100],
        "warnings": warnings,
    }
