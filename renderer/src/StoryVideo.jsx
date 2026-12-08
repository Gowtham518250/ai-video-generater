import React from "react";
import { ThreeCanvas } from "@remotion/three";
import { useFrame, useLoader } from "@react-three/fiber";
import { AnimationMixer, Box3, Vector3 } from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { clone as cloneSkeleton } from "three/examples/jsm/utils/SkeletonUtils.js";
import {
  Audio,
  OffthreadVideo,
  AbsoluteFill,
  Sequence,
  interpolate,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

const LOCATION_PALETTES = [
  { sky: "#19294a", glow: "#f29d65", ground: "#183f45", accent: "#f6ca83" },
  { sky: "#263c56", glow: "#d8a8ff", ground: "#31503e", accent: "#b9e3ce" },
  { sky: "#3d2334", glow: "#ff9f87", ground: "#5b3541", accent: "#ffd48a" },
  { sky: "#173d4a", glow: "#85d6d2", ground: "#235c53", accent: "#e5dd9a" },
];

const REFERENCE_COLOR_FILTERS = {
  natural: "none",
  cinematic: "contrast(1.08) saturate(1.08)",
  high_contrast: "contrast(1.22) saturate(0.94)",
  vibrant: "saturate(1.32)",
  warm: "sepia(0.12) saturate(1.12)",
  cool: "hue-rotate(9deg) saturate(0.92)",
};

const clamp = (value, min, max) => Math.min(max, Math.max(min, value));

function paletteFor(scene, sceneIndex) {
  const place = `${scene.location || ""} ${scene.title || ""} ${scene.description || ""} ${scene.action || ""} ${scene.visual_instructions || ""}`.toLowerCase();
  if (/night|dark|moon|space|cave/.test(place)) return LOCATION_PALETTES[0];
  if (/forest|woods|woodland|jungle|garden|field|park|tree/.test(place)) return LOCATION_PALETTES[1];
  if (/ocean|sea|river|lake|underwater|beach|water/.test(place)) return LOCATION_PALETTES[3];
  if (/desert|sand|savanna/.test(place)) {
    return { sky: "#5c3c35", glow: "#ffd27a", ground: "#9b6239", accent: "#ffe0a0" };
  }
  if (/school|home|room|town|city|street/.test(place)) return LOCATION_PALETTES[2];
  return LOCATION_PALETTES[sceneIndex % LOCATION_PALETTES.length];
}

function inferEnvironmentElements(scene) {
  const source = `${scene.location || ""} ${scene.title || ""} ${scene.description || ""} ${scene.action || ""} ${scene.visual_instructions || ""}`;
  const text = source.toLowerCase();
  const elements = [];
  const add = (kind, label, action = "still", position = "background") => {
    elements.push({ kind, label, action, position });
  };
  if (/\b(forest|woods|woodland|grove|jungle)\b/.test(text)) {
    add("tree", "Forest tree", "sway", "left");
    add("tree", "Forest tree", "sway", "right");
    add("tree", "Forest tree", "sway", "background");
  } else if (/\b(tree|trees|oak|pine|palm)\b/.test(text)) {
    add("tree", "Tree", "sway", "background");
  }
  if (/\b(flower|flowers|meadow|garden|blossom)\b/.test(text)) {
    add("flower", "Wildflower", "sway", "left");
    add("plant", "Green plants", "sway", "right");
  }
  if (/\b(mountain|mountains|hill|hills)\b/.test(text)) {
    add("mountain", "Mountain", "still", "background");
  }
  if (/\b(river|ocean|sea|lake|waterfall|underwater|pond)\b/.test(text)) {
    add("water", "Water", "sway", "background");
  }
  if (/\b(moon|moonlit|moonlight)\b/.test(text)) add("moon", "Moon", "still", "background");
  if (/\b(sunrise|sunset|sunny|sunlight)\b/.test(text)) add("sun", "Sun", "still", "background");
  if (/\b(starry|stars|night sky)\b/.test(text)) add("stars", "Stars", "still", "background");
  if (/\b(village|town square|city street|market|house|cabin)\b/.test(text)) {
    add("building", "Building", "still", "background");
  }
  if (/\b(farm|meadow|pasture)\b/.test(text)) add("fence", "Fence", "still", "background");
  const species = [
    "elephant", "butterfly", "rabbit", "squirrel", "horse", "turtle", "monkey",
    "parrot", "owl", "bird", "deer", "fox", "bear", "wolf", "dog", "cat",
    "fish", "frog", "duck", "lion", "tiger",
  ].find((name) => new RegExp(`\\b${name}\\b`, "i").test(text));
  if (species) {
    const action = /\b(fly|flying)\b/.test(text)
      ? "fly"
      : /\b(swim|swimming)\b/.test(text)
        ? "swim"
        : /\b(run|running|chase|chasing)\b/.test(text)
          ? "run"
          : /\b(hop|hopping|jump|jumping)\b/.test(text)
            ? "hop"
            : /\b(graze|grazing)\b/.test(text)
              ? "graze"
              : "walk";
    add("animal", species, action, "background");
  } else if (/\b(animals|wildlife)\b/.test(text)) {
    add("animal", "Wildlife", "walk", "background");
  }
  return elements.slice(0, 8);
}

function environmentElementsFor(scene) {
  const authoredElements = Array.isArray(scene.environment_elements)
    ? scene.environment_elements
    : [];
  const authoredKinds = new Set(authoredElements.map((element) => element.kind));
  const inferredElements = inferEnvironmentElements(scene)
    .filter((element) => !authoredKinds.has(element.kind));
  return [...authoredElements, ...inferredElements].slice(0, 8);
}

function environmentPosition(position, index, count, is3d = false, kind = "") {
  const positions2d = { left: 150, center: 540, right: 930 };
  const positions3d = { left: -1.55, center: 0, right: 1.55 };
  const positions = is3d ? positions3d : positions2d;
  if (is3d && (kind === "sun" || kind === "moon")) return 0;
  if (position === "background") {
    if (kind === "water" || kind === "mountain") return positions.center;
    if (kind === "animal") return is3d ? (index % 2 ? -1.35 : 1.35) : (index % 2 ? 130 : 950);
    return is3d ? [-1.55, 0, 1.55][index % 3] : [150, 540, 930][index % 3];
  }
  const spread = is3d ? 1.35 : 120;
  return positions[position] + (count > 1 ? (index - (count - 1) / 2) * spread : 0);
}

const ACTION_PATTERNS = [
  ["enter", /\b(enter|emerge|arrive|appear|approach|step in|come in)\b/i],
  ["dance", /\b(dance|mimic(?:k?ing)?|imitat(?:e|es|ed|ing)|copy|mirror|twirl|spin|sway)\b/i],
  ["run", /\b(run|rush|race|chase|escape|sprint)\b/i],
  ["walk", /\b(walk|move|step|follow|leave|cross)\b/i],
  ["jump", /\b(jump|leap|bounce)\b/i],
  ["reach", /\b(reach|grab|take|pick up|lift|raise|hold|offer|give)\b/i],
  ["point", /\b(point|indicate|show)\b/i],
  ["wave", /\b(wave|signal|beckon)\b/i],
  ["hug", /\b(hug|embrace|comfort)\b/i],
  ["fight", /\b(fight|punch|kick|push|attack|defend)\b/i],
  ["sit", /\b(sit|kneel|crouch)\b/i],
  ["stand", /\b(stand|rise|get up)\b/i],
  ["look", /\b(look|watch|stare|inspect|notice|see)\b/i],
  ["turn", /\b(turn|face|look back)\b/i],
  ["celebrate", /\b(celebrate|cheer|clap|rejoice)\b/i],
  ["react", /\b(flinch|startle|gasp|freeze|tremble|cry|laugh)\b/i],
];

function inferMotionCues(scene) {
  const actionText = `${scene.title || ""} ${scene.action || ""} ${scene.visual_instructions || ""} ${scene.description || ""}`;
  const matches = ACTION_PATTERNS.filter(([, pattern]) => pattern.test(actionText));
  if (!matches.length && Array.isArray(scene.dialogue) && scene.dialogue.length) {
    return scene.dialogue.map((line, dialogueIndex) => ({
      character: line.speaker,
      action: "talk",
      dialogue_index: dialogueIndex,
      phase: "during",
    }));
  }
  const cast = Array.isArray(scene.characters) && scene.characters.length
    ? scene.characters
    : ["Narrator"];
  const everyone = /\b(all|everyone|they|townspeople|crowd|group|people|each other)\b/i.test(actionText);
  return matches.slice(0, 6).map(([action], index) => {
    const namedCharacter = cast.find((name) =>
      actionText.toLocaleLowerCase().includes(name.toLocaleLowerCase()),
    );
    return {
      character: everyone ? "all" : namedCharacter || cast[0],
      action,
      dialogue_index: null,
      phase: action === "enter" ? "before" : "during",
      inferred_index: index,
    };
  });
}

function timedMotionCues(scene, audioCues, duration) {
  const cues = Array.isArray(scene.motion_cues) && scene.motion_cues.length
    ? scene.motion_cues
    : inferMotionCues(scene);
  const dialogueCues = audioCues.filter((cue) => !cue.is_narration);
  return cues.map((cue, index) => {
    if (Number.isFinite(cue.start_seconds) && Number.isFinite(cue.duration_seconds)) {
      const start = clamp(cue.start_seconds, 0, duration);
      const end = clamp(start + cue.duration_seconds, start, duration);
      return { ...cue, start_seconds: start, end_seconds: end };
    }
    const dialogueIndex = Number.isInteger(cue.dialogue_index)
      ? cue.dialogue_index
      : dialogueCues.length
        ? Math.min(cue.inferred_index ?? index, dialogueCues.length - 1)
        : -1;
    const line = dialogueIndex >= 0 ? dialogueCues[dialogueIndex] : null;
    let start;
    let end;
    if (line) {
      if (cue.phase === "before") {
        start = Math.max(0, line.start_seconds - 0.65);
        end = line.start_seconds;
        if (end - start < 0.2) start = Math.max(0, end - 0.2);
      } else if (cue.phase === "after") {
        start = line.start_seconds + line.duration_seconds;
        end = dialogueCues[dialogueIndex + 1]?.start_seconds ?? duration;
      } else {
        start = line.start_seconds;
        end = line.start_seconds + line.duration_seconds;
      }
    } else {
      const segmentLength = duration / Math.max(1, cues.length);
      start = index * segmentLength;
      end = index === cues.length - 1 ? duration : start + segmentLength;
    }
    start = clamp(start, 0, duration);
    end = clamp(end, 0, duration);
    if (end <= start) end = Math.min(duration, start + 0.25);
    return { ...cue, start_seconds: start, end_seconds: end };
  });
}

function easeMotionProgress(progress, easing = "ease_in_out") {
  const value = clamp(progress, 0, 1);
  if (easing === "linear") return value;
  if (easing === "ease_in") return value * value;
  if (easing === "ease_out") return 1 - (1 - value) * (1 - value);
  return value < 0.5
    ? 2 * value * value
    : 1 - Math.pow(-2 * value + 2, 2) / 2;
}

function motionForCharacter(cues, name, time) {
  const cue = cues
    .filter((item) =>
      (item.character === "all" || item.character.toLocaleLowerCase() === name.toLocaleLowerCase())
      && time >= item.start_seconds
      && time < item.end_seconds,
    )
    .at(-1);
  if (!cue) return null;
  const rawProgress = clamp(
    (time - cue.start_seconds) / Math.max(0.001, cue.end_seconds - cue.start_seconds),
    0,
    1,
  );
  const progress = easeMotionProgress(rawProgress, cue.easing);
  const edgeFade = Math.min(1, progress / 0.14, (1 - progress) / 0.14);
  const blend = 0.5 - Math.cos(Math.PI * clamp(edgeFade, 0, 1)) / 2;
  return {
    ...cue,
    raw_progress: rawProgress,
    progress,
    blend,
    intensity: clamp(Number(cue.intensity ?? 1), 0.2, 2) * blend,
    synchronized: cue.character === "all" || cue.action === "dance",
  };
}

function activeSpeech(audioCues, time) {
  const cue = audioCues.find(
    (item) => time >= item.start_seconds && time < item.start_seconds + item.duration_seconds,
  );
  if (!cue) return null;
  const elapsed = Math.max(0, time - cue.start_seconds);
  const interval = Number(cue.envelope_interval_seconds) || 0.06;
  const envelope = Array.isArray(cue.mouth_envelope) ? cue.mouth_envelope : null;
  const envelopeIndex = Math.min(
    Math.max(0, Math.floor(elapsed / interval)),
    Math.max(0, (envelope?.length || 1) - 1),
  );
  return {
    ...cue,
    mouth_strength: envelope?.length ? Number(envelope[envelopeIndex]) || 0 : null,
  };
}

function EnvironmentDecor2D({ scene, time }) {
  const layerOrder = {
    cloud: 0,
    moon: 0,
    mountain: 0,
    stars: 0,
    sun: 0,
    water: 1,
    building: 2,
    tree: 2,
    fence: 3,
    rock: 3,
    flower: 4,
    plant: 4,
    animal: 5,
  };
  const elements = [...environmentElementsFor(scene)].sort(
    (first, second) => layerOrder[first.kind] - layerOrder[second.kind],
  );
  return (
    <svg
      viewBox="0 0 1080 1920"
      preserveAspectRatio="none"
      aria-hidden="true"
      style={{ position: "absolute", inset: 0, width: "100%", height: "100%", pointerEvents: "none" }}
    >
      {elements.map((element, index) => {
        const sameKindCount = elements.filter((item) => item.kind === element.kind).length;
        const sameKindIndex = elements.slice(0, index).filter((item) => item.kind === element.kind).length;
        const x = environmentPosition(element.position, sameKindIndex, sameKindCount, false, element.kind);
        const scale = element.position === "background" ? 0.72 : 0.9;
        const sway = element.action === "sway" || element.action === "rustle"
          ? Math.sin(time * 1.2 + index) * 3
          : 0;
        const motionPhase = time * (element.action === "run" ? 3.8 : 2.2) + index;
        const travel = ["fly", "walk", "run", "swim"].includes(element.action)
          ? Math.sin(motionPhase) * (element.action === "run" ? 72 : 44)
          : 0;
        const lift = element.action === "fly"
          ? Math.sin(motionPhase) * 26
          : element.action === "hop"
            ? Math.abs(Math.sin(motionPhase)) * 30
            : 0;
        const visibleOpacity = element.position === "background" ? 0.72 : 0.92;

        if (element.kind === "tree") {
          return (
            <g
              key={`${element.kind}-${index}`}
              transform={`translate(${x} 1380) scale(${scale}) rotate(${sway})`}
              opacity={visibleOpacity}
            >
              <rect x="-24" y="-250" width="48" height="270" rx="14" fill="#62442f" />
              <path d="M0 -490 L-170 -210 L170 -210 Z" fill="#285841" />
              <path d="M0 -405 L-140 -145 L140 -145 Z" fill="#34734c" />
              <path d="M0 -320 L-108 -80 L108 -80 Z" fill="#43865a" />
            </g>
          );
        }
        if (element.kind === "mountain") {
          return (
            <g key={`${element.kind}-${index}`} opacity={visibleOpacity}>
              <path d={`M${x - 250} 1310 L${x} 870 L${x + 250} 1310 Z`} fill="#536679" />
              <path d={`M${x - 85} 1020 L${x} 870 L${x + 82} 1016 L${x + 20} 992 L${x} 1020 Z`} fill="#dce7e7" />
            </g>
          );
        }
        if (element.kind === "water") {
          const waterWidth = /ocean|sea|river|waterfall/i.test(element.label) ? 1080 : 520;
          const waterHalfWidth = waterWidth / 2;
          return (
            <g key={`${element.kind}-${index}`} opacity={visibleOpacity}>
              <path d={`M${x - waterHalfWidth} 1365 Q${x - waterHalfWidth / 2} 1325 ${x} 1365 T${x + waterHalfWidth} 1365 L${x + waterHalfWidth} 1450 L${x - waterHalfWidth} 1450 Z`} fill="#327c91" />
              <path d={`M${x - waterHalfWidth + 40} 1388 Q${x - 85} 1368 ${x} 1388 T${x + waterHalfWidth - 40} 1388`} fill="none" stroke="#a9e3dd" strokeWidth="8" opacity=".65" />
              <path d={`M${x - waterHalfWidth + 65} 1420 Q${x - 65} 1402 ${x} 1420 T${x + waterHalfWidth - 65} 1420`} fill="none" stroke="#a9e3dd" strokeWidth="6" opacity=".45" />
            </g>
          );
        }
        if (element.kind === "animal") {
          const label = String(element.label || "Animal");
          const animal = label.toLowerCase();
          const animalColor = /fox|deer|lion|tiger|squirrel/.test(animal) ? "#c5824e" : "#b8a078";
          const isBird = /bird|owl|parrot|duck/.test(animal);
          const isFish = /fish|turtle/.test(animal);
          const animalBaseY = element.action === "swim" ? 1390 : 1375;
          return (
            <g
              key={`${element.kind}-${index}`}
              transform={`translate(${x + travel} ${animalBaseY - lift}) scale(${scale})`}
              opacity={visibleOpacity}
            >
              {isFish ? (
                <>
                  <ellipse cx="0" cy="-35" rx="62" ry="33" fill="#59a9a8" />
                  <path d="M-56 -35 L-100 -68 L-100 -2 Z" fill="#438889" />
                  <circle cx="37" cy="-44" r="5" fill="#182532" />
                </>
              ) : (
                <>
                  <ellipse cx="0" cy="-40" rx={isBird ? 46 : 62} ry={isBird ? 28 : 34} fill={animalColor} />
                  <circle cx={isBird ? 38 : 54} cy="-66" r={isBird ? 21 : 25} fill={animalColor} />
                  <path d={isBird ? "M52 -68 L78 -60 L53 -54 Z" : "M43 -85 L48 -112 L61 -83 Z"} fill="#8f623e" />
                  {isBird ? (
                    <path d={`M-5 -54 Q22 -88 32 -41 Q8 -25 -5 -54`} fill="#e1c98f" />
                  ) : (
                    <>
                      <path d="M-60 -42 Q-105 -62 -99 -94" fill="none" stroke={animalColor} strokeWidth="10" strokeLinecap="round" />
                      <line x1="-38" y1="-18" x2="-43" y2="10" stroke={animalColor} strokeWidth="12" strokeLinecap="round" />
                      <line x1="30" y1="-18" x2="35" y2="10" stroke={animalColor} strokeWidth="12" strokeLinecap="round" />
                    </>
                  )}
                  <circle cx={isBird ? 44 : 63} cy="-70" r="4" fill="#182532" />
                </>
              )}
              <text x="0" y="44" textAnchor="middle" fill="white" fontSize="23" fontWeight="700" stroke="#182532" strokeWidth="4" paintOrder="stroke">
                {label}
              </text>
            </g>
          );
        }
        if (element.kind === "flower" || element.kind === "plant") {
          return (
            <g key={`${element.kind}-${index}`} transform={`translate(${x} 1390) scale(${scale}) rotate(${sway})`} opacity={visibleOpacity}>
              <path d="M0 0 Q-8 -70 0 -140" fill="none" stroke="#4d9656" strokeWidth="12" />
              <path d="M0 -52 Q-55 -95 -70 -48 Q-34 -30 0 -52 M0 -82 Q55 -122 72 -78 Q37 -61 0 -82" fill="#58a861" />
              {element.kind === "flower" ? (
                <>
                  <circle cx="0" cy="-150" r="24" fill="#f3c86c" />
                  <circle cx="-24" cy="-150" r="17" fill="#e98794" />
                  <circle cx="24" cy="-150" r="17" fill="#e98794" />
                  <circle cx="0" cy="-174" r="17" fill="#e98794" />
                  <circle cx="0" cy="-126" r="17" fill="#e98794" />
                </>
              ) : null}
            </g>
          );
        }
        if (element.kind === "rock") {
          return <path key={`${element.kind}-${index}`} d={`M${x - 74} 1390 Q${x - 60} 1320 ${x} 1334 Q${x + 68} 1324 ${x + 85} 1390 Z`} fill="#69727c" opacity={visibleOpacity} />;
        }
        if (element.kind === "cloud") {
          return (
            <g key={`${element.kind}-${index}`} transform={`translate(${x} 360)`} fill="#e4edf0" opacity={visibleOpacity}>
              <circle cx="-42" cy="0" r="40" /><circle cx="0" cy="-18" r="55" /><circle cx="52" cy="5" r="38" />
            </g>
          );
        }
        if (element.kind === "sun" || element.kind === "moon") {
          return <circle key={`${element.kind}-${index}`} cx={x} cy="310" r="72" fill={element.kind === "sun" ? "#ffd889" : "#e4e9ec"} opacity={visibleOpacity} />;
        }
        if (element.kind === "stars") {
          return (
            <g key={`${element.kind}-${index}`} fill="#fff1b7" opacity={visibleOpacity}>
              {[[-90, -35], [0, 20], [84, -55], [42, 70], [-55, 96]].map(([dx, dy]) => (
                <path key={`${dx}-${dy}`} d={`M${x + dx} ${340 + dy - 14} l4 10 10 4 -10 4 -4 10 -4 -10 -10 -4 10 -4 Z`} />
              ))}
            </g>
          );
        }
        if (element.kind === "building") {
          return (
            <g key={`${element.kind}-${index}`} transform={`translate(${x} 1370)`} opacity={visibleOpacity}>
              <rect x="-150" y="-250" width="300" height="250" fill="#795a50" />
              <path d="M-180 -250 L0 -390 L180 -250 Z" fill="#b46f58" />
              <rect x="-28" y="-115" width="56" height="115" fill="#3c3540" />
              <rect x="-110" y="-200" width="48" height="58" fill="#f3d996" />
              <rect x="62" y="-200" width="48" height="58" fill="#f3d996" />
            </g>
          );
        }
        if (element.kind === "fence") {
          return (
            <g key={`${element.kind}-${index}`} transform={`translate(${x} 1370)`} stroke="#b48b61" strokeWidth="16" opacity={visibleOpacity}>
              <line x1="-180" y1="-115" x2="180" y2="-115" />
              <line x1="-180" y1="-45" x2="180" y2="-45" />
              {[-160, -80, 0, 80, 160].map((dx) => <line key={dx} x1={dx} y1="-165" x2={dx} y2="0" />)}
            </g>
          );
        }
        return null;
      })}
    </svg>
  );
}

function StickFigure({ name, index, count, time, motion, speaking, mouthStrength }) {
  const action = motion?.action || "idle";
  const intensity = clamp(Number(motion?.intensity ?? 1), 0, 2);
  const phase = motion?.synchronized ? 0 : index * 1.7;
  const cycle = time * (action === "run" ? 9 : 5) + phase;
  const stride = action === "walk" || action === "run" || action === "dance" || action === "fight"
    ? Math.sin(cycle) * intensity
    : 0;
  const dance = action === "dance";
  const talkingGesture = action === "talk" || action === "gesture" || speaking;
  const armLift = (dance
    ? 84 + Math.sin(cycle) * 35
    : action === "reach" || action === "celebrate" || action === "gesture"
      ? 105
      : action === "wave" || action === "point"
        ? 78
        : action === "hug"
          ? 38
          : talkingGesture
            ? 24 + Math.sin(cycle * 0.7) * 20
            : 0) * intensity;
  const bodyTilt = dance
    ? Math.sin(cycle * 0.5) * 0.12
    : action === "run" || action === "fight"
      ? 0.12
      : action === "react"
        ? Math.sin(cycle * 5) * 0.1
        : action === "turn"
          ? Math.sin(cycle * 0.65) * 0.2
      : 0;
  const jump = (action === "jump"
    ? Math.abs(Math.sin(motion.progress * Math.PI)) * 95
    : dance
      ? Math.abs(Math.sin(cycle)) * 30
      : 0) * intensity;
  const entrance = action === "enter" ? 1 - motion.progress : 0;
  const spread = count === 1 ? 0 : (index - (count - 1) / 2) * 250;
  const entranceOffset = entrance * (index % 2 ? 520 : -520);
  const travel = (action === "walk"
    ? Math.sin(cycle * 0.4) * 38
    : action === "run"
      ? Math.sin(cycle * 0.28) * 110
      : 0) * intensity;
  const leftArmX = action === "hug" ? 78 : action === "fight" ? 110 + stride * 48 : 47;
  const rightArmX = action === "point" ? 205 : action === "hug" ? 142 : action === "fight" ? 110 - stride * 48 : 170 + stride * 24;
  const leftArmY = armLift ? 157 - armLift : 231;
  const rightArmY = action === "wave"
    ? 75 + Math.sin(cycle * 1.7) * 22
    : action === "fight"
      ? 105 + Math.abs(stride) * 55
    : armLift
      ? 157 - armLift + (action === "dance" ? Math.cos(cycle) * 18 : 0)
      : 221 - Math.abs(stride) * 20;
  const mouthOpen = speaking && (
    typeof mouthStrength === "number"
      ? mouthStrength > 0.075
      : Math.sin(time * 15) > 0
  );
  const headTilt = action === "look"
    ? Math.sin(time * 0.8) * 8
    : action === "react"
      ? Math.sin(cycle * 5) * 9
      : action === "turn"
        ? Math.sin(cycle * 0.7) * 18
        : 0;

  return (
    <div
      style={{
        position: "absolute",
        left: "50%",
        bottom: 0,
        width: 260,
        height: 560,
        marginLeft: -130,
        transform: `translate(${spread + entranceOffset + travel}px, ${-300 - jump}px)`,
        textAlign: "center",
      }}
    >
      <svg viewBox="0 0 220 470" width="100%" height="100%" role="img" aria-label={name}>
        <g transform={`rotate(${bodyTilt * 57.3} 110 210)`}>
          <g transform={`rotate(${headTilt} 110 82)`}>
            <circle cx="110" cy="82" r="44" fill="#fff" stroke="#171717" strokeWidth="9" />
            <path d="M75 76 Q108 20 148 66" fill="none" stroke="#181923" strokeWidth="10" strokeLinecap="round" />
            <path
              d={mouthOpen ? "M96 105 Q110 118 124 105" : "M97 105 Q110 108 123 105"}
              fill="none"
              stroke="#171717"
              strokeWidth="5"
              strokeLinecap="round"
            />
          </g>
          <line x1="110" y1="126" x2="110" y2="285" stroke="#171717" strokeWidth="17" strokeLinecap="round" />
          <line x1="110" y1="157" x2={leftArmX} y2={leftArmY} stroke="#171717" strokeWidth="13" strokeLinecap="round" />
          <line
            x1="110"
            y1="157"
            x2={rightArmX}
            y2={rightArmY}
            stroke="#171717"
            strokeWidth="13"
            strokeLinecap="round"
          />
          <line
            x1="110"
            y1="285"
            x2={68 + stride * (action === "run" ? 45 : 30)}
            y2={action === "sit" ? 340 : 405}
            stroke="#171717"
            strokeWidth="15"
            strokeLinecap="round"
          />
          <line
            x1="110"
            y1="285"
            x2={152 - stride * (action === "run" ? 45 : 30)}
            y2={action === "sit" ? 340 : 405}
            stroke="#171717"
            strokeWidth="15"
            strokeLinecap="round"
          />
          <ellipse cx="110" cy="450" rx="68" ry="12"           fill="rgba(0,0,0,.18)" />
        </g>
      </svg>
      <div
        style={{
          marginTop: -7,
          color: "#171717",
          fontSize: 28,
          fontWeight: 700,
          textShadow: "0 1px 3px rgba(255,255,255,.85)",
          background: "rgba(255,255,255,.82)",
          borderRadius: 8,
          padding: "3px 10px",
          display: "inline-block",
        }}
      >
        {name}
      </div>
    </div>
  );
}

function StickWorld({ scene, sceneIndex, palette, time, duration, audioCues }) {
  const characters = (scene.characters || []).slice(0, 3);
  const cast = characters.length ? characters : ["Narrator"];
  const motionCues = timedMotionCues(scene, audioCues, duration);
  const speech = activeSpeech(audioCues, time);
  return (
    <div style={{ position: "absolute", inset: 0, overflow: "hidden" }}>
      <div
        style={{
          position: "absolute",
          inset: "0 0 37%",
          background: `radial-gradient(ellipse at 50% 34%, ${palette.glow} 0%, transparent 42%), linear-gradient(180deg, ${palette.sky}, #263246)`,
        }}
      />
      <div
        style={{
          position: "absolute",
          left: "-10%",
          right: "-10%",
          bottom: "29%",
          height: "18%",
          borderRadius: "50%",
          background: `linear-gradient(180deg, ${palette.ground}, #101c25)`,
        }}
      />
      <div
        style={{
          position: "absolute",
          left: "12%",
          right: "12%",
          bottom: "34%",
          height: 7,
          opacity: 0.35,
          background: `linear-gradient(90deg, transparent, ${palette.accent}, transparent)`,
          transform: `translateY(${Math.sin(time * 0.7) * 8}px)`,
        }}
      />
      <EnvironmentDecor2D scene={scene} time={time} />
      {cast.map((character, index) => (
        <StickFigure
          key={`${character}-${index}`}
          name={character}
          index={index}
          count={cast.length}
          time={time}
          motion={motionForCharacter(motionCues, character, time)}
          speaking={speech?.speaker.toLocaleLowerCase() === character.toLocaleLowerCase()}
          mouthStrength={speech?.speaker.toLocaleLowerCase() === character.toLocaleLowerCase() ? speech.mouth_strength : 0}
        />
      ))}
    </div>
  );
}

class ImportedModelErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  render() {
    return this.state.hasError ? this.props.fallback : this.props.children;
  }
}

