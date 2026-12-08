from __future__ import annotations

import math
import re
from typing import Any

FPS_DEFAULT = 30
EDITING_STYLES = {"cinematic_documentary", "dynamic_social", "clean_explainer", "cinematic_story"}
SHOT_TYPES = {"wide", "medium", "close_up", "insert"}
CAMERA_MOTIONS = {"static", "slow_push_in", "push_in", "pull_out", "pan_left", "pan_right", "tracking"}
TRANSITIONS = {"cut", "fade", "whip"}

_ACTION = re.compile(r"\b(run|rush|race|chase|jump|fight|escape|crash|fall|attack|explode)\b", re.I)
_REVEAL = re.compile(r"\b(reveal|secret|surprise|unexpected|mystery|discover|shock|suddenly|twist)\b", re.I)
_EMOTION = re.compile(r"\b(sad|lonely|fear|afraid|hope|kind|help|loss|remember|heart|emotional|worried|tear)\b", re.I)
_HUMOR = re.compile(r"\b(funny|joke|laugh|comedy|embarrass|silly|ridiculous|punchline|prank)\b", re.I)
_DETAIL = re.compile(r"\b(phone|screen|server|water|bottle|note|letter|key|button|hand|money|food|object|document|detail|close[- ]?up)\b", re.I)
_WIDE = re.compile(r"\b(city|village|landscape|building|data center|datacenter|factory|forest|mountain|crowd|stadium|panorama|establishing)\b", re.I)


def _scene_text(scene: dict[str, Any]) -> str:
    values = [
        scene.get("title", ""),
        scene.get("description", ""),
        scene.get("location", ""),
        scene.get("action", ""),
        scene.get("visual_instructions", ""),
        scene.get("music_cue", ""),
        " ".join(str(item) for item in scene.get("sound_effects", []) if isinstance(item, str)),
        " ".join(
            f"{line.get('emotion', '')} {line.get('text', '')}"
            for line in scene.get("dialogue", [])
            if isinstance(line, dict)
        ),
    ]
    return " ".join(value for value in values if isinstance(value, str))


def _emotion(scene: dict[str, Any], source: str) -> str:
    explicit_tone = scene.get("emotional_tone", "neutral")
    tone_map = {
        "comedic": "comedic",
        "action": "action",
        "suspense": "suspense",
        "emotional": "emotional",
        "informative": "informative",
        "curious": "suspense",
        "excited": "action",
        "serious": "informative",
    }
    if explicit_tone in tone_map:
        return tone_map[explicit_tone]
    intent_map = {
        "hook": "suspense",
        "explanation": "informative",
        "action": "action",
        "reveal": "suspense",
        "emotional": "emotional",
        "comedy": "comedic",
        "ending": "emotional",
    }
    explicit_intent = scene.get("editing_intent", "neutral")
    if explicit_intent in intent_map:
        return intent_map[explicit_intent]
    emotions = " ".join(
        str(line.get("emotion", "")).lower()
        for line in scene.get("dialogue", [])
        if isinstance(line, dict)
    )
    combined = f"{source} {emotions}"
    if _HUMOR.search(combined):
        return "comedic"
    if _ACTION.search(combined):
        return "action"
    if _REVEAL.search(combined):
        return "suspense"
    if _EMOTION.search(combined):
        return "emotional"
    if re.search(r"\b(explain|means|because|therefore|process|how|what is|data|fact|report)\b", combined, re.I):
        return "informative"
    return "neutral"


def _shot_type(scene: dict[str, Any], source: str, emotion: str) -> str:
    preferred = scene.get("shot_preference", "auto")
    if preferred in {"wide", "medium", "close_up", "insert"}:
        return preferred
    camera = str(scene.get("camera", "")).lower()
    if _DETAIL.search(source) or re.search(r"\b(insert|detail|macro)\b", camera):
        return "insert"
    if _WIDE.search(source) or re.search(r"\b(wide|establishing|long shot)\b", camera):
        return "wide"
    if emotion in {"emotional", "suspense", "comedic"}:
        return "close_up"
    if len(scene.get("characters", [])) > 1:
        return "medium"
    return "medium"


