from __future__ import annotations

import argparse
import array
import base64
import hashlib
import io
import itertools
import json
import logging
import math
import os
import queue
import re
import secrets
import shutil
import sys
import sqlite3
import struct
import subprocess
import threading
import time
import uuid
import webbrowser
import wave
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, unquote, urlsplit
from urllib.request import Request, urlopen

from editing_engine import build_editing_plan, validate_editing_plan
from media_analysis import MediaAnalysisError, analyze_reference_video, inspect_rendered_video, probe_media_asset


APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"
DATA_DIR = APP_DIR / "data"
DATABASE_PATH = DATA_DIR / "studio.sqlite3"
RENDERER_DIR = APP_DIR / "renderer"
RENDER_OUTPUT_DIR = DATA_DIR / "renders"
RENDER_WORK_DIR = DATA_DIR / "render_jobs"
CHARACTER_LIBRARY_FOLDER = "00000000000000000000000000000000"
REFERENCE_DIR = DATA_DIR / "reference_videos"
TTS_CACHE_DIR = DATA_DIR / "tts_cache"
GROQ_API_ROOT = "https://api.groq.com/openai/v1"
SARVAM_API_ROOT = "https://api.sarvam.ai"
DEFAULT_MODEL = "qwen/qwen3.8-27b"
DEFAULT_SARVAM_MODEL = "bulbul:v4-flash"
MAX_BODY_BYTES = 1_000_000
MAX_SCENE_CLIP_BYTES = 200 * 1024 * 1024
MAX_INPUT_CHARS = 30_000
MAX_SCENES = 160
LOGGER = logging.getLogger("ai_video_studio")
EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="studio-ai")
JOB_STATE_LOCK = threading.RLock()
JOB_CANCEL_EVENTS: dict[str, threading.Event] = {}
RENDER_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="story-render")
RENDER_STATE_LOCK = threading.RLock()
RENDER_CANCEL_EVENTS: dict[str, threading.Event] = {}
RENDER_PROCESSES: dict[str, subprocess.Popen] = {}
RENDER_TIMEOUT_SECONDS = 3 * 60 * 60
SPEECH_CUE_GAP_SECONDS = 0.18
SPEECH_LEAD_IN_SECONDS = 0.35
MAX_SPEECH_SILENCE_SECONDS = 3.0
SPEECH_WORDS_PER_SECOND_DEFAULT = 2.0

LANGUAGES = {
    "en": "English",
    "te": "Telugu",
    "hi": "Hindi",
    "ta": "Tamil",
    "kn": "Kannada",
    "ml": "Malayalam",
    "bn": "Bengali",
    "mr": "Marathi",
    "gu": "Gujarati",
    "es": "Spanish",
    "fr": "French",
    "ar": "Arabic",
    "pt": "Portuguese",
    "id": "Indonesian",
}
CATEGORIES = {
    "comedy",
    "education",
    "motivation",
    "entertainment",
    "storytelling",
    "horror",
    "adventure",
    "fantasy",
    "business",
    "facts",
    "news_explainer",
    "custom",
}
ANIMATION_STYLES = {"stick_figure", "3d"}
SCORE_KEYS = (
    "hook_strength",
    "story_clarity",
    "audience_engagement",
    "originality",
    "emotional_impact",
    "duration_suitability",
    "visual_potential",
)
MOTION_EASINGS = {"linear", "ease_in", "ease_out", "ease_in_out"}
MOTION_ACTIONS = {
    "celebrate",
    "dance",
    "enter",
    "fight",
    "gesture",
    "hug",
    "jump",
    "look",
    "point",
    "reach",
    "react",
    "run",
    "sit",
    "stand",
    "talk",
    "turn",
    "walk",
    "wave",
}
ENVIRONMENT_KINDS = {
    "animal",
    "building",
    "cloud",
    "fence",
    "flower",
    "mountain",
    "moon",
    "plant",
    "rock",
    "stars",
    "sun",
    "tree",
    "water",
}
ENVIRONMENT_ACTIONS = {
    "fly",
    "graze",
    "hop",
    "run",
    "rustle",
    "still",
    "sway",
    "swim",
    "walk",
}
ENVIRONMENT_POSITIONS = {"background", "center", "left", "right"}
EDITING_INTENTS = {"hook", "setup", "explanation", "action", "reveal", "emotional", "comedy", "ending", "neutral"}
EDITING_TONES = {"neutral", "curious", "excited", "serious", "emotional", "comedic", "suspense", "action", "informative"}
SHOT_PREFERENCES = {"auto", "wide", "medium", "close_up", "insert"}
CAMERA_PREFERENCES = {"auto", "static", "slow_push_in", "push_in", "pull_out", "pan_left", "pan_right", "tracking"}
TRANSITION_PREFERENCES = {"auto", "cut", "fade", "whip"}
SARVAM_LANGUAGE_CODES = {
    "bn": "bn-IN",
    "en": "en-IN",
    "gu": "gu-IN",
    "hi": "hi-IN",
    "kn": "kn-IN",
    "ml": "ml-IN",
    "mr": "mr-IN",
    "od": "od-IN",
    "pa": "pa-IN",
    "ta": "ta-IN",
    "te": "te-IN",
}
SARVAM_DEFAULT_SPEAKERS = {
    "bn": "roopa_bn_conversational",
    "en": "shubh_en_narration",
    "gu": "pooja_gu_conversational",
    "hi": "shubh_hi_stories_dramatic",
    "kn": "chaitra_kn_narration",
    "ml": "shubh_enhi_ads",
    "mr": "ritu_mr_narration",
    "od": "shubh_enhi_ads",
    "pa": "harpreet_pa_narration",
    "ta": "vijay_ta_narration",
    "te": "kavitha_te_narration",
}


class StudioError(Exception):
    pass


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read_env_file(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        candidate = line.strip()
        if candidate.startswith("export "):
            candidate = candidate[7:].lstrip()
        if not candidate or candidate.startswith("#"):
            continue
        name, separator, value = candidate.partition("=")
        if separator and name.strip():
            values[name.strip()] = value.strip().strip("\"'")
    return values


def _configuration() -> dict[str, str]:
    values = {}
    for path in (
        APP_DIR.parent / "Youtube_Automation" / ".env",
        APP_DIR / ".env",
    ):
        values.update(_read_env_file(path))
    values.update(os.environ)
    return values


def _groq_api_key() -> str:
    key = _configuration().get("GROQ_API_KEY", "").strip()
    if not key:
        raise StudioError(
            "Groq is not configured. Set GROQ_API_KEY in this app's .env file "
            "or the environment."
        )
    return key


def _groq_model() -> str:
    return _configuration().get("GROQ_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL


def _rate_limit_delay(exc: HTTPError, detail: str) -> float:
    retry_after = exc.headers.get("Retry-After") if exc.headers else None
    if retry_after:
        try:
            return max(0.0, float(retry_after))
        except ValueError:
            try:
                retry_time = parsedate_to_datetime(retry_after)
                return max(
                    0.0,
                    (retry_time - datetime.now(retry_time.tzinfo)).total_seconds(),
                )
            except (TypeError, ValueError, OverflowError):
                pass
    match = re.search(r"try again in\s+(\d+(?:\.\d+)?)\s*(ms|seconds?|secs?|s)\b", detail, re.I)
    if not match:
        return 0
    delay = float(match.group(1))
    return delay / 1000 if match.group(2).lower() == "ms" else delay


def _post_groq(messages: list[dict], max_tokens: int = 8192) -> dict:
    payload = json.dumps(
        {
            "model": _groq_model(),
            "temperature": 0.35,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "messages": messages,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {_groq_api_key()}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "AI-Video-Creation-Studio/1.0",
    }

    total_wait = 0.0
    retries = 0
    while True:
        request = Request(
            f"{GROQ_API_ROOT}/chat/completions",
            data=payload,
            headers=headers,
            method="POST",
        )
        try:
            with urlopen(request, timeout=180) as response:
                response_data = json.loads(response.read())
        except HTTPError as exc:
            try:
                error_data = json.loads(exc.read())
            except (json.JSONDecodeError, UnicodeDecodeError):
                error_data = {}
            error = error_data.get("error", {}) if isinstance(error_data, dict) else {}
            detail = error.get("message", "") if isinstance(error, dict) else ""
            if exc.code == 429:
                delay = _rate_limit_delay(exc, detail)
                if retries < 2 and delay > 0 and total_wait + delay <= 90:
                    retries += 1
                    total_wait += delay
                    LOGGER.warning("Groq rate limited a Studio job; retry %d in %.1fs.", retries, delay)
                    time.sleep(delay + 1)
                    continue
            message = f"Groq request failed (HTTP {exc.code})."
            if detail:
                message += f" {detail[:300]}"
            raise StudioError(message) from exc
        except URLError as exc:
            raise StudioError("Could not connect to Groq. Check the network and retry.") from exc
        except TimeoutError as exc:
            raise StudioError("Groq request timed out. Retry the generation.") from exc
        except json.JSONDecodeError as exc:
            raise StudioError("Groq returned invalid JSON.") from exc

        if not isinstance(response_data, dict):
            raise StudioError("Groq returned an unexpected response shape.")
        choices = response_data.get("choices")
        message = choices[0].get("message") if isinstance(choices, list) and choices else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise StudioError("Groq returned an empty generation response.")
        try:
            result = json.loads(content)
        except json.JSONDecodeError as exc:
            raise StudioError("Groq returned a response that was not valid JSON.") from exc
        if not isinstance(result, dict):
            raise StudioError("Groq response must be a JSON object.")
        return result


def _post_groq_vision(report: dict, frames: list[dict]) -> dict:
    """Infer broad editing patterns from video measurements and sampled frames."""
    api_key = _groq_api_key()
    model = _configuration().get("GROQ_VISION_MODEL", "qwen/qwen3.8-27b").strip()
    content = [{
        "type": "text",
        "text": (
            "Analyze this user-provided reference video's broad editing language. "
            "Use metadata, cut pacing, audio observations and sampled frames. Do not claim "
            "to recover exact source keyframes, plugins or original project files. Return JSON "
            "with camera_bias (static|slow_push|dynamic|mixed), "
            "shot_bias (wide|close_up|balanced), transition_bias (cut|fade|mixed), "
            "pacing (fast|medium|slow), caption_style (minimal|kinetic|standard|none), "
            "color_treatment (natural|cinematic|high_contrast|vibrant|warm|cool), "
            "effect_density (low|medium|high), confidence (0..1), observations "
            "(up to 6 short strings), and shot_observations (up to 12 objects, one per "
            "provided sample). Each shot_observation must include timestamp_seconds, "
            "shot_size (wide|medium|close_up|insert|unknown), camera_movement "
            "(static|pan_left|pan_right|push_in|pull_out|tracking|handheld|unknown), "
            "and visual_summary (short factual description). Use the exact sample timestamp. "
            "Do not invent objects, actions or camera motion not visible in the image. "
            "Be conservative when evidence is limited.\n\n"
            + json.dumps(report, ensure_ascii=False)
        ),
    }]
    for frame in frames[:12]:
        content.append({"type": "text", "text": frame["label"]})
        content.append({"type": "image_url", "image_url": {"url": frame["data_url"]}})
    payload = json.dumps({
        "model": model,
        "temperature": 0.2,
        "max_tokens": 2400,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": "You are a careful video editing analyst. Separate observation from inference."},
            {"role": "user", "content": content},
        ],
    }, ensure_ascii=False).encode("utf-8")
    request = Request(
        f"{GROQ_API_ROOT}/chat/completions",
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "AI-Video-Creation-Studio/1.0",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=180) as response:
            response_data = json.loads(response.read())
    except HTTPError as exc:
        try:
            error_data = json.loads(exc.read())
        except (json.JSONDecodeError, UnicodeDecodeError):
            error_data = {}
        provider_error = error_data.get("error", {}) if isinstance(error_data, dict) else {}
        detail = provider_error.get("message", "") if isinstance(provider_error, dict) else ""
        message = f"Groq reference-frame analysis failed (HTTP {exc.code})."
        if detail:
            message += f" {str(detail)[:300]}"
        raise StudioError(message) from exc
    except (URLError, TimeoutError) as exc:
        raise StudioError("Could not connect to Groq vision analysis. Check the network and retry.") from exc
    except json.JSONDecodeError as exc:
        raise StudioError("Groq vision analysis returned invalid JSON.") from exc

    choices = response_data.get("choices") if isinstance(response_data, dict) else None
    message = choices[0].get("message") if isinstance(choices, list) and choices else None
    raw = message.get("content") if isinstance(message, dict) else None
    if not isinstance(raw, str) or not raw.strip():
        raise StudioError("Groq vision analysis returned an empty response.")
    try:
        profile = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise StudioError("Groq vision analysis did not return valid JSON.") from exc
    if not isinstance(profile, dict):
        raise StudioError("Groq vision analysis must return a JSON object.")
    allowed = {
        "camera_bias": {"static", "slow_push", "dynamic", "mixed"},
        "shot_bias": {"wide", "close_up", "balanced"},
        "transition_bias": {"cut", "fade", "mixed"},
        "pacing": {"fast", "medium", "slow"},
        "caption_style": {"minimal", "kinetic", "standard", "none"},
        "color_treatment": {"natural", "cinematic", "high_contrast", "vibrant", "warm", "cool"},
        "effect_density": {"low", "medium", "high"},
    }
    clean = {}
    for key, values in allowed.items():
        if profile.get(key) not in values:
            raise StudioError(f"Groq vision analysis returned an unsupported {key}.")
        clean[key] = profile[key]
    confidence = profile.get("confidence", 0.5)
    observations = profile.get("observations", [])
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
        raise StudioError("Groq vision analysis returned an invalid confidence score.")
    if not isinstance(observations, list) or len(observations) > 6 or not all(
        isinstance(item, str) and len(item) <= 240 for item in observations
    ):
        raise StudioError("Groq vision analysis returned invalid observations.")
    clean["confidence"] = round(float(confidence), 2)
    clean["observations"] = observations
    available_times = [
        float(frame["timestamp_seconds"])
        for frame in frames[:12]
        if isinstance(frame, dict)
        and isinstance(frame.get("timestamp_seconds"), (int, float))
        and not isinstance(frame.get("timestamp_seconds"), bool)
    ]
    raw_shots = profile.get("shot_observations", [])
    if not isinstance(raw_shots, list) or len(raw_shots) > 12:
        raise StudioError("Groq vision analysis returned an invalid shot observation list.")
    shot_sizes = {"wide", "medium", "close_up", "insert", "unknown"}
    camera_moves = {"static", "pan_left", "pan_right", "push_in", "pull_out", "tracking", "handheld", "unknown"}
    clean_shots = []
    for item in raw_shots:
        if not isinstance(item, dict):
            raise StudioError("Groq vision analysis returned an invalid shot observation.")
        timestamp = item.get("timestamp_seconds")
        if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)) or not math.isfinite(timestamp):
            raise StudioError("Groq vision analysis returned an invalid shot timestamp.")
        if not available_times:
            continue
        nearest = min(available_times, key=lambda value: abs(value - float(timestamp)))
        if abs(nearest - float(timestamp)) > 1.5:
            raise StudioError("Groq vision analysis returned a timestamp outside the sampled frames.")
        shot_size = item.get("shot_size", "unknown")
        camera_movement = item.get("camera_movement", "unknown")
        visual_summary = item.get("visual_summary", "")
        if shot_size not in shot_sizes or camera_movement not in camera_moves:
            raise StudioError("Groq vision analysis returned an unsupported shot observation.")
        if not isinstance(visual_summary, str) or len(visual_summary) > 220:
            raise StudioError("Groq vision analysis returned an invalid shot summary.")
        clean_shots.append({
            "timestamp_seconds": round(nearest, 3),
            "shot_size": shot_size,
            "camera_movement": camera_movement,
            "visual_summary": visual_summary.strip(),
        })
    clean["shot_observations"] = clean_shots
    reference_duration = report.get("metadata", {}).get("duration_seconds")
    if isinstance(reference_duration, (int, float)) and not isinstance(reference_duration, bool) and math.isfinite(reference_duration) and reference_duration > 0:
        clean["reference_duration_seconds"] = round(float(reference_duration), 3)
    return clean


def normalize_generation_payload(payload: object) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("Generation request must be a JSON object.")
    mode = payload.get("input_mode", "topic")
    if not isinstance(mode, str) or mode not in {"topic", "script"}:
        raise ValueError("Choose topic or script input.")
    source_text = payload.get("source_text", "")
    if not isinstance(source_text, str):
        raise ValueError("Enter a topic or script.")
    source_text = source_text.strip()
    if not source_text or len(source_text) > MAX_INPUT_CHARS:
        raise ValueError(f"Enter up to {MAX_INPUT_CHARS:,} characters of source text.")
    language_code = payload.get("language_code", "")
    language_name = payload.get("language_name", "")
    if not isinstance(language_code, str):
        raise ValueError("Choose a supported language.")
    if language_code == "custom":
        if not isinstance(language_name, str) or not language_name.strip():
            raise ValueError("Enter the language you want to use.")
        language_name = language_name.strip()[:64]
    elif language_code in LANGUAGES:
        language_name = LANGUAGES[language_code]
    else:
        raise ValueError("Choose a supported language.")
    category = payload.get("category", "")
    if not isinstance(category, str) or category not in CATEGORIES:
        raise ValueError("Choose a supported story category.")
    duration = payload.get("duration_seconds")
    if isinstance(duration, bool) or not isinstance(duration, int) or not 15 <= duration <= 600:
        raise ValueError("Video duration must be between 15 and 600 seconds.")
    animation_style = payload.get("animation_style")
    if not isinstance(animation_style, str) or animation_style not in ANIMATION_STYLES:
        raise ValueError("Choose Stick-Figure or 3D animation.")
    tone = payload.get("tone", "engaging")
    audience = payload.get("audience", "general")
    if not isinstance(tone, str) or not tone.strip() or len(tone) > 80:
        raise ValueError("Enter a tone of up to 80 characters.")
    if not isinstance(audience, str) or not audience.strip() or len(audience) > 80:
        raise ValueError("Enter an audience of up to 80 characters.")
    return {
        "input_mode": mode,
        "source_text": source_text,
        "language_code": language_code,
        "language_name": language_name,
        "category": category,
        "duration_seconds": duration,
        "animation_style": animation_style,
        "tone": tone.strip(),
        "audience": audience.strip(),
    }