function ImportedCharacter3D({
  modelFile,
  position,
  rotation,
  time,
  motionAction,
  motionIntensity = 1,
  speaking = false,
  mouthStrength = 0,
}) {
  const gltf = useLoader(GLTFLoader, staticFile(modelFile));
  const model = React.useMemo(() => cloneSkeleton(gltf.scene), [gltf.scene]);
  const placement = React.useMemo(() => {
    const bounds = new Box3().setFromObject(model);
    const size = bounds.getSize(new Vector3());
    const center = bounds.getCenter(new Vector3());
    const scale = size.y > 0.001 ? 2.8 / size.y : 1;
    return {
      scale,
      position: [-center.x * scale, -bounds.min.y * scale, -center.z * scale],
    };
  }, [model]);
  const mixer = React.useMemo(() => new AnimationMixer(model), [model]);
  const mouthRig = React.useMemo(() => {
    const morphTargets = [];
    const jawBones = [];
    model.traverse((object) => {
      const dictionary = object.morphTargetDictionary;
      const influences = object.morphTargetInfluences;
      if (dictionary && influences) {
        const match = Object.entries(dictionary).find(([targetName]) =>
          /(?:mouth|jaw)[ _-]*(?:open|wide|aa|ah)|viseme[ _-]*(?:aa|ah|open)/i.test(targetName),
        );
        if (match && Number.isInteger(match[1])) {
          morphTargets.push({ mesh: object, index: match[1] });
        }
      }
      if (object.isBone && /(?:jaw|mandible)/i.test(object.name || "")) {
        jawBones.push({ bone: object, baseRotationX: object.rotation.x });
      }
    });
    return { morphTargets, jawBones };
  }, [model]);
  const animationClip = React.useMemo(() => {
    const clips = Array.isArray(gltf.animations) ? gltf.animations : [];
    if (!clips.length) return null;
    const preferredName = String(motionAction || "idle").toLowerCase();
    const alias = {
      idle: ["idle", "stand", "rest"],
      walk: ["walk", "walking"],
      run: ["run", "running"],
      dance: ["dance", "dancing"],
      fight: ["fight", "punch", "attack"],
      talk: ["talk", "speak", "talking"],
      wave: ["wave", "waving"],
      jump: ["jump", "jumping"],
      celebrate: ["celebrate", "cheer"],
    }[preferredName] || [preferredName];
    return clips.find((clip) => alias.some((name) => clip.name.toLowerCase().includes(name)))
      || clips[0];
  }, [gltf.animations, motionAction]);

  React.useEffect(() => {
    mixer.stopAllAction();
    if (animationClip) {
      mixer.clipAction(animationClip).reset().play();
    }
    return () => mixer.stopAllAction();
  }, [mixer, animationClip]);

  useFrame(() => {
    if (animationClip) {
      const duration = Math.max(0.001, animationClip.duration);
      const normalizedIntensity = Number.isFinite(Number(motionIntensity))
        ? clamp(Number(motionIntensity), 0, 2)
        : 1;
      const playbackTime = Math.max(0, time) * normalizedIntensity;
      mixer.setTime(((playbackTime % duration) + duration) % duration);
    }
    // Prefer recognizable facial morph targets. If the GLB has no compatible
    // mouth shape, use a modest jaw-bone rotation when a jaw/mandible bone exists.
    const strength = speaking ? clamp(Number(mouthStrength) || 0, 0, 1) : 0;
    if (mouthRig.morphTargets.length) {
      for (const target of mouthRig.morphTargets) {
        target.mesh.morphTargetInfluences[target.index] = strength;
      }
    } else {
      for (const item of mouthRig.jawBones) {
        item.bone.rotation.x = item.baseRotationX + strength * 0.18;
      }
    }
  });

  return (
    <group position={position} rotation={rotation}>
      <primitive object={model} position={placement.position} scale={placement.scale} />
    </group>
  );
}

