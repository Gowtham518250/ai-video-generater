(() => {
  "use strict";

  const token = document.querySelector('meta[name="app-token"]').content;
  const state = {
    project: null,
    inputMode: "topic",
    activeJobId: null,
    activeRenderPolls: new Set(),
    sarvamConfigured: null,
    toastTimer: null,
    draggingSceneId: null,
  };
  const views = ["dashboard", "create", "library", "videos", "settings"];
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

  async function api(path, options = {}) {
    const headers = { ...(options.headers || {}) };
    if (options.body !== undefined) headers["Content-Type"] = "application/json";
    headers["X-Local-App-Token"] = token;
    const response = await fetch(path, { ...options, headers });
    let result;
    try {
      result = await response.json();
    } catch {
      throw new Error("The local server returned an invalid response.");
    }
    if (!response.ok) throw new Error(result.error || `Request failed (${response.status}).`);
    return result;
  }

  function node(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  }

  function setView(view) {
    if (!views.includes(view)) return;
    for (const name of views) $(`#${name}-view`).hidden = name !== view;
    $$("[data-view]").forEach((button) => {
      button.classList.toggle("active", button.dataset.view === view);
    });
    if (view === "dashboard") refreshDashboard();
    if (view === "library") refreshLibrary();
    if (view === "videos") refreshVideoLibrary();
  }

  function showToast(message, type = "success") {
    const toast = $("#toast");
    toast.textContent = message;
    toast.className = `toast ${type === "error" ? "toast-error" : ""}`;
    toast.hidden = false;
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => { toast.hidden = true; }, 3200);
  }

  function showEditorMessage(message, type = "success") {
    const box = $("#editor-message");
    box.textContent = message;
    box.className = `notice ${type === "error" ? "notice-error" : "notice-success"}`;
    box.hidden = false;
  }

  function formatDuration(seconds) {
    const value = Math.max(0, Math.round(Number(seconds) || 0));
    if (value < 60) return `${value} sec`;
    const minutes = Math.floor(value / 60);
    const remainder = value % 60;
    return remainder ? `${minutes} min ${remainder} sec` : `${minutes} min`;
  }

  function projectRow(project) {
    const row = node("article", "project-row");
    const details = node("div", "project-row-main");
    details.append(
      node("strong", "project-row-title", project.title),
      node("span", "project-row-meta", `${project.category.replaceAll("_", " ")} · ${project.language_name} · ${formatDuration(project.duration_seconds)}`),
    );
    const stateTag = node("span", `state-tag state-${project.status}`, project.status.replaceAll("_", " "));
    const open = node("button", "button button-secondary small-button", "Open");
    open.type = "button";
    open.dataset.projectId = project.id;
    row.append(details, stateTag, open);
    return row;
  }

  async function refreshDashboard() {
    try {
      const data = await api("/api/dashboard");
      $("#stat-projects").textContent = data.project_count;
      $("#stat-approved").textContent = data.approved_scripts;
      $("#stat-jobs").textContent = data.active_jobs;
      $("#stat-videos").textContent = data.rendered_videos;
      const recent = $("#recent-projects");
      recent.replaceChildren();
      if (!data.recent_projects.length) {
        recent.append(node("p", "empty-copy", "No projects yet. Create your first story to get started."));
      } else {
        data.recent_projects.forEach((project) => recent.append(projectRow(project)));
      }
    } catch (error) {
      showToast(error.message, "error");
    }
  }

  async function refreshLibrary() {
    try {
      const data = await api("/api/projects");
      const list = $("#library-projects");
      list.replaceChildren();
      if (!data.projects.length) {
        list.append(node("p", "empty-copy", "Your saved scripts will appear here."));
      } else {
        data.projects.forEach((project) => list.append(projectRow(project)));
      }
    } catch (error) {
      showToast(error.message, "error");
    }
  }

  async function loadSettings() {
    try {
      const data = await api("/api/health");
      state.sarvamConfigured = data.sarvam_configured;
      $("#model-name").textContent = data.model;
      $("#groq-status").textContent = data.groq_configured
        ? "API key found on this computer."
        : "API key not configured. Add GROQ_API_KEY to a local .env file.";
      $("#groq-indicator").textContent = data.groq_configured ? "Connected" : "Setup needed";
      $("#groq-indicator").className = `status-chip ${data.groq_configured ? "status-ready" : "status-warning"}`;
      $("#sarvam-status").textContent = data.sarvam_configured
        ? "Speech generation is configured on this computer."
        : "Add SARVAM_API_KEY to a local .env file to render dialogue.";
      $("#sarvam-indicator").textContent = data.sarvam_configured ? "Ready" : "Setup needed";
      $("#sarvam-indicator").className = `status-chip ${data.sarvam_configured ? "status-ready" : "status-warning"}`;
      $("#media-status").textContent = data.ffmpeg_configured
        ? "FFmpeg and FFprobe are available for reference analysis and render QA."
        : "Install FFmpeg and FFprobe and add them to PATH for reference analysis and render QA.";
      $("#media-indicator").textContent = data.ffmpeg_configured ? "Ready" : "Setup needed";
      $("#media-indicator").className = `status-chip ${data.ffmpeg_configured ? "status-ready" : "status-warning"}`;
      $("#renderer-status").textContent = data.renderer_configured
        ? "Remotion and Node.js are ready for local video rendering."
        : "Install Node.js and the renderer dependencies to enable video rendering.";
      $("#renderer-indicator").textContent = data.renderer_configured ? "Ready" : "Setup needed";
      $("#renderer-indicator").className = `status-chip ${data.renderer_configured ? "status-ready" : "status-warning"}`;
      updateRenderHint();
    } catch (error) {
      $("#groq-status").textContent = error.message;
      $("#groq-indicator").textContent = "Unavailable";
      $("#groq-indicator").className = "status-chip status-warning";
      state.sarvamConfigured = false;
      $("#sarvam-status").textContent = error.message;
      $("#sarvam-indicator").textContent = "Unavailable";
      $("#sarvam-indicator").className = "status-chip status-warning";
      $("#media-status").textContent = error.message;
      $("#media-indicator").textContent = "Unavailable";
      $("#media-indicator").className = "status-chip status-warning";
      $("#renderer-status").textContent = error.message;
      $("#renderer-indicator").textContent = "Unavailable";
      $("#renderer-indicator").className = "status-chip status-warning";
      updateRenderHint();
    }
  }

  function renderConcepts(project) {
    const list = $("#concept-list");
    list.replaceChildren();
    for (const concept of project.concepts) {
      const selected = concept.id === project.selected_concept_id;
      const card = node("article", `concept-card${selected ? " concept-selected" : ""}`);
      const top = node("div", "concept-top");
      const titleWrap = node("div");
      titleWrap.append(node("p", "concept-kicker", selected ? "AI SELECTED" : "STORY CONCEPT"), node("h4", "", concept.title));
      const score = node("span", "score-bubble", `${concept.overall_score}/10`);
      top.append(titleWrap, score);
      card.append(top, node("p", "concept-hook", concept.hook), node("p", "concept-summary", concept.summary));

      const facts = node("div", "concept-facts");
      facts.append(
        node("p", "", `Conflict: ${concept.conflict}`),
        node("p", "", `Twist: ${concept.twist}`),
        node("p", "", `Ending: ${concept.ending}`),
        node("p", "", `Characters: ${concept.characters.join(", ") || "Not specified"}`),
      );
      card.append(facts);
      const scores = node("div", "score-list");
      for (const [label, value] of Object.entries(concept.scores)) {
        const chip = node("span", "score-chip", `${label.replaceAll("_", " ")} ${value}`);
        scores.append(chip);
      }
      card.append(scores, node("p", "score-reason", concept.score_reason));
      if (!selected) {
        const choose = node("button", "button button-secondary choose-concept", "Write script for this concept");
        choose.type = "button";
        choose.dataset.conceptId = concept.id;
        card.append(choose);
      } else {
        card.append(node("span", "selected-label", "Current screenplay"));
      }
      list.append(card);
    }
  }

  function field(labelText, value, options = {}) {
    const wrap = node("label", "scene-field");
    wrap.append(node("span", "field-label", labelText));
    const isSelect = Array.isArray(options.options);
    const inputTag = isSelect ? "select" : options.multiline ? "textarea" : "input";
    const input = node(inputTag, options.multiline ? "textarea" : "text-input");
    if (isSelect) {
      for (const optionValue of options.options) {
        const option = node("option");
        option.value = optionValue;
        option.textContent = optionValue.replaceAll("_", " ");
        input.append(option);
      }
    }
    input.value = value ?? options.defaultValue ?? (isSelect ? options.options[0] : "");
    if (!options.multiline && !isSelect) input.type = options.type || "text";
    if (options.maxLength) input.maxLength = options.maxLength;
    if (options.min !== undefined) input.min = String(options.min);
    if (options.step) input.step = String(options.step);
    input.dataset.field = options.key;
    wrap.append(input);
    return wrap;
  }

  function formatMotionCueLines(cues = []) {
    return cues.map((cue) => [
      cue.character || "all",
      cue.action || "talk",
      cue.dialogue_index ?? "",
      cue.phase || "during",
      cue.start_seconds ?? "",
      cue.duration_seconds ?? "",
      cue.easing || "ease_in_out",
      cue.intensity ?? 1,
    ].join(" | ")).join("\n");
  }

  function parseMotionCueLines(value) {
    return value.split(/\r?\n/).map((line) => line.trim()).filter(Boolean).map((line, index) => {
      const columns = line.split("|").map((part) => part.trim());
      if (columns.length !== 8) {
        throw new Error(`Motion keyframe ${index + 1} needs 8 columns separated by |.`);
      }
      const [character, action, dialogueRaw, phaseRaw, startRaw, durationRaw, easingRaw, intensityRaw] = columns;
      if (!character || !action) throw new Error(`Motion keyframe ${index + 1} needs a character and action.`);
      const dialogueIndex = dialogueRaw === "" ? null : Number(dialogueRaw);
      if (dialogueIndex !== null && (!Number.isInteger(dialogueIndex) || dialogueIndex < 0)) {
        throw new Error(`Motion keyframe ${index + 1} dialogue index must be a zero-based integer or blank.`);
      }
      const explicitStart = startRaw !== "";
      const explicitDuration = durationRaw !== "";
      if (explicitStart !== explicitDuration) {
        throw new Error(`Motion keyframe ${index + 1} needs both start and duration, or leave both blank.`);
      }
      const startSeconds = explicitStart ? Number(startRaw) : null;
      const durationSeconds = explicitDuration ? Number(durationRaw) : null;
      const intensity = intensityRaw === "" ? 1 : Number(intensityRaw);
      if (explicitStart && (!Number.isFinite(startSeconds) || startSeconds < 0)) {
        throw new Error(`Motion keyframe ${index + 1} start time must be zero or greater.`);
      }
      if (explicitDuration && (!Number.isFinite(durationSeconds) || durationSeconds < 0.1)) {
        throw new Error(`Motion keyframe ${index + 1} duration must be at least 0.1 seconds.`);
      }
      if (!Number.isFinite(intensity) || intensity < 0.2 || intensity > 2) {
        throw new Error(`Motion keyframe ${index + 1} intensity must be between 0.2 and 2.0.`);
      }
      return {
        character,
        action,
        dialogue_index: dialogueIndex,
        phase: phaseRaw || "during",
        easing: easingRaw || "ease_in_out",
        intensity,
        ...(explicitStart ? { start_seconds: startSeconds, duration_seconds: durationSeconds } : {}),
      };
    });
  }

  function renderScene(scene, index) {
    const card = node("article", "scene-card");
    card.dataset.sceneIndex = String(index);
    card.dataset.sceneId = scene.id;
    const heading = node("div", "scene-heading");
    const headline = node("div");
    headline.append(node("span", "scene-number", `SCENE ${String(index + 1).padStart(2, "0")}`), node("h4", "", scene.title));
    const order = node("div", "scene-order-actions");
    const drag = node("button", "button button-secondary tiny-button scene-drag-handle", "⠿");
    drag.type = "button";
    drag.draggable = true;
    drag.dataset.dragScene = "true";
    drag.title = "Drag to reorder scene";
    const up = node("button", "button button-secondary tiny-button", "↑");
    up.type = "button";
    up.title = "Move scene earlier";
    up.dataset.moveScene = "-1";
    up.disabled = index === 0;
    const down = node("button", "button button-secondary tiny-button", "↓");
    down.type = "button";
    down.title = "Move scene later";
    down.dataset.moveScene = "1";
    order.append(drag, up, down);
    heading.append(headline, node("span", "count-pill", formatDuration(scene.duration_seconds)), order);
    card.append(heading);

    const sceneGrid = node("div", "scene-field-grid");
    sceneGrid.append(
      field("Scene title", scene.title, { key: "title", maxLength: 180 }),
      field("Location", scene.location, { key: "location", maxLength: 240 }),
      field("Characters (comma-separated)", scene.characters.join(", "), { key: "characters", maxLength: 1000 }),
      field("Duration (seconds)", scene.duration_seconds, { key: "duration_seconds", type: "number", min: 0.1, step: 0.1 }),
      field("Description", scene.description, { key: "description", multiline: true }),
      field("Character action", scene.action, { key: "action", multiline: true }),
      field("Dialogue — one line per speaker (Name: words)", scene.dialogue.map((line) => `${line.speaker}: ${line.text}`).join("\n"), { key: "dialogue", multiline: true }),
      field("Visual direction", scene.visual_instructions, { key: "visual_instructions", multiline: true }),
      field("Camera direction", scene.camera, { key: "camera", multiline: true }),
      field(
        "Motion keyframes — Character | action | dialogue index | phase | start sec | duration sec | easing | intensity",
        formatMotionCueLines(scene.motion_cues || []),
        { key: "motion_cues", multiline: true },
      ),
      field("Story beat / editing intent", scene.editing_intent || "neutral", {
        key: "editing_intent",
        options: ["hook", "setup", "explanation", "action", "reveal", "emotional", "comedy", "ending", "neutral"],
      }),
      field("Emotional tone", scene.emotional_tone || "neutral", {
        key: "emotional_tone",
        options: ["neutral", "curious", "excited", "serious", "emotional", "comedic", "suspense", "action", "informative"],
      }),
      field("Shot size", scene.shot_preference || "auto", {
        key: "shot_preference",
        options: ["auto", "wide", "medium", "close_up", "insert"],
      }),
      field("Camera movement", scene.camera_preference || "auto", {
        key: "camera_preference",
        options: ["auto", "static", "slow_push_in", "push_in", "pull_out", "pan_left", "pan_right", "tracking"],
      }),
      field("Transition", scene.transition_preference || "auto", {
        key: "transition_preference",
        options: ["auto", "cut", "fade", "whip"],
      }),
      field("Sound effects (one per line)", scene.sound_effects.join("\n"), { key: "sound_effects", multiline: true }),
      field("Imported SFX offset (seconds)", scene.source_audio_offset_seconds ?? 0, { key: "source_audio_offset_seconds", type: "number", min: 0, step: 0.05 }),
      field("Imported SFX volume (0–1)", scene.source_audio_volume ?? 0.7, { key: "source_audio_volume", type: "number", min: 0, step: 0.05 }),
      field("Music cue", scene.music_cue, { key: "music_cue", maxLength: 400 }),
    );
    card.append(sceneGrid);
    const mediaSettings = node("details", "scene-media-settings");
    mediaSettings.append(node("summary", "", "Clip timing, playback and audio mix"));
    const mediaGrid = node("div", "scene-field-grid scene-media-grid");
    mediaGrid.append(
      field("Video trim in (seconds)", scene.source_video_trim_in_seconds ?? 0, { key: "source_video_trim_in_seconds", type: "number", min: 0, step: 0.05 }),
      field("Video trim out (seconds)", scene.source_video_trim_out_seconds ?? scene.source_video_metadata?.duration_seconds ?? scene.duration_seconds, { key: "source_video_trim_out_seconds", type: "number", min: 0, step: 0.05 }),
      field("Video playback speed", scene.source_video_playback_rate ?? 1, { key: "source_video_playback_rate", type: "number", min: 0.25, step: 0.05 }),
      field("Video sizing", scene.source_video_fit ?? "cover", { key: "source_video_fit", options: ["cover", "contain"] }),
      field("Use imported video audio", scene.source_video_audio_enabled ? "on" : "off", { key: "source_video_audio_enabled", options: ["off", "on"] }),
      field("Video audio volume (0–1)", scene.source_video_volume ?? 0.8, { key: "source_video_volume", type: "number", min: 0, step: 0.05 }),
      field("Video audio fade-in (seconds)", scene.source_video_audio_fade_in_seconds ?? 0.15, { key: "source_video_audio_fade_in_seconds", type: "number", min: 0, step: 0.05 }),
      field("Video audio fade-out (seconds)", scene.source_video_audio_fade_out_seconds ?? 0.2, { key: "source_video_audio_fade_out_seconds", type: "number", min: 0, step: 0.05 }),
      field("SFX trim in (seconds)", scene.source_audio_trim_in_seconds ?? 0, { key: "source_audio_trim_in_seconds", type: "number", min: 0, step: 0.05 }),
      field("SFX trim out (seconds)", scene.source_audio_trim_out_seconds ?? scene.source_audio_metadata?.duration_seconds ?? scene.duration_seconds, { key: "source_audio_trim_out_seconds", type: "number", min: 0, step: 0.05 }),
      field("SFX playback speed", scene.source_audio_playback_rate ?? 1, { key: "source_audio_playback_rate", type: "number", min: 0.25, step: 0.05 }),
      field("SFX fade-in (seconds)", scene.source_audio_fade_in_seconds ?? 0.05, { key: "source_audio_fade_in_seconds", type: "number", min: 0, step: 0.05 }),
      field("SFX fade-out (seconds)", scene.source_audio_fade_out_seconds ?? 0.12, { key: "source_audio_fade_out_seconds", type: "number", min: 0, step: 0.05 }),
    );
    mediaSettings.append(mediaGrid);
    card.append(mediaSettings);
    card.append(node(
      "p",
      "field-hint",
      "One motion cue per line. Example: Mira | wave | 0 | during | 1.5 | 2 | ease_out | 1.2. Leave both timing columns blank to follow dialogue timing.",
    ));
    const environmentSummary = (scene.environment_elements || [])
      .map((element) => `${element.label} · ${element.action}`)
      .join("  |  ");
    card.append(node(
      "p",
      "field-hint",
      environmentSummary
        ? `Generated scene environment: ${environmentSummary}`
        : "Scene background details are built from the location and visual direction.",
    ));
    const clipRow = node("div", "scene-clip-row");
    const clipStatus = node(
      "span",
      "field-hint",
      scene.source_video
        ? `Imported MP4 · ${formatDuration(scene.source_video_metadata?.duration_seconds || scene.duration_seconds)} · ${scene.source_video_metadata?.width || "?"}×${scene.source_video_metadata?.height || "?"} · ${scene.source_video_metadata?.fps || "?"} FPS`
        : "Optional: attach an MP4 generated with Google Flow or another video tool.",
    );
    const clipLabel = node("label", "button button-secondary small-button", "Import scene MP4");
    const clipInput = node("input");
    clipInput.type = "file";
    clipInput.accept = "video/mp4,.mp4";
    clipInput.hidden = true;
    clipInput.dataset.uploadSceneClip = String(index);
    clipLabel.append(clipInput);
    clipRow.append(clipStatus, clipLabel);
    card.append(clipRow);
    const audioRow = node("div", "scene-clip-row");
    const audioStatus = node(
      "span",
      "field-hint",
      scene.source_audio
        ? `Scene audio · ${formatDuration(scene.source_audio_metadata?.duration_seconds || scene.duration_seconds)} · ${scene.source_audio_metadata?.audio_codec || "media"}`
        : "Optional: attach an MP3/WAV sound effect or ambience clip.",
    );
    const audioLabel = node("label", "button button-secondary small-button", "Import scene audio");
    const audioInput = node("input");
    audioInput.type = "file";
    audioInput.accept = "audio/mpeg,audio/wav,.mp3,.wav";
    audioInput.hidden = true;
    audioInput.dataset.uploadSceneAudio = String(index);
    audioLabel.append(audioInput);
    audioRow.append(audioStatus, audioLabel);
    card.append(audioRow);
    const regenerate = node("div", "regenerate-row");
    const instruction = node("input", "text-input");
    instruction.type = "text";
    instruction.maxLength = 500;
    instruction.placeholder = "Optional: make this funnier, add suspense, simplify the action…";
    instruction.dataset.field = "regenerate_instruction";
    const button = node("button", "button button-secondary", "Regenerate scene");
    button.type = "button";
    button.dataset.regenerateScene = String(index);
    regenerate.append(instruction, button);
    card.append(regenerate);
    return card;
  }

  function timelineSceneDataFromCards() {
    return $(".scene-card", $("#scene-list")).map((card) => {
      const original = state.project?.script?.scenes?.find((scene) => scene.id === card.dataset.sceneId);
      let motionCues = original?.motion_cues || [];
      const motionInput = $('[data-field="motion_cues"]', card);
      if (motionInput) {
        try { motionCues = parseMotionCueLines(motionInput.value); }
        catch { /* Keep the last valid plan while a line is being edited. */ }
      }
      return {
        id: card.dataset.sceneId,
        title: $('[data-field="title"]', card)?.value || "Untitled scene",
        duration_seconds: Math.max(0.1, Number($('[data-field="duration_seconds"]', card)?.value) || 0.1),
        dialogue: ($('[data-field="dialogue"]', card)?.value || "").trim(),
        motion_cues: motionCues,
        source_audio: original?.source_audio || null,
        source_video: original?.source_video || null,
        source_video_trim_in_seconds: original?.source_video_trim_in_seconds ?? 0,
        source_video_trim_out_seconds: original?.source_video_trim_out_seconds ?? null,
        source_video_metadata: original?.source_video_metadata || null,
        source_audio_metadata: original?.source_audio_metadata || null,
      };
    });
  }

  function renderTimeline(project) {
    const root = $("#timeline-view");
    if (!root) return;
    root.replaceChildren();
    const scenes = project.script.scenes || [];
    if (!scenes.length) {
      root.append(node("p", "empty-copy", "Timeline appears after script generation."));
      return;
    }
    const totalSeconds = scenes.reduce((sum, scene) => sum + Math.max(0.1, Number(scene.duration_seconds) || 0.1), 0);
    const totalFrames = Math.ceil(totalSeconds * 30);
    root.append(node("p", "timeline-summary", `${scenes.length} scenes · ${formatDuration(totalSeconds)} · ${totalFrames.toLocaleString()} frames at 30 FPS`));

    const tracks = [
      { id: "video", label: "SCENE VIDEO", active: () => true },
      { id: "dialogue", label: "DIALOGUE / CAPTIONS", active: (scene) => {
        const value = Array.isArray(scene.dialogue) ? scene.dialogue.length > 0 : Boolean(scene.dialogue);
        return value;
      } },
      { id: "motion", label: "CHARACTER MOTION", active: (scene) => Array.isArray(scene.motion_cues) && scene.motion_cues.length > 0 },
      { id: "source", label: "IMPORTED MP4", active: (scene) => Boolean(scene.source_video) },
      { id: "sfx", label: "SFX / AMBIENCE", active: (scene) => Boolean(scene.source_audio) },
    ];
    for (const track of tracks) {
      const row = node("div", "timeline-track");
      row.append(node("span", "timeline-track-label", track.label));
      const lane = node("div", `timeline-lane timeline-lane-${track.id}`);
      for (const [index, scene] of scenes.entries()) {
        const active = track.active(scene);
        const segment = node(
          "button",
          `timeline-segment ${active ? "timeline-active" : "timeline-inactive"} timeline-${track.id}`,
          track.id === "video"
            ? `S${index + 1} · ${scene.title}`
            : track.id === "dialogue"
              ? active ? "Speech" : "—"
              : track.id === "motion"
                ? active ? `${scene.motion_cues.length} cues · ${scene.motion_cues.slice(0, 2).map((cue) => cue.action).join("/")}` : "—"
                : track.id === "source"
                  ? active ? "MP4 clip" : "—"
                  : active ? "SFX" : "—",
        );
        segment.type = "button";
        segment.dataset.timelineSceneId = scene.id;
        segment.style.flexGrow = String(Math.max(0.1, Number(scene.duration_seconds) || 0.1));
        segment.title = `${scene.title} · ${formatDuration(scene.duration_seconds)}`;
        const waveform = track.id === "source"
          ? scene.source_video_metadata?.waveform_samples
          : track.id === "sfx"
            ? scene.source_audio_metadata?.waveform_samples
            : null;
        if ((track.id === "source" || track.id === "sfx") && Array.isArray(waveform) && waveform.length) {
          const label = node("span", "timeline-segment-label", track.id === "source" ? "MP4 audio" : "SFX waveform");
          const wave = node("span", "timeline-waveform");
          wave.setAttribute("aria-hidden", "true");
          for (const sample of waveform) {
            const bar = node("span", "timeline-wave-bar");
            const amplitude = Math.max(0, Math.min(1, Number(sample) || 0));
            bar.style.height = `${Math.max(8, Math.round(amplitude * 100))}%`;
            bar.style.opacity = String(0.2 + amplitude * 0.8);
            wave.append(bar);
          }
          segment.classList.add("timeline-has-waveform");
          segment.replaceChildren(label, wave);
          segment.setAttribute("aria-label", `${track.label}, ${scene.title}, audio waveform preview`);
        }
        lane.append(segment);
      }
      row.append(lane);
      root.append(row);
    }
    const music = node("div", "timeline-track");
    music.append(node("span", "timeline-track-label", "MUSIC"));
    const musicLane = node("div", "timeline-lane timeline-lane-music");
    const hasMusic = Boolean(project.script.background_music);
    const musicSegment = node("div", `timeline-segment ${hasMusic ? "timeline-active timeline-music" : "timeline-inactive"}`, hasMusic ? "Background music" : "No background track");
    musicSegment.style.flexGrow = String(Math.max(1, totalSeconds));
    musicLane.append(musicSegment);
    music.append(musicLane);
    root.append(music);
  }

  function refreshSceneOrderControls() {
    const cards = $$(".scene-card", $("#scene-list"));
    cards.forEach((card, index) => {
      const sceneIndex = String(index);
      card.dataset.sceneIndex = sceneIndex;
      const number = $(".scene-number", card);
      if (number) number.textContent = `SCENE ${String(index + 1).padStart(2, "0")}`;
      const up = $('[data-move-scene="-1"]', card);
      const down = $('[data-move-scene="1"]', card);
      if (up) up.disabled = index === 0;
      if (down) down.disabled = index === cards.length - 1;
      const clipInput = $("[data-upload-scene-clip]", card);
      const audioInput = $("[data-upload-scene-audio]", card);
      const regenerateButton = $("[data-regenerate-scene]", card);
      if (clipInput) clipInput.dataset.uploadSceneClip = sceneIndex;
      if (audioInput) audioInput.dataset.uploadSceneAudio = sceneIndex;
      if (regenerateButton) regenerateButton.dataset.regenerateScene = sceneIndex;
    });
  }

  function moveScene(card, direction) {
    const list = $("#scene-list");
    const cards = $$(".scene-card", list);
    const index = cards.indexOf(card);
    const target = index + direction;
    if (index < 0 || target < 0 || target >= cards.length) return;
    if (direction < 0) list.insertBefore(card, cards[target]);
    else list.insertBefore(cards[target], card);
    refreshSceneOrderControls();
    renderTimeline({ script: { scenes: timelineSceneDataFromCards(), background_music: state.project?.script?.background_music } });
  }

  function renderVoiceProfiles(project) {
    const list = $("#voice-profiles");
    list.replaceChildren();
    const speakers = new Set();
    for (const scene of project.script.scenes) {
      for (const line of scene.dialogue || []) {
        if (line.speaker) speakers.add(line.speaker);
      }
    }
    speakers.add("Narrator");
    const profiles = project.script.voice_profiles || {};
    const allSettings = project.script.voice_settings || {};
    const ranges = {
      pace: { min: 0.5, max: 2, step: 0.05, value: 1, label: "Pace" },
      pitch: { min: -0.5, max: 0.5, step: 0.05, value: 0, label: "Pitch" },
      loudness: { min: 0.1, max: 2.5, step: 0.1, value: 1, label: "Loudness" },
      temperature: { min: 0.01, max: 1, step: 0.05, value: 0.6, label: "Expressiveness" },
    };
    for (const speaker of speakers) {
      const row = node("article", "voice-profile-row");
      const header = node("div", "voice-profile-header");
      header.append(node("strong", "", speaker));
      const preview = node("button", "button button-secondary tiny-button voice-preview-button", "▶ Preview");
      preview.type = "button";
      preview.dataset.previewVoice = speaker;
      header.append(preview);
      const label = node("label", "field-label", "Sarvam speaker ID");
      const input = node("input", "text-input");
      input.type = "text";
      input.maxLength = 80;
      input.value = profiles[speaker] || "";
      input.placeholder = "Lowercase speaker ID for the configured Bulbul model; blank uses the language default";
      input.dataset.voiceSpeaker = speaker;
      row.append(header, label, input);
      const settings = allSettings[speaker] || {};
      const grid = node("div", "voice-setting-grid");
      for (const [key, config] of Object.entries(ranges)) {
        const fieldWrap = node("label", "voice-setting-field");
        fieldWrap.append(node("span", "field-hint", config.label));
        const fieldInput = node("input", "text-input");
        fieldInput.type = "number";
        fieldInput.min = String(config.min);
        fieldInput.max = String(config.max);
        fieldInput.step = String(config.step);
        fieldInput.value = settings[key] ?? config.value;
        fieldInput.dataset.voiceSetting = key;
        fieldInput.dataset.voiceSettingSpeaker = speaker;
        fieldWrap.append(fieldInput);
        grid.append(fieldWrap);
      }
      row.append(grid);
      list.append(row);
    }
  }

  async function previewCharacterVoice(button) {
    if (!state.project) throw new Error("Open a project before previewing a voice.");
    const speaker = button.dataset.previewVoice;
    const row = button.closest(".voice-profile-row");
    const speakerInput = $("[data-voice-speaker]", row);
    const settings = {};
    $$("[data-voice-setting]", row).forEach((input) => {
      settings[input.dataset.voiceSetting] = Number(input.value);
    });
    const lines = state.project.script.scenes.flatMap((scene) => scene.dialogue || []);
    const matchingLine = lines.find((line) => line.speaker?.toLocaleLowerCase() === speaker.toLocaleLowerCase());
    const firstScene = state.project.script.scenes[0] || {};
    const previewText = matchingLine?.text
      || firstScene.description
      || firstScene.action
      || "Hello, this is a voice preview.";
    button.disabled = true;
    button.textContent = "Generating…";
    try {
      const response = await fetch(
        `/api/projects/${encodeURIComponent(state.project.id)}/voice-preview`,
        {
          method: "POST",
          headers: {
            "X-Local-App-Token": token,
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            character: speaker,
            speaker_id: speakerInput?.value?.trim() || "",
            voice_settings: settings,
            text: previewText.slice(0, 2500),
          }),
        },
      );
      if (!response.ok) {
        let message = `Voice preview failed (${response.status}).`;
        try { message = (await response.json()).error || message; } catch {}
        throw new Error(message);
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      audio.addEventListener("ended", () => URL.revokeObjectURL(url), { once: true });
      audio.addEventListener("error", () => URL.revokeObjectURL(url), { once: true });
      await audio.play();
      showEditorMessage(`Playing ${speaker} voice preview.`, "success");
    } finally {
      button.disabled = false;
      button.textContent = "▶ Preview";
    }
  }

  function renderCharacterModels(project) {
    const root = $("#character-models");
    if (!root) return;
    root.replaceChildren();
    if (project.animation_style !== "3d") {
      root.append(node("p", "field-hint", "Switch this project to 3D animation to assign imported character models."));
      return;
    }
    const names = new Set();
    for (const scene of project.script.scenes) {
      for (const name of scene.characters || []) {
        if (name) names.add(name);
      }
    }
    const assigned = project.script.character_models || {};
    const library = project.character_library || [];
    if (!names.size) {
      root.append(node("p", "empty-copy", "Add character names to scenes to assign 3D models."));
      return;
    }
    for (const name of names) {
      const row = node("article", "character-model-row");
      const details = node("div", "character-model-details");
      const current = assigned[name];
      const currentAsset = library.find((asset) => asset.relative_path === current);
      details.append(
        node("strong", "", name),
        node(
          "p",
          "field-hint",
          current
            ? currentAsset
              ? `Shared GLB assigned · ${currentAsset.metadata?.animation_count || 0} embedded animation clip(s).`
              : "A project GLB is assigned; it is not yet in the shared library."
            : "Using the procedural Three.js character until a model is assigned.",
        ),
      );
      row.append(details);

      if (library.length) {
        const assignment = node("div", "character-model-assignment");
        const select = node("select", "text-input character-model-select");
        select.dataset.characterModelSelect = name;
        const emptyOption = node("option");
        emptyOption.value = "";
        emptyOption.textContent = "Choose from shared library…";
        select.append(emptyOption);
        for (const asset of library) {
          const option = node("option");
          option.value = asset.id;
          const clipCount = Number(asset.metadata?.animation_count) || 0;
          option.textContent = `${asset.display_name} · ${clipCount} clip(s)`;
          select.append(option);
        }
        if (currentAsset) select.value = currentAsset.id;
        const assign = node("button", "button button-secondary small-button", "Assign model");
        assign.type = "button";
        assign.dataset.assignCharacterModel = name;
        assignment.append(select, assign);
        row.append(assignment);
      } else {
        row.append(node("p", "field-hint", "Your shared character library is empty. Upload a GLB below to add the first model."));
      }

      const label = node("label", "button button-secondary small-button", "Upload new GLB");
      const input = node("input");
      input.type = "file";
      input.accept = ".glb,model/gltf-binary";
      input.hidden = true;
      input.dataset.uploadCharacterModel = name;
      label.append(input);
      row.append(label);
      root.append(row);
    }
  }

  async function assignCharacterModel(button) {
    if (!state.project) throw new Error("Open a project before assigning a 3D model.");
    const characterName = button.dataset.assignCharacterModel;
    const row = button.closest(".character-model-row");
    const select = $(".character-model-select", row);
    if (!select?.value) throw new Error("Choose a model from the shared library first.");
    button.disabled = true;
    try {
      const updated = await api(
        `/api/projects/${encodeURIComponent(state.project.id)}/characters/${encodeURIComponent(characterName)}/model/assign`,
        {
          method: "POST",
          body: JSON.stringify({ asset_id: select.value }),
        },
      );
      renderProject(updated);
      showEditorMessage(`Shared GLB assigned to ${characterName}.`, "success");
    } finally {
      button.disabled = false;
    }
  }

  async function uploadCharacterModel(input) {
    const file = input.files?.[0];
    if (!file || !state.project) return;
    if (file.size > 150 * 1024 * 1024) {
      showEditorMessage("GLB character models must be 150 MB or smaller.", "error");
      input.value = "";
      return;
    }
    if (!file.name.toLowerCase().endsWith(".glb")) {
      showEditorMessage("Upload a binary glTF .glb file exported from Blender or another 3D tool.", "error");
      input.value = "";
      return;
    }
    const characterName = input.dataset.uploadCharacterModel;
    input.disabled = true;
    showEditorMessage(`Uploading 3D model for ${characterName}…`, "success");
    try {
      const response = await fetch(
        `/api/projects/${encodeURIComponent(state.project.id)}/characters/${encodeURIComponent(characterName)}/model`,
        {
          method: "POST",
          headers: {
            "X-Local-App-Token": token,
            "Content-Type": "model/gltf-binary",
          },
          body: file,
        },
      );
      let result;
      try { result = await response.json(); }
      catch { throw new Error("The local server returned an invalid GLB upload response."); }
      if (!response.ok) throw new Error(result.error || `Upload failed (${response.status}).`);
      renderProject(result);
      showEditorMessage(`GLB model assigned to ${characterName}. Approve and render to see it in 3D scenes.`, "success");
      showToast(`Imported ${file.name}`);
    } catch (error) {
      showEditorMessage(error.message, "error");
    } finally {
      input.disabled = false;
      input.value = "";
    }
  }

  function renderEditingPlan(project) {
    const list = $("#editing-plan");
    list.replaceChildren();
    const plan = project.script.editing_plan;
    if (!plan || !Array.isArray(plan.scenes) || !plan.scenes.length) {
      list.append(node("p", "empty-copy", "The editing plan will be generated when the script is saved."));
      return;
    }
    for (const item of plan.scenes) {
      const row = node("article", "editing-plan-item");
      const title = node("strong", "", `Scene ${String(item.scene_index + 1).padStart(2, "0")} · ${String(item.shot_type || "medium").replaceAll("_", " ")}`);
      const timing = node("span", "editing-plan-timing", `Frames ${item.start_frame}–${item.end_frame} · ${item.camera_motion} · ${item.zoom}×`);
      const reason = node("p", "field-hint", item.rationale || "Content-aware camera decision.");
      row.append(title, timing, reason);
      list.append(row);
    }
  }

  async function uploadSceneAudio(input) {
    const file = input.files?.[0];
    if (!file || !state.project) return;
    if (file.size > 40 * 1024 * 1024) {
      showEditorMessage("Scene audio must be 40 MB or smaller.", "error");
      input.value = "";
      return;
    }
    const sceneIndex = Number(input.dataset.uploadSceneAudio);
    input.disabled = true;
    showEditorMessage(`Uploading scene ${sceneIndex + 1} audio…`, "success");
    try {
      const response = await fetch(
        `/api/projects/${encodeURIComponent(state.project.id)}/scenes/${sceneIndex}/audio`,
        {
          method: "POST",
          headers: {
            "X-Local-App-Token": token,
            "Content-Type": file.type || "application/octet-stream",
          },
          body: file,
        },
      );
      let result;
      try { result = await response.json(); }
      catch { throw new Error("The local server returned an invalid audio upload response."); }
      if (!response.ok) throw new Error(result.error || `Upload failed (${response.status}).`);
      renderProject(result);
      showEditorMessage("Scene audio imported. Set its offset and volume, then approve to render.", "success");
      showToast(`Imported ${file.name}`);
    } catch (error) {
      showEditorMessage(error.message, "error");
    } finally {
      input.disabled = false;
      input.value = "";
    }
  }

  async function uploadSceneClip(input) {
    const file = input.files?.[0];
    if (!file || !state.project) return;
    if (file.size > 200 * 1024 * 1024) {
      showEditorMessage("MP4 clips must be 200 MB or smaller.", "error");
      input.value = "";
      return;
    }
    if (file.type && file.type !== "video/mp4" && !file.name.toLowerCase().endsWith(".mp4")) {
      showEditorMessage("Choose an MP4 video clip.", "error");
      input.value = "";
      return;
    }
    const sceneIndex = Number(input.dataset.uploadSceneClip);
    input.disabled = true;
    showEditorMessage(`Uploading scene ${sceneIndex + 1} video clip…`, "success");
    try {
      const response = await fetch(
        `/api/projects/${encodeURIComponent(state.project.id)}/scenes/${sceneIndex}/clip`,
        {
          method: "POST",
          headers: {
            "X-Local-App-Token": token,
            "Content-Type": "video/mp4",
          },
          body: file,
        },
      );
      let result;
      try {
        result = await response.json();
      } catch {
        throw new Error("The local server returned an invalid upload response.");
      }
      if (!response.ok) throw new Error(result.error || `Upload failed (${response.status}).`);
      renderProject(result);
      showEditorMessage("Scene video imported. Save and approve the script before rendering.", "success");
      showToast(`Imported ${file.name}`);
    } catch (error) {
      showEditorMessage(error.message, "error");
    } finally {
      input.disabled = false;
      input.value = "";
    }
  }

  function renderReferenceAnalysis(project) {
    const root = $("#reference-report");
    if (!root) return;
    root.replaceChildren();
    const record = project.reference_analysis;
    if (!record) {
      root.append(node("p", "field-hint", "No reference video analyzed for this project."));
      return;
    }
    const stateLine = node("p", "reference-state", `Analysis status: ${record.status}`);
    root.append(stateLine);
    if (record.error) root.append(node("p", "video-error", record.error));
    const metadata = record.analysis?.metadata;
    const cuts = record.analysis?.cut_analysis;
    if (metadata) {
      const metrics = node("div", "reference-metrics");
      metrics.append(
        node("span", "score-chip", `${metadata.width}×${metadata.height}`),
        node("span", "score-chip", `${formatDuration(metadata.duration_seconds)}`),
        node("span", "score-chip", metadata.fps ? `${metadata.fps} FPS` : "FPS unknown"),
        node("span", "score-chip", `${cuts?.scene_change_count ?? 0} detected cuts`),
        node("span", "score-chip", `Avg shot ${cuts?.average_shot_seconds ?? "—"}s`),
      );
      root.append(metrics);
    }
    const profile = record.profile || project.script.reference_profile;
    if (profile) {
      const summary = node("div", "reference-profile");
      summary.append(
        node("strong", "", "Inferred style profile"),
        node("p", "", `Pacing: ${profile.pacing} · Camera: ${profile.camera_bias} · Shots: ${profile.shot_bias}`),
        node("p", "", `Transitions: ${profile.transition_bias} · Captions: ${profile.caption_style}`),
        node("p", "", `Color: ${profile.color_treatment} · Effect density: ${profile.effect_density} · Confidence: ${Math.round(profile.confidence * 100)}%`),
      );
      for (const observation of (profile.observations || [])) summary.append(node("p", "field-hint", observation));
      const shotObservations = Array.isArray(profile.shot_observations) ? profile.shot_observations : [];
      if (shotObservations.length) {
        const shotList = node("div", "reference-shot-list");
        shotList.append(node("strong", "reference-shot-heading", "Shot-by-shot visual notes"));
        for (const shot of shotObservations) {
          const row = node("div", "reference-shot-row");
          const timestamp = Number(shot.timestamp_seconds);
          const shotName = String(shot.shot_size || "unknown").replaceAll("_", " ");
          const cameraName = String(shot.camera_movement || "unknown").replaceAll("_", " ");
          row.append(
            node("strong", "", `${Number.isFinite(timestamp) ? formatDuration(timestamp) : "—"} · ${shotName} · ${cameraName}`),
            node("p", "field-hint", shot.visual_summary || "No visual note available."),
          );
          shotList.append(row);
        }
        summary.append(shotList);
      }
      root.append(summary);
    }
    if (record.status === "queued" || record.status === "running") {
      root.append(node("p", "field-hint", "Reference analysis is running in the background."));
    }
  }

  async function uploadBackgroundMusic() {
    const input = $("#background-music");
    const file = input.files?.[0];
    if (!file || !state.project) throw new Error("Choose an MP3 or WAV background track first.");
    if (file.size > 40 * 1024 * 1024) throw new Error("Background music must be 40 MB or smaller.");
    const button = $("#upload-background-music");
    button.disabled = true;
    try {
      const response = await fetch(
        `/api/projects/${encodeURIComponent(state.project.id)}/music`,
        {
          method: "POST",
          headers: {
            "X-Local-App-Token": token,
            "Content-Type": file.type || "application/octet-stream",
          },
          body: file,
        },
      );
      let result;
      try { result = await response.json(); }
      catch { throw new Error("The local server returned an invalid audio upload response."); }
      if (!response.ok) throw new Error(result.error || `Upload failed (${response.status}).`);
      renderProject(result);
      showEditorMessage("Background music added. The track will be mixed under dialogue.", "success");
      showToast(`Added ${file.name}`);
    } finally {
      button.disabled = false;
      input.value = "";
    }
  }

  async function uploadReferenceVideo() {
    const input = $("#reference-video");
    const file = input.files?.[0];
    if (!file || !state.project) throw new Error("Choose an MP4 reference video first.");
    if (file.size > 200 * 1024 * 1024) throw new Error("Reference videos must be 200 MB or smaller.");
    if (file.type && file.type !== "video/mp4" && !file.name.toLowerCase().endsWith(".mp4")) {
      throw new Error("Choose an MP4 reference video.");
    }
    const button = $("#analyze-reference");
    button.disabled = true;
    try {
      const response = await fetch(
        `/api/projects/${encodeURIComponent(state.project.id)}/reference`,
        {
          method: "POST",
          headers: { "X-Local-App-Token": token, "Content-Type": "video/mp4" },
          body: file,
        },
      );
      let result;
      try { result = await response.json(); }
      catch { throw new Error("The local server returned an invalid upload response."); }
      if (!response.ok) throw new Error(result.error || `Upload failed (${response.status}).`);
      showEditorMessage("Reference uploaded. FFmpeg and Groq vision analysis has started.", "success");
      await waitForJob(result.job_id);
    } finally {
      button.disabled = false;
      input.value = "";
    }
  }

  function updateRenderHint() {
    if (!state.project) return;
    const hasDialogue = state.project.script.scenes.some((scene) => scene.dialogue.length > 0);
    $("#render-approval-hint").textContent = state.project.status !== "approved"
      ? "Save any edits and approve the script before rendering."
      : hasDialogue && state.sarvamConfigured === false
        ? "Add SARVAM_API_KEY to the local .env file to generate dialogue audio."
        : "The currently approved version will be rendered.";
  }

  function renderProject(project) {
    state.project = project;
    $("#project-editor").hidden = false;
    $("#editor-title").textContent = project.title;
    $("#script-title").value = project.script.title;
    $("#editor-meta").textContent =
      `${project.language_name} · ${project.animation_style === "3d" ? "3D animation" : "2D stick-figure"} · ${formatDuration(project.duration_seconds)} · ${project.category.replaceAll("_", " ")}`;
    $("#selection-reason").textContent = project.selection_reason;
    $("#scene-count").textContent = `${project.script.scenes.length} scenes · ${formatDuration(project.script.estimated_duration_seconds)} estimated`;
    $("#approve-script").textContent = project.status === "approved" ? "Approved ✓" : "Approve script";
    $("#approve-script").classList.toggle("button-approved", project.status === "approved");
    $("#render-video").disabled = project.status !== "approved";
    $("#render-preflight").disabled = project.status !== "approved";
    $("#render-preflight-report").hidden = true;
    updateRenderHint();
    renderConcepts(project);
    const scenes = $("#scene-list");
    scenes.replaceChildren(...project.script.scenes.map(renderScene));
    renderVoiceProfiles(project);
    renderCharacterModels(project);
    renderEditingPlan(project);
    renderReferenceAnalysis(project);
    renderTimeline(project);
    const musicStatus = $("#background-music-status");
    if (musicStatus) {
      musicStatus.textContent = project.script.background_music
        ? "A background music track is attached to this project."
        : "No background music track attached.";
    }
    const musicVolume = $("#background-music-volume");
    const musicVolumeLabel = $("#background-music-volume-label");
    if (musicVolume) musicVolume.value = String(project.script.background_music_volume ?? 0.16);
    if (musicVolumeLabel) musicVolumeLabel.textContent = `${Math.round(Number(musicVolume?.value || 0) * 100)}%`;
    refreshProjectRenders(project.id);
  }

  function renderVideoCard(render) {
    const card = node("article", "video-card");
    card.dataset.renderId = render.id;
    const heading = node("div", "video-card-heading");
    const title = node("div", "video-card-title");
    title.append(
      node("strong", "", render.project_title || "Untitled project"),
      node("span", "", new Date(render.created_at).toLocaleString()),
    );
    const status = node("span", `render-status-chip render-${render.status}`, render.status.replaceAll("_", " "));
    heading.append(title, status);
    card.append(heading);
    const description = node("p", "video-card-message", render.message);
    card.append(description);
    if (render.qa_report) {
      const qa = node("div", "qa-report");
      const status = render.qa_report.ok === true
        ? "Automated checks passed"
        : render.qa_report.ok === false
          ? "Quality checks found a structural issue"
          : "Quality checks partially available";
      qa.append(node("strong", "", status));
      for (const warning of (render.qa_report.warnings || []).slice(0, 4)) {
        qa.append(node("p", "", warning));
      }
      card.append(qa);
    }
    if (render.status === "succeeded" && render.video_url) {
      const video = node("video", "video-preview");
      video.controls = true;
      video.playsInline = true;
      video.preload = "metadata";
      video.src = `${render.video_url}?token=${encodeURIComponent(token)}`;
      const actions = node("div", "video-actions");
      const download = node("a", "button button-secondary small-button", "Download MP4");
      download.href = video.src;
      download.download = `${(render.project_title || "story").replace(/[\\/:*?"<>|]+/g, "_")}.mp4`;
      actions.append(download);
      card.append(video, actions);
    } else if (render.status === "failed" && render.error) {
      card.append(node("p", "video-error", render.error));
    }
    if (render.status === "queued" || render.status === "running") {
      const actions = node("div", "video-actions");
      const cancel = node("button", "button button-secondary small-button", "Cancel render");
      cancel.type = "button";
      cancel.addEventListener("click", async () => {
        cancel.disabled = true;
        try {
          await api(`/api/renders/${encodeURIComponent(render.id)}/cancel`, {
            method: "POST",
            body: JSON.stringify({}),
          });
          showToast("Render cancellation requested.", "success");
          await refreshProjectRenders(render.project_id);
          if (!$("#videos-view").hidden) await refreshVideoLibrary();
        } catch (error) {
          cancel.disabled = false;
          showToast(error.message, "error");
        }
      });
      actions.append(cancel);
      card.append(actions);
    } else if (render.status === "failed" || render.status === "cancelled") {
      const actions = node("div", "video-actions");
      const retry = node("button", "button button-secondary small-button", "Retry render");
      retry.type = "button";
      retry.addEventListener("click", async () => {
        retry.disabled = true;
        try {
          const result = await api(`/api/renders/${encodeURIComponent(render.id)}/retry`, {
            method: "POST",
            body: JSON.stringify({}),
          });
          showToast("A new render was queued.", "success");
          await refreshProjectRenders(render.project_id);
          if (!$("#videos-view").hidden) await refreshVideoLibrary();
          watchRender(result.render_id, render.project_id);
        } catch (error) {
          retry.disabled = false;
          showToast(error.message, "error");
        }
      });
      actions.append(retry);
      card.append(actions);
    }
    return card;
  }

  function upsertVideoCard(container, render) {
    if (!container) return;
    const existing = $(`[data-render-id="${render.id}"]`, container);
    const card = renderVideoCard(render);
    if (existing) existing.replaceWith(card);
    else container.prepend(card);
  }

  async function refreshProjectRenders(projectId) {
    const list = $("#project-renders");
    list.replaceChildren();
    try {
      const data = await api(`/api/projects/${encodeURIComponent(projectId)}/renders`);
      if (state.project?.id !== projectId) return;
      if (!data.renders.length) {
        list.append(node("p", "empty-copy", "No video renders yet."));
      } else {
        data.renders.forEach((render) => {
          list.append(renderVideoCard(render));
          if (render.status === "queued" || render.status === "running") watchRender(render.id, projectId);
        });
      }
    } catch (error) {
      list.append(node("p", "video-error", error.message));
    }
  }

  async function refreshVideoLibrary() {
    const list = $("#video-library");
    try {
      const data = await api("/api/renders");
      list.replaceChildren();
      if (!data.renders.length) {
        list.append(node("p", "empty-copy", "Your rendered MP4s will appear here after you render an approved script."));
      } else {
        data.renders.forEach((render) => {
          list.append(renderVideoCard(render));
          if (render.status === "queued" || render.status === "running") watchRender(render.id, render.project_id);
        });
      }
    } catch (error) {
      list.replaceChildren(node("p", "video-error", error.message));
    }
  }

  async function watchRender(renderId, projectId) {
    if (state.activeRenderPolls.has(renderId)) return;
    state.activeRenderPolls.add(renderId);
    try {
      while (true) {
        await new Promise((resolve) => setTimeout(resolve, 1800));
        const render = await api(`/api/renders/${encodeURIComponent(renderId)}`);
        const projectList = $("#project-renders");
        if (state.project?.id === projectId) upsertVideoCard(projectList, render);
        if (!$("#videos-view").hidden) upsertVideoCard($("#video-library"), render);
        if (render.status !== "queued" && render.status !== "running") {
          showToast(render.status === "succeeded" ? "Video render complete." : render.error || "Video render failed.", render.status === "succeeded" ? "success" : "error");
          refreshDashboard();
          break;
        }
      }
    } catch (error) {
      showToast(error.message, "error");
    } finally {
      state.activeRenderPolls.delete(renderId);
    }
  }

  async function runRenderPreflight() {
    if (!state.project?.id) throw new Error("Open a project before running the render check.");
    const button = $("#render-preflight");
    const report = $("#render-preflight-report");
    button.disabled = true;
    button.textContent = "Checking…";
    report.hidden = false;
    report.replaceChildren(node("p", "field-hint", "Checking local tools, voice settings and project assets…"));
    try {
      const result = await api(`/api/projects/${encodeURIComponent(state.project.id)}/preflight`);
      report.replaceChildren();
      report.append(node("strong", result.ok ? "preflight-heading preflight-ready" : "preflight-heading preflight-blocked", result.ok ? "Ready to start a local render" : "Fix the blocking items before rendering"));
      const list = node("div", "preflight-check-list");
      for (const check of result.checks || []) {
        const stateLabel = check.ok ? "PASS" : check.blocking ? "BLOCK" : "WARN";
        const row = node("div", check.ok ? "preflight-check preflight-pass" : check.blocking ? "preflight-check preflight-fail" : "preflight-check preflight-warn");
        const copy = node("div", "preflight-check-copy");
        copy.append(node("strong", "", check.label), node("p", "field-hint", check.detail));
        row.append(node("span", "preflight-state", stateLabel), copy);
        list.append(row);
      }
      report.append(list, node("p", "preflight-note", result.note || ""));
      if (!result.ok) showEditorMessage("Local render preflight found blocking issues. Fix them before rendering.", "error");
      else if ((result.warnings || []).length) showEditorMessage("Preflight passed with optional warnings.", "success");
      else showEditorMessage("Local render preflight passed.", "success");
      return result;
    } catch (error) {
      report.replaceChildren(node("p", "video-error", error.message));
      throw error;
    } finally {
      button.disabled = !state.project || state.project.status !== "approved";
      button.textContent = "Check local setup";
    }
  }
  async function startRender() {
    if (!state.project) throw new Error("Open a project before rendering.");
    if (state.project.status !== "approved") throw new Error("Approve the current script before rendering.");
    const button = $("#render-video");
    button.disabled = true;
    try {
      const result = await api(`/api/projects/${encodeURIComponent(state.project.id)}/renders`, {
        method: "POST",
        body: JSON.stringify({}),
      });
      showEditorMessage("Render queued. You can keep editing other projects while it runs.", "success");
      await refreshProjectRenders(state.project.id);
      watchRender(result.render_id, state.project.id);
    } finally {
      button.disabled = state.project?.status !== "approved";
    }
  }

  function setJobStatus(message, detail = "The AI job is running in the background.") {
    $("#job-empty").hidden = true;
    $("#job-status").hidden = false;
    $("#job-message").textContent = message;
    $("#job-detail").textContent = detail;
    $("#cancel-ai-job").hidden = !state.activeJobId;
    $("#generation-error").hidden = true;
  }

  async function waitForJob(jobId) {
    state.activeJobId = jobId;
    while (state.activeJobId === jobId) {
      await new Promise((resolve) => setTimeout(resolve, 1200));
      const job = await api(`/api/jobs/${encodeURIComponent(jobId)}`);
      const detail = job.status === "queued"
        ? "Waiting for a worker."
        : job.job_type === "analyze_reference"
          ? "FFmpeg is measuring cuts and audio; Groq vision is inspecting sampled frames."
          : "Groq is generating structured story content.";
      setJobStatus(job.message, detail);
      if (job.status === "succeeded") {
        state.activeJobId = null;
        state.lastFailedJobId = null;
        $("#cancel-ai-job").hidden = true;
        $("#retry-ai-job").hidden = true;
        const project = await api(`/api/projects/${encodeURIComponent(job.result.project_id)}`);
        renderProject(project);
        $("#project-summary").hidden = false;
        $("#project-summary").textContent = "Your project and screenplay are saved locally.";
        await Promise.all([refreshDashboard(), refreshLibrary()]);
        showToast(job.message);
        return;
      }
      if (job.status === "failed" || job.status === "cancelled") {
        state.activeJobId = null;
        state.lastFailedJobId = jobId;
        $("#cancel-ai-job").hidden = true;
        $("#retry-ai-job").hidden = false;
        $("#job-status").hidden = true;
        $("#job-empty").hidden = true;
        $("#generation-error").textContent = job.status === "cancelled"
          ? "AI task cancelled. Your previously saved project data is unchanged."
          : job.error || "Generation failed. Check the local server log.";
        $("#generation-error").hidden = false;
        return;
      }
    }
  }

  async function startJob(path, payload, label) {
    state.lastFailedJobId = null;
    $("#retry-ai-job").hidden = true;
    setJobStatus(label, "Queued locally; no progress is simulated.");
    try {
      const result = await api(path, { method: "POST", body: JSON.stringify(payload) });
      await waitForJob(result.job_id);
    } catch (error) {
      state.activeJobId = null;
      $("#job-status").hidden = true;
      $("#job-empty").hidden = true;
      $("#generation-error").textContent = error.message;
      $("#generation-error").hidden = false;
      throw error;
    }
  }

  function generationPayload() {
    const durationSelection = $("#duration").value;
    const languageCode = $("#language-code").value;
    return {
      input_mode: state.inputMode,
      source_text: $("#source-text").value,
      language_code: languageCode,
      language_name: languageCode === "custom" ? $("#custom-language").value : "",
      category: $("#category").value,
      duration_seconds: durationSelection === "custom" ? Number($("#custom-duration").value) : Number(durationSelection),
      animation_style: $("#animation-style").value,
      tone: $("#tone").value,
      audience: $("#audience").value,
    };
  }

  function parseDialogue(text, original) {
    const oldLines = new Map(original.map((line) => [line.speaker.toLowerCase(), line]));
    return text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean).map((line) => {
      const separator = line.indexOf(":");
      if (separator <= 0) throw new Error("Write dialogue as “Speaker: words”, one line at a time.");
      const speaker = line.slice(0, separator).trim();
      const words = line.slice(separator + 1).trim();
      if (!speaker || !words) throw new Error("Each dialogue line needs a speaker and words.");
      const previous = oldLines.get(speaker.toLowerCase());
      return { speaker, text: words, emotion: previous?.emotion || "neutral" };
    });
  }

  function readScriptEditor() {
    if (!state.project) throw new Error("Open a project before saving the script.");
    const script = structuredClone(state.project.script);
    script.title = $("#script-title").value.trim();
    if (!script.title) throw new Error("Enter a script title.");
    script.scenes = $$(".scene-card", $("#scene-list")).map((card, index) => {
      const values = {};
      $$("[data-field]", card).forEach((input) => { values[input.dataset.field] = input.value; });
      const sceneId = card.dataset.sceneId;
      const originalScene = state.project.script.scenes.find((item) => item.id === sceneId)
        || state.project.script.scenes[index];
      const scene = structuredClone(originalScene);
      const previousMotionSource = JSON.stringify([
        scene.title,
        scene.description,
        scene.characters,
        scene.action,
        scene.dialogue,
        scene.visual_instructions,
      ]);
      const previousEnvironmentSource = JSON.stringify([
        scene.title,
        scene.location,
        scene.description,
        scene.action,
        scene.visual_instructions,
      ]);
      scene.title = values.title.trim();
      scene.location = values.location.trim();
      scene.characters = values.characters.split(",").map((item) => item.trim()).filter(Boolean);
      scene.duration_seconds = Number(values.duration_seconds);
      scene.source_audio_offset_seconds = Number(values.source_audio_offset_seconds || 0);
      scene.source_audio_volume = Number(values.source_audio_volume ?? 0.7);
      scene.source_video_trim_in_seconds = Number(values.source_video_trim_in_seconds || 0);
      scene.source_video_trim_out_seconds = Number(values.source_video_trim_out_seconds || scene.source_video_metadata?.duration_seconds || scene.duration_seconds);
      scene.source_video_playback_rate = Number(values.source_video_playback_rate || 1);
      scene.source_video_fit = values.source_video_fit || "cover";
      scene.source_video_audio_enabled = values.source_video_audio_enabled === "on";
      scene.source_video_volume = Number(values.source_video_volume ?? 0.8);
      scene.source_video_audio_fade_in_seconds = Number(values.source_video_audio_fade_in_seconds ?? 0.15);
      scene.source_video_audio_fade_out_seconds = Number(values.source_video_audio_fade_out_seconds ?? 0.2);
      scene.source_audio_trim_in_seconds = Number(values.source_audio_trim_in_seconds || 0);
      scene.source_audio_trim_out_seconds = Number(values.source_audio_trim_out_seconds || scene.source_audio_metadata?.duration_seconds || scene.duration_seconds);
      scene.source_audio_playback_rate = Number(values.source_audio_playback_rate || 1);
      scene.source_audio_fade_in_seconds = Number(values.source_audio_fade_in_seconds ?? 0.05);
      scene.source_audio_fade_out_seconds = Number(values.source_audio_fade_out_seconds ?? 0.12);
      scene.description = values.description.trim();
      scene.action = values.action.trim();
      scene.dialogue = parseDialogue(values.dialogue, scene.dialogue);
      scene.visual_instructions = values.visual_instructions.trim();
      const updatedMotionSource = JSON.stringify([
        scene.title,
        scene.description,
        scene.characters,
        scene.action,
        scene.dialogue,
        scene.visual_instructions,
      ]);
      const updatedEnvironmentSource = JSON.stringify([
        scene.title,
        scene.location,
        scene.description,
        scene.action,
        scene.visual_instructions,
      ]);
      if (previousMotionSource !== updatedMotionSource) scene.motion_cues = [];
      if (previousEnvironmentSource !== updatedEnvironmentSource) scene.environment_elements = [];
      scene.motion_cues = parseMotionCueLines(values.motion_cues || "");
      scene.camera = values.camera.trim();
      scene.editing_intent = values.editing_intent;
      scene.emotional_tone = values.emotional_tone;
      scene.shot_preference = values.shot_preference;
      scene.camera_preference = values.camera_preference;
      scene.transition_preference = values.transition_preference;
      scene.sound_effects = values.sound_effects.split(/\r?\n/).map((item) => item.trim()).filter(Boolean);
      scene.music_cue = values.music_cue.trim();
      if (!scene.title || !scene.description || !scene.action || !scene.visual_instructions || !scene.camera || !scene.music_cue) {
        throw new Error(`Complete the required fields in scene ${index + 1}.`);
      }
      if (!Number.isFinite(scene.duration_seconds) || scene.duration_seconds <= 0) {
        throw new Error(`Scene ${index + 1} needs a positive duration.`);
      }
      if (!Number.isFinite(scene.source_audio_offset_seconds) || scene.source_audio_offset_seconds < 0 || scene.source_audio_offset_seconds >= scene.duration_seconds) {
        throw new Error(`Scene ${index + 1} audio offset must be within its duration.`);
      }
      if (!Number.isFinite(scene.source_audio_volume) || scene.source_audio_volume < 0 || scene.source_audio_volume > 1) {
        throw new Error(`Scene ${index + 1} audio volume must be between 0 and 1.`);
      }
      const mediaRanges = [
        ["video trim", scene.source_video_trim_in_seconds, scene.source_video_trim_out_seconds, scene.source_video_metadata?.duration_seconds, Boolean(scene.source_video)],
        ["SFX trim", scene.source_audio_trim_in_seconds, scene.source_audio_trim_out_seconds, scene.source_audio_metadata?.duration_seconds, Boolean(scene.source_audio)],
      ];
      for (const [label, start, end, sourceDuration, attached] of mediaRanges) {
        if (attached && (!Number.isFinite(start) || !Number.isFinite(end) || start < 0 || end <= start)) {
          throw new Error(`Scene ${index + 1} ${label} range is invalid.`);
        }
        if (attached && sourceDuration && end > sourceDuration + 0.01) {
          throw new Error(`Scene ${index + 1} ${label} exceeds the imported file duration.`);
        }
      }
      for (const [label, rate] of [["video", scene.source_video_playback_rate], ["SFX", scene.source_audio_playback_rate]]) {
        if (!Number.isFinite(rate) || rate < 0.25 || rate > 4) {
          throw new Error(`Scene ${index + 1} ${label} playback speed must be 0.25–4.0.`);
        }
      }
      if (!Number.isFinite(scene.source_video_volume) || scene.source_video_volume < 0 || scene.source_video_volume > 1) {
        throw new Error(`Scene ${index + 1} video audio volume must be 0–1.`);
      }
      if (!["cover", "contain"].includes(scene.source_video_fit)) {
        throw new Error(`Scene ${index + 1} video sizing must be cover or contain.`);
      }
      for (const [label, fade] of [
        ["video fade-in", scene.source_video_audio_fade_in_seconds],
        ["video fade-out", scene.source_video_audio_fade_out_seconds],
        ["SFX fade-in", scene.source_audio_fade_in_seconds],
        ["SFX fade-out", scene.source_audio_fade_out_seconds],
      ]) {
        if (!Number.isFinite(fade) || fade < 0 || fade > 10) {
          throw new Error(`Scene ${index + 1} ${label} must be between 0 and 10 seconds.`);
        }
      }
      return scene;
    });
    script.voice_profiles = {};
    $$("[data-voice-speaker]", $("#voice-profiles")).forEach((input) => {
      const speakerId = input.value.trim();
      if (speakerId) script.voice_profiles[input.dataset.voiceSpeaker] = speakerId;
    });
    script.voice_settings = {};
    $$("[data-voice-setting]", $("#voice-profiles")).forEach((input) => {
      const speaker = input.dataset.voiceSettingSpeaker;
      if (!script.voice_settings[speaker]) script.voice_settings[speaker] = {};
      script.voice_settings[speaker][input.dataset.voiceSetting] = Number(input.value);
    });
    const currentCast = new Set(
      script.scenes.flatMap((scene) => scene.characters || []).map((name) => String(name).toLocaleLowerCase()),
    );
    script.character_models = Object.fromEntries(
      Object.entries(script.character_models || {}).filter(([name]) =>
        currentCast.has(String(name).toLocaleLowerCase())
      ),
    );
    script.background_music_volume = Number($("#background-music-volume")?.value ?? 0.16);
    script.estimated_duration_seconds = Number(script.scenes.reduce((sum, scene) => sum + scene.duration_seconds, 0).toFixed(2));
    return script;
  }

  async function saveScript(showMessage = true) {
    const script = readScriptEditor();
    const updated = await api(`/api/projects/${encodeURIComponent(state.project.id)}/save`, {
      method: "PATCH",
      body: JSON.stringify({ script }),
    });
    renderProject(updated);
    if (showMessage) showEditorMessage("Script changes saved.", "success");
    return updated;
  }

  async function handleSceneRegeneration(index, button) {
    try {
      const scene = $(`.scene-card[data-scene-index="${index}"]`, $("#scene-list"));
      const instruction = $('[data-field="regenerate_instruction"]', scene).value;
      await saveScript(false);
      const currentButton = $(`[data-regenerate-scene="${index}"]`, $("#scene-list"));
      currentButton.disabled = true;
      await startJob(
        `/api/projects/${encodeURIComponent(state.project.id)}/scenes/${index}/regenerate`,
        { instruction },
        `Regenerating scene ${index + 1}`,
      );
    } catch (error) {
      showEditorMessage(error.message, "error");
    } finally {
      const currentButton = $(`[data-regenerate-scene="${index}"]`, $("#scene-list"));
      if (currentButton) currentButton.disabled = false;
    }
  }

  function updateInputMode(mode) {
    state.inputMode = mode;
    $$(".mode-button").forEach((button) => {
      button.classList.toggle("selected", button.dataset.inputMode === mode);
    });
    $("#source-label").textContent = mode === "topic" ? "What should the video be about?" : "Paste or import your script";
    $("#source-text").placeholder = mode === "topic"
      ? "A shy young inventor builds a tiny robot that helps a lonely neighborhood reconnect..."
      : "Paste a full script. The AI will preserve its important details while shaping it into scenes.";
  }

  async function boot() {
    $$("[data-view]").forEach((button) => button.addEventListener("click", () => setView(button.dataset.view)));
    $$(".mode-button").forEach((button) => button.addEventListener("click", () => updateInputMode(button.dataset.inputMode)));
    $("#source-text").addEventListener("input", (event) => {
      $("#char-count").textContent = `${event.target.value.length.toLocaleString()} / 30,000`;
    });
    $("#language-code").addEventListener("change", (event) => {
      $("#custom-language").hidden = event.target.value !== "custom";
      $("#custom-language").required = event.target.value === "custom";
    });
    $("#duration").addEventListener("change", (event) => {
      $("#custom-duration").hidden = event.target.value !== "custom";
      $("#custom-duration").required = event.target.value === "custom";
    });
    $("#script-file").addEventListener("change", async (event) => {
      const file = event.target.files?.[0];
      if (!file) return;
      if (file.size > 1_000_000) {
        showToast("Text files must be 1 MB or smaller.", "error");
        event.target.value = "";
        return;
      }
      try {
        updateInputMode("script");
        $("#source-text").value = await file.text();
        $("#char-count").textContent = `${$("#source-text").value.length.toLocaleString()} / 30,000`;
        showToast(`Loaded ${file.name}`);
      } catch {
        showToast("The selected text file could not be read.", "error");
      }
    });
    $("#create-form").addEventListener("submit", async (event) => {
      event.preventDefault();
      $("#form-error").hidden = true;
      $("#generate-button").disabled = true;
      $("#project-editor").hidden = true;
      $("#project-summary").hidden = true;
      try {
        const payload = generationPayload();
        if (!payload.source_text.trim()) throw new Error("Enter a topic or script first.");
        await startJob("/api/generations", payload, "Generating concepts and a complete script");
      } catch (error) {
        $("#form-error").textContent = error.message;
        $("#form-error").hidden = false;
      } finally {
        $("#generate-button").disabled = false;
      }
    });
    $("#cancel-ai-job").addEventListener("click", async () => {
      const jobId = state.activeJobId;
      if (!jobId) return;
      const button = $("#cancel-ai-job");
      button.disabled = true;
      try {
        await api(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, {
          method: "POST",
          body: JSON.stringify({}),
        });
        showToast("AI task cancellation requested.", "success");
      } catch (error) {
        showToast(error.message, "error");
      } finally {
        button.disabled = false;
      }
    });
    $("#retry-ai-job").addEventListener("click", async () => {
      const jobId = state.lastFailedJobId;
      if (!jobId) return;
      const button = $("#retry-ai-job");
      button.disabled = true;
      try {
        const result = await api(`/api/jobs/${encodeURIComponent(jobId)}/retry`, {
          method: "POST",
          body: JSON.stringify({}),
        });
        button.hidden = true;
        await waitForJob(result.job_id);
      } catch (error) {
        showToast(error.message, "error");
      } finally {
        button.disabled = false;
      }
    });
    $("#character-models").addEventListener("change", async (event) => {
      const input = event.target.closest("[data-upload-character-model]");
      if (input) await uploadCharacterModel(input);
    });
    $("#character-models").addEventListener("click", async (event) => {
      const button = event.target.closest("[data-assign-character-model]");
      if (!button) return;
      try {
        await assignCharacterModel(button);
      } catch (error) {
        showEditorMessage(error.message, "error");
      }
    });
    $("#scene-list").addEventListener("dragstart", (event) => {
      const handle = event.target.closest("[data-drag-scene]");
      if (!handle) {
        event.preventDefault();
        return;
      }
      const card = handle.closest(".scene-card");
      if (!card) return;
      state.draggingSceneId = card.dataset.sceneId;
      card.classList.add("scene-dragging");
      if (event.dataTransfer) {
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("text/plain", state.draggingSceneId);
      }
    });
    $("#scene-list").addEventListener("dragover", (event) => {
      if (!state.draggingSceneId) return;
      const target = event.target.closest(".scene-card");
      if (!target || target.dataset.sceneId === state.draggingSceneId) return;
      event.preventDefault();
      const list = $("#scene-list");
      const dragging = $$(".scene-card", list).find((card) => card.dataset.sceneId === state.draggingSceneId);
      if (!dragging) return;
      const bounds = target.getBoundingClientRect();
      const insertAfter = event.clientY > bounds.top + bounds.height / 2;
      list.insertBefore(dragging, insertAfter ? target.nextSibling : target);
    });
    $("#scene-list").addEventListener("drop", (event) => {
      if (!state.draggingSceneId) return;
      event.preventDefault();
      refreshSceneOrderControls();
      renderTimeline({ script: { scenes: timelineSceneDataFromCards(), background_music: state.project?.script?.background_music } });
    });
    $("#scene-list").addEventListener("dragend", () => {
      $(".scene-card.scene-dragging", $("#scene-list")).forEach((card) => card.classList.remove("scene-dragging"));
      state.draggingSceneId = null;
      refreshSceneOrderControls();
      renderTimeline({ script: { scenes: timelineSceneDataFromCards(), background_music: state.project?.script?.background_music } });
    });
    $("#scene-list").addEventListener("change", async (event) => {
      const input = event.target.closest("[data-upload-scene-clip]");
      const audioInput = event.target.closest("[data-upload-scene-audio]");
      if (input) await uploadSceneClip(input);
      if (audioInput) await uploadSceneAudio(audioInput);
      if (event.target.matches('[data-field="duration_seconds"], [data-field="title"], [data-field="dialogue"]')) {
        renderTimeline({ script: { scenes: timelineSceneDataFromCards(), background_music: state.project?.script?.background_music } });
      }
    });
    $("#timeline-view").addEventListener("click", (event) => {
      const segment = event.target.closest("[data-timeline-scene-id]");
      if (!segment) return;
      const card = $$(".scene-card", $("#scene-list")).find((item) => item.dataset.sceneId === segment.dataset.timelineSceneId);
      card?.scrollIntoView({ behavior: "smooth", block: "center" });
    });
    $("#background-music-volume").addEventListener("input", (event) => {
      $("#background-music-volume-label").textContent = `${Math.round(Number(event.target.value) * 100)}%`;
    });
    $("#upload-background-music").addEventListener("click", async () => {
      try {
        await uploadBackgroundMusic();
      } catch (error) {
        showEditorMessage(error.message, "error");
      }
    });
    $("#analyze-reference").addEventListener("click", async () => {
      try {
        await uploadReferenceVideo();
      } catch (error) {
        showEditorMessage(error.message, "error");
      }
    });
    $("#save-script").addEventListener("click", async () => {
      try {
        await saveScript();
      } catch (error) {
        showEditorMessage(error.message, "error");
      }
    });
    $("#approve-script").addEventListener("click", async () => {
      const button = $("#approve-script");
      button.disabled = true;
      try {
        await saveScript(false);
        const approved = await api(`/api/projects/${encodeURIComponent(state.project.id)}/approve`, {
          method: "PATCH",
          body: JSON.stringify({}),
        });
        renderProject(approved);
        showEditorMessage("Script approved. You can now render a local, code-generated MP4.", "success");
        await refreshDashboard();
      } catch (error) {
        showEditorMessage(error.message, "error");
      } finally {
        button.disabled = false;
      }
    });
    $("#project-editor").addEventListener("click", async (event) => {
      const previewButton = event.target.closest("[data-preview-voice]");
      if (previewButton) {
        try {
          await previewCharacterVoice(previewButton);
        } catch (error) {
          showEditorMessage(error.message, "error");
        }
        return;
      }
      const moveButton = event.target.closest("[data-move-scene]");
      if (moveButton) {
        const card = moveButton.closest(".scene-card");
        if (card) moveScene(card, Number(moveButton.dataset.moveScene));
        return;
      }
      const conceptButton = event.target.closest("[data-concept-id]");
      if (conceptButton) {
        conceptButton.disabled = true;
        try {
          await saveScript(false);
          await startJob(
            `/api/projects/${encodeURIComponent(state.project.id)}/select-concept`,
            { concept_id: conceptButton.dataset.conceptId },
            "Writing a screenplay for the selected concept",
          );
        } catch (error) {
          showEditorMessage(error.message, "error");
        } finally {
          conceptButton.disabled = false;
        }
        return;
      }
      const regenerateButton = event.target.closest("[data-regenerate-scene]");
      if (regenerateButton) {
        await handleSceneRegeneration(Number(regenerateButton.dataset.regenerateScene), regenerateButton);
      }
    });
    document.addEventListener("click", async (event) => {
      const projectButton = event.target.closest("[data-project-id]");
      if (!projectButton) return;
      try {
        const project = await api(`/api/projects/${encodeURIComponent(projectButton.dataset.projectId)}`);
        renderProject(project);
        setView("create");
        $("#project-editor").scrollIntoView({ behavior: "smooth", block: "start" });
      } catch (error) {
        showToast(error.message, "error");
      }
    });
    $("#render-preflight").addEventListener("click", async () => {
      try {
        await runRenderPreflight();
      } catch (error) {
        showEditorMessage(error.message, "error");
      }
    });
    $("#render-video").addEventListener("click", async () => {
      try {
        await startRender();
      } catch (error) {
        showEditorMessage(error.message, "error");
      }
    });
    $("#refresh-videos").addEventListener("click", refreshVideoLibrary);
    $("#theme-toggle").addEventListener("click", () => {
      document.body.classList.toggle("light-theme");
      localStorage.setItem("studio-theme", document.body.classList.contains("light-theme") ? "light" : "dark");
    });
    if (localStorage.getItem("studio-theme") === "light") document.body.classList.add("light-theme");
    await Promise.all([refreshDashboard(), loadSettings()]);
  }

  boot().catch((error) => showToast(error.message, "error"));
})();
