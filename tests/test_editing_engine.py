import unittest

from editing_engine import build_editing_plan, validate_editing_plan


def scene(scene_id, duration, *, title="", action="", dialogue=None, characters=None, location=""):
    return {
        "id": scene_id,
        "title": title,
        "description": title,
        "location": location,
        "characters": characters or ["Pappu"],
        "action": action,
        "dialogue": dialogue or [],
        "visual_instructions": action or title,
        "camera": "",
        "sound_effects": [],
        "music_cue": "",
        "duration_seconds": duration,
    }


class EditingEngineTests(unittest.TestCase):
    def test_creates_contiguous_frame_based_timeline_using_remotion_ceil_rounding(self):
        plan = build_editing_plan(
            [scene("one", 1.01), scene("two", 2.001)],
            fps=30,
        )
        self.assertEqual(plan["scenes"][0]["duration_frames"], 31)
        self.assertEqual(plan["scenes"][1]["start_frame"], 31)
        self.assertEqual(plan["scenes"][1]["duration_frames"], 61)
        self.assertEqual(plan["total_frames"], 92)
        self.assertEqual(plan["scenes"][-1]["end_frame"], 92)

    def test_detects_comedy_and_uses_reaction_framing(self):
        plan = build_editing_plan(
            [scene(
                "funny",
                4,
                title="A funny joke",
                action="Pappu laughs at a silly joke.",
                dialogue=[{"speaker": "Pappu", "text": "That was ridiculous!", "emotion": "playful"}],
            )]
        )
        item = plan["scenes"][0]
        self.assertEqual(item["emotion"], "comedic")
        self.assertEqual(item["shot_type"], "close_up")
        self.assertEqual(item["camera_motion"], "push_in")

    def test_detects_action_and_selects_tracking_camera(self):
        plan = build_editing_plan(
            [scene("action", 3, title="The chase", action="Pappu runs and escapes through the street.")],
            style="dynamic_social",
        )
        item = plan["scenes"][0]
        self.assertEqual(item["emotion"], "action")
        self.assertEqual(item["camera_motion"], "tracking")
        self.assertEqual(item["transition_in"], "fade")

    def test_uses_stable_framing_for_informative_documentary_scenes(self):
        plan = build_editing_plan(
            [scene(
                "facts",
                8,
                title="Data center electricity",
                action="Explain how servers use electricity and data center power demand.",
            )]
        )
        item = plan["scenes"][0]
        self.assertEqual(item["emotion"], "informative")
        self.assertEqual(item["camera_motion"], "static")
        self.assertIn("documentary framing", item["rationale"])

    def test_reference_profile_guides_neutral_shots_without_overriding_action(self):
        scenes = [
            scene("facts", 5, title="A data report", action="Explain the data and describe the result."),
            scene("chase", 3, title="The chase", action="Pappu runs and escapes through the street."),
        ]
        profile = {
            "camera_bias": "static",
            "shot_bias": "balanced",
            "transition_bias": "cut",
        }
        plan = build_editing_plan(
            scenes,
            style="cinematic_story",
            reference_profile=profile,
        )
        self.assertEqual(plan["scenes"][0]["camera_motion"], "static")
        self.assertEqual(plan["scenes"][1]["camera_motion"], "tracking")
        self.assertEqual(plan["scenes"][1]["transition_in"], "whip")

    def test_uses_structured_scene_directives_for_non_english_content(self):
        plan = build_editing_plan(
            [{
                "id": "telugu-reveal",
                "title": "రహస్యం బయటపడింది",
                "description": "పప్పు ఒక ఆశ్చర్యకరమైన విషయాన్ని కనుగొంటాడు.",
                "location": "గ్రామం",
                "characters": ["పప్పు"],
                "action": "పప్పు పెట్టెను తెరిచి ఆశ్చర్యపోతాడు.",
                "dialogue": [{"speaker": "పప్పు", "text": "ఇది ఎలా జరిగింది?", "emotion": "ఆశ్చర్యం"}],
                "visual_instructions": "పెట్టె లోపల ఉన్న వస్తువును చూపించు.",
                "duration_seconds": 4,
                "editing_intent": "reveal",
                "emotional_tone": "suspense",
                "shot_preference": "close_up",
                "camera_preference": "slow_push_in",
                "transition_preference": "fade",
            }]
        )
        item = plan["scenes"][0]
        self.assertEqual(item["emotion"], "suspense")
        self.assertEqual(item["shot_type"], "close_up")
        self.assertEqual(item["camera_motion"], "slow_push_in")
        self.assertEqual(item["transition_in"], "fade")

    def test_rejects_timeline_gap_or_overlap(self):
        plan = build_editing_plan([scene("one", 2), scene("two", 2)])
        plan["scenes"][1]["start_frame"] += 1
        plan["scenes"][1]["end_frame"] += 1
        with self.assertRaisesRegex(ValueError, "gap or overlap"):
            validate_editing_plan(plan, 2)

    def test_rejects_invalid_zoom_and_style(self):
        with self.assertRaisesRegex(ValueError, "editing style"):
            build_editing_plan([scene("one", 2)], style="random")
        plan = build_editing_plan([scene("one", 2)])
        plan["scenes"][0]["zoom"] = 9
        with self.assertRaisesRegex(ValueError, "zoom"):
            validate_editing_plan(plan, 1)




class ReferenceShotGuidanceTests(unittest.TestCase):
    def test_shot_observations_guide_auto_framing_and_camera(self):
        scenes = [scene("one", 4, title="Intro", action="Mira explains the topic")]
        profile = {
            "reference_duration_seconds": 12.0,
            "shot_observations": [{
                "timestamp_seconds": 6.0,
                "shot_size": "wide",
                "camera_movement": "pan_left",
                "visual_summary": "Wide establishing shot.",
            }],
        }
        planned = build_editing_plan(scenes, reference_profile=profile)["scenes"][0]
        self.assertEqual(planned["shot_type"], "wide")
        self.assertEqual(planned["camera_motion"], "pan_left")
        self.assertIn("Reference shot at 6.0s", planned["rationale"])

    def test_manual_scene_preferences_override_reference_observations(self):
        scenes = [scene("one", 4, title="Intro", action="Mira explains the topic")]
        scenes[0]["shot_preference"] = "close_up"
        scenes[0]["camera_preference"] = "static"
        profile = {
            "reference_duration_seconds": 12.0,
            "shot_observations": [{
                "timestamp_seconds": 6.0,
                "shot_size": "wide",
                "camera_movement": "pan_left",
                "visual_summary": "Wide establishing shot.",
            }],
        }
        planned = build_editing_plan(scenes, reference_profile=profile)["scenes"][0]
        self.assertEqual(planned["shot_type"], "close_up")
        self.assertEqual(planned["camera_motion"], "static")


if __name__ == "__main__":
    unittest.main()