function Character3D({
  name,
  index,
  count,
  time,
  color,
  motion,
  speaking,
  mouthStrength,
  modelFile,
}) {
  const intensity = clamp(Number(motion?.intensity ?? 1), 0, 2);
  const normalizedName = String(name || "").toLowerCase();
  const isPanda = /panda|pappu/.test(normalizedName);
  const isTiger = /tiger|seth/.test(normalizedName);
  const headColor = isPanda ? "#f5f2eb" : isTiger ? "#e8993e" : "#f0c7a2";
  const outfitColor = isPanda ? "#2f88d6" : isTiger ? "#a92f35" : color;
  const bodyColor = isPanda ? "#f5f2eb" : isTiger ? "#df8733" : color;
  const limbColor = outfitColor;
  const trouserColor = isPanda ? "#d4a33d" : isTiger ? "#303039" : "#262b39";
  const action = motion?.action || "idle";
  const phase = motion?.synchronized ? 0 : index * 1.6;
  const cycle = time * (action === "run" ? 9 : 5) + phase;
  const movement = ["walk", "run", "dance", "fight"].includes(action);
  const step = movement ? Math.sin(cycle) * intensity : Math.sin(time * 1.6 + phase) * 0.08;
  const x = count === 1 ? 0 : (index - (count - 1) / 2) * 2.35;
  const progress = motion?.progress || 0;
  const reaction = action === "react" ? Math.sin(cycle * 5) * 0.06 : 0;
  const travel = (action === "enter"
    ? (index % 2 ? 1 : -1) * (1 - progress) * 5
    : action === "walk"
      ? Math.sin(cycle * 0.4) * 0.4
      : action === "run"
        ? Math.sin(cycle * 0.28) * 1.1
        : 0) * intensity;
  const jump = (action === "jump"
    ? Math.abs(Math.sin(progress * Math.PI)) * 1.4
    : action === "dance"
      ? Math.abs(Math.sin(cycle)) * 0.45
      : 0) * intensity;
  const bodyTilt = action === "dance"
    ? Math.sin(cycle * 0.5) * 0.2
    : action === "run" || action === "fight"
      ? 0.16
      : action === "turn"
        ? Math.sin(cycle * 0.7) * 0.24
        : reaction;
  const armLift = (action === "dance" || action === "celebrate" || action === "gesture"
    ? 1.05 + Math.sin(cycle) * 0.35
    : action === "reach" || action === "point" || action === "wave" || action === "hug"
      ? 0.9
      : action === "fight"
        ? 0.75 + Math.abs(step) * 0.45
      : action === "talk" || speaking
        ? 0.35 + Math.sin(cycle * 0.7) * 0.2
        : 0.32) * intensity;
  const armWave = action === "wave"
    ? Math.sin(cycle * 1.8) * 0.45
    : action === "fight"
      ? Math.sin(cycle * 1.8) * 0.4
      : 0;

  if (modelFile) {
    const proceduralFallback = (
      <Character3D
        name={name}
        index={index}
        count={count}
        time={time}
        color={color}
        motion={motion}
        speaking={speaking}
        mouthStrength={mouthStrength}
      />
    );
    return (
      <ImportedModelErrorBoundary key={modelFile} fallback={proceduralFallback}>
        <React.Suspense fallback={proceduralFallback}>
          <ImportedCharacter3D
            modelFile={modelFile}
            position={[x + travel, -2.05 + jump, 0]}
            rotation={[0, 0, bodyTilt]}
            time={time}
            motionAction={action}
            motionIntensity={intensity}
            speaking={speaking}
            mouthStrength={mouthStrength}
          />
        </React.Suspense>
      </ImportedModelErrorBoundary>
    );
  }

  return (
    <group position={[x + travel, -0.5 + jump, 0]} rotation={[0, 0, bodyTilt]}>
      <mesh position={[0, 1.65, 0]} castShadow>
        <sphereGeometry args={[0.46, 28, 24]} />
        <meshStandardMaterial color={headColor} roughness={0.82} />
      </mesh>
      <mesh position={[0, 0.55, 0]} castShadow>
        <capsuleGeometry args={[0.35, 0.95, 6, 12]} />
        <meshStandardMaterial color={bodyColor} roughness={0.72} />
      </mesh>
      {isPanda || isTiger ? (
        <mesh position={[0, 0.57, 0.015]} castShadow>
          <capsuleGeometry args={[0.365, 0.69, 7, 14]} />
          <meshStandardMaterial color={outfitColor} roughness={0.9} />
        </mesh>
      ) : null}
      {isTiger ? (
        <mesh position={[0.46, -0.05, -0.12]} rotation={[0, 0, -0.72]} castShadow>
          <capsuleGeometry args={[0.075, 0.75, 5, 9]} />
          <meshStandardMaterial color="#df8733" roughness={0.82} />
        </mesh>
      ) : null}
      {isPanda || isTiger ? (
        <>
          <mesh position={[-0.31, 2.02, 0]} scale={[0.72, 0.72, 0.55]} castShadow>
            <sphereGeometry args={[0.22, 18, 14]} />
            <meshStandardMaterial color={isPanda ? "#222329" : "#d77c2c"} roughness={0.85} />
          </mesh>
          <mesh position={[0.31, 2.02, 0]} scale={[0.72, 0.72, 0.55]} castShadow>
            <sphereGeometry args={[0.22, 18, 14]} />
            <meshStandardMaterial color={isPanda ? "#222329" : "#d77c2c"} roughness={0.85} />
          </mesh>
          <mesh position={[-0.16, 1.73, 0.385]} scale={[0.17, 0.22, 0.055]}>
            <sphereGeometry args={[1, 18, 14]} />
            <meshStandardMaterial color={isPanda ? "#222329" : "#fff7e9"} />
          </mesh>
          <mesh position={[0.16, 1.73, 0.385]} scale={[0.17, 0.22, 0.055]}>
            <sphereGeometry args={[1, 18, 14]} />
            <meshStandardMaterial color={isPanda ? "#222329" : "#fff7e9"} />
          </mesh>
          <mesh position={[0, 1.49, 0.405]} scale={[0.22, 0.14, 0.09]}>
            <sphereGeometry args={[1, 18, 14]} />
            <meshStandardMaterial color={isPanda ? "#eee9df" : "#fff0dc"} />
          </mesh>
          <mesh position={[0, 1.53, 0.485]} scale={[0.075, 0.05, 0.04]}>
            <sphereGeometry args={[1, 12, 10]} />
            <meshBasicMaterial color="#201b1c" />
          </mesh>
          {isTiger ? (
            <>
              <mesh position={[-0.12, 1.99, 0.26]} rotation={[0, 0, -0.35]} scale={[0.035, 0.2, 0.045]}>
                <sphereGeometry args={[1, 10, 8]} />
                <meshBasicMaterial color="#242027" />
              </mesh>
              <mesh position={[0.12, 1.99, 0.26]} rotation={[0, 0, 0.35]} scale={[0.035, 0.2, 0.045]}>
                <sphereGeometry args={[1, 10, 8]} />
                <meshBasicMaterial color="#242027" />
              </mesh>
              <mesh position={[-0.27, 1.45, 0.17]} rotation={[0, 0, -0.25]} scale={[0.04, 0.22, 0.06]}>
                <sphereGeometry args={[1, 10, 8]} />
                <meshBasicMaterial color="#242027" />
              </mesh>
              <mesh position={[0.27, 1.45, 0.17]} rotation={[0, 0, 0.25]} scale={[0.04, 0.22, 0.06]}>
                <sphereGeometry args={[1, 10, 8]} />
                <meshBasicMaterial color="#242027" />
              </mesh>
            </>
          ) : null}
        </>
      ) : null}
      <mesh position={[-0.48, 0.72, 0]} rotation={[0, 0, armLift + step * 0.22]} castShadow>
        <capsuleGeometry args={[0.12, 0.75, 4, 8]} />
        <meshStandardMaterial color={limbColor} roughness={0.8} />
      </mesh>
      <mesh position={[0.48, 0.72, 0]} rotation={[0, 0, -armLift - step * 0.22 + armWave]} castShadow>
        <capsuleGeometry args={[0.12, 0.75, 4, 8]} />
        <meshStandardMaterial color={limbColor} roughness={0.8} />
      </mesh>
      <mesh position={[-0.2, -0.35, 0]} rotation={[0, 0, step * 0.3]} castShadow>
        <capsuleGeometry args={[0.14, 0.72, 4, 8]} />
        <meshStandardMaterial color={trouserColor} roughness={0.85} />
      </mesh>
      <mesh position={[0.2, -0.35, 0]} rotation={[0, 0, -step * 0.3]} castShadow>
        <capsuleGeometry args={[0.14, 0.72, 4, 8]} />
        <meshStandardMaterial color={trouserColor} roughness={0.85} />
      </mesh>
      <mesh position={[0, 2.13, 0]}>
        <sphereGeometry args={[0.42, 16, 10, 0, Math.PI * 2, 0, Math.PI * 0.48]} />
        <meshStandardMaterial color="#26212b" roughness={0.9} />
      </mesh>
      {speaking ? (
        <mesh
          position={[0, 1.58, 0.39]}
          scale={[
            0.09,
            0.035 + (typeof mouthStrength === "number" ? mouthStrength : Math.abs(Math.sin(time * 15))) * 0.11,
            0.035,
          ]}
        >
          <sphereGeometry args={[1, 10, 8]} />
          <meshBasicMaterial color="#23191b" />
        </mesh>
      ) : null}
      <mesh position={[0, -0.95, 0]} rotation={[-Math.PI / 2, 0, 0]} receiveShadow>
        <circleGeometry args={[0.58, 24]} />
        <meshBasicMaterial color="#111723" transparent opacity={0.28} />
      </mesh>
    </group>
  );
}