def _required_text(value: object, label: str, max_length: int = 2000) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > max_length:
        raise StudioError(f"Generated {label} is missing or too long.")
    return value.strip()


def _normalize_visual_instructions(
    value: object,
    scene_number: int,
    description: str,
    action: str,
) -> str:
    if isinstance(value, str) and value.strip() and len(value.strip()) <= 2000:
        return value.strip()

    reason = "missing or invalid" if not isinstance(value, str) or not value.strip() else "too long"
    fallback = f"{description} {action}".strip()
    if len(fallback) > 2000:
        fallback = fallback[:1997].rsplit(" ", 1)[0].rstrip(" .,;:") + "..."
    LOGGER.warning(
        "Generated scene %d visual instructions were %s; derived them from its description and action.",
        scene_number,
        reason,
    )
    return fallback


def _normalize_camera_direction(value: object, scene_number: int, visual_instructions: str) -> str:
    if isinstance(value, str) and value.strip() and len(value.strip()) <= 600:
        return value.strip()

    reason = "missing or invalid" if not isinstance(value, str) or not value.strip() else "too long"
    fallback = re.split(r"(?<=[.!?。！？])\s*", visual_instructions, maxsplit=1)[0].strip()
    if len(fallback) > 600:
        fallback = fallback[:597].rsplit(" ", 1)[0].rstrip(" .,;:") + "..."
    LOGGER.warning(
        "Generated scene %d camera direction was %s; derived it from its visual instructions.",
        scene_number,
        reason,
    )
    return fallback


def validate_script(script: object, language_code: str) -> dict:
    if not isinstance(script, dict):
        raise StudioError("Generated script must be a JSON object.")
    title = _required_text(script.get("title"), "script title", 180)
    returned_language = script.get("language_code")
    if returned_language != language_code:
        raise StudioError("Generated script language did not match your selection.")
    scenes = script.get("scenes")
    if not isinstance(scenes, list) or not 1 <= len(scenes) <= MAX_SCENES:
        raise StudioError(f"Generated script must contain 1 to {MAX_SCENES} scenes.")

    raw_voice_settings = script.get("voice_settings", {})
    if not isinstance(raw_voice_settings, dict) or len(raw_voice_settings) > 30:
        raise StudioError("Voice settings must be an object with at most 30 characters.")
    voice_settings = {}
    voice_setting_ranges = {
        "pace": (0.5, 2.0, 1.0),
        "pitch": (-0.5, 0.5, 0.0),
        "loudness": (0.1, 2.5, 1.0),
        "temperature": (0.01, 1.0, 0.6),
    }
    for character_name, raw_settings in raw_voice_settings.items():
        if not isinstance(character_name, str) or not character_name.strip() or len(character_name.strip()) > 80:
            raise StudioError("Voice settings character names must be 1 to 80 characters.")
        if not isinstance(raw_settings, dict):
            raise StudioError(f"Voice settings for {character_name} must be an object.")
        clean_settings = {}
        for key, (minimum, maximum, default) in voice_setting_ranges.items():
            value = raw_settings.get(key, default)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise StudioError(f"Voice setting {key} for {character_name} must be a finite number.")
            if not minimum <= value <= maximum:
                raise StudioError(f"Voice setting {key} for {character_name} must be between {minimum} and {maximum}.")
            clean_settings[key] = float(value)
        voice_settings[character_name.strip()] = clean_settings

    raw_voice_profiles = script.get("voice_profiles", {})
    if not isinstance(raw_voice_profiles, dict) or len(raw_voice_profiles) > 30:
        raise StudioError("Voice profiles must be an object with at most 30 characters.")
    background_music = script.get("background_music")
    if background_music is not None and (
        not isinstance(background_music, str)
        or not re.fullmatch(
            r"studio-audio-assets/[a-f0-9]{32}/background_[a-f0-9]{32}\\.(?:mp3|wav)",
            background_music,
        )
    ):
        raise StudioError("Project background music path is invalid.")
    background_music_volume = script.get("background_music_volume", 0.16)
    if isinstance(background_music_volume, bool) or not isinstance(background_music_volume, (int, float)) or not math.isfinite(background_music_volume) or not 0 <= background_music_volume <= 1:
        raise StudioError("Background music volume must be between 0 and 1.")

    raw_character_models = script.get("character_models", {})
    if not isinstance(raw_character_models, dict) or len(raw_character_models) > 30:
        raise StudioError("Character model assignments must be an object with at most 30 characters.")
    character_models = {}
    for character_name, model_path in raw_character_models.items():
        if not isinstance(character_name, str) or not character_name.strip() or len(character_name.strip()) > 80:
            raise StudioError("Character model names must be 1 to 80 characters.")
        if not isinstance(model_path, str) or not re.fullmatch(
            r"studio-character-models/[a-f0-9]{32}/[a-f0-9]{32}\.glb", model_path
        ):
            raise StudioError(f"Character model path for {character_name} is invalid.")
        character_models[character_name.strip()] = model_path

    voice_profiles = {}
    for character_name, speaker_id in raw_voice_profiles.items():
        if not isinstance(character_name, str) or not character_name.strip() or len(character_name.strip()) > 80:
            raise StudioError("Voice profile character names must be 1 to 80 characters.")
        if not isinstance(speaker_id, str) or len(speaker_id.strip()) > 80:
            raise StudioError("Sarvam speaker IDs must be text of at most 80 characters.")
        speaker_id = speaker_id.strip()
        if speaker_id and (
            not speaker_id.islower()
            or not re.fullmatch(r"[a-z0-9_.-]+", speaker_id)
        ):
            raise StudioError("Sarvam speaker IDs must be lowercase and may contain letters, numbers, dots, underscores and hyphens only.")
        if speaker_id:
            voice_profiles[character_name.strip()] = speaker_id

    clean_scenes = []
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            raise StudioError(f"Scene {index + 1} is not a valid object.")
        duration = scene.get("duration_seconds")
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or duration <= 0:
            raise StudioError(f"Scene {index + 1} needs a positive duration.")
        dialogue = scene.get("dialogue")
        if not isinstance(dialogue, list):
            raise StudioError(f"Scene {index + 1} dialogue must be a list.")
        clean_dialogue = []
        for line in dialogue:
            if not isinstance(line, dict):
                raise StudioError(f"Scene {index + 1} contains invalid dialogue.")
            clean_dialogue.append(
                {
                    "speaker": _required_text(line.get("speaker"), "dialogue speaker", 80),
                    "text": _required_text(line.get("text"), "dialogue", 2000),
                    "emotion": _required_text(line.get("emotion", "neutral"), "emotion", 80),
                }
            )
        sound_effects = scene.get("sound_effects", [])
        characters = scene.get("characters", [])
        if not isinstance(sound_effects, list):
            raise StudioError(f"Scene {index + 1} sound effects must be a list.")
        clean_sound_effects = []
        for effect in sound_effects:
            if isinstance(effect, str):
                clean_sound_effects.append(effect)
                continue
            if isinstance(effect, dict):
                description = next(
                    (
                        effect.get(key)
                        for key in ("description", "sound", "effect", "cue", "name", "text")
                        if isinstance(effect.get(key), str) and effect[key].strip()
                    ),
                    None,
                )
                if description:
                    clean_sound_effects.append(description.strip())
                    continue
            raise StudioError(
                f"Scene {index + 1} contains a sound effect without a text description."
            )
        if not isinstance(characters, list) or not all(isinstance(item, str) for item in characters):
            raise StudioError(f"Scene {index + 1} characters must be a list of names.")
        clean_description = _required_text(
            scene.get("description"), f"scene {index + 1} description"
        )
        clean_action = _required_text(scene.get("action"), f"scene {index + 1} action")
        clean_visual_instructions = _normalize_visual_instructions(
            scene.get("visual_instructions"),
            index + 1,
            clean_description,
            clean_action,
        )
        clean_camera = _normalize_camera_direction(
            scene.get("camera"),
            index + 1,
            clean_visual_instructions,
        )
        raw_motion_cues = scene.get("motion_cues", [])
        if not isinstance(raw_motion_cues, list) or len(raw_motion_cues) > 8:
            raise StudioError(f"Scene {index + 1} motion cues must be a list of at most 8 actions.")
        clean_motion_cues = []
        for cue in raw_motion_cues:
            if not isinstance(cue, dict):
                raise StudioError(f"Scene {index + 1} contains an invalid motion cue.")
            character = _required_text(cue.get("character"), "motion cue character", 80)
            if character.lower() == "all":
                character = "all"
            else:
                matched_character = next(
                    (item for item in characters if item.casefold() == character.casefold()),
                    None,
                )
                if matched_character is None:
                    raise StudioError(
                        f"Scene {index + 1} motion cue character must match a scene character."
                    )
                character = matched_character
            action_name = cue.get("action")
            if not isinstance(action_name, str) or action_name not in MOTION_ACTIONS:
                raise StudioError(
                    f"Scene {index + 1} motion cue action must be a supported movement."
                )
            dialogue_index = cue.get("dialogue_index")
            if dialogue_index is not None and (
                isinstance(dialogue_index, bool)
                or not isinstance(dialogue_index, int)
                or not 0 <= dialogue_index < len(clean_dialogue)
            ):
                raise StudioError(
                    f"Scene {index + 1} motion cue dialogue_index is outside its dialogue."
                )
            phase = cue.get("phase", "during")
            if not isinstance(phase, str) or phase not in {"before", "during", "after"}:
                raise StudioError(
                    f"Scene {index + 1} motion cue phase must be before, during, or after."
                )
            start_seconds = cue.get("start_seconds")
            cue_duration = cue.get("duration_seconds")
            if start_seconds is not None or cue_duration is not None:
                if (
                    isinstance(start_seconds, bool)
                    or not isinstance(start_seconds, (int, float))
                    or not math.isfinite(start_seconds)
                    or isinstance(cue_duration, bool)
                    or not isinstance(cue_duration, (int, float))
                    or not math.isfinite(cue_duration)
                ):
                    raise StudioError(
                        f"Scene {index + 1} explicit motion cues need numeric start and duration."
                    )
                if start_seconds < 0 or cue_duration < 0.1 or start_seconds + cue_duration > float(duration) + 0.01:
                    raise StudioError(
                        f"Scene {index + 1} motion cue timing must fit inside the scene duration."
                    )
            easing = cue.get("easing", "ease_in_out")
            if not isinstance(easing, str) or easing not in MOTION_EASINGS:
                raise StudioError(f"Scene {index + 1} motion cue easing is not supported.")
            intensity = cue.get("intensity", 1.0)
            if (
                isinstance(intensity, bool)
                or not isinstance(intensity, (int, float))
                or not math.isfinite(intensity)
                or not 0.2 <= intensity <= 2.0
            ):
                raise StudioError(f"Scene {index + 1} motion cue intensity must be between 0.2 and 2.0.")
            clean_motion_cues.append(
                {
                    "character": character,
                    "action": action_name,
                    "dialogue_index": dialogue_index,
                    "phase": phase,
                    "easing": easing,
                    "intensity": round(float(intensity), 3),
                    **(
                        {
                            "start_seconds": round(float(start_seconds), 3),
                            "duration_seconds": round(float(cue_duration), 3),
                        }
                        if start_seconds is not None and cue_duration is not None
                        else {}
                    ),
                }
            )
        raw_environment_elements = scene.get("environment_elements", [])
        if not isinstance(raw_environment_elements, list) or len(raw_environment_elements) > 8:
            raise StudioError(
                f"Scene {index + 1} environment elements must be a list of at most 8 items."
            )
        clean_environment_elements = []
        for element in raw_environment_elements:
            if not isinstance(element, dict):
                raise StudioError(f"Scene {index + 1} contains an invalid environment element.")
            kind = element.get("kind")
            if not isinstance(kind, str) or kind not in ENVIRONMENT_KINDS:
                raise StudioError(
                    f"Scene {index + 1} environment element kind is not supported."
                )
            action = element.get("action", "still")
            if not isinstance(action, str) or action not in ENVIRONMENT_ACTIONS:
                raise StudioError(
                    f"Scene {index + 1} environment element action is not supported."
                )
            position = element.get("position", "background")
            if not isinstance(position, str) or position not in ENVIRONMENT_POSITIONS:
                raise StudioError(
                    f"Scene {index + 1} environment element position is not supported."
                )
            clean_environment_elements.append(
                {
                    "kind": kind,
                    "label": _required_text(element.get("label"), "environment element label", 80),
                    "action": action,
                    "position": position,
                }
            )
        source_video = scene.get("source_video")
        if source_video is not None:
            if not isinstance(source_video, str) or not re.fullmatch(
                r"studio-clips/[a-f0-9]{32}/scene_[1-9][0-9]*\.mp4", source_video
            ):
                raise StudioError(f"Scene {index + 1} has an invalid imported video asset path.")
        source_audio = scene.get("source_audio")
        if source_audio is not None:
            if not isinstance(source_audio, str) or not re.fullmatch(
                r"studio-scene-audio/[a-f0-9]{32}/scene_[1-9][0-9]*_[a-f0-9]{32}\.(?:mp3|wav)", source_audio
            ):
                raise StudioError(f"Scene {index + 1} has an invalid imported audio asset path.")

        def clean_media_metadata(raw: object, label: str, required_stream: str) -> dict | None:
            if raw is None:
                return None
            if not isinstance(raw, dict):
                raise StudioError(f"Scene {index + 1} {label} metadata must be an object.")
            raw_duration = raw.get("duration_seconds")
            if (isinstance(raw_duration, bool) or not isinstance(raw_duration, (int, float))
                    or not math.isfinite(raw_duration) or raw_duration <= 0 or raw_duration > 3600):
                raise StudioError(f"Scene {index + 1} {label} duration metadata is invalid.")
            has_video, has_audio = raw.get("has_video", False), raw.get("has_audio", False)
            if not isinstance(has_video, bool) or not isinstance(has_audio, bool):
                raise StudioError(f"Scene {index + 1} {label} stream metadata is invalid.")
            if required_stream == "video" and not has_video:
                raise StudioError(f"Scene {index + 1} imported MP4 does not contain a video stream.")
            if required_stream == "audio" and not has_audio:
                raise StudioError(f"Scene {index + 1} imported audio does not contain an audio stream.")
            raw_waveform = raw.get("waveform_samples", [])
            if not isinstance(raw_waveform, list) or len(raw_waveform) > 48:
                raise StudioError(f"Scene {index + 1} {label} waveform must contain at most 48 samples.")
            waveform = []
            for sample in raw_waveform:
                if isinstance(sample, bool) or not isinstance(sample, (int, float)) or not math.isfinite(sample) or not 0 <= sample <= 1:
                    raise StudioError(f"Scene {index + 1} {label} waveform contains an invalid sample.")
                waveform.append(round(float(sample), 3))
            waveform_duration = raw.get("waveform_duration_seconds", 0.0)
            if isinstance(waveform_duration, bool) or not isinstance(waveform_duration, (int, float)) or not math.isfinite(waveform_duration) or not 0 <= waveform_duration <= raw_duration:
                raise StudioError(f"Scene {index + 1} {label} waveform duration is invalid.")
            width, height, fps_value = raw.get("width"), raw.get("height"), raw.get("fps")
            if required_stream == "video" and (
                isinstance(width, bool) or not isinstance(width, int) or width <= 0
                or isinstance(height, bool) or not isinstance(height, int) or height <= 0
            ):
                raise StudioError(f"Scene {index + 1} imported video dimensions are invalid.")
            if fps_value is not None and (
                isinstance(fps_value, bool) or not isinstance(fps_value, (int, float))
                or not math.isfinite(fps_value) or fps_value <= 0 or fps_value > 240
            ):
                raise StudioError(f"Scene {index + 1} imported media frame rate is invalid.")
            return {
                "duration_seconds": round(float(raw_duration), 3),
                "width": width if isinstance(width, int) and not isinstance(width, bool) else None,
                "height": height if isinstance(height, int) and not isinstance(height, bool) else None,
                "fps": round(float(fps_value), 3) if fps_value is not None else None,
                "has_video": has_video,
                "has_audio": has_audio,
                "video_codec": _required_text(raw.get("video_codec") or "unknown", f"scene {index + 1} video codec", 40),
                "audio_codec": _required_text(raw.get("audio_codec") or "unknown", f"scene {index + 1} audio codec", 40),
                "waveform_samples": waveform,
                "waveform_duration_seconds": round(float(waveform_duration), 3),
            }

        source_video_metadata = clean_media_metadata(scene.get("source_video_metadata"), "video", "video")
        source_audio_metadata = clean_media_metadata(scene.get("source_audio_metadata"), "audio", "audio")
        video_source_duration = source_video_metadata["duration_seconds"] if source_video and source_video_metadata else float(duration)
        audio_source_duration = source_audio_metadata["duration_seconds"] if source_audio and source_audio_metadata else float(duration)

        def media_number(key: str, default: float, low: float, high: float, label: str) -> float:
            value = scene.get(key, default)
            if (isinstance(value, bool) or not isinstance(value, (int, float))
                    or not math.isfinite(value) or value < low or value > high):
                raise StudioError(f"Scene {index + 1} {label} must be between {low} and {high}.")
            return float(value)

        source_video_trim_in = media_number("source_video_trim_in_seconds", 0.0, 0.0, 3600.0, "video trim-in")
        source_video_trim_out = media_number("source_video_trim_out_seconds", video_source_duration, 0.0, 3600.0, "video trim-out")
        source_video_playback_rate = media_number("source_video_playback_rate", 1.0, 0.25, 4.0, "video playback rate")
        source_video_fit = scene.get("source_video_fit", "cover")
        if source_video_fit not in {"cover", "contain"}:
            raise StudioError(f"Scene {index + 1} video fit must be cover or contain.")
        source_video_audio_enabled = scene.get("source_video_audio_enabled", False)
        if not isinstance(source_video_audio_enabled, bool):
            raise StudioError(f"Scene {index + 1} video-audio toggle must be boolean.")
        source_video_volume = media_number("source_video_volume", 0.8, 0.0, 1.0, "video audio volume")
        source_video_fade_in = media_number("source_video_audio_fade_in_seconds", 0.15, 0.0, 10.0, "video audio fade-in")
        source_video_fade_out = media_number("source_video_audio_fade_out_seconds", 0.2, 0.0, 10.0, "video audio fade-out")
        source_audio_trim_in = media_number("source_audio_trim_in_seconds", 0.0, 0.0, 3600.0, "audio trim-in")
        source_audio_trim_out = media_number("source_audio_trim_out_seconds", audio_source_duration, 0.0, 3600.0, "audio trim-out")
        source_audio_playback_rate = media_number("source_audio_playback_rate", 1.0, 0.25, 4.0, "audio playback rate")
        source_audio_fade_in = media_number("source_audio_fade_in_seconds", 0.05, 0.0, 10.0, "audio fade-in")
        source_audio_fade_out = media_number("source_audio_fade_out_seconds", 0.12, 0.0, 10.0, "audio fade-out")
        if source_video:
            if source_video_trim_out <= source_video_trim_in or source_video_trim_out > video_source_duration + 0.01:
                raise StudioError(f"Scene {index + 1} video trim range must be inside the imported clip.")
        elif source_video_metadata is not None:
            raise StudioError(f"Scene {index + 1} has video metadata but no imported video asset.")
        if source_audio:
            if source_audio_trim_out <= source_audio_trim_in or source_audio_trim_out > audio_source_duration + 0.01:
                raise StudioError(f"Scene {index + 1} audio trim range must be inside the imported audio.")
        elif source_audio_metadata is not None:
            raise StudioError(f"Scene {index + 1} has audio metadata but no imported audio asset.")
        source_audio_volume = scene.get("source_audio_volume", 0.7)
        if isinstance(source_audio_volume, bool) or not isinstance(source_audio_volume, (int, float)) or not math.isfinite(source_audio_volume) or not 0 <= source_audio_volume <= 1:
            raise StudioError(f"Scene {index + 1} audio volume must be between 0 and 1.")
        source_audio_offset = scene.get("source_audio_offset_seconds", 0.0)
        if isinstance(source_audio_offset, bool) or not isinstance(source_audio_offset, (int, float)) or not math.isfinite(source_audio_offset) or not 0 <= source_audio_offset < float(duration):
            raise StudioError(f"Scene {index + 1} audio offset must be within the scene duration.")

        editing_intent = scene.get("editing_intent", "neutral")
        emotional_tone = scene.get("emotional_tone", "neutral")
        shot_preference = scene.get("shot_preference", "auto")
        camera_preference = scene.get("camera_preference", "auto")
        transition_preference = scene.get("transition_preference", "auto")
        for label, value, allowed in (
            ("editing intent", editing_intent, EDITING_INTENTS),
            ("emotional tone", emotional_tone, EDITING_TONES),
            ("shot preference", shot_preference, SHOT_PREFERENCES),
            ("camera preference", camera_preference, CAMERA_PREFERENCES),
            ("transition preference", transition_preference, TRANSITION_PREFERENCES),
        ):
            if not isinstance(value, str) or value not in allowed:
                raise StudioError(f"Scene {index + 1} has an unsupported {label}.")

        clean_scenes.append(
            {
                "id": str(scene.get("id") or f"scene_{index + 1}")[:80],
                "title": _required_text(scene.get("title"), f"scene {index + 1} title", 180),
                "description": clean_description,
                "location": _required_text(scene.get("location", "Unspecified"), f"scene {index + 1} location", 240),
                "characters": characters,
                "action": clean_action,
                "dialogue": clean_dialogue,
                "motion_cues": clean_motion_cues,
                "environment_elements": clean_environment_elements,
                "visual_instructions": clean_visual_instructions,
                "camera": clean_camera,
                "sound_effects": clean_sound_effects,
                "music_cue": _required_text(scene.get("music_cue", "None"), f"scene {index + 1} music cue", 400),
                "editing_intent": editing_intent,
                "emotional_tone": emotional_tone,
                "shot_preference": shot_preference,
                "camera_preference": camera_preference,
                "transition_preference": transition_preference,
                "duration_seconds": round(float(duration), 2),
                "source_audio_volume": round(float(source_audio_volume), 3),
                "source_audio_offset_seconds": round(float(source_audio_offset), 3),
                **({
                    "source_video": source_video,
                    "source_video_trim_in_seconds": round(source_video_trim_in, 3),
                    "source_video_trim_out_seconds": round(source_video_trim_out, 3),
                    "source_video_playback_rate": round(source_video_playback_rate, 3),
                    "source_video_fit": source_video_fit,
                    "source_video_audio_enabled": source_video_audio_enabled,
                    "source_video_volume": round(source_video_volume, 3),
                    "source_video_audio_fade_in_seconds": round(source_video_fade_in, 3),
                    "source_video_audio_fade_out_seconds": round(source_video_fade_out, 3),
                    **({"source_video_metadata": source_video_metadata} if source_video_metadata else {}),
                } if source_video else {}),
                **({
                    "source_audio": source_audio,
                    "source_audio_trim_in_seconds": round(source_audio_trim_in, 3),
                    "source_audio_trim_out_seconds": round(source_audio_trim_out, 3),
                    "source_audio_playback_rate": round(source_audio_playback_rate, 3),
                    "source_audio_fade_in_seconds": round(source_audio_fade_in, 3),
                    "source_audio_fade_out_seconds": round(source_audio_fade_out, 3),
                    **({"source_audio_metadata": source_audio_metadata} if source_audio_metadata else {}),
                } if source_audio else {}),
            }
        )
    available_characters = {
        str(name).casefold()
        for scene in clean_scenes
        for name in scene["characters"]
    }
    for character_name in character_models:
        if character_name.casefold() not in available_characters:
            raise StudioError(
                f"Character model assignment references '{character_name}', which is not used in this screenplay."
            )

    estimated = script.get("estimated_duration_seconds")
    if isinstance(estimated, bool) or not isinstance(estimated, (int, float)) or estimated <= 0:
        raise StudioError("Generated script needs a positive estimated duration.")
    return {
        "title": title,
        "language_code": language_code,
        "estimated_duration_seconds": round(float(estimated), 2),
        "scenes": clean_scenes,
        "voice_profiles": voice_profiles,
        "voice_settings": voice_settings,
        "character_models": character_models,
        "background_music_volume": round(float(background_music_volume), 3),
        **({"background_music": background_music} if background_music else {}),
    }


