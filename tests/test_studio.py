import base64
import io
import tempfile
import unittest
import json
import os
import struct
import wave
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

import studio


def generation_payload():
    return {
        "input_mode": "topic",
        "source_text": "A shy inventor helps a small town through an unexpected blackout.",
        "language_code": "en",
        "language_name": "",
        "category": "storytelling",
        "duration_seconds": 60,
        "animation_style": "stick_figure",
        "tone": "warm and funny",
        "audience": "general audience",
    }


def wav_bytes(duration_seconds):
    sample_rate = 8000
    frame_count = int(sample_rate * duration_seconds)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio_file:
        audio_file.setnchannels(1)
        audio_file.setsampwidth(2)
        audio_file.setframerate(sample_rate)
        audio_file.writeframes(b"\0\0" * frame_count)
    return buffer.getvalue()


def valid_script(language_code="en", scene_count=1):
    return {
        "title": "The Lantern Maker",
        "language_code": language_code,
        "estimated_duration_seconds": 15 * scene_count,
        "scenes": [
            {
                "id": f"scene_{index}",
                "title": f"The lights go out {index}",
                "description": "A sudden blackout leaves the neighborhood in darkness.",
                "location": "Town square",
                "characters": ["Mira"],
                "action": "Mira searches for a way to help.",
                "dialogue": [
                    {"speaker": "Mira", "text": "I have an idea.", "emotion": "hopeful"}
                ],
                "visual_instructions": "Show Mira lighting a handmade lantern.",
                "camera": "Slow push-in.",
                "sound_effects": ["Power click"],
                "music_cue": "Soft hopeful strings",
                "duration_seconds": 12,
            }
            for index in range(1, scene_count + 1)
        ],
    }



def minimal_glb(external_image_uri=None):
    document = {
        "asset": {"version": "2.0", "generator": "Studio test fixture"},
        "buffers": [{"byteLength": 36}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 36}],
        "accessors": [{
            "bufferView": 0,
            "componentType": 5126,
            "count": 3,
            "type": "VEC3",
            "min": [-1, -1, -1],
            "max": [1, 1, 1],
        }],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "nodes": [{"mesh": 0}],
        "scenes": [{"nodes": [0]}],
        "scene": 0,
    }
    if external_image_uri:
        document["images"] = [{"uri": external_image_uri}]
    json_chunk = json.dumps(document, separators=(",", ":")).encode("utf-8")
    json_chunk += b" " * ((4 - len(json_chunk) % 4) % 4)
    binary_chunk = b"\\x00" * 36
    total_length = 12 + 8 + len(json_chunk) + 8 + len(binary_chunk)
    return (
        struct.pack("<4sII", b"glTF", 2, total_length)
        + struct.pack("<II", len(json_chunk), 0x4E4F534A)
        + json_chunk
        + struct.pack("<II", len(binary_chunk), 0x004E4942)
        + binary_chunk
    )


def valid_generation_result():
    score = {key: 8 for key in studio.SCORE_KEYS}
    concepts = []
    for index in range(1, 4):
        concepts.append(
            {
                "id": f"concept_{index}",
                "title": f"Concept {index}",
                "hook": "A surprising beginning.",
                "summary": "A compact story about helping a community.",
                "characters": ["Mira"],
                "conflict": "The town loses power.",
                "twist": "The blackout reveals a hidden community project.",
                "ending": "The neighbors solve the problem together.",
                "estimated_duration_seconds": 60,
                "scores": score,
                "score_reason": "Clear stakes and strong animation potential.",
            }
        )
    return {
        "concepts": concepts,
        "selected_concept_id": "concept_2",
        "selection_reason": "Concept two has the clearest emotional payoff.",
        "script": valid_script(),
    }


def valid_concepts_result():
    result = valid_generation_result()
    return {
        "concepts": result["concepts"],
        "selected_concept_id": result["selected_concept_id"],
        "selection_reason": result["selection_reason"],
    }