function EnvironmentDecor3D({ elements, time, palette }) {
  return (
    <group>
      {elements.map((element, index) => {
        const sameKindCount = elements.filter((item) => item.kind === element.kind).length;
        const sameKindIndex = elements.slice(0, index).filter((item) => item.kind === element.kind).length;
        const x = environmentPosition(element.position, sameKindIndex, sameKindCount, true, element.kind);
        const phase = time * (element.action === "run" ? 3.8 : 2.2) + index;
        const sway = element.action === "sway" || element.action === "rustle"
          ? Math.sin(phase) * 0.06
          : 0;
        if (element.kind === "tree") {
          return (
            <group key={`${element.kind}-${index}`} position={[x, -2.05, -5]} rotation={[0, 0, sway]} scale={0.68}>
              <mesh position={[0, 1.15, 0]}>
                <cylinderGeometry args={[0.18, 0.28, 2.3, 8]} />
                <meshStandardMaterial color="#62442f" roughness={1} />
              </mesh>
              <mesh position={[0, 2.5, 0]}>
                <coneGeometry args={[1.1, 2.2, 7]} />
                <meshStandardMaterial color="#285841" roughness={0.9} />
              </mesh>
              <mesh position={[0, 3.25, 0]}>
                <coneGeometry args={[0.82, 1.8, 7]} />
                <meshStandardMaterial color="#43865a" roughness={0.9} />
              </mesh>
            </group>
          );
        }
        if (element.kind === "animal") {
          const travel = ["fly", "walk", "run", "swim"].includes(element.action)
            ? Math.sin(phase) * (element.action === "run" ? 0.8 : 0.45)
            : 0;
          const lift = element.action === "fly"
            ? Math.sin(phase) * 0.25
            : element.action === "hop"
              ? Math.abs(Math.sin(phase)) * 0.35
              : 0;
          const bird = /bird|owl|parrot|duck/i.test(element.label);
          const fish = /fish|turtle/i.test(element.label);
          return (
            <group key={`${element.kind}-${index}`} position={[x + travel, -1.65 + lift, 1]} scale={element.position === "background" ? 0.5 : 0.8}>
              <mesh scale={bird ? [0.45, 0.32, 0.35] : fish ? [0.7, 0.4, 0.35] : [0.72, 0.43, 0.42]}>
                <sphereGeometry args={[1, 14, 12]} />
                <meshStandardMaterial color={bird ? "#c6a85f" : fish ? "#59a9a8" : "#b88a5a"} roughness={0.88} />
              </mesh>
              <mesh position={[bird ? 0.36 : 0.58, 0.2, 0]} scale={[0.32, 0.32, 0.3]}>
                <sphereGeometry args={[1, 12, 10]} />
                <meshStandardMaterial color={bird ? "#c6a85f" : "#b88a5a"} roughness={0.88} />
              </mesh>
              {bird ? (
                <mesh position={[0, 0.28, 0.28]} rotation={[0, 0, Math.sin(phase * 2) * 0.35]}>
                  <capsuleGeometry args={[0.09, 0.45, 4, 8]} />
                  <meshStandardMaterial color="#e1c98f" roughness={0.8} />
                </mesh>
              ) : fish ? (
                <mesh position={[-0.8, 0, 0]} rotation={[0, 0, Math.sin(phase) * 0.15]}>
                  <coneGeometry args={[0.35, 0.5, 3]} />
                  <meshStandardMaterial color="#438889" roughness={0.8} />
                </mesh>
              ) : (
                <>
                  {[-0.4, 0.4].map((leg) => (
                    <mesh key={leg} position={[leg, -0.5, 0]} scale={[0.1, 0.36, 0.1]}>
                      <capsuleGeometry args={[0.5, 1, 4, 8]} />
                      <meshStandardMaterial color="#8f623e" roughness={0.9} />
                    </mesh>
                  ))}
                  <mesh position={[-0.74, 0.08, 0]} rotation={[0, 0, Math.sin(phase) * 0.2]}>
                    <capsuleGeometry args={[0.07, 0.42, 4, 8]} />
                    <meshStandardMaterial color="#8f623e" roughness={0.9} />
                  </mesh>
                </>
              )}
            </group>
          );
        }
        if (element.kind === "mountain") {
          return (
            <mesh key={`${element.kind}-${index}`} position={[x, -0.85, -4.5]}>
              <coneGeometry args={[2.3, 3.1, 5]} />
              <meshStandardMaterial color="#536679" roughness={1} />
            </mesh>
          );
        }
        if (element.kind === "water") {
          const panoramicWater = /ocean|sea|river|waterfall/i.test(element.label);
          return (
            <mesh key={`${element.kind}-${index}`} position={[panoramicWater ? 0 : x + 1.2, -1.98, -2.3]} rotation={[-Math.PI / 2, 0, 0]} scale={[1.8, 1, 1]}>
              <circleGeometry args={[panoramicWater ? 5 : 0.95, 28]} />
              <meshStandardMaterial color="#327c91" transparent opacity={0.8} roughness={0.35} />
            </mesh>
          );
        }
        if (element.kind === "rock") {
          return (
            <mesh key={`${element.kind}-${index}`} position={[x, -1.65, -1.5]} scale={[0.8, 0.48, 0.6]}>
              <icosahedronGeometry args={[0.65, 0]} />
              <meshStandardMaterial color="#69727c" roughness={1} />
            </mesh>
          );
        }
        if (element.kind === "plant" || element.kind === "flower") {
          return (
            <group key={`${element.kind}-${index}`} position={[x, -2.05, -1.4]} rotation={[0, 0, sway]}>
              <mesh position={[0, 0.55, 0]}>
                <cylinderGeometry args={[0.035, 0.06, 1.1, 6]} />
                <meshStandardMaterial color="#4d9656" />
              </mesh>
              <mesh position={[0, 1.15, 0]}>
                <sphereGeometry args={[0.23, 12, 10]} />
                <meshStandardMaterial color={element.kind === "flower" ? "#e98794" : "#58a861"} />
              </mesh>
            </group>
          );
        }
        if (element.kind === "sun" || element.kind === "moon") {
          return (
            <mesh key={`${element.kind}-${index}`} position={[x, 3.5, -4.5]}>
              <sphereGeometry args={[0.24, 16, 12]} />
              <meshStandardMaterial color={element.kind === "sun" ? "#ffd889" : "#e4e9ec"} emissive={palette.glow} emissiveIntensity={0.25} />
            </mesh>
          );
        }
        if (element.kind === "cloud") {
          return (
            <group key={`${element.kind}-${index}`} position={[x, 2.4, -3.5]}>
              <mesh position={[-0.38, 0, 0]}><sphereGeometry args={[0.36, 12, 10]} /><meshStandardMaterial color="#e4edf0" /></mesh>
              <mesh><sphereGeometry args={[0.5, 12, 10]} /><meshStandardMaterial color="#e4edf0" /></mesh>
              <mesh position={[0.42, -0.04, 0]}><sphereGeometry args={[0.34, 12, 10]} /><meshStandardMaterial color="#e4edf0" /></mesh>
            </group>
          );
        }
        if (element.kind === "building") {
          return (
            <group key={`${element.kind}-${index}`} position={[x, -2.05, -3.2]}>
              <mesh position={[0, 1.15, 0]}><boxGeometry args={[2.8, 2.3, 1.2]} /><meshStandardMaterial color="#795a50" /></mesh>
              <mesh position={[0, 2.55, 0]}><coneGeometry args={[1.9, 1.2, 4]} /><meshStandardMaterial color="#b46f58" /></mesh>
              <mesh position={[0, 0.55, 0.62]}><boxGeometry args={[0.48, 1.1, 0.08]} /><meshStandardMaterial color="#3c3540" /></mesh>
            </group>
          );
        }
        if (element.kind === "fence") {
          return (
            <group key={`${element.kind}-${index}`} position={[x, -1.65, -1.6]}>
              {[-1.3, -0.65, 0, 0.65, 1.3].map((dx) => (
                <mesh key={dx} position={[dx, 0, 0]}><boxGeometry args={[0.1, 1.2, 0.1]} /><meshStandardMaterial color="#b48b61" /></mesh>
              ))}
              <mesh position={[0, 0.35, 0]}><boxGeometry args={[2.8, 0.12, 0.12]} /><meshStandardMaterial color="#b48b61" /></mesh>
              <mesh position={[0, -0.2, 0]}><boxGeometry args={[2.8, 0.12, 0.12]} /><meshStandardMaterial color="#b48b61" /></mesh>
            </group>
          );
        }
        if (element.kind === "stars") {
          return (
            <group key={`${element.kind}-${index}`} position={[x, 2.4, -3.2]}>
              {[-1.5, -0.7, 0.2, 1, 1.7].map((dx, starIndex) => (
                <mesh key={dx} position={[dx, (starIndex % 2) * 0.8, 0]}>
                  <sphereGeometry args={[0.06, 8, 6]} />
                  <meshBasicMaterial color="#fff1b7" />
                </mesh>
              ))}
            </group>
          );
        }
        return null;
      })}
    </group>
  );
}

