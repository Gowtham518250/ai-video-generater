import { readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderMedia, selectComposition } from "@remotion/renderer";

const directory = path.dirname(fileURLToPath(import.meta.url));
const [inputPath, outputPath] = process.argv.slice(2);

if (!inputPath || !outputPath) {
  throw new Error("Usage: node render.mjs <input-props.json> <output.mp4>");
}

const inputProps = JSON.parse(await readFile(inputPath, "utf8"));
const serveUrl = await bundle({
  entryPoint: path.join(directory, "src", "index.jsx"),
  onProgress: (progress) => {
    if (progress === 100) console.log("STUDIO_PROGRESS 0");
  },
});
const composition = await selectComposition({
  serveUrl,
  id: "StoryVideo",
  inputProps,
});

await renderMedia({
  composition,
  serveUrl,
  codec: "h264",
  outputLocation: outputPath,
  inputProps,
  concurrency: 2,
  crf: 20,
  pixelFormat: "yuv420p",
  logLevel: "error",
  onProgress: ({ progress }) => {
    console.log(`STUDIO_PROGRESS ${Math.round(progress * 100)}`);
  },
});