def _validate_concepts_result(result: object) -> dict:
    if not isinstance(result, dict):
        raise StudioError("Groq did not return a valid concept object.")
    concepts = result.get("concepts")
    if not isinstance(concepts, list) or len(concepts) != 3:
        raise StudioError("Groq must return exactly three story concepts.")
    clean_concepts = []
    seen_ids = set()
    for concept in concepts:
        if not isinstance(concept, dict):
            raise StudioError("A generated story concept is invalid.")
        concept_id = _required_text(concept.get("id"), "concept id", 80)
        if concept_id in seen_ids:
            raise StudioError("Generated concept identifiers must be unique.")
        seen_ids.add(concept_id)
        scores = concept.get("scores")
        if not isinstance(scores, dict):
            raise StudioError(f"Concept {concept_id} is missing evaluation scores.")
        clean_scores = {}
        for key in SCORE_KEYS:
            value = scores.get(key)
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 10:
                raise StudioError(f"Concept {concept_id} has an invalid {key} score.")
            clean_scores[key] = value
        duration = concept.get("estimated_duration_seconds")
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or duration <= 0:
            raise StudioError(f"Concept {concept_id} has an invalid duration.")
        characters = concept.get("characters")
        if not isinstance(characters, list) or not all(isinstance(item, str) for item in characters):
            raise StudioError(f"Concept {concept_id} characters must be a list.")
        clean_concepts.append(
            {
                "id": concept_id,
                "title": _required_text(concept.get("title"), "concept title", 180),
                "hook": _required_text(concept.get("hook"), "concept hook", 500),
                "summary": _required_text(concept.get("summary"), "concept summary"),
                "characters": characters,
                "conflict": _required_text(concept.get("conflict"), "concept conflict"),
                "twist": _required_text(concept.get("twist"), "concept twist"),
                "ending": _required_text(concept.get("ending"), "concept ending"),
                "estimated_duration_seconds": round(float(duration), 2),
                "scores": clean_scores,
                "overall_score": round(sum(clean_scores.values()) / len(SCORE_KEYS), 1),
                "score_reason": _required_text(concept.get("score_reason"), "concept score explanation"),
            }
        )
    selected_id = result.get("selected_concept_id")
    if not isinstance(selected_id, str) or selected_id not in seen_ids:
        raise StudioError("Groq selected a concept that was not returned.")
    selection_reason = _required_text(result.get("selection_reason"), "selection explanation")
    return {
        "concepts": clean_concepts,
        "selected_concept_id": selected_id,
        "selection_reason": selection_reason,
    }


def _validate_generation_result(result: object, language_code: str) -> dict:
    if not isinstance(result, dict):
        raise StudioError("Groq did not return a valid generation object.")
    concepts = _validate_concepts_result(result)
    script = validate_script(result.get("script"), language_code)
    return {
        **concepts,
        "script": script,
    }


def _generate_concepts_and_script(
    payload: dict,
    on_progress=None,
) -> dict:
    category = payload["category"].replace("_", " ")
    source_label = "topic or story idea" if payload["input_mode"] == "topic" else "user-provided script"
    system = (
        "You are a professional story editor. Generate exactly three genuinely different "
        "story concepts and score them against every requested criterion. Select the concept "
        "with the strongest overall fit. Return only one JSON object with concepts, "
        "selected_concept_id, and selection_reason. Write every human-readable field in the "
        "requested language. Preserve important details in user-provided scripts and do not "
        "invent factual claims for news, business, or educational content. Keep concept fields "
        "very concise so the complete response fits within the output token limit: each hook, "
        "summary, conflict, twist, ending, and score_reason must be at most 12 words. Use no "
        "more than three character names per concept. Include every required field."
    )
    user = {
        "input_type": source_label,
        "input": payload["source_text"],
        "category": category,
        "language_code": payload["language_code"],
        "language_name": payload["language_name"],
        "duration_seconds": payload["duration_seconds"],
        "animation_style": payload["animation_style"],
        "tone": payload["tone"],
        "target_audience": payload["audience"],
        "requirements": {
            "concept_count": 3,
            "score_scale": "integer 1 to 10",
            "score_fields": list(SCORE_KEYS),
            "text_limits": (
                "Keep hook, summary, conflict, twist, ending, and score_reason to 12 words "
                "maximum each. Include every required field."
            ),
            "output_shape": {
                "concepts": [
                    {
                        "id": "concept_1",
                        "title": "string",
                        "hook": "string",
                        "summary": "string",
                        "characters": ["name"],
                        "conflict": "string",
                        "twist": "string",
                        "ending": "string",
                        "estimated_duration_seconds": "number",
                        "scores": {
                            score_key: "integer from 1 to 10"
                            for score_key in SCORE_KEYS
                        },
                        "score_reason": "string",
                    }
                ],
                "selected_concept_id": "id from concepts",
                "selection_reason": "brief explanation based on scores and story fit",
            },
        },
    }
    concepts = _validate_concepts_result(
        _post_groq(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
            ],
            max_tokens=900,
        )
    )
    if on_progress:
        on_progress("Concepts scored; writing the selected screenplay")
    script = _generate_selected_script(
        payload,
        next(
            concept
            for concept in concepts["concepts"]
            if concept["id"] == concepts["selected_concept_id"]
        ),
        on_progress=on_progress,
    )
    return {**concepts, "script": script}


def _normalize_generated_part_durations(
    response: object,
    target_duration: float,
    expected_scene_count: int,
) -> object:
    if not isinstance(response, dict):
        return response
    scenes = response.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        return response
    inferred_duration = round(target_duration / expected_scene_count, 2)
    inferred_any = False
    for scene in scenes:
        if not isinstance(scene, dict):
            continue
        duration = scene.get("duration_seconds")
        if duration is None or duration == "":
            scene["duration_seconds"] = inferred_duration
            inferred_any = True
        elif isinstance(duration, str):
            match = re.fullmatch(
                r"\s*(\d+(?:\.\d+)?)\s*(?:seconds?|secs?|s)?\s*",
                duration,
                re.IGNORECASE,
            )
            if match:
                scene["duration_seconds"] = float(match.group(1))
    if inferred_any:
        LOGGER.warning(
            "Groq omitted a scene duration; using the requested part duration allocation."
        )
    if response.get("estimated_duration_seconds") is None:
        numeric_durations = [
            scene.get("duration_seconds")
            for scene in scenes
            if isinstance(scene, dict)
            and isinstance(scene.get("duration_seconds"), (int, float))
            and not isinstance(scene.get("duration_seconds"), bool)
        ]
        if len(numeric_durations) == len(scenes):
            response["estimated_duration_seconds"] = round(sum(numeric_durations), 2)
    return response


def _generate_selected_script(project: dict, concept: dict, on_progress=None) -> dict:
    system = (
        "Write one consecutive part of a complete animation screenplay for the selected concept. "
        "Return only one JSON object with exactly these top-level fields: title, language_code, "
        "estimated_duration_seconds, scenes. Write every human-readable value in the selected "
        "language. Preserve the selected concept and user details, continue from prior scenes, "
        "and do not resolve the story before the final part. Use concise but specific scene "
        "descriptions and dialogue. Every scene must include a short, concrete visual_instructions "
        "sentence describing what should appear on screen, and a concise camera direction; "
        "do not omit either field or make them long. "
        "Use characters as an array of strings and sound_effects as "
        "an array of strings. Use dialogue as an array of objects with speaker, text, and emotion."
    )
    duration = project["duration_seconds"]
    scene_count = max(1, (duration + 14) // 15)
    batch_size = 3
    batch_count = (scene_count + batch_size - 1) // batch_size
    scenes = []
    title = None

    scene_schema = {
        "id": "string",
        "title": "string",
        "description": "string",
        "location": "string",
        "characters": ["character name string"],
        "action": "string",
        "dialogue": [
            {
                "speaker": "character name string",
                "text": "spoken words string",
                "emotion": "delivery emotion string",
            }
        ],
        "motion_cues": [
            {
                "character": "scene character name or all",
                "action": "one supported movement label",
                "dialogue_index": "integer zero-based line index or null",
                "phase": "before, during, or after the spoken line",
                "start_seconds": "optional scene-relative start time",
                "duration_seconds": "optional cue duration",
                "easing": "linear|ease_in|ease_out|ease_in_out",
                "intensity": "number from 0.2 to 2.0",
            }
        ],
        "environment_elements": [
            {
                "kind": "tree|plant|flower|mountain|water|rock|cloud|animal|building|fence|sun|moon|stars",
                "label": "short visible name in the selected language",
                "action": "still|sway|rustle|fly|walk|run|swim|hop|graze",
                "position": "left|center|right|background",
            }
        ],
        "visual_instructions": "string",
        "camera": "string",
        "sound_effects": ["sound cue string; use [] if none"],
        "music_cue": "string; use None if no music",
        "editing_intent": "hook|setup|explanation|action|reveal|emotional|comedy|ending|neutral",
        "emotional_tone": "neutral|curious|excited|serious|emotional|comedic|suspense|action|informative",
        "shot_preference": "auto|wide|medium|close_up|insert",
        "camera_preference": "auto|static|slow_push_in|push_in|pull_out|pan_left|pan_right|tracking",
        "transition_preference": "auto|cut|fade|whip",
        "duration_seconds": 15,
    }

    for batch_index in range(batch_count):
        first_scene = batch_index * batch_size
        current_count = min(batch_size, scene_count - first_scene)
        if on_progress:
            on_progress(f"Writing screenplay part {batch_index + 1} of {batch_count}")
        user = {
            "selected_concept": concept,
            "language_code": project["language_code"],
            "language_name": project["language_name"],
            "total_duration_seconds": duration,
            "animation_style": project["animation_style"],
            "tone": project["tone"],
            "audience": project["audience"],
            "part": {
                "index": batch_index + 1,
                "count": batch_count,
                "scene_numbers": list(range(first_scene + 1, first_scene + current_count + 1)),
                "scene_count": current_count,
                "target_duration_seconds": round(duration * current_count / scene_count, 2),
            },
            "user_source": project["source_text"] if batch_index == 0 else None,
            "previous_scenes": [
                {
                    "title": scene["title"],
                    "description": scene["description"],
                    "characters": scene["characters"],
                    "action": scene["action"],
                    "environment_elements": scene.get("environment_elements", []),
                }
                for scene in scenes[-4:]
            ],
            "scene_timing_guidance": (
                "Create exactly the requested number of consecutive scenes. Each scene should "
                "usually last 5 to 15 seconds; their durations should total the part's target. "
                "Every scene must include a numeric duration_seconds and all fields in the schema. "
                "Keep visual_instructions to one concise sentence based on the location, description "
                "and action, and camera to one short framing or movement direction of at most 120 characters. "
                "For each scene choose the structured editing_intent, emotional_tone, shot_preference, "
                "camera_preference and transition_preference fields from the supplied enums. Prefer auto "
                "when a specific edit is not justified. Base these fields on the meaning of the scene in "
                "the selected language, not on English keyword matching. Keep other fields concise but "
                "useful for production. Add at most three motion_cues "
                "per scene, only for actions stated or directly implied by its action and visual "
                "direction. Use these action labels only: celebrate, dance, enter, fight, gesture, "
                "hug, jump, look, point, reach, react, run, sit, stand, talk, turn, walk, wave. "
                "Set dialogue_index to the zero-based line that triggers the movement, or null "
                "when it is independent of dialogue. Use phase before, during, or after. For precise "
                "choreography, optionally provide scene-relative start_seconds and duration_seconds, "
                "easing linear/ease_in/ease_out/ease_in_out, and intensity from 0.2 to 2.0. "
                "Also add up to six environment_elements explicitly derived from the location "
                "and visual instructions: forests should include suitable trees/plants, and "
                "animals mentioned in the scene should appear as animal elements with a fitting "
                "movement. Do not invent wildlife or scenery the screenplay does not support. "
                "Keep talking characters in characters; use animal elements for visible "
                "background/non-speaking animals. Use only the environment kind/action/position "
                "labels listed in the schema."
            ),
            "scene_schema": scene_schema,
            "output_shape": {
                "title": "string",
                "language_code": project["language_code"],
                "estimated_duration_seconds": "number",
                "scenes": ["scene object matching scene_schema"],
            },
        }
        response = _post_groq(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
            ],
            max_tokens=900,
        )
        response = _normalize_generated_part_durations(
            response,
            duration * current_count / scene_count,
            current_count,
        )
        part = validate_script(response, project["language_code"])
        if len(part["scenes"]) > current_count:
            raise StudioError(
                f"Screenplay part {batch_index + 1} returned too many scenes "
                f"({len(part['scenes'])} instead of {current_count})."
            )
        if title is None:
            title = part["title"]

        part_scenes = part["scenes"]
        missing_count = current_count - len(part_scenes)
        if missing_count:
            missing_start = first_scene + len(part_scenes) + 1
            missing_numbers = list(range(missing_start, first_scene + current_count + 1))
            LOGGER.warning(
                "Screenplay part %d returned %d of %d scenes; requesting the missing scenes once.",
                batch_index + 1,
                len(part_scenes),
                current_count,
            )
            follow_up_user = {
                **user,
                "part": {
                    "index": batch_index + 1,
                    "count": batch_count,
                    "scene_numbers": missing_numbers,
                    "scene_count": missing_count,
                    "target_duration_seconds": round(
                        duration * missing_count / scene_count,
                        2,
                    ),
                },
                "user_source": None,
                "previous_scenes": [
                    {
                        "title": scene["title"],
                        "description": scene["description"],
                        "characters": scene["characters"],
                        "action": scene["action"],
                        "environment_elements": scene.get("environment_elements", []),
                    }
                    for scene in (scenes + part_scenes)[-4:]
                ],
                "scene_timing_guidance": (
                    user["scene_timing_guidance"]
                    + f" The previous response supplied {len(part_scenes)} scenes. "
                    + f"Generate only the {missing_count} missing scene(s), numbered "
                    + f"{', '.join(str(number) for number in missing_numbers)}. "
                    + "Do not repeat or rewrite any previous scene."
                ),
            }
            follow_up_response = _post_groq(
                [
                    {"role": "system", "content": system},
                    {
                        "role": "user",
                        "content": json.dumps(follow_up_user, ensure_ascii=False),
                    },
                ],
                max_tokens=600,
            )
            follow_up_response = _normalize_generated_part_durations(
                follow_up_response,
                duration * missing_count / scene_count,
                missing_count,
            )
            follow_up_part = validate_script(follow_up_response, project["language_code"])
            if len(follow_up_part["scenes"]) != missing_count:
                raise StudioError(
                    f"Screenplay part {batch_index + 1} is incomplete: generated "
                    f"{len(part_scenes) + len(follow_up_part['scenes'])} of "
                    f"{current_count} scenes after one follow-up request."
                )
            part_scenes.extend(follow_up_part["scenes"])

        for scene in part_scenes:
            scene["id"] = f"scene_{len(scenes) + 1}"
            scenes.append(scene)

    return {
        "title": title,
        "language_code": project["language_code"],
        "estimated_duration_seconds": round(
            sum(scene["duration_seconds"] for scene in scenes), 2
        ),
        "scenes": scenes,
    }