function ThreeWorld({ scene, palette, time, duration, audioCues, characterModels = {} }) {
  const characters = (scene.characters || []).slice(0, 3);
  const cast = characters.length ? characters : ["Narrator"];
  const environmentElements = environmentElementsFor(scene);
  const motionCues = timedMotionCues(scene, audioCues, duration);
  const speech = activeSpeech(audioCues, time);
  return (
    <ThreeCanvas
      width={1080}
      height={1920}
      camera={{ fov: 36, position: [0, 2.3, 11] }}
      style={{ position: "absolute", inset: 0, background: "transparent" }}
      gl={{ alpha: true, antialias: true, preserveDrawingBuffer: true }}
    >
      <ambientLight intensity={1.35} />
      <directionalLight position={[-4, 8, 7]} intensity={3} castShadow />
      <pointLight position={[4, 4, 2]} intensity={1.1} color={palette.glow} />
      <mesh position={[0, -2.05, 0]} rotation={[-Math.PI / 2, 0, 0]} receiveShadow>
        <planeGeometry args={[24, 24]} />
        <meshStandardMaterial color={palette.ground} roughness={0.92} />
      </mesh>
      <mesh position={[0, -1.65, -3]}>
        <boxGeometry args={[16, 0.8, 0.4]} />
        <meshStandardMaterial color={palette.sky} roughness={1} />
      </mesh>
      <EnvironmentDecor3D elements={environmentElements} time={time} palette={palette} />
      {cast.map((character, index) => (
        <Character3D
          key={`${character}-${index}`}
          name={character}
          index={index}
          count={cast.length}
          time={time}
          color={palette.accent}
          motion={motionForCharacter(motionCues, character, time)}
          speaking={speech?.speaker.toLocaleLowerCase() === character.toLocaleLowerCase()}
          mouthStrength={speech?.speaker.toLocaleLowerCase() === character.toLocaleLowerCase() ? speech.mouth_strength : 0}
          modelFile={Object.entries(characterModels).find(
            ([characterName]) => characterName.toLocaleLowerCase() === character.toLocaleLowerCase(),
          )?.[1]}
        />
      ))}
    </ThreeCanvas>
  );
}

