# PROJECT: AI VIDEO CREATION STUDIO

## Autonomous Script Selection, AI Animation and Video Editing Platform
Act as a senior AI engineer, full-stack developer, animation engineer, and video editing systems architect.

Build a production-ready web application that automatically creates high-quality videos from a user's idea, topic, or uploaded content.

The platform must support two major animation styles:

1. 2D Stick-Figure Animation
2. 3D Animated Videos
The user should be able to select their preferred language, video style, duration, story genre, characters, voice and editing style.

The entire workflow must be automated, from script selection to final video rendering.

IMPORTANT: Do not build just a UI prototype. Implement functional frontend, backend, API integrations, processing pipelines and video rendering.

---

# 1. PRODUCT OBJECTIVE
Build a website where users can:

- Enter a video topic or idea.
- Automatically generate multiple story concepts.
- Let AI select the strongest story.
- Generate a complete script.
- Edit and approve the script.
- Select the video language.
- Select Stick-Figure or 3D animation.
- Generate consistent characters.
- Generate character-specific voices.
- Automatically select appropriate animations.
- Automatically edit the video.
- Preview the video.
- Render and export the final video.
The application should work for different topics and video categories, not just one predefined story.

# 2. TECH STACK
Use the existing project architecture if one already exists. Do not unnecessarily replace working components.

Recommended architecture:

Frontend:

- Next.js or React
- TypeScript
- Tailwind CSS
- Responsive dashboard
- Timeline editor
- Video preview player
Backend:

- Python FastAPI
- PostgreSQL
- Redis
- Background job processing
- REST APIs
AI:

- Groq API for script writing, reasoning and editing decisions.
- Sarvam AI for voice generation.
- Configurable vision model for video and frame understanding.
Animation and Rendering:

- Remotion
- React Three Fiber
- Three.js
- @remotion/three
- HTML5 Canvas or SVG for 2D stick-figure animation.
- Blender with Python for advanced 3D assets and animations.
- FFmpeg for final encoding and audio processing.
Keep provider integrations modular.

# 3. WEBSITE DESIGN
Create a modern professional AI video production dashboard.

Main navigation:

- Dashboard
- Create Video
- Script Library
- Character Library
- Voice Library
- Animation Library
- Video Projects
- Render History
- Settings
Dashboard should display:

- Total videos generated.
- Videos currently processing.
- Recent projects.
- Saved characters.
- Available video templates.
- Rendering status.
- Recent activity.
Design requirements:

- Modern professional interface.
- Dark/light mode.
- Responsive layout.
- Smooth interactions.
- Beautiful video preview area.
- Timeline-based editing interface.
- Clear generation progress.
- No fake buttons or nonfunctional UI.

# 4. CREATE VIDEO WORKFLOW
Create a multi-step video creation workflow.

STEP 1: CONTENT INPUT

Allow users to:

- Enter a topic.
- Enter a story idea.
- Provide a script.
- Upload a text file.
- Upload an existing video for reference analysis.
- Provide a transcript.
- Select a content category.
Categories:

- Comedy
- Education
- Motivation
- Entertainment
- Storytelling
- Horror
- Adventure
- Fantasy
- Business
- Facts
- News explainers
- Custom
STEP 2: LANGUAGE SELECTION

Language selection is mandatory.

Allow users to select languages dynamically based on supported TTS and language-generation capabilities.

Include options such as:

- Telugu
- English
- Hindi
- Tamil
- Kannada
- Malayalam
- Bengali
- Marathi
- Gujarati
- Other supported languages
The selected language must apply consistently to:

1. Script generation.
2. Character dialogues.
3. Narration.
4. Voice generation.
5. Captions.
6. On-screen text.
Do not silently change the language.

Allow users to optionally enable bilingual dialogue or translated subtitles.

STEP 3: VIDEO SETTINGS

Allow users to configure:

Video style:

- Stick-Figure Animation
- 3D Animation
Aspect ratios:

- 9:16 vertical
- 16:9 landscape
- 1:1 square
Duration:

- 15 seconds
- 30 seconds
- 60 seconds
- 90 seconds
- 3 minutes
- Custom
Quality:

- 720p
- 1080p
- 4K where rendering assets and infrastructure support it.
Allow users to select:

- Story genre.
- Tone.
- Audience.
- Animation complexity.
- Editing intensity.
- Voice style.
- Background music preference.

# 5. AUTONOMOUS SCRIPT SELECTION ENGINE
This is one of the most important features.

Use Groq API as the primary script-writing and reasoning engine.

Do not generate a random script immediately.

Implement this pipeline:

A. Topic Understanding

Understand the user's topic, genre, duration, selected language and target audience.

B. Story Concept Generation

Generate three different story concepts.

Each concept should include:

- Title.
- Hook.
- Story summary.
- Main characters.
- Central conflict.
- Twist.
- Ending.
- Estimated duration.
C. Automatic Script Evaluation

Evaluate the concepts based on:

- Hook strength.
- Story clarity.
- Audience engagement.
- Originality.
- Emotional impact.
- Duration suitability.
- Character opportunities.
- Visual animation potential.
D. Automatic Script Selection

Select the highest-scoring script.

Provide a clear explanation of why it was selected.

Allow the user to choose a different concept manually.

E. Complete Script Generation

Generate the final script with:

- Scene descriptions.
- Dialogue.
- Character actions.
- Character emotions.
- Visual instructions.
- Camera instructions.
- Sound effects.
- Music cues.
- Scene duration.
F. Script Editing

Allow users to regenerate individual scenes without rewriting the entire story.

Support:

- Rewrite dialogue.
- Change ending.
- Add a twist.
- Make it funnier.
- Increase suspense.
- Shorten the story.
- Expand the story.
- Change language.
Maintain consistency when regenerating scenes.

# 6. CHARACTER MANAGEMENT ENGINE
Create persistent character identities.

Each character should contain:

- Character ID.
- Character name.
- Description.
- Personality.
- Appearance.
- Voice identity.
- Speaking style.
- Animation capabilities.
- Default expressions.
- Character reference image or 3D model.
- Character proportions and visual properties.
Characters must remain visually and vocally consistent across all scenes.

Support multiple characters in a single video.

Create a reusable Character Library so users can reuse their characters in future projects.

# 7. STICK-FIGURE ANIMATION ENGINE
Build a complete 2D stick-figure animation system.

Use HTML5 Canvas, SVG or React-based animation components.

Required capabilities:

Character actions:

- Walking.
- Running.
- Jumping.
- Sitting.
- Standing.
- Talking.
- Fighting in a non-graphic cartoon style.
- Dancing.
- Laughing.
- Crying.
- Surprised reactions.
- Pointing.
- Waving.
- Falling.
Character expressions:

- Happy.
- Sad.
- Angry.
- Surprised.
- Confused.
- Excited.
- Scared.
Animation capabilities:

- Body movement.
- Arm and leg articulation.
- Facial animation.
- Lip synchronization.
- Character interaction.
- Object interaction.
- Camera zoom.
- Camera pan.
- Scene transitions.
Build a reusable keyframe animation engine.

Do not generate unrelated random movements.

Every animation must correspond to the actual story and dialogue.

Preserve character identity and proportions across scenes.

# 8. 3D ANIMATION ENGINE
Create a separate 3D animation pipeline.

Use:

- Three.js.
- React Three Fiber.
- Remotion Three.
- Blender Python for advanced asset creation and rendering where appropriate.
Support:

- 3D character models.
- Character animation rigs.
- Walking and running cycles.
- Facial expressions.
- Character interactions.
- Procedural environments.
- Lighting.
- Shadows.
- Camera movement.
- Object movement.
- Particle effects.
- Cinematic scene composition.
Use reusable 3D assets.

Provide a scene planner that determines:

- Environment.
- Characters.
- Props.
- Character positions.
- Camera position.
- Camera movements.
- Lighting.
- Animation actions.
- Scene duration.
Do not render the same generic 3D scene for every story.

The visual scene must match the story.

# 9. VOICE GENERATION ENGINE
Integrate Sarvam AI as the primary voice provider.

Use the appropriate documented Sarvam Bulbul TTS model and API schema.

Create a provider abstraction so additional voice providers can be integrated in the future.