def _camera_motion(
    emotion: str,
    source: str,
    style: str,
    index: int,
    shot: str,
    preferred: str = "auto",
) -> tuple[str, float]:
    preferred_zoom = {
        "static": 1.0,
        "slow_push_in": 1.1,
        "push_in": 1.15,
        "pull_out": 1.08,
        "pan_left": 1.04,
        "pan_right": 1.04,
        "tracking": 1.1,
    }
    if preferred in preferred_zoom:
        return preferred, preferred_zoom[preferred]
    if style == "cinematic_documentary" and emotion == "informative":
        return "static", 1.0
    if style == "clean_explainer":
        return ("pan_left", 1.04) if shot == "wide" else ("static", 1.0)
    if style == "dynamic_social":
        if emotion == "action":
            return "tracking", 1.13
        if emotion in {"comedic", "suspense"}:
            return "push_in", 1.17
        return ("pan_right", 1.08) if shot == "wide" else ("slow_push_in", 1.08)
    if style == "cinematic_story":
        if emotion == "action":
            return "tracking", 1.12
        if emotion == "comedic":
            return "push_in", 1.16
        if emotion in {"emotional", "suspense"}:
            return "slow_push_in", 1.12
        return "pull_out", 1.05 if index == 0 else 1.03
    if emotion == "action":
        return "tracking", 1.1
    if emotion == "comedic":
        return "push_in", 1.14
    if emotion == "suspense":
        return "slow_push_in", 1.13
    if emotion == "emotional":
        return "slow_push_in", 1.1
    if shot == "wide":
        return ("pan_right", 1.05) if index % 2 else ("pan_left", 1.05)
    return "static", 1.0


def _transition(emotion: str, index: int, style: str, preferred: str = "auto") -> str:
    if preferred in {"cut", "fade", "whip"}:
        return preferred
    if index == 0:
        return "fade"
    if emotion == "action" and style in {"dynamic_social", "cinematic_story"}:
        return "whip"
    if emotion == "emotional":
        return "fade"
    return "cut"