function Subtitle({ audioCues, time, captionStyle = "standard" }) {
  const line = activeSpeech(audioCues, time);
  if (!line || captionStyle === "none") return null;
  const elapsed = Math.max(0, time - line.start_seconds);
  const cueProgress = Math.min(1, elapsed / Math.max(0.1, line.duration_seconds));
  const kineticScale = captionStyle === "kinetic"
    ? 0.96 + Math.sin(Math.min(1, cueProgress * 5) * Math.PI) * 0.04
    : 1;
  const minimal = captionStyle === "minimal";

  return (
    <div
      style={{
        position: "absolute",
        left: 90,
        right: 90,
        bottom: 105,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: minimal ? 3 : 6,
        textAlign: "center",
        fontFamily: '"Nirmala UI", "Segoe UI", Arial, sans-serif',
        textShadow: "0 3px 14px rgba(0,0,0,.9)",
        transform: `scale(${kineticScale})`,
        zIndex: 7,
      }}
    >
      {line.speaker && !minimal ? (
        <span
          style={{
            padding: "5px 13px",
            borderRadius: 999,
            background: "rgba(200,244,119,.95)",
            color: "#171b10",
            fontSize: 19,
            fontWeight: 800,
            textShadow: "none",
          }}
        >
          {line.speaker}
        </span>
      ) : null}
      <span
        style={{
          maxWidth: 860,
          padding: minimal ? "4px 0" : "10px 18px",
          borderRadius: minimal ? 0 : 10,
          background: minimal ? "rgba(7,9,15,.22)" : "rgba(7,9,15,.82)",
          color: "white",
          fontSize: minimal ? (line.is_narration ? 27 : 32) : (line.is_narration ? 32 : 38),
          fontWeight: 700,
          lineHeight: 1.18,
          overflowWrap: "break-word",
        }}
      >
        {line.text}
      </span>
    </div>
  );
}

