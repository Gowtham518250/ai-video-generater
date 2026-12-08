# AI Video Creation Studio

A local-first story studio that turns a topic or supplied script into scored
story concepts and an editable screenplay. Once approved, the screenplay can
also be rendered into a vertical MP4 using procedural Remotion animation.
Groq is used for writing only; video rendering does not call an AI video
generation service.

## Requirements

- Python 3.10+
- Node.js compatible with Remotion 4
- A Groq API key for script generation

No third-party Python packages are required. Install the JavaScript renderer
dependencies once:

```powershell
Set-Location renderer
npm install
Set-Location ..
```

## Run

```powershell
py -3.12 studio.py
```

The app opens at `http://127.0.0.1:8766/`. Keep the terminal open while AI jobs
or video renders are running. To use another port or keep the browser closed:

```powershell
py -3.12 studio.py --port 8770 --no-browser
```

The server binds to localhost only. Set `GROQ_API_KEY` in the environment or in
a local `.env` beside `studio.py`. For convenience, the app also reads the
existing `Youtube_Automation\.env` file when present. Credentials are only
read by the Python server and are never returned to the browser. The default
script model is `qwen/qwen3.8-27b`; set `GROQ_MODEL` to override it.

The local `.env` file takes precedence over the shared file. Screenplays are
generated in short, numbered parts so requests stay within Groq's output-token
limit. For renders with dialogue, configure `SARVAM_API_KEY`; the default
speech model is `bulbul:v4-flash`. You can optionally set
`SARVAM_TTS_MODEL=bulbul:v3` or `SARVAM_TTS_SPEAKER` in the same `.env` file.
The Studio reports whether speech is configured without exposing credentials.

## Scripts and videos

- Create from a topic or pasted/imported text and choose the output language,
  story category, target duration, animation style, tone and audience.
- Review three scored concepts and an editable scene-by-scene screenplay.
- Select another concept, regenerate individual scenes, save edits and approve
  the screenplay.
- Render an approved screenplay from the **Create video** view. The renderer
  creates black-and-white 2D stick figures against full-color scenes or stylized
  color 3D scenes, choosing scene
  environments and background elements (for example forests, trees, mountains,
  water and animals) from each scene's setting and visual direction, animates
  screenplay actions, and includes Sarvam dialogue audio plus short, subtitled
  action narration so audio gaps between scenes stay within three seconds.
  Speech timing uses measured audio durations, and scene timing adjusts to avoid
  cutting off speech. It does not create photorealistic footage.
- The default speech model is mapped for Bengali, English, Gujarati, Hindi,
  Kannada, Marathi, Tamil and Telugu. Other language/model combinations require
  a compatible configured model and speaker; unsupported combinations fail
  explicitly rather than switching speech providers.
- Find previewable and downloadable MP4s in **Video library**. Files are saved
  under `data\renders`; render status and errors are stored in the local
  SQLite database.
- Rendering runs in one background worker at a time. An interrupted render is
  marked failed when the app restarts; start it again from the approved script.

Instagram publishing and generated source footage are not implemented.

Projects and render jobs are stored in `data\studio.sqlite3`. This directory is
excluded from version control.

## Validate

```powershell
py -3.12 -m unittest discover -s tests -v
py -3.12 -m py_compile studio.py tests\test_studio.py
node --check static\app.js
node --check renderer\render.mjs
```