class GenerationValidationTests(unittest.TestCase):
    def test_normalizes_language_and_accepts_custom_duration(self):
        normalized = studio.normalize_generation_payload(
            {**generation_payload(), "duration_seconds": 600}
        )
        self.assertEqual(normalized["language_name"], "English")
        self.assertEqual(normalized["duration_seconds"], 600)

    def test_accepts_custom_language_name(self):
        normalized = studio.normalize_generation_payload(
            {
                **generation_payload(),
                "language_code": "custom",
                "language_name": "Swahili",
            }
        )
        self.assertEqual(normalized["language_name"], "Swahili")

    def test_rejects_malformed_types_and_unsupported_options(self):
        for update in (
            {"input_mode": []},
            {"language_code": []},
            {"category": []},
            {"category": "unknown"},
            {"duration_seconds": True},
            {"duration_seconds": 601},
            {"animation_style": "random"},
            {"source_text": ""},
        ):
            with self.subTest(update=update):
                with self.assertRaises(ValueError):
                    studio.normalize_generation_payload(
                        {**generation_payload(), **update}
                    )

    def test_validates_three_scores_and_selected_concept(self):
        result = studio._validate_generation_result(valid_generation_result(), "en")
        self.assertEqual(len(result["concepts"]), 3)
        self.assertEqual(result["selected_concept_id"], "concept_2")
        self.assertEqual(result["concepts"][1]["overall_score"], 8)

    def test_accepts_explicit_motion_keyframe_timing_and_easing(self):
        script = valid_script()
        script["scenes"][0]["motion_cues"] = [{
            "character": "Mira",
            "action": "wave",
            "dialogue_index": None,
            "phase": "during",
            "start_seconds": 1.5,
            "duration_seconds": 2.5,
            "easing": "ease_out",
            "intensity": 1.4,
        }]
        clean = studio.validate_script(script, "en")
        cue = clean["scenes"][0]["motion_cues"][0]
        self.assertEqual(cue["start_seconds"], 1.5)
        self.assertEqual(cue["duration_seconds"], 2.5)
        self.assertEqual(cue["easing"], "ease_out")
        self.assertEqual(cue["intensity"], 1.4)

    def test_rejects_motion_keyframe_outside_scene_duration(self):
        script = valid_script()
        script["scenes"][0]["motion_cues"] = [{
            "character": "Mira",
            "action": "wave",
            "dialogue_index": None,
            "phase": "during",
            "start_seconds": 10,
            "duration_seconds": 3,
        }]
        with self.assertRaisesRegex(studio.StudioError, "fit inside"):
            studio.validate_script(script, "en")

    def test_rejects_invalid_motion_easing_and_intensity(self):
        for key, value in (("easing", "bounce"), ("intensity", 2.5)):
            with self.subTest(key=key):
                script = valid_script()
                script["scenes"][0]["motion_cues"] = [{
                    "character": "Mira",
                    "action": "wave",
                    "dialogue_index": None,
                    "phase": "during",
                    key: value,
                }]
                with self.assertRaises(studio.StudioError):
                    studio.validate_script(script, "en")

    def test_validates_structured_scene_editing_directives(self):
        script = valid_script()
        script["scenes"][0].update({
            "editing_intent": "reveal",
            "emotional_tone": "suspense",
            "shot_preference": "close_up",
            "camera_preference": "slow_push_in",
            "transition_preference": "fade",
        })
        clean = studio.validate_script(script, "en")
        self.assertEqual(clean["scenes"][0]["editing_intent"], "reveal")
        self.assertEqual(clean["scenes"][0]["camera_preference"], "slow_push_in")

    def test_rejects_unknown_structured_scene_editing_directive(self):
        script = valid_script()
        script["scenes"][0]["camera_preference"] = "random_zoom"
        with self.assertRaisesRegex(studio.StudioError, "camera preference"):
            studio.validate_script(script, "en")

    def test_accepts_valid_character_model_assignment(self):
        script = valid_script()
        model_path = "studio-character-models/" + "a" * 32 + "/" + "b" * 32 + ".glb"
        script["character_models"] = {"Mira": model_path}
        clean = studio.validate_script(script, "en")
        self.assertEqual(clean["character_models"]["Mira"], model_path)

    def test_rejects_invalid_or_unknown_character_model_assignment(self):
        for assignment in (
            {"Mira": "../../outside.glb"},
            {"Unknown": "studio-character-models/" + "a" * 32 + "/" + "b" * 32 + ".glb"},
        ):
            with self.subTest(assignment=assignment):
                script = valid_script()
                script["character_models"] = assignment
                with self.assertRaises(studio.StudioError):
                    studio.validate_script(script, "en")

    def test_rejects_script_in_wrong_language(self):
        with self.assertRaisesRegex(studio.StudioError, "language"):
            studio.validate_script(valid_script("te"), "en")

    def test_validates_per_character_sarvam_voice_settings(self):
        script = valid_script()
        script["voice_settings"] = {
            "Mira": {"pace": 1.15, "pitch": -0.1, "loudness": 1.1, "temperature": 0.7}
        }
        clean = studio.validate_script(script, "en")
        self.assertEqual(clean["voice_settings"]["Mira"]["pace"], 1.15)
        self.assertEqual(clean["voice_settings"]["Mira"]["pitch"], -0.1)

    def test_rejects_out_of_range_voice_settings(self):
        for key, value in (
            ("pace", 2.1),
            ("pitch", -0.6),
            ("loudness", 0.05),
            ("temperature", 1.1),
        ):
            with self.subTest(key=key):
                script = valid_script()
                script["voice_settings"] = {"Mira": {key: value}}
                with self.assertRaisesRegex(studio.StudioError, "Voice setting"):
                    studio.validate_script(script, "en")

    def test_derives_missing_or_overlong_visual_instructions_from_scene(self):
        for value in (None, "", "too long " * 300):
            script = valid_script()
            if value is None:
                script["scenes"][0].pop("visual_instructions")
            else:
                script["scenes"][0]["visual_instructions"] = value
            with self.subTest(value="missing" if value is None else len(value)):
                with self.assertLogs(studio.LOGGER, level="WARNING") as logs:
                    clean = studio.validate_script(script, "en")
                visual_instructions = clean["scenes"][0]["visual_instructions"]
                self.assertIn("blackout", visual_instructions)
                self.assertIn("searches for a way to help", visual_instructions)
                self.assertLessEqual(len(visual_instructions), 2000)
                self.assertIn("derived them from its description and action", logs.output[0])

    def test_derives_missing_or_overlong_camera_direction_from_visual_instructions(self):
        for value in (None, "", "too long " * 100):
            script = valid_script()
            if value is None:
                script["scenes"][0].pop("camera")
            else:
                script["scenes"][0]["camera"] = value
            with self.subTest(value="missing" if value is None else len(value)):
                with self.assertLogs(studio.LOGGER, level="WARNING") as logs:
                    clean = studio.validate_script(script, "en")
                self.assertEqual(
                    clean["scenes"][0]["camera"],
                    "Show Mira lighting a handmade lantern.",
                )
                self.assertIn(
                    "derived it from its visual instructions",
                    logs.output[0],
                )

    def test_normalizes_structured_sound_cues(self):
        script = valid_script()
        script["scenes"][0]["sound_effects"] = [
            {"description": "A lantern clicks on."},
            {"cue": "Gentle chime"},
        ]
        clean = studio.validate_script(script, "en")
        self.assertEqual(
            clean["scenes"][0]["sound_effects"],
            ["A lantern clicks on.", "Gentle chime"],
        )

    def test_normalizes_scene_environment_elements_and_rejects_unknown_kinds(self):
        script = valid_script()
        script["scenes"][0]["environment_elements"] = [
            {"kind": "tree", "label": "Oak tree", "action": "sway", "position": "left"},
            {"kind": "animal", "label": "Owl", "action": "fly", "position": "background"},
        ]
        clean = studio.validate_script(script, "en")
        self.assertEqual(
            clean["scenes"][0]["environment_elements"],
            script["scenes"][0]["environment_elements"],
        )

        script["scenes"][0]["environment_elements"][0]["kind"] = "spaceship"
        with self.assertRaisesRegex(studio.StudioError, "environment element kind"):
            studio.validate_script(script, "en")

    def test_rejects_invalid_concept_scores(self):
        result = valid_generation_result()
        result["concepts"][0]["scores"]["hook_strength"] = 11
        with self.assertRaisesRegex(studio.StudioError, "score"):
            studio._validate_generation_result(result, "en")

    def test_generation_prompt_declares_each_score_field(self):
        progress = []
        with patch.object(
            studio,
            "_post_groq",
            side_effect=[
                valid_concepts_result(),
                valid_script(scene_count=3),
                valid_script(scene_count=1),
            ],
        ) as post:
            result = studio._generate_concepts_and_script(
                studio.normalize_generation_payload(generation_payload()),
                on_progress=progress.append,
            )

        concept_request = json.loads(post.call_args_list[0].args[0][1]["content"])
        script_request = json.loads(post.call_args_list[1].args[0][1]["content"])
        shape = concept_request["requirements"]["output_shape"]
        score_schema = shape["concepts"][0]["scores"]
        self.assertEqual(set(score_schema), set(studio.SCORE_KEYS))
        self.assertEqual(
            script_request["scene_schema"]["sound_effects"],
            ["sound cue string; use [] if none"],
        )
        self.assertIn("environment_elements", script_request["scene_schema"])
        self.assertIn("forests should include", script_request["scene_timing_guidance"])
        self.assertIn("animals mentioned in the scene", script_request["scene_timing_guidance"])
        self.assertIn(
            "visual_instructions to one concise sentence",
            script_request["scene_timing_guidance"],
        )
        self.assertIn(
            "camera to one short framing or movement direction",
            script_request["scene_timing_guidance"],
        )
        self.assertEqual(result["selected_concept_id"], "concept_2")
        self.assertEqual(len(result["script"]["scenes"]), 4)
        self.assertEqual(progress, [
            "Concepts scored; writing the selected screenplay",
            "Writing screenplay part 1 of 2",
            "Writing screenplay part 2 of 2",
        ])
        self.assertEqual(post.call_args_list[0].kwargs["max_tokens"], 900)
        self.assertEqual(post.call_args_list[1].kwargs["max_tokens"], 900)
        self.assertEqual(post.call_args_list[2].kwargs["max_tokens"], 900)

    def test_long_screenplay_is_batched_and_scene_ids_remain_unique(self):
        project = studio.normalize_generation_payload(
            {**generation_payload(), "duration_seconds": 75}
        )
        concept = valid_concepts_result()["concepts"][0]
        with patch.object(
            studio,
            "_post_groq",
            side_effect=[valid_script(scene_count=3), valid_script(scene_count=2)],
        ) as post:
            script = studio._generate_selected_script(project, concept)

        self.assertEqual(post.call_count, 2)
        self.assertEqual(len(script["scenes"]), 5)
        self.assertEqual(
            [scene["id"] for scene in script["scenes"]],
            [f"scene_{index}" for index in range(1, 6)],
        )

    def test_short_screenplay_part_requests_only_its_missing_scenes_once(self):
        project = studio.normalize_generation_payload(generation_payload())
        concept = valid_concepts_result()["concepts"][0]
        with patch.object(
            studio,
            "_post_groq",
            side_effect=[
                valid_script(scene_count=2),
                valid_script(scene_count=1),
                valid_script(scene_count=1),
            ],
        ) as post:
            script = studio._generate_selected_script(project, concept)

        self.assertEqual(post.call_count, 3)
        self.assertEqual(len(script["scenes"]), 4)
        self.assertEqual(
            [scene["id"] for scene in script["scenes"]],
            ["scene_1", "scene_2", "scene_3", "scene_4"],
        )
        follow_up = json.loads(post.call_args_list[1].args[0][1]["content"])
        self.assertEqual(follow_up["part"]["scene_numbers"], [3])
        self.assertEqual(follow_up["part"]["scene_count"], 1)
        self.assertIsNone(follow_up["user_source"])
        self.assertEqual(len(follow_up["previous_scenes"]), 2)
        self.assertIn(
            "Do not repeat or rewrite any previous scene.",
            follow_up["scene_timing_guidance"],
        )
        self.assertEqual(post.call_args_list[1].kwargs["max_tokens"], 600)

    def test_local_env_overrides_shared_env_and_environment_has_highest_priority(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            shared = root / "Youtube_Automation"
            local = root / "AI_Video_Creation_Studio_Agent"
            shared.mkdir()
            local.mkdir()
            (shared / ".env").write_text("GROQ_API_KEY=shared-key\n", encoding="utf-8")
            (local / ".env").write_text("GROQ_API_KEY=local-key\n", encoding="utf-8")
            with (
                patch.object(studio, "APP_DIR", local),
                patch.dict(os.environ, {}, clear=True),
            ):
                self.assertEqual(studio._configuration()["GROQ_API_KEY"], "local-key")
            with (
                patch.object(studio, "APP_DIR", local),
                patch.dict(os.environ, {"GROQ_API_KEY": "environment-key"}, clear=True),
            ):
                self.assertEqual(
                    studio._configuration()["GROQ_API_KEY"],
                    "environment-key",
                )


class SpeechAudioTests(unittest.TestCase):
    def test_sarvam_wav_response_is_cached_and_duration_is_measured(self):
        audio_data = wav_bytes(0.75)
        response_body = json.dumps(
            {"audios": [base64.b64encode(audio_data).decode("ascii")]}
        ).encode("utf-8")

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return response_body

        with tempfile.TemporaryDirectory() as temporary:
            with (
                patch.object(studio, "TTS_CACHE_DIR", Path(temporary)),
                patch.object(
                    studio,
                    "_configuration",
                    return_value={"SARVAM_API_KEY": "test-key"},
                ),
                patch.object(studio, "urlopen", return_value=FakeResponse()) as request,
            ):
                voice_settings = {"pace": 1.2, "pitch": -0.1, "loudness": 1.1, "temperature": 0.7}
                first_audio, duration = studio._sarvam_dialogue_audio(
                    "Hello there.", "en", voice_settings=voice_settings
                )
                second_audio, cached_duration = studio._sarvam_dialogue_audio(
                    "Hello there.", "en", voice_settings=voice_settings
                )

        self.assertEqual(first_audio, audio_data)
        self.assertEqual(second_audio, audio_data)
        self.assertAlmostEqual(duration, 0.75, places=2)
        self.assertAlmostEqual(cached_duration, 0.75, places=2)
        request.assert_called_once()
        self.assertEqual(request.call_args.args[0].get_header("Api-subscription-key"), "test-key")
        sent_payload = json.loads(request.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(sent_payload["pace"], 1.2)
        self.assertEqual(sent_payload["pitch"], -0.1)
        self.assertEqual(sent_payload["loudness"], 1.1)
        self.assertEqual(sent_payload["temperature"], 0.7)

    def test_wav_mouth_envelope_measures_speech_energy(self):
        buffer = io.BytesIO()
        sample_rate = 8000
        with wave.open(buffer, "wb") as audio_file:
            audio_file.setnchannels(1)
            audio_file.setsampwidth(2)
            audio_file.setframerate(sample_rate)
            audio_file.writeframes(b"\x00\x00" * 480)
            audio_file.writeframes(b"\xff\x7f" * 480)
            audio_file.writeframes(b"\x00\x00" * 480)
        envelope = studio._wav_mouth_envelope(buffer.getvalue(), window_seconds=0.06)
        self.assertGreaterEqual(len(envelope), 3)
        self.assertEqual(envelope[0], 0.0)
        self.assertGreater(envelope[1], 0.9)
        self.assertEqual(envelope[2], 0.0)

    def test_sarvam_voice_settings_are_range_checked(self):
        defaults = studio._normalize_sarvam_voice_settings()
        self.assertEqual(defaults, {
            "pace": 1.0,
            "pitch": 0.0,
            "loudness": 1.0,
            "temperature": 0.6,
        })
        with self.assertRaisesRegex(studio.StudioError, "pace"):
            studio._normalize_sarvam_voice_settings({"pace": 2.1})

    def test_sarvam_current_language_and_default_speaker_mappings(self):
        expected = {
            "gu": ("gu-IN", "pooja_gu_conversational"),
            "ml": ("ml-IN", "shubh_enhi_ads"),
            "od": ("od-IN", "shubh_enhi_ads"),
            "pa": ("pa-IN", "harpreet_pa_narration"),
        }
        with patch.object(
            studio,
            "_configuration",
            return_value={
                "SARVAM_API_KEY": "test-key",
                "SARVAM_TTS_MODEL": "bulbul:v4-flash",
            },
        ):
            for language_code, (language_name, speaker_name) in expected.items():
                with self.subTest(language=language_code):
                    _api_key, model, mapped_language, speaker = studio._sarvam_settings(language_code)
                    self.assertEqual(model, "bulbul:v4-flash")
                    self.assertEqual(mapped_language, language_name)
                    self.assertEqual(speaker, speaker_name)

    def test_sarvam_rejects_model_mismatched_or_mixed_case_speaker_ids(self):
        with patch.object(
            studio,
            "_configuration",
            return_value={
                "SARVAM_API_KEY": "test-key",
                "SARVAM_TTS_MODEL": "bulbul:v4-flash",
            },
        ):
            with self.assertRaisesRegex(studio.StudioError, "lowercase"):
                studio._sarvam_settings("gu", "Pooja_GU_Conversational")
            with self.assertRaisesRegex(studio.StudioError, "requires a persona"):
                studio._sarvam_settings("gu", "pooja")
        with patch.object(
            studio,
            "_configuration",
            return_value={
                "SARVAM_API_KEY": "test-key",
                "SARVAM_TTS_MODEL": "bulbul:v3",
            },
        ):
            with self.assertRaisesRegex(studio.StudioError, "uses short speaker IDs"):
                studio._sarvam_settings("gu", "pooja_gu_conversational")
            api_key, model, language_code, speaker = studio._sarvam_settings("gu", "pooja")
            self.assertEqual(model, "bulbul:v3")
            self.assertEqual(language_code, "gu-IN")
            self.assertEqual(speaker, "pooja")

    def test_script_voice_profiles_reject_mixed_case_speaker_ids(self):
        script = valid_script()
        script["voice_profiles"] = {"Mira": "Pooja_GU_Conversational"}
        with self.assertRaisesRegex(studio.StudioError, "lowercase"):
            studio.validate_script(script, "en")

    def test_sarvam_configuration_errors_are_explicit(self):
        with patch.object(studio, "_configuration", return_value={}):
            with self.assertRaisesRegex(studio.StudioError, "SARVAM_API_KEY"):
                studio._sarvam_settings("en")

    def test_speech_audio_cues_follow_measured_line_durations(self):
        first_audio = wav_bytes(0.65)
        second_audio = wav_bytes(0.5)
        props = {
            "scenes": [
                {
                    "duration_seconds": 0.5,
                    "dialogue": [
                        {"speaker": "Mira", "text": "I have an idea."},
                        {"speaker": "Mira", "text": "Let's go!"},
                    ],
                }
            ]
        }

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            renderer_dir = root / "renderer"
            work_dir = root / "work"
            with (
                patch.object(studio, "RENDERER_DIR", renderer_dir),
                patch.object(
                    studio,
                    "_sarvam_dialogue_audio",
                    side_effect=[(first_audio, 0.65), (second_audio, 0.5)],
                ) as generate_audio,
            ):
                public_audio_dir = studio._prepare_speech_audio(
                    props,
                    {"language_code": "en"},
                    work_dir,
                    "render-test",
                )

            cues = props["audio_cues"]
            self.assertEqual([cue["start_seconds"] for cue in cues], [0.35, 1.18])
            self.assertAlmostEqual(props["scenes"][0]["duration_seconds"], 1.93, places=2)
            self.assertAlmostEqual(props["estimated_duration_seconds"], 1.93, places=2)
            self.assertEqual(generate_audio.call_count, 2)
            self.assertTrue((public_audio_dir / "scene_1_line_1.wav").is_file())
            self.assertTrue((public_audio_dir / "scene_1_line_2.wav").is_file())
            final_silence = props["scenes"][-1]["duration_seconds"] - (
                cues[-1]["start_seconds"] + cues[-1]["duration_seconds"]
            )
            self.assertGreaterEqual(final_silence, 0)
            self.assertLessEqual(final_silence, studio.MAX_SPEECH_SILENCE_SECONDS)

    def test_scene_narration_keeps_inter_scene_silence_within_three_seconds(self):
        props = {
            "scenes": [
                {
                    "duration_seconds": 15,
                    "description": "Mira watches as neighbors approach across the courtyard.",
                    "action": "Mira guides the neighbors across the moonlit square.",
                    "visual_instructions": "Show Mira leading the neighbors to the lantern.",
                    "dialogue": [{"speaker": "Mira", "text": "I have an idea."}],
                },
                {
                    "duration_seconds": 15,
                    "description": "The neighbors gather beneath the lantern and share their stories.",
                    "action": "Everyone celebrates together in the town square.",
                    "visual_instructions": "Show the townspeople celebrating beneath the lantern.",
                    "dialogue": [],
                },
            ]
        }

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            renderer_dir = root / "renderer"
            work_dir = root / "work"
            with (
                patch.object(studio, "RENDERER_DIR", renderer_dir),
                patch.object(
                    studio,
                    "_sarvam_dialogue_audio",
                    side_effect=[
                        (wav_bytes(4), 4.0),
                        (wav_bytes(8), 8.0),
                        (wav_bytes(12), 12.0),
                    ],
                ) as generate_audio,
            ):
                studio._prepare_speech_audio(
                    props,
                    {"language_code": "en"},
                    work_dir,
                    "narration-test",
                )
            narration_file_exists = (
                renderer_dir
                / "public"
                / "studio-audio"
                / "narration-test"
                / "scene_1_narration.wav"
            ).is_file()

        cues = props["audio_cues"]
        self.assertEqual(generate_audio.call_count, 3)
        self.assertEqual(
            [cue.get("is_narration", False) for cue in cues],
            [False, True, True],
        )
        self.assertEqual([cue["start_seconds"] for cue in cues], [0.35, 4.53, 0.35])
        first_scene_end = props["scenes"][0]["duration_seconds"]
        first_narration_end = cues[1]["start_seconds"] + cues[1]["duration_seconds"]
        inter_scene_silence = first_scene_end - first_narration_end + cues[2]["start_seconds"]
        self.assertAlmostEqual(inter_scene_silence, 3.0, places=2)
        final_scene_silence = props["scenes"][-1]["duration_seconds"] - (
            cues[-1]["start_seconds"] + cues[-1]["duration_seconds"]
        )
        self.assertAlmostEqual(final_scene_silence, 2.65, places=2)
        self.assertLessEqual(final_scene_silence, studio.MAX_SPEECH_SILENCE_SECONDS)
        self.assertAlmostEqual(props["estimated_duration_seconds"], 30.18, places=2)
        self.assertTrue(narration_file_exists)


class GlbValidationTests(unittest.TestCase):
    def test_accepts_self_contained_glb_with_mesh_and_binary_data(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "character.glb"
            payload = minimal_glb()
            path.write_bytes(payload)
            result = studio._validate_glb_file(path, len(payload))
        self.assertEqual(result["mesh_count"], 1)
        self.assertEqual(result["node_count"], 1)

    def test_rejects_glb_with_external_texture_dependency(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "character.glb"
            payload = minimal_glb("textures/skin.png")
            path.write_bytes(payload)
            with self.assertRaisesRegex(studio.StudioError, "self-contained"):
                studio._validate_glb_file(path, len(payload))

    def test_rejects_glb_with_mismatched_declared_size(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "character.glb"
            payload = bytearray(minimal_glb())
            payload[8:12] = struct.pack("<I", len(payload) + 4)
            path.write_bytes(payload)
            with self.assertRaisesRegex(studio.StudioError, "valid glTF 2.0"):
                studio._validate_glb_file(path, len(payload))


class ProjectPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.data_patch = patch.object(studio, "DATA_DIR", root)
        self.database_patch = patch.object(studio, "DATABASE_PATH", root / "studio.sqlite3")
        self.render_output_patch = patch.object(studio, "RENDER_OUTPUT_DIR", root / "renders")
        self.data_patch.start()
        self.database_patch.start()
        self.render_output_patch.start()
        self.addCleanup(self.data_patch.stop)
        self.addCleanup(self.database_patch.stop)
        self.addCleanup(self.render_output_patch.stop)
        studio.initialize_db()

    def create_project(self):
        payload = studio.normalize_generation_payload(generation_payload())
        result = studio._validate_generation_result(valid_generation_result(), "en")
        return studio._save_project(payload, result)

    def test_health_reports_speech_configuration_without_exposing_keys(self):
        server = studio.LocalStudioServer(("127.0.0.1", 0), studio.RequestHandler)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        with patch.object(
            studio,
            "_configuration",
            return_value={
                "GROQ_API_KEY": "groq-test-secret",
                "SARVAM_API_KEY": "sarvam-test-secret",
            },
        ):
            with urlopen(f"http://127.0.0.1:{server.server_port}/api/health") as response:
                body = response.read().decode("utf-8")
                health = json.loads(body)

        self.assertTrue(health["groq_configured"])
        self.assertTrue(health["sarvam_configured"])
        self.assertNotIn("groq-test-secret", body)
        self.assertNotIn("sarvam-test-secret", body)

    def test_render_preflight_blocks_missing_sarvam_key_and_warns_if_media_tools_are_missing(self):
        project_id = self.create_project()
        with studio._connect() as connection:
            connection.execute("UPDATE projects SET status='approved' WHERE id=?", (project_id,))
        project = studio.get_project(project_id)
        renderer_dir = Path(self.temporary.name) / "renderer"
        (renderer_dir / "node_modules" / "@remotion" / "renderer").mkdir(parents=True)
        with (
            patch.object(studio, "_configuration", return_value={}),
            patch.object(studio, "_render_props", return_value={}),
            patch.object(studio.shutil, "which", side_effect=lambda name: "node.exe" if name == "node" else None),
            patch.object(studio, "RENDERER_DIR", renderer_dir),
        ):
            report = studio._render_preflight(project)
        checks = {item["id"]: item for item in report["checks"]}
        self.assertFalse(report["ok"])
        self.assertFalse(checks["sarvam_voice"]["ok"])
        self.assertFalse(checks["media_tools"]["blocking"])
        self.assertTrue(report["blockers"])

    def test_render_preflight_accepts_valid_local_voice_and_asset_settings(self):
        project_id = self.create_project()
        with studio._connect() as connection:
            connection.execute("UPDATE projects SET status='approved' WHERE id=?", (project_id,))
        project = studio.get_project(project_id)
        renderer_dir = Path(self.temporary.name) / "renderer"
        (renderer_dir / "node_modules" / "@remotion" / "renderer").mkdir(parents=True)
        with (
            patch.object(studio, "_configuration", return_value={"SARVAM_API_KEY": "local-test-key"}),
            patch.object(studio, "_sarvam_settings", return_value=("local-test-key", "bulbul:v4-flash", "en-IN", "simran_en_customer")),
            patch.object(studio, "_render_props", return_value={}),
            patch.object(studio.shutil, "which", side_effect=lambda name: f"/tools/{name}" if name in {"node", "ffmpeg", "ffprobe"} else None),
            patch.object(studio, "RENDERER_DIR", renderer_dir),
        ):
            report = studio._render_preflight(project)
        self.assertTrue(report["ok"])
        self.assertFalse(report["blockers"])
        self.assertTrue(next(item for item in report["checks"] if item["id"] == "assets")["ok"])
    def test_saves_and_reopens_a_project(self):
        payload = studio.normalize_generation_payload(generation_payload())
        result = studio._validate_generation_result(valid_generation_result(), "en")
        project_id = studio._save_project(payload, result)

        project = studio.get_project(project_id)
        self.assertEqual(project["title"], "The Lantern Maker")
        self.assertEqual(project["selected_concept_id"], "concept_2")
        self.assertEqual(project["script"]["scenes"][0]["dialogue"][0]["speaker"], "Mira")

    def test_script_edits_are_saved_and_reset_approval(self):
        payload = studio.normalize_generation_payload(generation_payload())
        result = studio._validate_generation_result(valid_generation_result(), "en")
        project_id = studio._save_project(payload, result)
        with studio._connect() as connection:
            connection.execute(
                "UPDATE projects SET status='approved' WHERE id=?",
                (project_id,),
            )
        script = valid_script()
        script["title"] = "Edited Lantern Story"

        project = studio._save_edited_script(project_id, {"script": script})
        self.assertEqual(project["title"], "Edited Lantern Story")
        self.assertEqual(project["status"], "script_ready")

    def test_reference_profile_and_background_music_survive_script_edits(self):
        project_id = self.create_project()
        project = studio.get_project(project_id)
        script = project["script"]
        script["reference_profile"] = {
            "camera_bias": "slow_push",
            "shot_bias": "balanced",
            "transition_bias": "cut",
            "pacing": "medium",
            "caption_style": "standard",
            "color_treatment": "cinematic",
            "effect_density": "low",
            "confidence": 0.8,
            "observations": ["Steady documentary framing."],
        }
        script["background_music"] = (
            "studio-audio-assets/" + "a" * 32 + "/background_" + "b" * 32 + ".mp3"
        )
        script["background_music_volume"] = 0.14
        studio._update_project_script(project_id, script)

        replacement = valid_script()
        replacement["title"] = "Edited with media assets"
        updated = studio._save_edited_script(project_id, {"script": replacement})
        self.assertEqual(updated["script"]["reference_profile"]["camera_bias"], "slow_push")
        self.assertTrue(updated["script"]["background_music"].endswith(".mp3"))
        self.assertEqual(updated["script"]["background_music_volume"], 0.14)
        renderer_dir = Path(self.temporary.name) / "renderer"
        music_file = renderer_dir / "public" / updated["script"]["background_music"]
        music_file.parent.mkdir(parents=True, exist_ok=True)
        music_file.write_bytes(b"ID3test-audio")
        with patch.object(studio, "RENDERER_DIR", renderer_dir):
            render_props = studio._render_props(updated)
        self.assertEqual(render_props["reference_profile"]["camera_bias"], "slow_push")

    def test_shared_character_model_can_be_reused_in_another_project(self):
        first_project_id = self.create_project()
        second_project_id = self.create_project()
        asset_id = "b" * 32
        relative_path = (
            "studio-character-models/"
            + studio.CHARACTER_LIBRARY_FOLDER
            + "/"
            + asset_id
            + ".glb"
        )
        now = studio._utc_now()
        with studio._connect() as connection:
            connection.execute(
                "INSERT INTO character_model_library "
                "(id,display_name,relative_path,metadata_json,created_at,updated_at) "
                "VALUES (?,?,?,?,?,?)",
                (
                    asset_id,
                    "Mira rig",
                    relative_path,
                    json.dumps({"mesh_count": 1, "animation_count": 3}),
                    now,
                    now,
                ),
            )
        renderer_dir = Path(self.temporary.name) / "renderer"
        model_path = renderer_dir / "public" / relative_path
        model_path.parent.mkdir(parents=True, exist_ok=True)
        model_path.write_bytes(b"glTF-test-model")

        with patch.object(studio, "RENDERER_DIR", renderer_dir):
            first = studio._assign_character_model_to_project(
                first_project_id, "Mira", asset_id
            )
            second = studio._assign_character_model_to_project(
                second_project_id, "Mira", asset_id
            )
            props = studio._render_props(second)

        self.assertEqual(first["script"]["character_models"]["Mira"], relative_path)
        self.assertEqual(second["script"]["character_models"]["Mira"], relative_path)
        self.assertEqual(props["character_models"]["Mira"], relative_path)
        self.assertEqual(second["character_library"][0]["id"], asset_id)
        self.assertEqual(second["character_library"][0]["metadata"]["animation_count"], 3)

    def test_render_props_validates_and_returns_background_music(self):
        project_id = self.create_project()
        project = studio.get_project(project_id)
        relative = "studio-audio-assets/" + "a" * 32 + "/background_" + "b" * 32 + ".mp3"
        script = project["script"]
        script["background_music"] = relative
        script["background_music_volume"] = 0.2
        studio._update_project_script(project_id, script)
        project = studio.get_project(project_id)

        renderer_dir = Path(self.temporary.name) / "renderer"
        music_path = renderer_dir / "public" / relative
        music_path.parent.mkdir(parents=True)
        music_path.write_bytes(b"ID3test-audio")
        with patch.object(studio, "RENDERER_DIR", renderer_dir):
            props = studio._render_props(project)
        self.assertEqual(props["background_music"], relative)
        self.assertEqual(props["background_music_volume"], 0.2)

    def test_database_migrates_render_quality_report_column(self):
        with studio._connect() as connection:
            columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(render_jobs)").fetchall()
            }
        self.assertIn("qa_report_json", columns)
        with studio._connect() as connection:
            row = connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='reference_profiles'"
            ).fetchone()
        self.assertIsNotNone(row)

    def test_render_props_validates_and_returns_scene_audio_assets(self):
        project_id = self.create_project()
        project = studio.get_project(project_id)
        scene = project["script"]["scenes"][0]
        relative = "studio-scene-audio/" + "a" * 32 + "/scene_1_" + "b" * 32 + ".wav"
        scene["source_audio"] = relative
        scene["source_audio_volume"] = 0.55
        scene["source_audio_offset_seconds"] = 0.5
        studio._update_project_script(project_id, project["script"])
        project = studio.get_project(project_id)

        renderer_dir = Path(self.temporary.name) / "renderer"
        audio_path = renderer_dir / "public" / relative
        audio_path.parent.mkdir(parents=True)
        audio_path.write_bytes(b"RIFF" + b"\x00" * 4 + b"WAVE")
        with patch.object(studio, "RENDERER_DIR", renderer_dir):
            props = studio._render_props(project)
        self.assertEqual(props["scenes"][0]["source_audio"], relative)
        self.assertEqual(props["scenes"][0]["source_audio_volume"], 0.55)
        self.assertEqual(props["scenes"][0]["source_audio_offset_seconds"], 0.5)

    def test_scene_audio_asset_path_rejects_untrusted_paths(self):
        script = valid_script()
        script["scenes"][0]["source_audio"] = "../../secrets.wav"
        with self.assertRaisesRegex(studio.StudioError, "audio asset path"):
            studio.validate_script(script, "en")

    def test_render_requires_approved_script(self):
        project_id = self.create_project()
        renderer_dir = Path(self.temporary.name) / "renderer"
        (renderer_dir / "node_modules" / "@remotion" / "renderer").mkdir(parents=True)
        with (
            patch.object(studio, "RENDERER_DIR", renderer_dir),
            patch.object(studio.shutil, "which", return_value="node"),
            patch.object(studio.RENDER_EXECUTOR, "submit") as submit,
        ):
            with self.assertRaisesRegex(ValueError, "Approve"):
                studio._create_render_job(project_id)
        submit.assert_not_called()

    def test_approved_render_is_persisted_and_duplicate_is_rejected(self):
        project_id = self.create_project()
        with studio._connect() as connection:
            connection.execute("UPDATE projects SET status='approved' WHERE id=?", (project_id,))
        renderer_dir = Path(self.temporary.name) / "renderer"
        (renderer_dir / "node_modules" / "@remotion" / "renderer").mkdir(parents=True)
        completed_future = studio.Future()
        completed_future.set_result(None)
        with (
            patch.object(studio, "RENDERER_DIR", renderer_dir),
            patch.object(studio.shutil, "which", return_value="node"),
            patch.object(studio, "_render_preflight", return_value={"ok": True, "blockers": []}),
            patch.object(studio.RENDER_EXECUTOR, "submit", return_value=completed_future) as submit,
        ):
            render_id = studio._create_render_job(project_id)
            self.assertEqual(submit.call_count, 1)
            render = studio._get_render(render_id)
            self.assertEqual(render["status"], "queued")
            self.assertEqual(render["project_id"], project_id)
            self.assertTrue(render["output_filename"].endswith(".mp4"))
            with self.assertRaisesRegex(ValueError, "already running"):
                studio._create_render_job(project_id)

    def test_range_video_route_streams_saved_mp4(self):
        project_id = self.create_project()
        render_id = "a" * 32
        output_filename = f"story_{render_id}.mp4"
        video_bytes = b"0123456789" * 200
        studio.RENDER_OUTPUT_DIR.mkdir(parents=True)
        (studio.RENDER_OUTPUT_DIR / output_filename).write_bytes(video_bytes)
        now = studio._utc_now()
        with studio._connect() as connection:
            connection.execute(
                "INSERT INTO render_jobs "
                "(id, project_id, status, message, output_filename, created_at, updated_at) "
                "VALUES (?, ?, 'succeeded', ?, ?, ?, ?)",
                (render_id, project_id, "Video ready", output_filename, now, now),
            )
        server = studio.LocalStudioServer(("127.0.0.1", 0), studio.RequestHandler)
        server.app_token = "local-test-token"
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        request = Request(
            f"http://127.0.0.1:{server.server_port}/api/renders/{render_id}/video"
            f"?token={server.app_token}",
            headers={"Range": "bytes=10-29"},
        )
        with urlopen(request) as response:
            self.assertEqual(response.status, 206)
            self.assertEqual(response.headers["Content-Range"], f"bytes 10-29/{len(video_bytes)}")
            self.assertEqual(response.read(), video_bytes[10:30])
        unauthorized = Request(
            f"http://127.0.0.1:{server.server_port}/api/renders/{render_id}/video"
        )
        with self.assertRaises(HTTPError) as error:
            urlopen(unauthorized)
        self.assertEqual(error.exception.code, 403)

    def test_video_access_token_is_redacted_from_request_logs(self):
        handler = studio.RequestHandler.__new__(studio.RequestHandler)
        with (
            patch.object(handler, "address_string", return_value="127.0.0.1"),
            patch.object(studio.LOGGER, "info") as log_info,
        ):
            handler.log_message(
                '"%s" %s %s',
                "GET /api/renders/test/video?token=do-not-log HTTP/1.1",
                206,
                "-",
            )
        logged_text = " ".join(str(argument) for argument in log_info.call_args.args)
        self.assertNotIn("do-not-log", logged_text)
        self.assertIn("token=[redacted]", logged_text)




class ImportedMediaTimelineValidationTests(unittest.TestCase):
    def _script_with_video(self):
        script = valid_script()
        scene = script["scenes"][0]
        scene["source_video"] = "studio-clips/" + "a" * 32 + "/scene_1.mp4"
        scene["source_video_metadata"] = {
            "duration_seconds": 20.0, "width": 1920, "height": 1080, "fps": 30.0,
            "has_video": True, "has_audio": True, "video_codec": "h264", "audio_codec": "aac",
        }
        scene["source_video_trim_in_seconds"] = 2.0
        scene["source_video_trim_out_seconds"] = 18.0
        scene["source_video_playback_rate"] = 1.5
        scene["source_video_fit"] = "contain"
        scene["source_video_audio_enabled"] = True
        scene["source_video_volume"] = 0.6
        return script

    def test_imported_video_controls_are_normalized(self):
        scene = studio.validate_script(self._script_with_video(), "en")["scenes"][0]
        self.assertEqual(scene["source_video_trim_in_seconds"], 2.0)
        self.assertEqual(scene["source_video_trim_out_seconds"], 18.0)
        self.assertEqual(scene["source_video_playback_rate"], 1.5)
        self.assertEqual(scene["source_video_fit"], "contain")
        self.assertTrue(scene["source_video_audio_enabled"])
        self.assertEqual(scene["source_video_volume"], 0.6)
        self.assertEqual(scene["source_video_metadata"]["width"], 1920)

    def test_imported_video_rejects_invalid_controls(self):
        cases = (
            ({"source_video_trim_in_seconds": 19.0}, "video trim range"),
            ({"source_video_trim_out_seconds": 21.0}, "video trim range"),
            ({"source_video_playback_rate": 0.1}, "video playback rate"),
            ({"source_video_fit": "stretch"}, "video fit"),
            ({"source_video_audio_enabled": "yes"}, "video-audio toggle"),
            ({"source_video_volume": 1.2}, "video audio volume"),
            ({"source_video_audio_fade_in_seconds": -0.1}, "video audio fade-in"),
        )
        for changes, message in cases:
            with self.subTest(changes=changes):
                script = self._script_with_video()
                script["scenes"][0].update(changes)
                with self.assertRaisesRegex(studio.StudioError, message):
                    studio.validate_script(script, "en")

    def test_imported_audio_trim_speed_and_fades_are_normalized(self):
        script = valid_script()
        scene = script["scenes"][0]
        scene["source_audio"] = "studio-scene-audio/" + "b" * 32 + "/scene_1_" + "c" * 32 + ".mp3"
        scene["source_audio_metadata"] = {
            "duration_seconds": 8.0, "width": None, "height": None, "fps": None,
            "has_video": False, "has_audio": True, "video_codec": "unknown", "audio_codec": "mp3",
        }
        scene["source_audio_trim_in_seconds"] = 1.0
        scene["source_audio_trim_out_seconds"] = 7.0
        scene["source_audio_playback_rate"] = 0.8
        scene["source_audio_fade_in_seconds"] = 0.2
        scene["source_audio_fade_out_seconds"] = 0.3
        clean = studio.validate_script(script, "en")["scenes"][0]
        self.assertEqual(clean["source_audio_trim_in_seconds"], 1.0)
        self.assertEqual(clean["source_audio_trim_out_seconds"], 7.0)
        self.assertEqual(clean["source_audio_playback_rate"], 0.8)
        self.assertEqual(clean["source_audio_fade_in_seconds"], 0.2)
        scene["source_audio_trim_out_seconds"] = 8.5
        with self.assertRaisesRegex(studio.StudioError, "audio trim range"):
            studio.validate_script(script, "en")


class ImportedMediaUploadProbeTests(unittest.TestCase):
    def test_probe_media_asset_reports_streams_and_dimensions(self):
        from media_analysis import probe_media_asset
        import media_analysis
        import subprocess
        payload = {
            "format": {"duration": "12.5"},
            "streams": [
                {"codec_type": "video", "codec_name": "h264", "width": 1920, "height": 1080, "avg_frame_rate": "30/1"},
                {"codec_type": "audio", "codec_name": "aac"},
            ],
        }
        with tempfile.NamedTemporaryFile(suffix=".mp4") as media:
            with (
                patch.object(media_analysis, "_binary", return_value="ffprobe"),
                patch.object(media_analysis, "_run", return_value=subprocess.CompletedProcess([], 0, json.dumps(payload), "")),
                patch.object(media_analysis, "_extract_audio_waveform", return_value=[]),
            ):
                metadata = probe_media_asset(media.name)
        self.assertEqual(metadata["duration_seconds"], 12.5)
        self.assertEqual(metadata["width"], 1920)
        self.assertTrue(metadata["has_video"])
        self.assertTrue(metadata["has_audio"])
        self.assertEqual(metadata["fps"], 30.0)




class ReferenceShotSamplingTests(unittest.TestCase):
    def test_sampler_uses_detected_shot_midpoints(self):
        from media_analysis import select_reference_sample_times
        self.assertEqual(select_reference_sample_times(30.0, [5.0, 10.0]), [2.5, 7.5, 20.0])

    def test_sampler_caps_many_short_shots(self):
        from media_analysis import select_reference_sample_times
        timestamps = select_reference_sample_times(41.0, [float(value) for value in range(1, 40)], max_samples=12)
        self.assertEqual(len(timestamps), 12)
        self.assertEqual(timestamps, sorted(timestamps))
        self.assertTrue(all(0 < timestamp < 41 for timestamp in timestamps))


class RenderOutputQualityTests(unittest.TestCase):
    def test_quality_report_checks_resolution_loudness_and_silence(self):
        from media_analysis import inspect_rendered_video
        import media_analysis
        import subprocess
        probe = json.dumps({
            "format": {"duration": "8.0"},
            "streams": [
                {"codec_type": "video", "codec_name": "h264", "width": 1080, "height": 1920, "r_frame_rate": "30/1"},
                {"codec_type": "audio", "codec_name": "aac"},
            ],
        })
        with tempfile.NamedTemporaryFile(suffix=".mp4") as output:
            output.write(b"x" * 2048)
            output.flush()
            mocked_runs = [
                subprocess.CompletedProcess([], 0, probe, ""),
                subprocess.CompletedProcess([], 0, "", ""),
                subprocess.CompletedProcess([], 0, "", "mean_volume: -14.0 dB\nsilence_start: 1.0\nsilence_end: 4.0\n"),
            ]
            with (
                patch.object(media_analysis, "_binary", side_effect=["ffprobe", "ffmpeg"]),
                patch.object(media_analysis, "_run", side_effect=mocked_runs),
            ):
                report = inspect_rendered_video(output.name, expected_duration=8.0)
        self.assertTrue(report["checks"]["resolution_match"])
        self.assertTrue(report["checks"]["duration_match"])
        self.assertEqual(report["mean_audio_volume_db"], -14.0)
        self.assertEqual(report["audio_silence_segments"][0]["duration_seconds"], 3.0)
        self.assertTrue(any("silent audio section" in warning for warning in report["warnings"]))




class RenderJobControlTests(unittest.TestCase):
    def test_cancel_running_render_sets_event_and_status(self):
        render_id = "d" * 32
        event = studio.threading.Event()
        process = type("ProcessStub", (), {"poll": lambda self: None, "terminate": lambda self: setattr(self, "terminated", True)})()
        process.terminated = False
        running = {"id": render_id, "status": "running"}
        cancelled = {"id": render_id, "status": "cancelled"}
        with (
            patch.object(studio, "_get_render", side_effect=[running, cancelled]),
            patch.object(studio, "_set_render") as set_render,
            patch.dict(studio.RENDER_CANCEL_EVENTS, {render_id: event}),
            patch.dict(studio.RENDER_PROCESSES, {render_id: process}),
        ):
            result = studio._cancel_render_job(render_id)
        self.assertTrue(event.is_set())
        self.assertTrue(process.terminated)
        self.assertEqual(result["status"], "cancelled")
        set_render.assert_called_once_with(render_id, "cancelled", "Render cancelled by the user.")

    def test_only_failed_or_cancelled_renders_can_be_retried(self):
        render = {"id": "e" * 32, "project_id": "project-id", "status": "succeeded"}
        with patch.object(studio, "_get_render", return_value=render):
            with self.assertRaisesRegex(ValueError, "Only failed or cancelled"):
                studio._retry_render_job(render["id"])

    def test_failed_render_retry_creates_a_new_render_job(self):
        render = {"id": "f" * 32, "project_id": "project-id", "status": "failed"}
        with (
            patch.object(studio, "_get_render", return_value=render),
            patch.object(studio, "_create_render_job", return_value="a" * 32) as create,
        ):
            result = studio._retry_render_job(render["id"])
        self.assertEqual(result, "a" * 32)
        create.assert_called_once_with("project-id")




class AIJobControlTests(unittest.TestCase):
    def test_cancel_running_ai_job_sets_event_and_status(self):
        job_id = "b" * 32
        event = studio.threading.Event()
        running = {"id": job_id, "status": "running"}
        cancelled = {"id": job_id, "status": "cancelled"}
        with (
            patch.object(studio, "_get_job", side_effect=[running, cancelled]),
            patch.object(studio, "_set_job") as set_job,
            patch.dict(studio.JOB_CANCEL_EVENTS, {job_id: event}),
        ):
            result = studio._cancel_job(job_id)
        self.assertTrue(event.is_set())
        self.assertEqual(result["status"], "cancelled")
        set_job.assert_called_once_with(job_id, "cancelled", "AI job cancelled by the user.")

    def test_completed_ai_job_cannot_be_cancelled(self):
        job = {"id": "c" * 32, "status": "succeeded"}
        with patch.object(studio, "_get_job", return_value=job):
            with self.assertRaisesRegex(ValueError, "Only queued or running"):
                studio._cancel_job(job["id"])

    def test_retry_failed_ai_job_creates_new_task_from_saved_payload(self):
        job_id = "d" * 32
        job = {"id": job_id, "status": "failed"}
        payload = ("regenerate_scene", "project-id", {"scene_index": 0, "instruction": "Improve continuity."})
        with (
            patch.object(studio, "_get_job", return_value=job),
            patch.object(studio, "_get_job_retry_payload", return_value=payload),
            patch.object(studio, "_new_job", return_value="e" * 32) as create,
        ):
            result = studio._retry_job(job_id)
        self.assertEqual(result, "e" * 32)
        create.assert_called_once_with("regenerate_scene", {"scene_index": 0, "instruction": "Improve continuity."}, "project-id")

    def test_successful_ai_job_cannot_be_retried(self):
        job = {"id": "f" * 32, "status": "succeeded"}
        with patch.object(studio, "_get_job", return_value=job):
            with self.assertRaisesRegex(ValueError, "Only failed or cancelled"):
                studio._retry_job(job["id"])



class ImportedAudioWaveformTests(unittest.TestCase):
    def test_extract_waveform_returns_bounded_normalized_bins(self):
        from media_analysis import _extract_audio_waveform
        import array
        import subprocess
        pcm = array.array("h", [0, 1000, 2000, 4000, 8000, 12000, 16000, 22000] * 100)
        raw = pcm.tobytes()
        fake = subprocess.CompletedProcess([], 0, raw, b"")
        with patch("media_analysis.shutil.which", return_value="ffmpeg"), patch("media_analysis.subprocess.run", return_value=fake):
            samples = _extract_audio_waveform("sample.wav", 12.0)
        self.assertEqual(len(samples), 48)
        self.assertTrue(all(0 <= sample <= 1 for sample in samples))
        self.assertGreater(max(samples), 0.99)

    def test_probe_media_asset_keeps_waveform_optional_when_ffmpeg_is_missing(self):
        from media_analysis import probe_media_asset
        import media_analysis
        import subprocess
        payload = {"format": {"duration": "12.5"}, "streams": [{"codec_type": "audio", "codec_name": "aac"}]}
        with tempfile.NamedTemporaryFile(suffix=".mp3") as media:
            with (
                patch.object(media_analysis, "_binary", return_value="ffprobe"),
                patch.object(media_analysis, "_run", return_value=subprocess.CompletedProcess([], 0, json.dumps(payload), "")),
                patch.object(media_analysis.shutil, "which", return_value=None),
            ):
                metadata = probe_media_asset(media.name)
        self.assertEqual(metadata["waveform_samples"], [])
        self.assertEqual(metadata["waveform_duration_seconds"], 0.0)

if __name__ == "__main__":
    unittest.main()