def _regenerate_scene(project: dict, scene_index: int, instruction: str) -> dict:
    scenes = project["script"]["scenes"]
    if not 0 <= scene_index < len(scenes):
        raise ValueError("Scene does not exist in this script.")
    system = (
        "Rewrite exactly one screenplay scene. Preserve continuity with neighboring scenes, "
        "the selected story concept, language and animation style. Do not change unrelated "
        "characters or established facts. Return only one JSON scene with id, title, "
        "description, location, characters, action, dialogue, motion_cues, environment_elements, "
        "visual_instructions, camera, sound_effects, music_cue, editing_intent, emotional_tone, "
        "shot_preference, camera_preference, transition_preference and duration_seconds. Include "
        "the exact directive enums: intents hook, setup, explanation, action, reveal, emotional, "
        "comedy, ending, neutral; tones neutral, curious, excited, serious, emotional, comedic, "
        "suspense, action, informative; shots auto, wide, medium, close_up, insert; cameras auto, "
        "static, slow_push_in, push_in, pull_out, pan_left, pan_right, tracking; transitions auto, "
        "cut, fade, whip. Use auto when uncertain, and assign these from the story meaning even "
        "when the dialogue is not English. Include up to three concrete motion_cues with zero-based "
        "dialogue_index or null. Optional keyframe fields are start_seconds, duration_seconds, "
        "easing (linear, ease_in, ease_out, ease_in_out) and intensity (0.2 to 2.0). Use explicit "
        "timing only when it improves choreography. Include up to six "
        "environment_elements that match the location and are supported by the screenplay. "
        "Environment kinds: animal, building, cloud, fence, flower, mountain, moon, plant, rock, "
        "stars, sun, tree, water. Environment actions: fly, graze, hop, run, rustle, still, sway, "
        "swim, walk. Positions: left, center, right, background. Do not invent wildlife."
    )
    user = {
        "concept": next(
            concept for concept in project["concepts"]
            if concept["id"] == project["selected_concept_id"]
        ),
        "language_code": project["language_code"],
        "animation_style": project["animation_style"],
        "instruction": instruction,
        "previous_scene": scenes[scene_index - 1] if scene_index > 0 else None,
        "current_scene": scenes[scene_index],
        "next_scene": scenes[scene_index + 1] if scene_index + 1 < len(scenes) else None,
    }
    response = _post_groq(
        [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
        ],
        max_tokens=3000,
    )
    duration = response.get("duration_seconds")
    if isinstance(duration, bool) or not isinstance(duration, (int, float)) or duration <= 0:
        raise StudioError("Regenerated scene needs a positive duration.")
    scene_script = validate_script(
        {
            "title": project["script"]["title"],
            "language_code": project["language_code"],
            "estimated_duration_seconds": duration,
            "scenes": [response],
        },
        project["language_code"],
    )
    return scene_script["scenes"][0]