Voice requirements:

- Multiple character voices.
- Persistent voice assignment.
- Language selection.
- Emotion and expression controls where supported.
- Speaking pace.
- Pitch controls where supported.
- Dialogue generation.
- Narration.
- Voice preview.
- Audio caching.
- Audio regeneration.
Each character must have its own voice identity.

Example:

Panda:

- Voice ID: panda_voice
- Personality: Funny.
- Delivery: Playful.
Tiger:

- Voice ID: tiger_voice
- Personality: Confident.
- Delivery: Dramatic.
Never randomly change voices between scenes.

Generate individual audio assets for dialogues.

Handle unsupported language or voice combinations explicitly rather than silently substituting another language.

# 10. INTELLIGENT VIDEO EDITING ENGINE
This is the core differentiating feature.

Do not let Groq directly generate arbitrary Remotion code.

Groq must understand the story and create structured editing decisions.

Build a separate Editing Decision Engine.

The engine should determine:

- Where to apply zoom.
- Where to use camera movements.
- Which transitions are appropriate.
- Where to emphasize captions.
- When to apply slow motion.
- When to use fast motion.
- When to add sound effects.
- When to use reaction animations.
- When to add background music.
- When to use cinematic lighting in 3D.
- When to keep a scene visually simple.
Examples:

An emotional dialogue:

- Subtle zoom.
- Slower character movement.
- Soft background music.
A surprising moment:

- Quick camera zoom.
- Surprise expression.
- Appropriate sound effect.
A funny moment:

- Comedic pause.
- Reaction animation.
- Caption emphasis.
A dramatic reveal:

- Camera movement.
- Lighting adjustment.
- Sound design.
Effects must be based on the actual scene content.

Do not overuse effects.

Create a reusable effect library with validated settings.

# 11. REFERENCE VIDEO ANALYZER
Allow users to upload an edited reference video.

Analyze:

- Scene boundaries.
- Cuts.
- Transitions.
- Zooms.
- Camera movements.
- Captions.
- Speed changes.
- Color grading.
- Audio events.
- Music patterns.
Estimate editing timestamps and effect parameters.

Create a structured reference editing profile.

Allow users to apply the inferred style to their own videos.

Do not claim to recover exact original editing keyframes or proprietary effects from rendered footage.

# 12. MASTER TIMELINE GENERATION ENGINE
Create a structured JSON intermediate representation.

The timeline must contain:

- Scene IDs.
- Start and end frames.
- Character IDs.
- Dialogue IDs.
- Audio asset references.
- Animation IDs.
- Camera instructions.
- Effects.
- Captions.
- Music.
- Sound effects.
- Transitions.
The timeline compiler must convert validated JSON into actual Remotion components.

Use frame-based timing.

Validate:

- No negative timestamps.
- No invalid durations.
- No missing assets.
- No accidental audio overlaps.
- No inconsistent character references.
- No scene boundary errors.
- No invalid transitions.
Allow users to edit the timeline manually.

# 13. REMOTION VIDEO RENDERING
Use Remotion as the central video composition and rendering engine.

Create reusable components for:

- Stick-figure scenes.
- Three.js scenes.
- Character animations.
- Audio tracks.
- Animated captions.
- Transitions.
- Motion graphics.
- Backgrounds.
- Camera effects.
Support preview rendering and final rendering.

Implement:

- Rendering jobs.
- Render progress tracking.
- Job cancellation.
- Retry handling.
- Error reporting.
- Asset management.
- Final video storage.
- Download and export.
Integrate FFmpeg for final encoding and audio processing.

# 14. QUALITY ASSURANCE ENGINE
Before marking a video complete, automatically validate:

- Audio exists.
- Video exists.
- Correct aspect ratio.
- Correct duration.
- No black-frame failures.
- No missing scene assets.
- No character identity changes.
- No missing dialogue.
- Captions match the generated speech.
- Correct selected language.
- Audio and video synchronization.
- No unexpected silent sections.
For visual quality, sample rendered frames and check for scene mismatch, incorrect positioning and broken animations.

Provide actionable error messages and allow failed scenes to be regenerated independently.

# 15. DATABASE DESIGN
Create a proper database schema for:

Users
Projects
Scripts
Script Versions
Characters
Character Voice Profiles
Voice Assets
Scenes
Animation Assets
3D Models
Timeline Configurations
Editing Presets
Rendering Jobs
Generated Videos
Reference Videos
User Settings

Store assets separately from database records.

Use secure API key management.

Never expose Groq or Sarvam API keys in frontend code.

# 16. BACKGROUND PROCESSING
Video creation must not block normal API requests.

Use Redis-based background processing.

Suggested job stages:

1. Content analysis.
2. Story generation.
3. Script selection.
4. Script validation.
5. Scene generation.
6. Character planning.
7. Voice generation.
8. Animation generation.
9. Timeline compilation.
10. Video rendering.
11. Quality validation.
12. Export.
Provide live job status updates to the frontend.

Make each stage independently retryable.

Use caching and idempotent processing to prevent duplicate API calls and rendering jobs.

# 17. USER EXPERIENCE
Create a professional editing workspace.

The editor should include:

Left panel:

- Characters.
- Scenes.
- Assets.
- Animation library.
- Voice library.
Center:

- Video preview.
- Playback controls.
- Scene preview.
Bottom:

- Timeline.
- Video tracks.
- Character animation tracks.
- Dialogue tracks.
- Captions.
- Music and sound effects.
Right panel:

- Selected scene properties.
- Character properties.
- Camera settings.
- Animation parameters.
- Audio settings.
- Editing presets.
Allow the user to regenerate only one scene, one dialogue, one character animation or one voice asset.

Do not regenerate the entire video when only a single component changes.

# 18. IMPLEMENTATION STRATEGY
Before implementing:

1. Inspect the existing repository.
2. Understand the current architecture.
3. Identify reusable components.
4. Inspect existing Groq and Remotion integrations.
5. Check actual Sarvam API documentation.
6. Identify missing functionality.
7. Prepare an implementation plan.
Then implement in phases:

PHASE 1:

- Dashboard.
- Video creation form.
- Language selection.
- Groq script generation.
- Automatic script selection.
- Script editor.
PHASE 2:

- Character management.
- Sarvam TTS integration.
- Multi-character dialogue.
- Audio preview.
- Voice identity persistence.
PHASE 3:

- Stick-figure animation engine.
- Animation presets.
- Character movement.
- Lip synchronization.
PHASE 4:

- 3D scene engine.
- Three.js integration.
- 3D character assets.
- Camera and environment controls.
PHASE 5:

- Intelligent editing engine.
- Timeline compiler.
- Effect library.
- Remotion integration.
PHASE 6:

- Reference video analysis.
- Automated quality checks.
- Video rendering.
- Export and project management.

# 19. IMPORTANT DEVELOPMENT RULES

- Implement actual functionality, not placeholder buttons.
- Do not create fake generated videos.
- Do not simulate successful API responses.
- Do not hardcode API keys.
- Do not use random effects as AI editing decisions.
- Do not mix script generation and rendering logic.
- Keep all AI outputs structured and validated.
- Maintain consistent characters and voice identities.
- Preserve user-selected language throughout the pipeline.
- Avoid unnecessary recomputation.
- Keep rendering independent from the web request lifecycle.
- Write reusable, tested components.
- Log errors with enough context to debug them.
- Preserve existing working features.
- Verify each integration before moving to the next phase.

# 20. FINAL EXPECTED RESULT
Deliver a working AI Video Creation Studio where a user can:

1. Enter a topic.
2. Select language.
3. Select video duration and style.
4. Generate multiple story ideas.
5. Automatically select the best script.
6. Edit or approve the script.
7. Generate consistent characters.
8. Generate character-specific voices using Sarvam AI.
9. Create stick-figure or 3D animated scenes.
10. Automatically determine editing decisions.
11. Compile the editing timeline.
12. Preview the video.
13. Render and export the completed video.
The final product should be modular, scalable, maintainable and designed to support additional animation styles, AI providers and editing capabilities.

Start by inspecting the repository and implementing Phase 1. Continue through subsequent phases without breaking previously completed functionality. At the end of each phase, run tests and provide a summary of completed features, remaining work and integration issues.