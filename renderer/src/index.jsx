import React from "react";
import { Composition, registerRoot } from "remotion";
import { StoryVideo } from "./StoryVideo.jsx";

const FPS = 30;

const defaultProps = {
  title: "A story worth watching",
  language_name: "English",
  animation_style: "stick_figure",
  scenes: [
    {
      title: "A new beginning",
      location: "Open field",
      characters: ["Mira"],
      description: "A character enters a bright new world.",
      action: "Mira looks around with curiosity.",
      visual_instructions: "Warm morning light across a quiet field.",
      dialogue: [],
      duration_seconds: 4,
    },
  ],
};

function getDurationInFrames(scenes) {
  if (!Array.isArray(scenes) || scenes.length === 0) return FPS;
  return scenes.reduce(
    (total, scene) =>
      total + Math.max(1, Math.ceil(Number(scene.duration_seconds) * FPS)),
    0,
  );
}

const StoryRoot = () => {
  return (
    <Composition
      id="StoryVideo"
      component={StoryVideo}
      width={1080}
      height={1920}
      fps={FPS}
      durationInFrames={getDurationInFrames(defaultProps.scenes)}
      defaultProps={defaultProps}
      calculateMetadata={({ props: inputProps }) => ({
        durationInFrames: getDurationInFrames(inputProps.scenes),
      })}
    />
  );
};

registerRoot(StoryRoot);