@contextmanager
def _connect():
    connection = sqlite3.connect(DATABASE_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")
    try:
        yield connection
        connection.commit()
    finally:
        connection.close()


def initialize_db() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with _connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                input_mode TEXT NOT NULL,
                source_text TEXT NOT NULL,
                category TEXT NOT NULL,
                language_code TEXT NOT NULL,
                language_name TEXT NOT NULL,
                duration_seconds INTEGER NOT NULL,
                animation_style TEXT NOT NULL,
                tone TEXT NOT NULL,
                audience TEXT NOT NULL,
                status TEXT NOT NULL,
                concepts_json TEXT NOT NULL,
                selected_concept_id TEXT NOT NULL,
                selection_reason TEXT NOT NULL,
                script_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                job_type TEXT NOT NULL,
                project_id TEXT,
                status TEXT NOT NULL,
                message TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                result_json TEXT,
                error TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id)
            );
            CREATE INDEX IF NOT EXISTS jobs_project_id_idx ON jobs(project_id);
            CREATE INDEX IF NOT EXISTS projects_updated_at_idx ON projects(updated_at DESC);
            CREATE TABLE IF NOT EXISTS render_jobs (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                status TEXT NOT NULL,
                message TEXT NOT NULL,
                output_filename TEXT,
                error TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id)
            );
            CREATE INDEX IF NOT EXISTS render_jobs_project_idx
                ON render_jobs(project_id, created_at DESC);
            CREATE TABLE IF NOT EXISTS reference_profiles (
                project_id TEXT PRIMARY KEY,
                relative_path TEXT NOT NULL,
                status TEXT NOT NULL,
                analysis_json TEXT,
                profile_json TEXT,
                error TEXT,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id)
            );
            CREATE TABLE IF NOT EXISTS character_model_library (
                id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                relative_path TEXT NOT NULL UNIQUE,
                metadata_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS character_model_library_name_idx
                ON character_model_library(display_name COLLATE NOCASE);
            """
        )
        render_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(render_jobs)").fetchall()
        }
        if "qa_report_json" not in render_columns:
            connection.execute("ALTER TABLE render_jobs ADD COLUMN qa_report_json TEXT")
        connection.execute(
            "UPDATE jobs SET status='failed', message='Interrupted by app restart', "
            "error='The local app restarted before this job completed.', updated_at=? "
            "WHERE status IN ('queued', 'running')",
            (_utc_now(),),
        )
        connection.execute(
            "UPDATE render_jobs SET status='failed', message='Interrupted by app restart', "
            "error='The local app restarted before this render completed.', updated_at=? "
            "WHERE status IN ('queued', 'running')",
            (_utc_now(),),
        )


def _project_from_row(row: sqlite3.Row) -> dict:
    project = dict(row)
    project["concepts"] = json.loads(project.pop("concepts_json"))
    project["script"] = json.loads(project.pop("script_json"))
    return project


def _get_reference_record(project_id: str) -> dict | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT relative_path,status,analysis_json,profile_json,error,updated_at "
            "FROM reference_profiles WHERE project_id=?",
            (project_id,),
        ).fetchone()
    if not row:
        return None
    record = dict(row)
    for source, destination in (("analysis_json", "analysis"), ("profile_json", "profile")):
        raw = record.pop(source, None)
        record[destination] = json.loads(raw) if raw else None
    return record


def _set_reference_record(
    project_id: str,
    relative_path: str,
    status: str,
    analysis: dict | None = None,
    profile: dict | None = None,
    error: str | None = None,
) -> None:
    with _connect() as connection:
        connection.execute(
            "INSERT INTO reference_profiles "
            "(project_id,relative_path,status,analysis_json,profile_json,error,updated_at) "
            "VALUES (?,?,?,?,?,?,?) ON CONFLICT(project_id) DO UPDATE SET "
            "relative_path=excluded.relative_path,status=excluded.status,"
            "analysis_json=excluded.analysis_json,profile_json=excluded.profile_json,"
            "error=excluded.error,updated_at=excluded.updated_at",
            (
                project_id, relative_path, status,
                json.dumps(analysis, ensure_ascii=False) if analysis is not None else None,
                json.dumps(profile, ensure_ascii=False) if profile is not None else None,
                error, _utc_now(),
            ),
        )


def _analyze_reference_job(project_id: str, relative_path: str, on_progress=None, should_cancel=None) -> dict:
    root = DATA_DIR.resolve()
    media_path = (root / relative_path).resolve()
    if not media_path.is_relative_to(root) or not media_path.is_file():
        raise StudioError("Reference video asset is missing. Upload it again.")
    try:
        if on_progress:
            on_progress("Inspecting metadata, scene cuts, pacing and audio")
        report = analyze_reference_video(media_path)
        frames = report.pop("frames", [])
        if should_cancel and should_cancel():
            _set_reference_record(project_id, relative_path, "cancelled", report)
            return {"cancelled": True}
        if on_progress:
            on_progress("Analyzing representative frames with Groq vision")
        profile = _post_groq_vision(report, frames)
        if should_cancel and should_cancel():
            _set_reference_record(project_id, relative_path, "cancelled", report, profile)
            return {"cancelled": True}
        project = get_project(project_id)
        if not project:
            raise StudioError("Project no longer exists.")
        script = project["script"]
        script["reference_profile"] = profile
        _update_project_script(project_id, script)
        _set_reference_record(project_id, relative_path, "succeeded", report, profile)
        return {"project_id": project_id, "reference_profile": profile}
    except (MediaAnalysisError, StudioError) as exc:
        _set_reference_record(project_id, relative_path, "failed", error=str(exc))
        if isinstance(exc, StudioError):
            raise
        raise StudioError(str(exc)) from exc


def _list_character_model_assets() -> list[dict]:
    with _connect() as connection:
        rows = connection.execute(
            "SELECT id,display_name,relative_path,metadata_json,created_at,updated_at "
            "FROM character_model_library ORDER BY updated_at DESC, display_name COLLATE NOCASE"
        ).fetchall()
    assets = []
    for row in rows:
        asset = dict(row)
        raw_metadata = asset.pop("metadata_json", "{}")
        try:
            asset["metadata"] = json.loads(raw_metadata)
        except json.JSONDecodeError:
            asset["metadata"] = {}
        assets.append(asset)
    return assets


def get_project(project_id: str) -> dict | None:
    with _connect() as connection:
        row = connection.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
    if not row:
        return None
    project = _project_from_row(row)
    project["reference_analysis"] = _get_reference_record(project_id)
    project["character_library"] = _list_character_model_assets()
    return project



def _assign_character_model_to_project(project_id: str, character_name: str, asset_id: str) -> dict:
    project = get_project(project_id)
    if not project:
        raise ValueError("Project not found.")
    if not isinstance(character_name, str) or not character_name.strip() or len(character_name) > 80:
        raise ValueError("Character name is invalid.")
    if not isinstance(asset_id, str) or not re.fullmatch(r"[a-f0-9]{32}", asset_id):
        raise ValueError("Character model library item is invalid.")
    matching_name = next(
        (
            name
            for scene in project["script"]["scenes"]
            for name in scene.get("characters", [])
            if name.casefold() == character_name.casefold()
        ),
        None,
    )
    if not matching_name:
        raise ValueError("Add this character to a scene before assigning a 3D model.")
    with _connect() as connection:
        row = connection.execute(
            "SELECT id,relative_path FROM character_model_library WHERE id=?",
            (asset_id,),
        ).fetchone()
    if not row:
        raise ValueError("That model is no longer in the shared character library.")
    public_root = (RENDERER_DIR / "public").resolve()
    model_path = (public_root / row["relative_path"]).resolve()
    if not model_path.is_relative_to(public_root) or not model_path.is_file():
        raise StudioError("The shared character model file is missing. Import it again.")
    models = project["script"].get("character_models", {})
    if not isinstance(models, dict):
        models = {}
    models[matching_name] = row["relative_path"]
    project["script"]["character_models"] = models
    _update_project_script(project_id, project["script"])
    return get_project(project_id)


def _save_project(payload: dict, result: dict, project_id: str | None = None) -> str:
    project_id = project_id or uuid.uuid4().hex
    result["script"]["editing_plan"] = build_editing_plan(
        result["script"]["scenes"],
        fps=30,
        style="cinematic_documentary",
        reference_profile=result["script"].get("reference_profile"),
    )
    now = _utc_now()
    title = result["script"]["title"]
    with _connect() as connection:
        if project_id:
            exists = connection.execute("SELECT id FROM projects WHERE id=?", (project_id,)).fetchone()
        else:
            exists = None
        if exists:
            connection.execute(
                "UPDATE projects SET title=?, concepts_json=?, selected_concept_id=?, "
                "selection_reason=?, script_json=?, status='script_ready', updated_at=? WHERE id=?",
                (
                    title,
                    json.dumps(result["concepts"], ensure_ascii=False),
                    result["selected_concept_id"],
                    result["selection_reason"],
                    json.dumps(result["script"], ensure_ascii=False),
                    now,
                    project_id,
                ),
            )
        else:
            connection.execute(
                "INSERT INTO projects VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    project_id,
                    title,
                    payload["input_mode"],
                    payload["source_text"],
                    payload["category"],
                    payload["language_code"],
                    payload["language_name"],
                    payload["duration_seconds"],
                    payload["animation_style"],
                    payload["tone"],
                    payload["audience"],
                    "script_ready",
                    json.dumps(result["concepts"], ensure_ascii=False),
                    result["selected_concept_id"],
                    result["selection_reason"],
                    json.dumps(result["script"], ensure_ascii=False),
                    now,
                    now,
                ),
            )
    return project_id


def _update_project_script(project_id: str, script: dict, status: str = "script_ready") -> None:
    script["editing_plan"] = build_editing_plan(
        script["scenes"],
        fps=30,
        style="cinematic_documentary",
        reference_profile=script.get("reference_profile"),
    )
    with _connect() as connection:
        cursor = connection.execute(
            "UPDATE projects SET title=?, script_json=?, status=?, updated_at=? WHERE id=?",
            (script["title"], json.dumps(script, ensure_ascii=False), status, _utc_now(), project_id),
        )
        if cursor.rowcount != 1:
            raise ValueError("Project not found.")


def _new_job(job_type: str, payload: dict, project_id: str | None = None) -> str:
    job_id = uuid.uuid4().hex
    now = _utc_now()
    with _connect() as connection:
        connection.execute(
            "INSERT INTO jobs VALUES (?, ?, ?, 'queued', 'Queued for Groq', ?, NULL, NULL, ?, ?)",
            (job_id, job_type, project_id, json.dumps(payload, ensure_ascii=False), now, now),
        )
    with JOB_STATE_LOCK:
        JOB_CANCEL_EVENTS[job_id] = threading.Event()
    try:
        future = EXECUTOR.submit(_run_job, job_id)
    except Exception:
        with JOB_STATE_LOCK:
            JOB_CANCEL_EVENTS.pop(job_id, None)
        _set_job(job_id, "failed", "AI job could not be queued", error="The local AI worker could not accept this job.")
        raise
    future.add_done_callback(lambda finished: _record_unexpected_failure(job_id, finished))
    return job_id


def _job_cancel_requested(job_id: str) -> bool:
    with JOB_STATE_LOCK:
        cancel_event = JOB_CANCEL_EVENTS.get(job_id)
    return bool(cancel_event and cancel_event.is_set())


def _cancel_job(job_id: str) -> dict:
    job = _get_job(job_id)
    if not job:
        raise ValueError("AI job not found.")
    if job["status"] == "cancelled":
        return job
    if job["status"] not in {"queued", "running"}:
        raise ValueError("Only queued or running AI jobs can be cancelled.")
    with JOB_STATE_LOCK:
        cancel_event = JOB_CANCEL_EVENTS.get(job_id)
        if cancel_event:
            cancel_event.set()
    _set_job(job_id, "cancelled", "AI job cancelled by the user.")
    return _get_job(job_id) or {**job, "status": "cancelled"}


def _get_job_retry_payload(job_id: str) -> tuple[str, str | None, dict] | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT job_type, project_id, payload_json FROM jobs WHERE id=?",
            (job_id,),
        ).fetchone()
    if not row:
        return None
    try:
        payload = json.loads(row["payload_json"])
    except (TypeError, json.JSONDecodeError) as exc:
        raise StudioError("The original AI job payload cannot be read for retry.") from exc
    if not isinstance(payload, dict):
        raise StudioError("The original AI job payload is invalid.")
    return row["job_type"], row["project_id"], payload


def _retry_job(job_id: str) -> str:
    job = _get_job(job_id)
    if not job:
        raise ValueError("AI job not found.")
    if job["status"] not in {"failed", "cancelled"}:
        raise ValueError("Only failed or cancelled AI jobs can be retried.")
    retry_data = _get_job_retry_payload(job_id)
    if retry_data is None:
        raise ValueError("The original AI job could not be found.")
    job_type, project_id, payload = retry_data
    return _new_job(job_type, payload, project_id)


def _set_job(job_id: str, status: str, message: str, result: dict | None = None, error: str | None = None) -> None:
    with _connect() as connection:
        connection.execute(
            "UPDATE jobs SET status=?, message=?, result_json=?, error=?, updated_at=? "
            "WHERE id=? AND status!='cancelled'",
            (
                status,
                message,
                json.dumps(result, ensure_ascii=False) if result is not None else None,
                error,
                _utc_now(),
                job_id,
            ),
        )


def _render_record(row: sqlite3.Row) -> dict:
    record = dict(row)
    raw_qa = record.pop("qa_report_json", None)
    record["qa_report"] = json.loads(raw_qa) if raw_qa else None
    record["video_url"] = (
        f"/api/renders/{record['id']}/video"
        if record["status"] == "succeeded"
        else None
    )
    return record


def _get_render(render_id: str) -> dict | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT r.*, p.title AS project_title "
            "FROM render_jobs r JOIN projects p ON p.id=r.project_id WHERE r.id=?",
            (render_id,),
        ).fetchone()
    return _render_record(row) if row else None


def _list_renders(project_id: str | None = None) -> list[dict]:
    query = (
        "SELECT r.*, p.title AS project_title "
        "FROM render_jobs r JOIN projects p ON p.id=r.project_id"
    )
    parameters: tuple = ()
    if project_id:
        query += " WHERE r.project_id=?"
        parameters = (project_id,)
    query += " ORDER BY r.created_at DESC LIMIT 100"
    with _connect() as connection:
        rows = connection.execute(query, parameters).fetchall()
    return [_render_record(row) for row in rows]


def _set_render(
    render_id: str,
    status: str,
    message: str,
    output_filename: str | None = None,
    error: str | None = None,
    qa_report: dict | None = None,
) -> None:
    with _connect() as connection:
        connection.execute(
            "UPDATE render_jobs SET status=?, message=?, "
            "output_filename=COALESCE(?, output_filename), error=?, "
            "qa_report_json=COALESCE(?, qa_report_json), updated_at=? WHERE id=?",
            (
                status, message, output_filename, error,
                json.dumps(qa_report, ensure_ascii=False) if qa_report is not None else None,
                _utc_now(), render_id,
            ),
        )


def _render_cancel_requested(render_id: str) -> bool:
    with RENDER_STATE_LOCK:
        cancel_event = RENDER_CANCEL_EVENTS.get(render_id)
    return bool(cancel_event and cancel_event.is_set())


def _cancel_render_job(render_id: str) -> dict:
    render = _get_render(render_id)
    if not render:
        raise ValueError("Render job not found.")
    if render["status"] == "cancelled":
        return render
    if render["status"] not in {"queued", "running"}:
        raise ValueError("Only queued or running render jobs can be cancelled.")
    with RENDER_STATE_LOCK:
        cancel_event = RENDER_CANCEL_EVENTS.get(render_id)
        process = RENDER_PROCESSES.get(render_id)
        if cancel_event:
            cancel_event.set()
    _set_render(render_id, "cancelled", "Render cancelled by the user.")
    if process is not None and process.poll() is None:
        try:
            process.terminate()
        except OSError:
            LOGGER.warning("Could not terminate local render process %s.", render_id)
    return _get_render(render_id) or {**render, "status": "cancelled"}


def _retry_render_job(render_id: str) -> str:
    render = _get_render(render_id)
    if not render:
        raise ValueError("Render job not found.")
    if render["status"] not in {"failed", "cancelled"}:
        raise ValueError("Only failed or cancelled renders can be retried.")
    return _create_render_job(render["project_id"])


def _render_preflight(project: dict) -> dict:
    checks = []

    def add_check(check_id: str, label: str, ok: bool, detail: str, blocking: bool = True) -> None:
        checks.append({"id": check_id, "label": label, "ok": bool(ok), "blocking": bool(blocking), "detail": detail[:500]})

    approved = project.get("status") == "approved"
    add_check("script_approved", "Screenplay approved", approved, "This project is approved for rendering." if approved else "Approve the current screenplay before rendering.")
    scenes = project.get("script", {}).get("scenes", [])
    scenes_ok = isinstance(scenes, list) and bool(scenes)
    add_check("scenes_present", "Scenes available", scenes_ok, f"{len(scenes) if isinstance(scenes, list) else 0} scene(s) are available.")

    node_path = shutil.which("node")
    add_check("node", "Node.js installed", bool(node_path), f"Found {node_path}." if node_path else "Install Node.js 22 or later and reopen the terminal.")
    renderer_installed = (RENDERER_DIR / "node_modules" / "@remotion" / "renderer").is_dir()
    add_check("remotion", "Remotion dependencies installed", renderer_installed, "Renderer dependencies are installed." if renderer_installed else "Run npm install inside the renderer folder.")

    configuration = _configuration()
    if not configuration.get("SARVAM_API_KEY", "").strip():
        add_check("sarvam_voice", "Sarvam voice configuration", False, "Add SARVAM_API_KEY to the local .env file. Rendering generates narration and dialogue audio.")
    else:
        try:
            script = project.get("script", {})
            raw_profiles = script.get("voice_profiles", {})
            raw_settings = script.get("voice_settings", {})
            voice_map = {str(name).casefold(): value for name, value in raw_profiles.items() if isinstance(name, str) and isinstance(value, str)} if isinstance(raw_profiles, dict) else {}
            settings_map = {str(name).casefold(): _normalize_sarvam_voice_settings(value) for name, value in raw_settings.items() if isinstance(name, str)} if isinstance(raw_settings, dict) else {}
            speakers = {str(line.get("speaker", "")).casefold() for scene in scenes if isinstance(scene, dict) for line in scene.get("dialogue", []) if isinstance(line, dict)}
            speakers.add("narrator")
            for speaker_name in sorted(speakers):
                _sarvam_settings(project.get("language_code", "en"), voice_map.get(speaker_name))
                _normalize_sarvam_voice_settings(settings_map.get(speaker_name))
            add_check("sarvam_voice", "Sarvam voice configuration", True, "API key, language/model, speaker IDs and voice settings passed local validation. Live API access and remaining quota are not tested.")
        except (StudioError, ValueError, TypeError) as exc:
            add_check("sarvam_voice", "Sarvam voice configuration", False, str(exc))

    try:
        _render_props(project)
        add_check("assets", "Timeline and media assets", True, "Editing plan, imported MP4/SFX, background music and assigned 3D model paths passed local validation.")
    except (StudioError, ValueError, OSError, TypeError, KeyError) as exc:
        add_check("assets", "Timeline and media assets", False, str(exc))

    media_tools_ok = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
    add_check("media_tools", "FFmpeg and FFprobe", media_tools_ok, "Both tools are available for output QA and reference analysis." if media_tools_ok else "Rendering may still work, but output QA/reference analysis will be limited. Install FFmpeg and FFprobe and add them to PATH.", blocking=False)
    blockers = [item["detail"] for item in checks if item["blocking"] and not item["ok"]]
    warnings = [item["detail"] for item in checks if not item["blocking"] and not item["ok"]]
    return {"ok": not blockers, "project_id": project.get("id"), "project_title": project.get("title"), "checks": checks, "blockers": blockers, "warnings": warnings, "note": "This checks local configuration and asset paths only. It does not contact Groq/Sarvam, verify API quota, or perform a test render."}


def _create_render_job(project_id: str) -> str:
    project = get_project(project_id)
    if not project:
        raise ValueError("Project not found.")
    if project["status"] != "approved":
        raise ValueError("Approve the current script before rendering its video.")
    if not project["script"]["scenes"]:
        raise ValueError("The approved script has no scenes to render.")
    preflight = _render_preflight(project)
    if not preflight["ok"]:
        raise StudioError("Render preflight failed: " + " | ".join(preflight["blockers"]))
    if not shutil.which("node"):
        raise StudioError("Node.js is required to render videos. Install Node.js and restart the Studio.")
    if not (RENDERER_DIR / "node_modules" / "@remotion" / "renderer").is_dir():
        raise StudioError(
            "The Remotion renderer is not installed. Run `npm install` in the renderer folder."
        )
    with _connect() as connection:
        active = connection.execute(
            "SELECT id FROM render_jobs WHERE project_id=? AND status IN ('queued','running')",
            (project_id,),
        ).fetchone()
        if active:
            raise ValueError("A video render is already running for this project.")
        render_id = uuid.uuid4().hex
        now = _utc_now()
        output_filename = f"story_{render_id}.mp4"
        connection.execute(
            "INSERT INTO render_jobs "
            "(id, project_id, status, message, output_filename, error, created_at, updated_at) "
            "VALUES (?, ?, 'queued', ?, ?, NULL, ?, ?)",
            (render_id, project_id, "Queued for code-based rendering", output_filename, now, now),
        )
    with RENDER_STATE_LOCK:
        RENDER_CANCEL_EVENTS[render_id] = threading.Event()
    try:
        future = RENDER_EXECUTOR.submit(_run_render, render_id)
    except Exception:
        with RENDER_STATE_LOCK:
            RENDER_CANCEL_EVENTS.pop(render_id, None)
        _set_render(render_id, "failed", "Render could not be queued", error="The local render worker could not accept this job.")
        raise
    future.add_done_callback(
        lambda finished: _record_unexpected_render_failure(render_id, finished)
    )
    return render_id


def _render_props(project: dict) -> dict:
    animation_style = project.get("animation_style")
    if animation_style not in ANIMATION_STYLES:
        raise ValueError("The project has an unsupported animation style.")
    script = project.get("script")
    scenes = script.get("scenes") if isinstance(script, dict) else None
    if not isinstance(scenes, list) or not scenes:
        raise ValueError("The project script has no renderable scenes.")
    plan = validate_editing_plan(
        script.get("editing_plan") or build_editing_plan(
            scenes, fps=30, reference_profile=script.get("reference_profile")
        ),
        len(scenes),
        fps=30,
    )
    render_scenes = []
    public_root = (RENDERER_DIR / "public").resolve()
    for index, scene in enumerate(scenes):
        item = dict(scene)
        item["editing"] = plan["scenes"][index]
        if item.get("source_video"):
            clip_path = (public_root / item["source_video"]).resolve()
            if not clip_path.is_relative_to(public_root) or not clip_path.is_file():
                raise StudioError(f"Imported video for scene {index + 1} is missing. Re-upload it.")
        if item.get("source_audio"):
            audio_path = (public_root / item["source_audio"]).resolve()
            if not audio_path.is_relative_to(public_root) or not audio_path.is_file():
                raise StudioError(f"Imported scene audio for scene {index + 1} is missing. Re-upload it.")
        render_scenes.append(item)
    background_music = script.get("background_music")
    background_music_volume = script.get("background_music_volume", 0.16)
    if isinstance(background_music_volume, bool) or not isinstance(background_music_volume, (int, float)) or not 0 <= background_music_volume <= 1:
        raise StudioError("Background music volume must be between 0 and 1.")
    if background_music:
        if not isinstance(background_music, str) or not re.fullmatch(
            r"studio-audio-assets/[a-f0-9]{32}/background_[a-f0-9]{32}\.(?:mp3|wav)", background_music
        ):
            raise StudioError("Project background music path is invalid.")
        music_path = (public_root / background_music).resolve()
        if not music_path.is_relative_to(public_root) or not music_path.is_file():
            raise StudioError("Project background music file is missing. Upload it again.")
    raw_character_models = script.get("character_models", {})
    character_models = {}
    if isinstance(raw_character_models, dict):
        for character_name, model_path in raw_character_models.items():
            model_file = (public_root / model_path).resolve()
            if not model_file.is_relative_to(public_root) or not model_file.is_file():
                raise StudioError(f"3D character model for {character_name} is missing. Re-upload it.")
            character_models[character_name] = model_path
    return {
        "title": _required_text(script.get("title"), "script title", 180),
        "language_name": project.get("language_name") or "English",
        "animation_style": animation_style,
        "scenes": render_scenes,
        "editing_plan": plan,
        "background_music": background_music,
        "background_music_volume": float(background_music_volume),
        "character_models": character_models,
        "reference_profile": script.get("reference_profile") or {},
    }


def _sarvam_settings(language_code: str, speaker_override: str | None = None) -> tuple[str, str, str, str]:
    configuration = _configuration()
    api_key = configuration.get("SARVAM_API_KEY", "").strip()
    if not api_key:
        raise StudioError(
            "Sarvam speech is not configured. Add SARVAM_API_KEY to the local .env file."
        )
    model = configuration.get("SARVAM_TTS_MODEL", DEFAULT_SARVAM_MODEL).strip()
    if model not in {"bulbul:v3", "bulbul:v4-flash"}:
        raise StudioError("SARVAM_TTS_MODEL must be bulbul:v3 or bulbul:v4-flash.")
    sarvam_language = SARVAM_LANGUAGE_CODES.get(language_code)
    if language_code == "ml" and model == "bulbul:v3":
        sarvam_language = "ml-IN"
    if not sarvam_language:
        raise StudioError(
            "Sarvam speech does not support this project's selected language and model."
        )
    default_speaker = (
        SARVAM_DEFAULT_SPEAKERS.get(language_code)
        if model == "bulbul:v4-flash"
        else "shubh"
    )
    speaker = (speaker_override or "").strip() or configuration.get("SARVAM_TTS_SPEAKER", "").strip() or default_speaker
    if not speaker:
        raise StudioError(
            "No default Sarvam speaker is available for this language. "
            "Set SARVAM_TTS_SPEAKER to a supported voice."
        )
    if not speaker.islower() or not re.fullmatch(r"[a-z0-9_.-]+", speaker):
        raise StudioError("Sarvam speaker IDs are lowercase and case-sensitive.")
    if model == "bulbul:v4-flash" and "_" not in speaker:
        raise StudioError(
            "Bulbul v4 Flash requires a persona speaker ID such as simran_en_customer; "
            "short names such as shubh belong to bulbul:v3."
        )
    if model == "bulbul:v3" and "_" in speaker:
        raise StudioError(
            "Bulbul v3 uses short speaker IDs such as shubh; persona IDs belong to bulbul:v4-flash."
        )
    return api_key, model, sarvam_language, speaker


def _wav_duration(audio_data: bytes) -> float:
    try:
        with wave.open(io.BytesIO(audio_data), "rb") as audio_file:
            sample_rate = audio_file.getframerate()
            duration = audio_file.getnframes() / sample_rate
    except (wave.Error, EOFError, ZeroDivisionError) as exc:
        raise StudioError("Sarvam returned audio that is not a valid WAV file.") from exc
    if duration <= 0:
        raise StudioError("Sarvam returned an empty dialogue audio file.")
    return duration


def _wav_mouth_envelope(audio_data: bytes, window_seconds: float = 0.06) -> list[float]:
    """Create a compact RMS envelope for approximate audio-energy lip movement."""
    try:
        with wave.open(io.BytesIO(audio_data), "rb") as audio_file:
            if audio_file.getsampwidth() != 2:
                return []
            channels = max(1, audio_file.getnchannels())
            sample_rate = audio_file.getframerate()
            window_frames = max(1, int(sample_rate * window_seconds))
            envelope = []
            while True:
                chunk = audio_file.readframes(window_frames)
                if not chunk:
                    break
                samples = array.array("h")
                samples.frombytes(chunk)
                if not samples:
                    continue
                if sys.byteorder != "little":
                    samples.byteswap()
                frame_count = len(samples) // channels
                if frame_count <= 0:
                    continue
                usable = samples[: frame_count * channels]
                square_mean = sum(sample * sample for sample in usable) / len(usable)
                rms = math.sqrt(square_mean) / 32768.0
                # Scale gently for visible mouth motion while keeping quiet pauses closed.
                envelope.append(round(min(1.0, rms * 3.0), 3))
            return envelope
    except (wave.Error, EOFError, ZeroDivisionError, ValueError, OverflowError):
        return []


def _normalize_sarvam_voice_settings(settings: object = None) -> dict:
    defaults = {"pace": 1.0, "pitch": 0.0, "loudness": 1.0, "temperature": 0.6}
    ranges = {
        "pace": (0.5, 2.0),
        "pitch": (-0.5, 0.5),
        "loudness": (0.1, 2.5),
        "temperature": (0.01, 1.0),
    }
    if settings is None:
        return defaults
    if not isinstance(settings, dict):
        raise StudioError("Sarvam voice settings must be an object.")
    clean = {}
    for key, default in defaults.items():
        value = settings.get(key, default)
        minimum, maximum = ranges[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise StudioError(f"Sarvam {key} must be a finite number.")
        if not minimum <= value <= maximum:
            raise StudioError(f"Sarvam {key} must be between {minimum} and {maximum}.")
        clean[key] = round(float(value), 3)
    return clean


def _sarvam_dialogue_audio(
    text: str,
    language_code: str,
    speaker_override: str | None = None,
    voice_settings: dict | None = None,
) -> tuple[bytes, float]:
    if not isinstance(text, str) or not text.strip() or len(text) > 2500:
        raise StudioError("Sarvam speech text must contain 1 to 2,500 characters.")
    settings = _normalize_sarvam_voice_settings(voice_settings)
    api_key, model, sarvam_language, speaker = _sarvam_settings(language_code, speaker_override)
    cache_key = hashlib.sha256(
        json.dumps([model, sarvam_language, speaker, settings, text], ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    cache_path = TTS_CACHE_DIR / f"{cache_key}.wav"
    if cache_path.is_file():
        audio_data = cache_path.read_bytes()
        return audio_data, _wav_duration(audio_data)

    payload = json.dumps(
        {
            "text": text,
            "language_code": sarvam_language,
            "speaker": speaker,
            "model": model,
            "output_audio_codec": "wav",
            "speech_sample_rate": 22050,
            **settings,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    request = Request(
        f"{SARVAM_API_ROOT}/text-to-speech",
        data=payload,
        headers={
            "api-subscription-key": api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "AI-Video-Creation-Studio/1.0",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=180) as response:
            response_data = json.loads(response.read())
    except HTTPError as exc:
        try:
            error_data = json.loads(exc.read())
        except (json.JSONDecodeError, UnicodeDecodeError):
            error_data = {}
        detail = ""
        if isinstance(error_data, dict):
            provider_error = error_data.get("error", {})
            if isinstance(provider_error, dict):
                detail = str(provider_error.get("message", ""))
        detail = detail.replace(api_key, "[redacted]")[:300]
        message = f"Sarvam speech generation failed (HTTP {exc.code})."
        if detail:
            message += f" {detail}"
        raise StudioError(message) from exc
    except URLError as exc:
        raise StudioError("Could not connect to Sarvam speech. Check the network and retry.") from exc
    except TimeoutError as exc:
        raise StudioError("Sarvam speech generation timed out. Retry the render.") from exc
    except json.JSONDecodeError as exc:
        raise StudioError("Sarvam returned an invalid speech response.") from exc

    audios = response_data.get("audios") if isinstance(response_data, dict) else None
    if not isinstance(audios, list) or not audios or not isinstance(audios[0], str):
        raise StudioError("Sarvam returned no audio for this dialogue line.")
    try:
        audio_data = base64.b64decode(audios[0], validate=True)
    except (ValueError, TypeError) as exc:
        raise StudioError("Sarvam returned malformed encoded audio.") from exc
    duration = _wav_duration(audio_data)
    TTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    temporary_path = cache_path.with_suffix(".tmp")
    temporary_path.write_bytes(audio_data)
    temporary_path.replace(cache_path)
    return audio_data, duration


def _scene_narration_text(
    scene: dict,
    target_duration: float,
    words_per_second: float,
) -> str:
    candidates = []
    seen = set()
    for field in ("description", "action", "visual_instructions"):
        value = scene.get(field)
        if not isinstance(value, str):
            continue
        for sentence in re.split(r"(?<=[.!?。！？])\s+|\r?\n+", value.strip()):
            sentence = sentence.strip()
            normalized = " ".join(sentence.split()).casefold()
            if sentence and normalized not in seen:
                seen.add(normalized)
                candidates.append(sentence)
    candidates = candidates[:10]
    if not candidates:
        raise StudioError("Could not create narration because this scene has no descriptive text.")

    target_words = max(1, round(target_duration * words_per_second))
    choices = []
    for count in range(1, len(candidates) + 1):
        for sentences in itertools.combinations(candidates, count):
            word_count = sum(len(sentence.split()) for sentence in sentences)
            choices.append(
                (
                    (
                        abs(word_count - target_words),
                        word_count > target_words,
                        count,
                        word_count,
                    ),
                    sentences,
                )
            )
    _, selected = min(choices, key=lambda choice: choice[0])
    return " ".join(selected)


def _prepare_speech_audio(
    props: dict,
    project: dict,
    work_dir: Path,
    render_id: str,
) -> Path | None:
    audio_root = work_dir / "audio"
    public_audio_dir = RENDERER_DIR / "public" / "studio-audio" / render_id
    prepared_scenes = []
    total_dialogue_words = 0
    total_dialogue_duration = 0.0
    voice_profiles = project.get("script", {}).get("voice_profiles", {})
    voice_map = {
        str(name).casefold(): value
        for name, value in voice_profiles.items()
        if isinstance(name, str) and isinstance(value, str)
    } if isinstance(voice_profiles, dict) else {}
    raw_voice_settings = project.get("script", {}).get("voice_settings", {})
    settings_map = {
        str(name).casefold(): _normalize_sarvam_voice_settings(value)
        for name, value in raw_voice_settings.items()
        if isinstance(name, str)
    } if isinstance(raw_voice_settings, dict) else {}
    for scene_index, scene in enumerate(props["scenes"]):
        prepared_lines = []
        for line_index, line in enumerate(scene.get("dialogue", [])):
            speaker_override = voice_map.get(str(line["speaker"]).casefold())
            line_settings = settings_map.get(str(line["speaker"]).casefold())
            audio_data, duration = _sarvam_dialogue_audio(
                line["text"],
                project["language_code"],
                speaker_override,
                line_settings,
            )
            filename = f"scene_{scene_index + 1}_line_{line_index + 1}.wav"
            public_audio_dir.mkdir(parents=True, exist_ok=True)
            audio_root.mkdir(parents=True, exist_ok=True)
            (audio_root / filename).write_bytes(audio_data)
            (public_audio_dir / filename).write_bytes(audio_data)
            prepared_lines.append(
                {
                    "scene_index": scene_index,
                    "dialogue_index": line_index,
                    "speaker": line["speaker"],
                    "text": line["text"],
                    "emotion": line.get("emotion", "neutral"),
                    "audio_file": f"studio-audio/{render_id}/{filename}",
                    "duration_seconds": round(duration, 3),
                    "mouth_envelope": _wav_mouth_envelope(audio_data),
                    "envelope_interval_seconds": 0.06,
                }
            )
            total_dialogue_words += len(line["text"].split())
            total_dialogue_duration += duration
        prepared_scenes.append(prepared_lines)

    words_per_second = (
        total_dialogue_words / total_dialogue_duration
        if total_dialogue_duration > 0
        else SPEECH_WORDS_PER_SECOND_DEFAULT
    )
    words_per_second = min(3.0, max(1.0, words_per_second))
    audio_cues = []
    scene_offset = 0.0
    for scene_index, (scene, prepared_lines) in enumerate(zip(props["scenes"], prepared_scenes)):
        line_offset = SPEECH_LEAD_IN_SECONDS if prepared_lines else 0.0
        scene_cues = []
        for line in prepared_lines:
            line["start_seconds"] = round(line_offset, 3)
            scene_cues.append(line)
            line_offset += line["duration_seconds"] + SPEECH_CUE_GAP_SECONDS
        speech_end = line_offset - SPEECH_CUE_GAP_SECONDS if prepared_lines else 0.0
        narration_start = (
            speech_end + SPEECH_CUE_GAP_SECONDS
            if prepared_lines
            else SPEECH_LEAD_IN_SECONDS
        )
        original_duration = float(scene["duration_seconds"])
        narration_target_duration = (
            original_duration
            - narration_start
            - (MAX_SPEECH_SILENCE_SECONDS - SPEECH_LEAD_IN_SECONDS)
        )
        if not prepared_lines or narration_target_duration > 0:
            narration_text = _scene_narration_text(
                scene,
                max(0.5, narration_target_duration),
                words_per_second,
            )
            narrator_speaker = voice_map.get("narrator") if isinstance(voice_map, dict) else None
            narrator_settings = settings_map.get("narrator")
            audio_data, narration_duration = _sarvam_dialogue_audio(
                narration_text,
                project["language_code"],
                narrator_speaker,
                narrator_settings,
            )
            filename = f"scene_{scene_index + 1}_narration.wav"
            audio_root.mkdir(parents=True, exist_ok=True)
            public_audio_dir.mkdir(parents=True, exist_ok=True)
            (audio_root / filename).write_bytes(audio_data)
            (public_audio_dir / filename).write_bytes(audio_data)
            scene_cues.append(
                {
                    "scene_index": scene_index,
                    "dialogue_index": -1,
                    "speaker": "",
                    "text": narration_text,
                    "audio_file": f"studio-audio/{render_id}/{filename}",
                    "start_seconds": round(narration_start, 3),
                    "duration_seconds": round(narration_duration, 3),
                    "is_narration": True,
                }
            )
            speech_end = narration_start + narration_duration
            scene["duration_seconds"] = round(
                speech_end + MAX_SPEECH_SILENCE_SECONDS - SPEECH_LEAD_IN_SECONDS,
                3,
            )
        else:
            scene["duration_seconds"] = round(
                max(
                    speech_end + 0.25,
                    min(
                        original_duration,
                        speech_end + MAX_SPEECH_SILENCE_SECONDS - SPEECH_LEAD_IN_SECONDS,
                    ),
                ),
                3,
            )
        audio_cues.extend(scene_cues)
        scene_offset += scene["duration_seconds"]

    props["audio_cues"] = audio_cues
    props["estimated_duration_seconds"] = round(scene_offset, 3)
    return public_audio_dir if audio_cues else None


def _run_render(render_id: str) -> None:
    process = None
    public_audio_dir = None
    cancel_event = None
    with RENDER_STATE_LOCK:
        cancel_event = RENDER_CANCEL_EVENTS.get(render_id)
    try:
        render = _get_render(render_id)
        if cancel_event and cancel_event.is_set():
            _set_render(render_id, "cancelled", "Render cancelled before it started.")
            return
        if not render:
            raise ValueError("Render job disappeared before it started.")
        project = get_project(render["project_id"])
        if not project:
            raise ValueError("Project no longer exists.")
        if project["status"] != "approved":
            raise ValueError("Approve the script before rendering its video.")
        props = _render_props(project)
        RENDER_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        work_dir = RENDER_WORK_DIR / render_id
        work_dir.mkdir(parents=True, exist_ok=True)
        props_path = work_dir / "props.json"
        output_path = RENDER_OUTPUT_DIR / render["output_filename"]
        if any(scene.get("dialogue") for scene in props["scenes"]):
            _set_render(render_id, "running", "Generating dialogue audio and measuring each line")
            public_audio_dir = RENDERER_DIR / "public" / "studio-audio" / render_id
        prepared_audio_dir = _prepare_speech_audio(
            props,
            project,
            work_dir,
            render_id,
        )
        if prepared_audio_dir is None:
            public_audio_dir = None
        if cancel_event and cancel_event.is_set():
            _set_render(render_id, "cancelled", "Render cancelled during dialogue generation.")
            return
        # TTS may extend scene durations. Rebuild the frame plan after audio sizing
        # so the displayed/compiled timeline matches the actual spoken audio.
        props["editing_plan"] = build_editing_plan(
            props["scenes"],
            fps=30,
            style="cinematic_documentary",
            reference_profile=project.get("script", {}).get("reference_profile"),
        )
        for scene_index, scene in enumerate(props["scenes"]):
            scene["editing"] = props["editing_plan"]["scenes"][scene_index]
        props_path.write_text(json.dumps(props, ensure_ascii=False), encoding="utf-8")
        node = shutil.which("node")
        if not node:
            raise StudioError("Node.js is no longer available to the render worker.")

        _set_render(render_id, "running", "Compiling the code-generated animation")
        process = subprocess.Popen(
            [node, str(RENDERER_DIR / "render.mjs"), str(props_path), str(output_path)],
            cwd=RENDERER_DIR,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        with RENDER_STATE_LOCK:
            RENDER_PROCESSES[render_id] = process
        output_queue: queue.Queue[str | None] = queue.Queue()

        def capture_output() -> None:
            if process.stdout is None:
                output_queue.put(None)
                return
            for output_line in process.stdout:
                output_queue.put(output_line.rstrip())
            output_queue.put(None)

        reader = threading.Thread(target=capture_output, daemon=True)
        reader.start()
        last_output = []
        last_progress = -1
        started = time.monotonic()
        while True:
            if cancel_event and cancel_event.is_set():
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
                reader.join(timeout=5)
                output_path.unlink(missing_ok=True)
                _set_render(render_id, "cancelled", "Render cancelled by the user.")
                return
            try:
                output_line = output_queue.get(timeout=1)
            except queue.Empty:
                if process.poll() is not None and not reader.is_alive():
                    break
                if time.monotonic() - started > RENDER_TIMEOUT_SECONDS:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
                    raise StudioError("Video rendering exceeded the 3-hour time limit.")
                continue
            if output_line is None:
                break
            if output_line:
                last_output.append(output_line[:1000])
                if len(last_output) > 20:
                    last_output.pop(0)
            match = re.fullmatch(r"STUDIO_PROGRESS (\d{1,3})", output_line or "")
            if match:
                progress = min(100, int(match.group(1)))
                if progress >= 100:
                    _set_render(render_id, "running", "Finalizing the MP4 video")
                elif progress >= last_progress + 5:
                    _set_render(render_id, "running", f"Rendering video frames: {progress}%")
                    last_progress = progress

        return_code = process.wait()
        reader.join(timeout=5)
        if return_code != 0:
            detail = "\n".join(last_output[-8:])
            raise StudioError(
                "Remotion could not render this project."
                + (f" Details: {detail}" if detail else " Check the local server log.")
            )
        if cancel_event and cancel_event.is_set():
            output_path.unlink(missing_ok=True)
            _set_render(render_id, "cancelled", "Render cancelled by the user.")
            return
        if not output_path.is_file() or output_path.stat().st_size < 1024:
            raise StudioError("Remotion finished without producing a valid MP4 file.")
        try:
            qa_report = inspect_rendered_video(
                output_path,
                expected_duration=props.get("estimated_duration_seconds"),
                expected_width=1080,
                expected_height=1920,
            )
        except MediaAnalysisError as qa_error:
            qa_report = {
                "ok": None,
                "checks": {},
                "warnings": [f"Automated quality checks unavailable: {qa_error}"],
            }
        if cancel_event and cancel_event.is_set():
            output_path.unlink(missing_ok=True)
            _set_render(render_id, "cancelled", "Render cancelled during quality checks.")
            return
        _set_render(
            render_id,
            "succeeded",
            "Video rendered; automated quality checks completed",
            output_filename=output_path.name,
            qa_report=qa_report,
        )
    except (StudioError, MediaAnalysisError, ValueError, OSError, sqlite3.Error) as exc:
        if cancel_event and cancel_event.is_set():
            LOGGER.info("Video render %s was cancelled.", render_id)
            _set_render(render_id, "cancelled", "Render cancelled by the user.")
        else:
            LOGGER.warning("Video render %s failed: %s", render_id, exc)
            _set_render(render_id, "failed", "Video rendering failed", error=str(exc))
    finally:
        with RENDER_STATE_LOCK:
            RENDER_PROCESSES.pop(render_id, None)
            RENDER_CANCEL_EVENTS.pop(render_id, None)
        if public_audio_dir and public_audio_dir.is_dir():
            try:
                shutil.rmtree(public_audio_dir)
            except OSError:
                LOGGER.warning("Could not remove temporary speech files for render %s.", render_id)


def _record_unexpected_render_failure(render_id: str, future: Future) -> None:
    error = future.exception()
    if error is None:
        return
    current = _get_render(render_id)
    if current and current.get("status") == "cancelled":
        return
    LOGGER.error(
        "Unexpected error in video render %s.",
        render_id,
        exc_info=(type(error), error, error.__traceback__),
    )
    _set_render(
        render_id,
        "failed",
        "Unexpected renderer error",
        error="An unexpected server error stopped this render. Check the local server log.",
    )


def _record_unexpected_failure(job_id: str, future: Future) -> None:
    error = future.exception()
    if error is None:
        return
    current = _get_job(job_id)
    with JOB_STATE_LOCK:
        JOB_CANCEL_EVENTS.pop(job_id, None)
    if current and current.get("status") == "cancelled":
        return
    LOGGER.error(
        "Unexpected error in AI job %s.",
        job_id,
        exc_info=(type(error), error, error.__traceback__),
    )
    _set_job(
        job_id,
        "failed",
        "Unexpected server error",
        error="An unexpected server error stopped this job. Check the server log.",
    )


def _run_job(job_id: str) -> None:
    with JOB_STATE_LOCK:
        cancel_event = JOB_CANCEL_EVENTS.get(job_id)
    with _connect() as connection:
        row = connection.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not row:
        raise ValueError("AI job disappeared before it started.")
    job = dict(row)
    payload = json.loads(job["payload_json"])
    try:
        if cancel_event and cancel_event.is_set():
            _set_job(job_id, "cancelled", "AI job cancelled before it started.")
            return
        _set_job(job_id, "running", "Generating structured story content with Groq")
        if job["job_type"] == "generate":
            normalized = normalize_generation_payload(payload)
            result = _generate_concepts_and_script(
                normalized,
                on_progress=lambda message: _set_job(job_id, "running", message),
            )
            if _job_cancel_requested(job_id):
                _set_job(job_id, "cancelled", "AI job cancelled by the user.")
                return
            project_id = _save_project(normalized, result)
            _set_job(job_id, "succeeded", "Concepts and script are ready", {"project_id": project_id})
        elif job["job_type"] == "select_concept":
            project = get_project(job["project_id"])
            if not project:
                raise ValueError("Project no longer exists.")
            concept = next(
                (item for item in project["concepts"] if item["id"] == payload["concept_id"]),
                None,
            )
            if not concept:
                raise ValueError("Selected concept does not exist.")
            script = _generate_selected_script(
                project,
                concept,
                on_progress=lambda message: _set_job(job_id, "running", message),
            )
            if _job_cancel_requested(job_id):
                _set_job(job_id, "cancelled", "AI job cancelled by the user.")
                return
            result = {
                "concepts": project["concepts"],
                "selected_concept_id": concept["id"],
                "selection_reason": concept["score_reason"],
                "script": script,
            }
            _save_project(project, result, project["id"])
            _set_job(job_id, "succeeded", "Script generated for the selected concept", {"project_id": project["id"]})
        elif job["job_type"] == "analyze_reference":
            _set_job(job_id, "running", "Analyzing reference video")
            result = _analyze_reference_job(
                job["project_id"],
                payload["relative_path"],
                on_progress=lambda message: _set_job(job_id, "running", message),
                should_cancel=lambda: _job_cancel_requested(job_id),
            )
            if result.get("cancelled") or _job_cancel_requested(job_id):
                _set_job(job_id, "cancelled", "Reference analysis cancelled by the user.")
                return
            _set_job(job_id, "succeeded", "Reference style profile is ready", result)
        elif job["job_type"] == "regenerate_scene":
            project = get_project(job["project_id"])
            if not project:
                raise ValueError("Project no longer exists.")
            index = payload["scene_index"]
            scene = _regenerate_scene(project, index, payload["instruction"])
            if _job_cancel_requested(job_id):
                _set_job(job_id, "cancelled", "AI job cancelled by the user.")
                return
            script = project["script"]
            script["scenes"][index] = scene
            script["estimated_duration_seconds"] = round(
                sum(item["duration_seconds"] for item in script["scenes"]), 2
            )
            _update_project_script(project["id"], script)
            _set_job(job_id, "succeeded", "Scene regenerated", {"project_id": project["id"]})
        else:
            raise ValueError("Unsupported AI job type.")
    except (StudioError, MediaAnalysisError, ValueError, sqlite3.Error) as exc:
        if _job_cancel_requested(job_id):
            _set_job(job_id, "cancelled", "AI job cancelled by the user.")
        else:
            LOGGER.warning("AI job %s failed: %s", job_id, exc)
            _set_job(job_id, "failed", "Generation failed", error=str(exc))
    finally:
        with JOB_STATE_LOCK:
            JOB_CANCEL_EVENTS.pop(job_id, None)


def _get_job(job_id: str) -> dict | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT id, job_type, project_id, status, message, result_json, error, created_at, updated_at "
            "FROM jobs WHERE id=?",
            (job_id,),
        ).fetchone()
    if not row:
        return None
    result = dict(row)
    if result["result_json"]:
        result["result"] = json.loads(result.pop("result_json"))
    else:
        result.pop("result_json")
    return result


def _save_edited_script(project_id: str, payload: object) -> dict:
    project = get_project(project_id)
    if not project:
        raise ValueError("Project not found.")
    if not isinstance(payload, dict):
        raise ValueError("Script update must be a JSON object.")
    script = validate_script(payload.get("script"), project["language_code"])
    for key in ("reference_profile", "background_music", "voice_settings", "character_models"):
        if key not in script and key in project["script"]:
            script[key] = project["script"][key]
    if "background_music_volume" not in (payload.get("script") or {}):
        script["background_music_volume"] = project["script"].get("background_music_volume", 0.16)
    _update_project_script(project_id, script)
    updated = get_project(project_id)
    return updated


def _dashboard_data() -> dict:
    with _connect() as connection:
        totals = connection.execute(
            "SELECT COUNT(*) AS projects, "
            "SUM(CASE WHEN status='approved' THEN 1 ELSE 0 END) AS approved "
            "FROM projects"
        ).fetchone()
        active = connection.execute(
            "SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running')"
        ).fetchone()[0]
        rendered = connection.execute(
            "SELECT COUNT(*) FROM render_jobs WHERE status='succeeded'"
        ).fetchone()[0]
        rows = connection.execute(
            "SELECT id,title,status,category,language_name,duration_seconds,updated_at "
            "FROM projects ORDER BY updated_at DESC LIMIT 8"
        ).fetchall()
    return {
        "project_count": totals["projects"] or 0,
        "approved_scripts": totals["approved"] or 0,
        "active_jobs": active,
        "rendered_videos": rendered,
        "recent_projects": [dict(row) for row in rows],
    }


def _read_json_body(handler: BaseHTTPRequestHandler) -> object:
    try:
        length = int(handler.headers.get("Content-Length", "0"))
    except ValueError as exc:
        raise ValueError("Invalid request body length.") from exc
    if length <= 0 or length > MAX_BODY_BYTES:
        raise ValueError("Request body must be between 1 byte and 1 MB.")
    try:
        return json.loads(handler.rfile.read(length).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Request body must be valid UTF-8 JSON.") from exc


class LocalStudioServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class RequestHandler(BaseHTTPRequestHandler):
    server: LocalStudioServer

    def log_message(self, fmt: str, *args) -> None:
        message = re.sub(r"([?&]token=)[^&\s]+", r"\1[redacted]", fmt % args, flags=re.IGNORECASE)
        LOGGER.info("%s - %s", self.address_string(), message)

    def _json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _error(self, status: int, message: str) -> None:
        self._json(status, {"error": message})

    def _authorized(self) -> bool:
        if secrets.compare_digest(
            self.headers.get("X-Local-App-Token", ""),
            self.server.app_token,
        ):
            return True
        self._error(403, "Refresh the app page and try again.")
        return False

    def _send_render_video(self, render_id: str) -> None:
        supplied_token = parse_qs(urlsplit(self.path).query).get("token", [""])[0]
        if not secrets.compare_digest(supplied_token, self.server.app_token):
            self._error(403, "Refresh the app page and try again.")
            return
        render = _get_render(render_id)
        if not render or render["status"] != "succeeded":
            self._error(404, "Rendered video not found.")
            return
        filename = render.get("output_filename") or ""
        if not filename or Path(filename).name != filename:
            self._error(404, "Rendered video not found.")
            return
        video_path = RENDER_OUTPUT_DIR / filename
        try:
            file_size = video_path.stat().st_size
        except OSError:
            self._error(404, "Rendered video file is missing.")
            return
        start = 0
        end = file_size - 1
        status = 200
        range_header = self.headers.get("Range")
        if range_header:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
            if not match:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{file_size}")
                self.end_headers()
                return
            start_text, end_text = match.groups()
            if not start_text and not end_text:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{file_size}")
                self.end_headers()
                return
            if start_text:
                start = int(start_text)
                end = min(file_size - 1, int(end_text)) if end_text else file_size - 1
            else:
                suffix_size = int(end_text)
                start = max(0, file_size - suffix_size)
            if start >= file_size or end < start:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{file_size}")
                self.end_headers()
                return
            status = 206
        content_length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(content_length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Disposition", f'inline; filename="{filename}"')
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
        self.end_headers()
        try:
            with video_path.open("rb") as video_file:
                video_file.seek(start)
                remaining = content_length
                while remaining:
                    chunk = video_file.read(min(1024 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            LOGGER.info("Video preview client disconnected for render %s.", render_id)
        except OSError:
            LOGGER.exception("Could not stream rendered video %s.", render_id)

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/favicon.ico":
            self.send_response(204)
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            return
        if path == "/":
            try:
                page = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
            except OSError:
                self._error(500, "The Studio page could not be loaded.")
                return
            body = page.replace("__APP_TOKEN__", self.server.app_token).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/api/health":
            configuration = _configuration()
            self._json(
                200,
                {
                    "ok": True,
                    "model": _groq_model(),
                    "groq_configured": bool(configuration.get("GROQ_API_KEY", "").strip()),
                    "sarvam_configured": bool(configuration.get("SARVAM_API_KEY", "").strip()),
                    "ffmpeg_configured": bool(shutil.which("ffmpeg") and shutil.which("ffprobe")),
                    "renderer_configured": bool(
                        shutil.which("node")
                        and (RENDERER_DIR / "node_modules" / "@remotion" / "renderer").is_dir()
                    ),
                },
            )
            return
        if path.startswith("/api/"):
            tokenized_video = bool(
                re.fullmatch(r"/api/renders/[a-f0-9]{32}/video", path)
            )
            if not tokenized_video and not self._authorized():
                return
        if path == "/api/renders":
            self._json(200, {"renders": _list_renders()})
            return
        segments = [unquote(part) for part in path.strip("/").split("/")]
        if len(segments) == 4 and segments[:2] == ["api", "projects"] and segments[3] == "renders":
            if not get_project(segments[2]):
                self._error(404, "Project not found.")
                return
            self._json(200, {"renders": _list_renders(segments[2])})
            return
        if len(segments) == 4 and segments[:2] == ["api", "renders"] and segments[3] == "video":
            self._send_render_video(segments[2])
            return
        if len(segments) == 3 and segments[:2] == ["api", "renders"]:
            render = _get_render(segments[2])
            if render:
                self._json(200, render)
            else:
                self._error(404, "Render job not found.")
            return
        if path == "/api/dashboard":
            self._json(200, _dashboard_data())
            return
        if path == "/api/projects":
            with _connect() as connection:
                rows = connection.execute("SELECT * FROM projects ORDER BY updated_at DESC").fetchall()
            self._json(200, {"projects": [_project_from_row(row) for row in rows]})
            return
        if len(segments) == 4 and segments[:2] == ["api", "projects"] and segments[3] == "preflight":
            project = get_project(segments[2])
            if not project:
                self._error(404, "Project not found.")
                return
            self._json(200, _render_preflight(project))
            return
        if path.startswith("/api/projects/"):
            project_id = unquote(path.rsplit("/", 1)[-1])
            project = get_project(project_id)
            if project:
                self._json(200, project)
            else:
                self._error(404, "Project not found.")
            return
        if path.startswith("/api/jobs/"):
            job = _get_job(unquote(path.rsplit("/", 1)[-1]))
            if job:
                self._json(200, job)
            else:
                self._error(404, "Generation job not found.")
            return
        if path.startswith("/static/"):
            relative = path.removeprefix("/static/")
            if relative not in {"app.js", "styles.css"}:
                self._error(404, "Static file not found.")
                return
            file_path = STATIC_DIR / relative
            try:
                body = file_path.read_bytes()
            except OSError:
                self._error(404, "Static file not found.")
                return
            content_type = "text/javascript; charset=utf-8" if relative.endswith(".js") else "text/css; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(body)
            return
        self._error(404, "Not found.")

    def _upload_scene_clip(self, project_id: str, scene_index: int) -> None:
        project = get_project(project_id)
        if not project:
            self._error(404, "Project not found.")
            return
        scenes = project.get("script", {}).get("scenes", [])
        if not 0 <= scene_index < len(scenes):
            self._error(404, "Scene does not exist.")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._error(400, "Invalid video upload size.")
            return
        if length < 12 or length > MAX_SCENE_CLIP_BYTES:
            self._error(413, "Scene video must be an MP4 between 12 bytes and 200 MB.")
            return
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type not in {"video/mp4", "application/octet-stream"}:
            self._error(415, "Upload an MP4 video clip.")
            return

        relative = f"studio-clips/{project_id}/scene_{scene_index + 1}.mp4"
        public_root = (RENDERER_DIR / "public").resolve()
        destination = (public_root / relative).resolve()
        if not destination.is_relative_to(public_root):
            self._error(400, "Invalid video asset destination.")
            return
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(destination.name + f".{uuid.uuid4().hex}.upload")
        remaining = length
        header = bytearray()
        try:
            with temporary.open("wb") as output:
                while remaining:
                    chunk = self.rfile.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise ValueError("Video upload ended before all bytes were received.")
                    if len(header) < 12:
                        header.extend(chunk[: 12 - len(header)])
                    output.write(chunk)
                    remaining -= len(chunk)
            if len(header) < 12 or header[4:8] != b"ftyp":
                raise ValueError("The uploaded file is not a valid MP4 video.")
            try:
                metadata = probe_media_asset(temporary)
            except MediaAnalysisError as exc:
                raise StudioError(str(exc)) from exc
            if not metadata["has_video"]:
                raise ValueError("The uploaded MP4 does not contain a video stream.")
            temporary.replace(destination)
            scene = scenes[scene_index]
            scene["source_video"] = relative
            scene["source_video_metadata"] = metadata
            scene["source_video_trim_in_seconds"] = 0.0
            scene["source_video_trim_out_seconds"] = metadata["duration_seconds"]
            scene["source_video_playback_rate"] = 1.0
            scene["source_video_fit"] = "cover"
            scene["source_video_audio_enabled"] = False
            scene["source_video_volume"] = 0.8
            scene["source_video_audio_fade_in_seconds"] = 0.15
            scene["source_video_audio_fade_out_seconds"] = 0.2
            _update_project_script(project_id, project["script"])
            self._json(200, get_project(project_id))
        except (OSError, ValueError, sqlite3.Error, StudioError) as exc:
            temporary.unlink(missing_ok=True)
            if isinstance(exc, ValueError):
                self._error(400, str(exc))
            else:
                LOGGER.exception("Scene clip upload failed for project %s scene %s.", project_id, scene_index)
                self._error(500, str(exc) if isinstance(exc, StudioError) else "The scene video could not be saved.")


    def _upload_reference_video(self, project_id: str) -> None:
        project = get_project(project_id)
        if not project:
            self._error(404, "Project not found.")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._error(400, "Invalid reference video upload size.")
            return
        if length < 12 or length > MAX_SCENE_CLIP_BYTES:
            self._error(413, "Reference videos must be between 12 bytes and 200 MB.")
            return
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type not in {"video/mp4", "application/octet-stream"}:
            self._error(415, "Upload an MP4 reference video.")
            return

        reference_id = uuid.uuid4().hex
        relative = "reference_videos/" + project_id + "/" + reference_id + ".mp4"
        root = DATA_DIR.resolve()
        destination = (root / relative).resolve()
        if not destination.is_relative_to(root):
            self._error(400, "Invalid reference video destination.")
            return
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(destination.name + ".upload")
        remaining = length
        header = bytearray()
        try:
            with temporary.open("wb") as output:
                while remaining:
                    chunk = self.rfile.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise ValueError("Reference upload ended before all bytes were received.")
                    if len(header) < 12:
                        header.extend(chunk[: 12 - len(header)])
                    output.write(chunk)
                    remaining -= len(chunk)
            if len(header) < 12 or header[4:8] != b"ftyp":
                raise ValueError("The uploaded file is not a valid MP4 video.")
            temporary.replace(destination)
            _set_reference_record(project_id, relative, "queued")
            job_id = _new_job("analyze_reference", {"relative_path": relative}, project_id)
            self._json(202, {"job_id": job_id, "project_id": project_id})
        except (OSError, ValueError, sqlite3.Error, StudioError) as exc:
            temporary.unlink(missing_ok=True)
            if isinstance(exc, ValueError):
                self._error(400, str(exc))
            else:
                LOGGER.exception("Reference video upload failed for project %s.", project_id)
                self._error(500, str(exc) if isinstance(exc, StudioError) else "The reference video could not be saved.")


    def _upload_background_music(self, project_id: str) -> None:
        project = get_project(project_id)
        if not project:
            self._error(404, "Project not found.")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._error(400, "Invalid audio upload size.")
            return
        if length < 12 or length > 40 * 1024 * 1024:
            self._error(413, "Background music must be between 12 bytes and 40 MB.")
            return
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type not in {"audio/mpeg", "audio/mp3", "audio/wav", "audio/x-wav", "application/octet-stream"}:
            self._error(415, "Upload an MP3 or WAV audio file.")
            return
        relative_folder = "studio-audio-assets/" + project_id
        public_root = (RENDERER_DIR / "public").resolve()
        folder = (public_root / relative_folder).resolve()
        if not folder.is_relative_to(public_root):
            self._error(400, "Invalid audio asset destination.")
            return
        folder.mkdir(parents=True, exist_ok=True)
        temporary = folder / (uuid.uuid4().hex + ".upload")
        remaining = length
        header = bytearray()
        try:
            with temporary.open("wb") as output:
                while remaining:
                    chunk = self.rfile.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise ValueError("Audio upload ended before all bytes were received.")
                    if len(header) < 12:
                        header.extend(chunk[: 12 - len(header)])
                    output.write(chunk)
                    remaining -= len(chunk)
            is_wav = len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WAVE"
            is_mp3 = len(header) >= 3 and (
                header[:3] == b"ID3" or (header[0] == 0xFF and (header[1] & 0xE0) == 0xE0)
            )
            if not (is_wav or is_mp3):
                raise ValueError("The uploaded file is not a supported MP3 or WAV.")
            extension = "wav" if is_wav else "mp3"
            asset_id = uuid.uuid4().hex
            filename = "background_" + asset_id + "." + extension
            destination = folder / filename
            temporary.replace(destination)
            script = project["script"]
            script["background_music"] = relative_folder + "/" + filename
            script["background_music_volume"] = 0.16
            _update_project_script(project_id, script)
            self._json(200, get_project(project_id))
        except (OSError, ValueError, sqlite3.Error, StudioError) as exc:
            temporary.unlink(missing_ok=True)
            if isinstance(exc, ValueError):
                self._error(400, str(exc))
            else:
                LOGGER.exception("Background music upload failed for project %s.", project_id)
                self._error(500, str(exc) if isinstance(exc, StudioError) else "Background music could not be saved.")

    def _upload_scene_audio(self, project_id: str, scene_index: int) -> None:
        project = get_project(project_id)
        if not project:
            self._error(404, "Project not found.")
            return
        scenes = project.get("script", {}).get("scenes", [])
        if not 0 <= scene_index < len(scenes):
            self._error(404, "Scene does not exist.")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._error(400, "Invalid scene audio upload size.")
            return
        if length < 12 or length > 40 * 1024 * 1024:
            self._error(413, "Scene audio must be between 12 bytes and 40 MB.")
            return
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type not in {"audio/mpeg", "audio/mp3", "audio/wav", "audio/x-wav", "application/octet-stream"}:
            self._error(415, "Upload an MP3 or WAV sound-effect/ambience clip.")
            return
        relative_folder = "studio-scene-audio/" + project_id
        public_root = (RENDERER_DIR / "public").resolve()
        folder = (public_root / relative_folder).resolve()
        if not folder.is_relative_to(public_root):
            self._error(400, "Invalid scene audio destination.")
            return
        folder.mkdir(parents=True, exist_ok=True)
        temporary = folder / (uuid.uuid4().hex + ".upload")
        remaining = length
        header = bytearray()
        try:
            with temporary.open("wb") as output:
                while remaining:
                    chunk = self.rfile.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise ValueError("Scene audio upload ended before all bytes were received.")
                    if len(header) < 12:
                        header.extend(chunk[: 12 - len(header)])
                    output.write(chunk)
                    remaining -= len(chunk)
            is_wav = len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WAVE"
            is_mp3 = len(header) >= 3 and (
                header[:3] == b"ID3" or (header[0] == 0xFF and (header[1] & 0xE0) == 0xE0)
            )
            if not (is_wav or is_mp3):
                raise ValueError("The uploaded file is not a supported MP3 or WAV.")
            try:
                metadata = probe_media_asset(temporary)
            except MediaAnalysisError as exc:
                raise StudioError(str(exc)) from exc
            if not metadata["has_audio"]:
                raise ValueError("The uploaded file does not contain an audio stream.")
            extension = "wav" if is_wav else "mp3"
            asset_id = uuid.uuid4().hex
            filename = f"scene_{scene_index + 1}_{asset_id}.{extension}"
            destination = folder / filename
            temporary.replace(destination)
            scene = scenes[scene_index]
            scene["source_audio"] = relative_folder + "/" + filename
            scene["source_audio_metadata"] = metadata
            scene["source_audio_volume"] = 0.7
            scene["source_audio_offset_seconds"] = 0.0
            scene["source_audio_trim_in_seconds"] = 0.0
            scene["source_audio_trim_out_seconds"] = metadata["duration_seconds"]
            scene["source_audio_playback_rate"] = 1.0
            scene["source_audio_fade_in_seconds"] = 0.05
            scene["source_audio_fade_out_seconds"] = 0.12
            _update_project_script(project_id, project["script"])
            self._json(200, get_project(project_id))
        except (OSError, ValueError, sqlite3.Error, StudioError) as exc:
            temporary.unlink(missing_ok=True)
            if isinstance(exc, ValueError):
                self._error(400, str(exc))
            else:
                LOGGER.exception("Scene audio upload failed for project %s scene %s.", project_id, scene_index)
                self._error(500, str(exc) if isinstance(exc, StudioError) else "Scene audio could not be saved.")

def _validate_glb_file(path: Path, expected_size: int) -> dict:
    """Validate GLB 2.0 container chunks and self-contained mesh data."""
    try:
        actual_size = path.stat().st_size
        if actual_size != expected_size or actual_size < 20:
            raise StudioError("The GLB file size does not match its upload.")
        with path.open("rb") as source:
            header = source.read(20)
            magic, version, declared_length, json_length, chunk_type = struct.unpack("<4sIIII", header)
            if magic != b"glTF" or version != 2 or declared_length != actual_size:
                raise StudioError("The uploaded file is not a valid glTF 2.0 binary model.")
            if chunk_type != 0x4E4F534A or json_length < 2 or json_length % 4 or json_length > actual_size - 20:
                raise StudioError("The GLB model has an invalid JSON chunk.")
            json_bytes = source.read(json_length)
            offset = 20 + json_length
            binary_chunk_lengths = []
            while offset < actual_size:
                if actual_size - offset < 8:
                    raise StudioError("The GLB model contains a truncated chunk header.")
                source.seek(offset)
                raw_chunk = source.read(8)
                chunk_length, next_chunk_type = struct.unpack("<II", raw_chunk)
                offset += 8
                if chunk_length % 4 or chunk_length > actual_size - offset:
                    raise StudioError("The GLB model contains an invalid chunk length.")
                if next_chunk_type == 0x004E4942:
                    binary_chunk_lengths.append(chunk_length)
                offset += chunk_length
            if offset != actual_size or len(binary_chunk_lengths) > 1:
                raise StudioError("The GLB model has an invalid chunk layout.")
        try:
            document = json.loads(json_bytes.decode("utf-8").rstrip("\\x00 "))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise StudioError("The GLB model contains invalid JSON metadata.") from exc
        asset = document.get("asset") if isinstance(document, dict) else None
        version_text = asset.get("version") if isinstance(asset, dict) else None
        if not isinstance(version_text, str) or not version_text.startswith("2."):
            raise StudioError("Character models must use glTF 2.x.")
        meshes = document.get("meshes")
        if not isinstance(meshes, list) or not meshes:
            raise StudioError("The GLB file does not contain any character meshes.")
        for mesh in meshes:
            primitives = mesh.get("primitives") if isinstance(mesh, dict) else None
            if not isinstance(primitives, list) or not primitives:
                raise StudioError("The GLB model contains a mesh without renderable primitives.")
        buffers = document.get("buffers", [])
        buffer_views = document.get("bufferViews", [])
        accessors = document.get("accessors", [])
        if not isinstance(buffers, list) or not buffers:
            raise StudioError("The GLB model does not contain a binary data buffer.")
        if not isinstance(buffer_views, list) or not buffer_views:
            raise StudioError("The GLB model does not contain buffer views.")
        if not isinstance(accessors, list) or not accessors:
            raise StudioError("The GLB model does not contain mesh accessors.")
        embedded_buffers = []
        for buffer in buffers:
            if not isinstance(buffer, dict):
                raise StudioError("The GLB buffer metadata is invalid.")
            uri = buffer.get("uri")
            if uri and not uri.startswith("data:"):
                raise StudioError("Use a self-contained GLB with textures and buffers embedded.")
            if not uri:
                embedded_buffers.append(buffer)
        if len(embedded_buffers) > 1:
            raise StudioError("The GLB model must use one embedded binary buffer.")
        if embedded_buffers:
            if not binary_chunk_lengths:
                raise StudioError("The GLB model references a missing binary data chunk.")
            byte_length = embedded_buffers[0].get("byteLength")
            if isinstance(byte_length, bool) or not isinstance(byte_length, int):
                raise StudioError("The GLB binary buffer length is invalid.")
            if byte_length <= 0 or byte_length > binary_chunk_lengths[0]:
                raise StudioError("The GLB binary buffer is incomplete.")
        for view in buffer_views:
            if not isinstance(view, dict):
                raise StudioError("The GLB buffer view metadata is invalid.")
            buffer_index = view.get("buffer", 0)
            view_length = view.get("byteLength")
            if isinstance(buffer_index, bool) or not isinstance(buffer_index, int) or not 0 <= buffer_index < len(buffers):
                raise StudioError("The GLB buffer view references an unknown buffer.")
            if isinstance(view_length, bool) or not isinstance(view_length, int) or view_length <= 0:
                raise StudioError("The GLB buffer view has an invalid byte length.")
        for accessor in accessors:
            if not isinstance(accessor, dict):
                raise StudioError("The GLB accessor metadata is invalid.")
            view_index = accessor.get("bufferView")
            if view_index is not None and (
                isinstance(view_index, bool)
                or not isinstance(view_index, int)
                or not 0 <= view_index < len(buffer_views)
            ):
                raise StudioError("The GLB accessor references an unknown buffer view.")
        for mesh in meshes:
            for primitive in mesh["primitives"]:
                attributes = primitive.get("attributes")
                if not isinstance(attributes, dict) or "POSITION" not in attributes:
                    raise StudioError("Every character mesh needs a POSITION attribute.")
                for accessor_index in attributes.values():
                    if (
                        isinstance(accessor_index, bool)
                        or not isinstance(accessor_index, int)
                        or not 0 <= accessor_index < len(accessors)
                    ):
                        raise StudioError("The GLB mesh references an unknown attribute accessor.")
                indices = primitive.get("indices")
                if indices is not None and (
                    isinstance(indices, bool)
                    or not isinstance(indices, int)
                    or not 0 <= indices < len(accessors)
                ):
                    raise StudioError("The GLB mesh references an unknown index accessor.")
        images = document.get("images", [])
        if not isinstance(images, list):
            raise StudioError("The GLB images metadata is invalid.")
        for image in images:
            if not isinstance(image, dict):
                raise StudioError("The GLB image metadata is invalid.")
            uri = image.get("uri")
            if uri and not uri.startswith("data:"):
                raise StudioError("Use a self-contained GLB with textures and buffers embedded.")
        nodes = document.get("nodes", [])
        animations = document.get("animations", [])
        return {
            "mesh_count": len(meshes),
            "node_count": len(nodes) if isinstance(nodes, list) else 0,
            "animation_count": len(animations) if isinstance(animations, list) else 0,
        }
    except OSError as exc:
        raise StudioError("The uploaded GLB model could not be read.") from exc


    def _upload_character_model(self, project_id: str, character_name: str) -> None:
        project = get_project(project_id)
        if not project:
            self._error(404, "Project not found.")
            return
        if not isinstance(character_name, str) or not character_name.strip() or len(character_name) > 80:
            self._error(400, "Character name is invalid.")
            return
        known_characters = {
            str(name).casefold()
            for scene in project.get("script", {}).get("scenes", [])
            for name in scene.get("characters", [])
        }
        if character_name.casefold() not in known_characters:
            self._error(400, "Add this character to a scene before importing its 3D model.")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._error(400, "Invalid GLB upload size.")
            return
        if length < 20 or length > 150 * 1024 * 1024:
            self._error(413, "3D character models must be between 20 bytes and 150 MB.")
            return
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type not in {"model/gltf-binary", "application/octet-stream"}:
            self._error(415, "Upload a binary glTF .glb character model.")
            return
        relative_folder = "studio-character-models/" + CHARACTER_LIBRARY_FOLDER
        public_root = (RENDERER_DIR / "public").resolve()
        folder = (public_root / relative_folder).resolve()
        if not folder.is_relative_to(public_root):
            self._error(400, "Invalid 3D model destination.")
            return
        folder.mkdir(parents=True, exist_ok=True)
        temporary = folder / (uuid.uuid4().hex + ".upload")
        remaining = length
        header = bytearray()
        try:
            with temporary.open("wb") as output:
                while remaining:
                    chunk = self.rfile.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise ValueError("3D model upload ended before all bytes were received.")
                    if len(header) < 12:
                        header.extend(chunk[: 12 - len(header)])
                    output.write(chunk)
                    remaining -= len(chunk)
            model_metadata = _validate_glb_file(temporary, length)
            model_id = uuid.uuid4().hex
            filename = model_id + ".glb"
            destination = folder / filename
            temporary.replace(destination)
            relative_path = relative_folder + "/" + filename
            now = _utc_now()
            with _connect() as connection:
                connection.execute(
                    "INSERT INTO character_model_library "
                    "(id,display_name,relative_path,metadata_json,created_at,updated_at) "
                    "VALUES (?,?,?,?,?,?)",
                    (
                        model_id,
                        character_name.strip(),
                        relative_path,
                        json.dumps(model_metadata, ensure_ascii=False),
                        now,
                        now,
                    ),
                )
            matching_name = next(
                name
                for scene in project["script"]["scenes"]
                for name in scene.get("characters", [])
                if name.casefold() == character_name.casefold()
            )
            models = project["script"].get("character_models", {})
            if not isinstance(models, dict):
                models = {}
            models[matching_name] = relative_path
            project["script"]["character_models"] = models
            _update_project_script(project_id, project["script"])
            self._json(200, get_project(project_id))
        except (OSError, ValueError, sqlite3.Error, StudioError, StopIteration) as exc:
            temporary.unlink(missing_ok=True)
            if isinstance(exc, ValueError):
                self._error(400, str(exc))
            else:
                LOGGER.exception("3D model upload failed for project %s character %s.", project_id, character_name)
                self._error(500, str(exc) if isinstance(exc, StudioError) else "3D model could not be saved.")

    def do_POST(self) -> None:
        if not self._authorized():
            return
        path = urlsplit(self.path).path
        try:
            reference_segments = [unquote(part) for part in path.strip("/").split("/")]
            if (
                len(reference_segments) == 6
                and reference_segments[:2] == ["api", "projects"]
                and reference_segments[3] == "characters"
                and reference_segments[5] == "model"
            ):
                self._upload_character_model(reference_segments[2], reference_segments[4])
                return
            if (
                len(reference_segments) == 7
                and reference_segments[:2] == ["api", "projects"]
                and reference_segments[3] == "characters"
                and reference_segments[5:] == ["model", "assign"]
            ):
                assignment_payload = _read_json_body(self)
                if not isinstance(assignment_payload, dict):
                    raise ValueError("Character model assignment must be a JSON object.")
                updated = _assign_character_model_to_project(
                    reference_segments[2],
                    reference_segments[4],
                    assignment_payload.get("asset_id"),
                )
                self._json(200, updated)
                return
            if (
                len(reference_segments) == 4
                and reference_segments[:2] == ["api", "projects"]
                and reference_segments[3] == "music"
            ):
                self._upload_background_music(reference_segments[2])
                return
            reference_segments = [unquote(part) for part in path.strip("/").split("/")]
            if (
                len(reference_segments) == 4
                and reference_segments[:2] == ["api", "projects"]
                and reference_segments[3] == "reference"
            ):
                self._upload_reference_video(reference_segments[2])
                return
            if (
                len(reference_segments) == 6
                and reference_segments[:2] == ["api", "projects"]
                and reference_segments[3] == "scenes"
                and reference_segments[5] == "audio"
            ):
                try:
                    scene_audio_index = int(reference_segments[4])
                except ValueError:
                    self._error(400, "Scene number is invalid.")
                    return
                self._upload_scene_audio(reference_segments[2], scene_audio_index)
                return
            if (
                len(reference_segments) == 4
                and reference_segments[:2] == ["api", "projects"]
                and reference_segments[3] == "voice-preview"
            ):
                preview_payload = _read_json_body(self)
                if not isinstance(preview_payload, dict):
                    raise ValueError("Voice preview settings are invalid.")
                project = get_project(reference_segments[2])
                if not project:
                    self._error(404, "Project not found.")
                    return
                speaker_name = preview_payload.get("character")
                if not isinstance(speaker_name, str) or not speaker_name.strip() or len(speaker_name) > 80:
                    raise ValueError("Choose a valid character for the voice preview.")
                text_value = preview_payload.get("text")
                if not isinstance(text_value, str) or not text_value.strip() or len(text_value) > 2500:
                    raise ValueError("Voice preview text must contain 1 to 2,500 characters.")
                speaker_id = preview_payload.get("speaker_id", "")
                if not isinstance(speaker_id, str) or len(speaker_id) > 80:
                    raise ValueError("Sarvam speaker ID must be 80 characters or fewer.")
                speaker_id = speaker_id.strip()
                if speaker_id and (
                    not speaker_id.islower()
                    or not re.fullmatch(r"[a-z0-9_.-]+", speaker_id)
                ):
                    raise ValueError("Sarvam speaker IDs must be lowercase and contain only letters, numbers, dots, underscores and hyphens.")
                voice_settings = _normalize_sarvam_voice_settings(
                    preview_payload.get("voice_settings")
                )
                audio_data, _duration = _sarvam_dialogue_audio(
                    text_value.strip(),
                    project["language_code"],
                    speaker_id or None,
                    voice_settings,
                )
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(audio_data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Disposition", 'inline; filename="voice-preview.wav"')
                self.end_headers()
                self.wfile.write(audio_data)
                return
            upload_segments = [unquote(part) for part in path.strip("/").split("/")]
            if (
                len(upload_segments) == 6
                and upload_segments[:2] == ["api", "projects"]
                and upload_segments[3] == "scenes"
                and upload_segments[5] == "clip"
            ):
                try:
                    scene_index = int(upload_segments[4])
                except ValueError:
                    self._error(400, "Scene number is invalid.")
                    return
                self._upload_scene_clip(upload_segments[2], scene_index)
                return
            payload = _read_json_body(self)
            if len(segments) == 4 and segments[:2] == ["api", "jobs"] and segments[3] == "cancel":
                job = _cancel_job(segments[2])
                self._json(200, job)
                return
            if len(segments) == 4 and segments[:2] == ["api", "jobs"] and segments[3] == "retry":
                job_id = _retry_job(segments[2])
                self._json(202, {"job_id": job_id})
                return
            if path == "/api/generations":
                normalized = normalize_generation_payload(payload)
                job_id = _new_job("generate", normalized)
                self._json(202, {"job_id": job_id})
                return
            segments = [unquote(part) for part in path.strip("/").split("/")]
            if len(segments) == 4 and segments[:2] == ["api", "renders"] and segments[3] == "cancel":
                render = _cancel_render_job(segments[2])
                self._json(200, render)
                return
            if len(segments) == 4 and segments[:2] == ["api", "renders"] and segments[3] == "retry":
                render_id = _retry_render_job(segments[2])
                self._json(202, {"render_id": render_id})
                return
            if len(segments) == 4 and segments[:2] == ["api", "projects"] and segments[3] == "renders":
                render_id = _create_render_job(segments[2])
                self._json(202, {"render_id": render_id})
                return
            if len(segments) == 4 and segments[:2] == ["api", "projects"] and segments[3] == "select-concept":
                if not isinstance(payload, dict) or not isinstance(payload.get("concept_id"), str):
                    raise ValueError("Choose one of the generated concepts.")
                project = get_project(segments[2])
                if not project:
                    self._error(404, "Project not found.")
                    return
                if not any(item["id"] == payload["concept_id"] for item in project["concepts"]):
                    raise ValueError("Selected concept does not exist.")
                job_id = _new_job("select_concept", {"concept_id": payload["concept_id"]}, project["id"])
                self._json(202, {"job_id": job_id})
                return
            if len(segments) == 6 and segments[:2] == ["api", "projects"] and segments[3] == "scenes" and segments[5] == "regenerate":
                project = get_project(segments[2])
                if not project:
                    self._error(404, "Project not found.")
                    return
                try:
                    scene_index = int(segments[4])
                except ValueError as exc:
                    raise ValueError("Scene number is invalid.") from exc
                if not isinstance(payload, dict):
                    raise ValueError("Scene regeneration settings are invalid.")
                instruction = payload.get("instruction", "")
                if not isinstance(instruction, str) or len(instruction) > 500:
                    raise ValueError("Scene instruction must be 500 characters or fewer.")
                if not 0 <= scene_index < len(project["script"]["scenes"]):
                    raise ValueError("Scene does not exist.")
                job_id = _new_job(
                    "regenerate_scene",
                    {"scene_index": scene_index, "instruction": instruction.strip() or "Improve this scene while preserving the story and character continuity."},
                    project["id"],
                )
                self._json(202, {"job_id": job_id})
                return
            self._error(404, "Not found.")
        except ValueError as exc:
            self._error(400, str(exc))
        except (StudioError, sqlite3.Error) as exc:
            LOGGER.exception("Studio API request failed.")
            self._error(500, str(exc))

    def do_PATCH(self) -> None:
        if not self._authorized():
            return
        segments = [unquote(part) for part in urlsplit(self.path).path.strip("/").split("/")]
        try:
            payload = _read_json_body(self)
            if len(segments) != 4 or segments[:2] != ["api", "projects"]:
                self._error(404, "Not found.")
                return
            project_id = segments[2]
            action = segments[3]
            project = get_project(project_id)
            if not project:
                self._error(404, "Project not found.")
                return
            if action == "save":
                updated = _save_edited_script(project_id, payload)
                self._json(200, updated)
                return
            if action == "approve":
                if not project["script"]["scenes"]:
                    raise ValueError("Generate a script before approving it.")
                with _connect() as connection:
                    connection.execute(
                        "UPDATE projects SET status='approved', updated_at=? WHERE id=?",
                        (_utc_now(), project_id),
                    )
                self._json(200, get_project(project_id))
                return
            self._error(404, "Not found.")
        except ValueError as exc:
            self._error(400, str(exc))
        except (StudioError, sqlite3.Error) as exc:
            LOGGER.exception("Studio API update failed.")
            self._error(500, str(exc))


def serve(host: str = "127.0.0.1", port: int = 8766, open_browser: bool = True) -> None:
    if host not in {"127.0.0.1", "localhost"}:
        raise ValueError("The Studio must bind to localhost only.")
    initialize_db()
    server = LocalStudioServer((host, port), RequestHandler)
    server.app_token = secrets.token_urlsafe(32)
    address = f"http://127.0.0.1:{server.server_port}/"
    LOGGER.info("AI Video Creation Studio is running at %s", address)
    if open_browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        LOGGER.info("Stopping the AI Video Creation Studio.")
    finally:
        server.server_close()
        EXECUTOR.shutdown(wait=False, cancel_futures=True)
        RENDER_EXECUTOR.shutdown(wait=False, cancel_futures=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local AI Video Creation Studio.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        raise ValueError("Port must be between 1024 and 65535.")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    serve(args.host, args.port, open_browser=not args.no_browser)


if __name__ == "__main__":
    main()