def build_editing_plan(
    scenes: list[dict[str, Any]],
    fps: int = FPS_DEFAULT,
    style: str = "cinematic_documentary",
    reference_profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create explainable, content-aware shot and camera decisions for every scene.

    The planner uses scene semantics, dialogue emotion, actions and visual direction.
    It deliberately avoids selecting effects from a random pool.
    """
    if not isinstance(scenes, list) or not scenes:
        raise ValueError("An editing plan requires at least one screenplay scene.")
    if isinstance(fps, bool) or not isinstance(fps, int) or not 1 <= fps <= 120:
        raise ValueError("Editing plan FPS must be an integer between 1 and 120.")
    if style not in EDITING_STYLES:
        raise ValueError("Choose a supported editing style.")

    cursor = 0
    planned = []
    total_scene_seconds = sum(
        max(0.0, float(scene.get("duration_seconds", 0) or 0))
        for scene in scenes if isinstance(scene, dict)
    )
    profile = reference_profile if isinstance(reference_profile, dict) else {}
    raw_reference_shots = profile.get("shot_observations", [])
    reference_shots = sorted(
        [
            item for item in raw_reference_shots
            if isinstance(item, dict)
            and isinstance(item.get("timestamp_seconds"), (int, float))
            and not isinstance(item.get("timestamp_seconds"), bool)
            and math.isfinite(item["timestamp_seconds"])
        ],
        key=lambda item: float(item["timestamp_seconds"]),
    ) if isinstance(raw_reference_shots, list) else []
    try:
        reference_duration = float(profile.get("reference_duration_seconds") or 0)
    except (TypeError, ValueError):
        reference_duration = 0.0
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            raise ValueError(f"Scene {index + 1} is invalid.")
        try:
            duration = float(scene.get("duration_seconds", 0))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Scene {index + 1} has an invalid duration.") from exc
        if duration <= 0:
            raise ValueError(f"Scene {index + 1} needs a positive duration.")
        duration_frames = max(1, math.ceil(duration * fps))
        source = _scene_text(scene)
        emotion = _emotion(scene, source)
        shot_preference = scene.get("shot_preference", "auto")
        camera_preference = scene.get("camera_preference", "auto")
        transition_preference = scene.get("transition_preference", "auto")
        shot = _shot_type(scene, source, emotion)
        motion, zoom = _camera_motion(
            emotion, source, style, index, shot, camera_preference
        )
        transition = _transition(emotion, index, style, transition_preference)

        # Reference style is a bounded influence, never an unconditional effect script.
        shot_bias = profile.get("shot_bias")
        camera_bias = profile.get("camera_bias")
        transition_bias = profile.get("transition_bias")
        if shot_preference == "auto":
            if shot == "medium" and shot_bias == "wide" and _WIDE.search(source):
                shot = "wide"
            elif shot == "medium" and shot_bias == "close_up" and emotion in {"comedic", "emotional", "suspense"}:
                shot = "close_up"
        if camera_preference == "auto" and emotion not in {"action", "comedic"}:
            if camera_bias == "static" and emotion in {"informative", "neutral"}:
                motion, zoom = "static", 1.0
            elif camera_bias == "slow_push" and emotion in {"informative", "emotional", "neutral"}:
                motion, zoom = "slow_push_in", min(1.12, max(1.05, zoom))
            elif camera_bias == "dynamic" and emotion in {"emotional", "suspense"}:
                motion, zoom = "push_in", min(1.18, max(1.08, zoom))
            if profile.get("effect_density") == "low" and emotion == "neutral":
                motion, zoom = "static", 1.0
            elif profile.get("effect_density") == "high" and emotion in {"emotional", "suspense"}:
                motion, zoom = "push_in", min(1.16, max(1.08, zoom))
        if transition_preference == "auto" and index > 0 and emotion != "action":
            if transition_bias == "cut":
                transition = "cut"
            elif transition_bias == "fade":
                transition = "fade"
            elif transition_bias == "mixed":
                if profile.get("pacing") == "fast":
                    transition = "cut"
                elif profile.get("pacing") == "slow":
                    transition = "fade"
        reference_observation = None
        if reference_shots and total_scene_seconds > 0:
            scene_midpoint_seconds = cursor / fps + duration / 2
            progress = min(1.0, max(0.0, scene_midpoint_seconds / total_scene_seconds))
            reference_target = (
                progress * reference_duration
                if reference_duration > 0
                else progress * max(float(reference_shots[-1]["timestamp_seconds"]), 0.01)
            )
            reference_observation = min(
                reference_shots,
                key=lambda item: abs(float(item["timestamp_seconds"]) - reference_target),
            )
            if shot_preference == "auto" and reference_observation.get("shot_size") in SHOT_TYPES:
                shot = reference_observation["shot_size"]
            if camera_preference == "auto":
                motion_value = reference_observation.get("camera_movement")
                if motion_value == "handheld":
                    motion_value = "tracking"
                if motion_value in CAMERA_MOTIONS:
                    motion = motion_value
                    zoom = {
                        "static": 1.0,
                        "slow_push_in": 1.08,
                        "push_in": 1.12,
                        "pull_out": 1.06,
                        "pan_left": 1.04,
                        "pan_right": 1.04,
                        "tracking": 1.1,
                    }[motion]
        focus = "object" if shot == "insert" else "environment" if shot == "wide" else "character"
        rationale = {
            "comedic": "Use a reaction-focused close shot to land the comic beat.",
            "action": "Track the stated physical action instead of adding unrelated motion.",
            "suspense": "Build anticipation with a controlled push-in on the reveal.",
            "emotional": "Hold attention on the character's expression with a gentle push-in.",
            "informative": "Keep framing stable so the explanation remains easy to follow.",
            "neutral": "Use restrained framing that keeps the scene and dialogue clear.",
        }[emotion]
        if style == "cinematic_documentary" and emotion == "informative":
            rationale = "Use stable documentary framing so facts and visual evidence remain clear."
        if reference_observation and (
            reference_observation.get("shot_size") in SHOT_TYPES
            or reference_observation.get("camera_movement") in CAMERA_MOTIONS
            or reference_observation.get("camera_movement") == "handheld"
        ):
            rationale += (
                f" Reference shot at {float(reference_observation['timestamp_seconds']):.1f}s "
                "also informed the automatic framing choice."
            )
        planned.append({
            "scene_id": str(scene.get("id") or f"scene_{index + 1}"),
            "scene_index": index,
            "start_frame": cursor,
            "duration_frames": duration_frames,
            "end_frame": cursor + duration_frames,
            "shot_type": shot,
            "camera_motion": motion,
            "zoom": round(min(1.25, max(1.0, zoom)), 2),
            "focus": focus,
            "emotion": emotion,
            "transition_in": transition,
            "transition_frames": 8 if transition == "fade" else 5 if transition == "whip" else 0,
            "rationale": rationale,
        })
        cursor += duration_frames

    return {
        "version": 1,
        "fps": fps,
        "style": style,
        "total_frames": cursor,
        "total_duration_seconds": round(cursor / fps, 3),
        "scenes": planned,
    }


def validate_editing_plan(plan: object, scene_count: int, fps: int = FPS_DEFAULT) -> dict[str, Any]:
    if not isinstance(plan, dict) or plan.get("version") != 1:
        raise ValueError("Editing plan version is not supported.")
    if plan.get("fps") != fps:
        raise ValueError("Editing plan frame rate does not match the renderer.")
    scenes = plan.get("scenes")
    if not isinstance(scenes, list) or len(scenes) != scene_count:
        raise ValueError("Editing plan must contain one entry for every scene.")
    cursor = 0
    clean = []
    for index, item in enumerate(scenes):
        if not isinstance(item, dict):
            raise ValueError(f"Editing plan scene {index + 1} is invalid.")
        if item.get("scene_index") != index:
            raise ValueError("Editing plan scene order is invalid.")
        duration = item.get("duration_frames")
        if isinstance(duration, bool) or not isinstance(duration, int) or duration < 1:
            raise ValueError(f"Editing plan scene {index + 1} has an invalid frame duration.")
        if item.get("start_frame") != cursor or item.get("end_frame") != cursor + duration:
            raise ValueError("Editing plan contains a gap or overlap in its frame timeline.")
        if item.get("shot_type") not in SHOT_TYPES:
            raise ValueError(f"Editing plan scene {index + 1} has an unsupported shot type.")
        if item.get("camera_motion") not in CAMERA_MOTIONS:
            raise ValueError(f"Editing plan scene {index + 1} has unsupported camera motion.")
        if item.get("transition_in") not in TRANSITIONS:
            raise ValueError(f"Editing plan scene {index + 1} has an unsupported transition.")
        zoom = item.get("zoom")
        if isinstance(zoom, bool) or not isinstance(zoom, (int, float)) or not 1 <= zoom <= 1.25:
            raise ValueError(f"Editing plan scene {index + 1} has an invalid zoom.")
        clean.append(dict(item))
        cursor += duration
    if plan.get("total_frames") != cursor:
        raise ValueError("Editing plan total frame count is inconsistent.")
    return {
        "version": 1,
        "fps": fps,
        "style": plan.get("style") if plan.get("style") in EDITING_STYLES else "cinematic_documentary",
        "total_frames": cursor,
        "total_duration_seconds": round(cursor / fps, 3),
        "scenes": clean,
    }