function StoryScene({
  scene,
  index,
  sceneCount,
  animationStyle,
  title,
  audioCues,
  characterModels,
  referenceProfile,
}) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const time = frame / fps;
  const duration = Math.max(0.1, Number(scene.duration_seconds) || 0.1);
  const palette = paletteFor(scene, index);
  const editing = scene.editing || {};
  const captionStyle = referenceProfile?.caption_style || "standard";
  const colorFilter = REFERENCE_COLOR_FILTERS[referenceProfile?.color_treatment] || "none";
  const transition = editing.transition_in || "fade";
  const fade = transition === "fade" ? Math.min(0.35, duration / 4) : 0;
  const opacity = fade
    ? interpolate(time, [0, fade, duration - fade, duration], [0, 1, 1, 0], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      })
    : 1;
  const cameraMotion = editing.camera_motion || "static";
  const targetZoom = Math.min(1.25, Math.max(1, Number(editing.zoom) || 1));
  const cameraZoom = cameraMotion === "pull_out"
    ? interpolate(time, [0, duration], [targetZoom, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
    : ["push_in", "slow_push_in"].includes(cameraMotion)
      ? interpolate(time, [0, duration], [1, targetZoom], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
      : targetZoom;
  const cameraX = cameraMotion === "pan_left"
    ? interpolate(time, [0, duration], [24, -24], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
    : cameraMotion === "pan_right"
      ? interpolate(time, [0, duration], [-24, 24], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
      : cameraMotion === "tracking"
        ? Math.sin(time * 1.1) * 12
        : 0;
  const cameraY = transition === "whip"
    ? interpolate(time, [0, Math.min(0.22, duration)], [42, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
    : 0;
  const videoTrimIn = Math.max(0, Number(scene.source_video_trim_in_seconds) || 0);
  const videoTrimOut = Math.max(videoTrimIn + 0.05, Number(scene.source_video_trim_out_seconds ?? scene.source_video_metadata?.duration_seconds ?? duration));
  const videoPlaybackRate = clamp(Number(scene.source_video_playback_rate) || 1, 0.25, 4);
  const videoSourceFrames = Math.max(1, Math.round((videoTrimOut - videoTrimIn) * fps));
  const videoAudioEnabled = Boolean(scene.source_video_audio_enabled && scene.source_video_metadata?.has_audio);
  const videoAudioFadeIn = Math.max(0, Number(scene.source_video_audio_fade_in_seconds) || 0);
  const videoAudioFadeOut = Math.max(0, Number(scene.source_video_audio_fade_out_seconds) || 0);
  const videoAudioFade = Math.min(
    videoAudioFadeIn > 0 ? clamp(time / videoAudioFadeIn, 0, 1) : 1,
    videoAudioFadeOut > 0 ? clamp((duration - time) / videoAudioFadeOut, 0, 1) : 1,
  );
  const videoAudioVolume = clamp(Number(scene.source_video_volume ?? 0.8), 0, 1) * videoAudioFade;
  const audioTrimIn = Math.max(0, Number(scene.source_audio_trim_in_seconds) || 0);
  const audioTrimOut = Math.max(audioTrimIn + 0.05, Number(scene.source_audio_trim_out_seconds ?? scene.source_audio_metadata?.duration_seconds ?? duration));
  const audioPlaybackRate = clamp(Number(scene.source_audio_playback_rate) || 1, 0.25, 4);
  const audioSourceFrames = Math.max(1, Math.round((audioTrimOut - audioTrimIn) * fps));
  const audioOffset = Math.max(0, Number(scene.source_audio_offset_seconds) || 0);
  const audioDuration = (audioTrimOut - audioTrimIn) / audioPlaybackRate;
  const audioFadeIn = Math.max(0, Number(scene.source_audio_fade_in_seconds) || 0);
  const audioFadeOut = Math.max(0, Number(scene.source_audio_fade_out_seconds) || 0);
  const audioElapsed = time - audioOffset;
  const audioFade = Math.min(
    audioFadeIn > 0 ? clamp(audioElapsed / audioFadeIn, 0, 1) : 1,
    audioFadeOut > 0 ? clamp((audioDuration - audioElapsed) / audioFadeOut, 0, 1) : 1,
  );
  const importedAudioVolume = clamp(Number(scene.source_audio_volume ?? 0.7), 0, 1) * audioFade;

  return (
    <AbsoluteFill
      style={{
        background: `linear-gradient(180deg, ${palette.sky} 0%, #20283a 55%, ${palette.ground} 100%)`,
        opacity,
        overflow: "hidden",
      }}
    >
      {audioCues.map((cue) => (
        <Sequence
          key={`${cue.scene_index}-${cue.dialogue_index}`}
          from={Math.round(cue.start_seconds * fps)}
          durationInFrames={Math.max(1, Math.ceil(cue.duration_seconds * fps))}
        >
          <Audio src={staticFile(cue.audio_file)} />
        </Sequence>
      ))}
      {scene.source_audio ? (
        <Sequence from={Math.round(audioOffset * fps)}>
          <Audio
            src={staticFile(scene.source_audio)}
            trimBefore={Math.round(audioTrimIn * fps)}
            durationInFrames={audioSourceFrames}
            playbackRate={audioPlaybackRate}
            volume={importedAudioVolume}
          />
        </Sequence>
      ) : null}
      <div
        style={{
          position: "absolute",
          top: 100,
          left: 62,
          right: 62,
          zIndex: 5,
          display: "flex",
          justifyContent: "space-between",
          alignItems: "flex-start",
          color: "white",
          fontFamily: '"Nirmala UI", "Segoe UI", Arial, sans-serif',
        }}
      >
        <div style={{ maxWidth: 820 }}>
          <div style={{ color: palette.accent, fontSize: 22, fontWeight: 800, letterSpacing: 4 }}>
            {title}
          </div>
          <div style={{ marginTop: 16, fontSize: 45, fontWeight: 800, lineHeight: 1.12 }}>
            {scene.title}
          </div>
          <div style={{ marginTop: 12, color: "rgba(255,255,255,.72)", fontSize: 24 }}>
            {scene.location}
          </div>
        </div>
        <div style={{ fontSize: 22, color: "rgba(255,255,255,.65)", letterSpacing: 2 }}>
          {String(index + 1).padStart(2, "0")} / {String(sceneCount).padStart(2, "0")}
        </div>
      </div>
      <div
        style={{
          position: "absolute",
          inset: 0,
          overflow: "hidden",
          transform: `translate3d(${cameraX}px, ${cameraY}px, 0) scale(${cameraZoom})`,
          transformOrigin: editing.shot_type === "insert" ? "50% 45%" : "50% 50%",
          filter: colorFilter,
        }}
      >
        {scene.source_video ? (
          <Sequence
            durationInFrames={videoSourceFrames}
            trimBefore={Math.round(videoTrimIn * fps)}
            playbackRate={videoPlaybackRate}
            loop
          >
            <OffthreadVideo
              src={staticFile(scene.source_video)}
              muted={!videoAudioEnabled}
              volume={videoAudioVolume}
              style={{
                position: "absolute",
                inset: 0,
                width: "100%",
                height: "100%",
                objectFit: scene.source_video_fit || "cover",
              }}
            />
          </Sequence>
        ) : animationStyle === "3d" ? (
          <ThreeWorld
            scene={scene}
            palette={palette}
            time={time}
            duration={duration}
            audioCues={audioCues}
            characterModels={characterModels}
          />
        ) : (
          <StickWorld
            scene={scene}
            sceneIndex={index}
            palette={palette}
            time={time}
            duration={duration}
            audioCues={audioCues}
          />
        )}
      </div>
      <Subtitle audioCues={audioCues} time={time} captionStyle={captionStyle} />
    </AbsoluteFill>
  );
}

export function StoryVideo({
  title,
  animation_style,
  scenes,
  audio_cues = [],
  background_music = null,
  background_music_volume = 0.16,
  character_models = {},
  reference_profile = {},
}) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const sceneOffsets = [];
  let sceneTime = 0;
  for (const scene of scenes) {
    sceneOffsets.push(sceneTime);
    sceneTime += Math.max(0.1, Number(scene.duration_seconds) || 0.1);
  }
  const time = frame / fps;
  const baseMusicVolume = Math.min(1, Math.max(0, Number(background_music_volume) || 0));
  let duckFactor = 1;
  for (const cue of audio_cues) {
    const sceneStart = sceneOffsets[cue.scene_index] || 0;
    const cueStart = sceneStart + Math.max(0, Number(cue.start_seconds) || 0);
    const cueEnd = cueStart + Math.max(0, Number(cue.duration_seconds) || 0);
    const fadeIn = 0.12;
    const fadeOut = 0.22;
    if (time >= cueStart && time < cueEnd) {
      duckFactor = Math.min(duckFactor, 0.34);
    } else if (time >= cueStart - fadeIn && time < cueStart) {
      const progress = (time - (cueStart - fadeIn)) / fadeIn;
      duckFactor = Math.min(duckFactor, 1 - progress * 0.66);
    } else if (time >= cueEnd && time < cueEnd + fadeOut) {
      const progress = (time - cueEnd) / fadeOut;
      duckFactor = Math.min(duckFactor, 0.34 + progress * 0.66);
    }
  }
  // Duck the background bed under imported SFX and enabled MP4 source audio too.
  for (const [index, scene] of scenes.entries()) {
    const sceneStart = sceneOffsets[index] || 0;
    const sceneEnd = sceneStart + Math.max(0, Number(scene.duration_seconds) || 0);
    const audioOffset = Math.max(0, Number(scene.source_audio_offset_seconds) || 0);
    const trimIn = Math.max(0, Number(scene.source_audio_trim_in_seconds) || 0);
    const trimOut = Number(scene.source_audio_trim_out_seconds ?? scene.source_audio_metadata?.duration_seconds ?? 0);
    const rate = clamp(Number(scene.source_audio_playback_rate) || 1, 0.25, 4);
    const audioEnd = sceneStart + audioOffset + Math.max(0, trimOut - trimIn) / rate;
    const hasVideoAudio = Boolean(scene.source_video && scene.source_video_audio_enabled && scene.source_video_metadata?.has_audio);
    if (scene.source_audio && time >= sceneStart + audioOffset && time < audioEnd) {
      duckFactor = Math.min(duckFactor, 0.42);
    }
    if (hasVideoAudio && time >= sceneStart && time < sceneEnd) {
      duckFactor = Math.min(duckFactor, 0.42);
    }
  }
  const effectiveMusicVolume = baseMusicVolume * duckFactor;
  let from = 0;
  const content = scenes.map((scene, index) => {
    const durationInFrames = Math.max(1, Math.ceil(Number(scene.duration_seconds) * fps));
    const sceneFrom = from;
    from += durationInFrames;
    const sceneAudioCues = audio_cues.filter((cue) => cue.scene_index === index);
    return (
      <Sequence key={`${scene.id || index}-${index}`} from={sceneFrom} durationInFrames={durationInFrames}>
        <StoryScene
          scene={scene}
          index={index}
          sceneCount={scenes.length}
          animationStyle={animation_style}
          title={title}
          audioCues={sceneAudioCues}
          characterModels={character_models}
          referenceProfile={reference_profile}
        />
      </Sequence>
    );
  });

  return (
    <AbsoluteFill style={{ backgroundColor: "#151a25" }}>
      {content}
      {background_music ? (
        <Audio
          src={staticFile(background_music)}
          volume={effectiveMusicVolume}
          loop
        />
      ) : null}
    </AbsoluteFill>
  );
}
