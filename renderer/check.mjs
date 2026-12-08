import path from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";

const directory = path.dirname(fileURLToPath(import.meta.url));
const output = await bundle({
  entryPoint: path.join(directory, "src", "index.jsx"),
  onProgress: (progress) => {
    if (progress === 100) console.log("Remotion composition bundle complete.");
  },
});
if (!output) {
  throw new Error("Remotion bundler did not return a serve URL.");
}
