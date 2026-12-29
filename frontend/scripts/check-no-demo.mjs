/* global console, process */
// Fails when the production build contains the demo data layer (src/demo).
// Run after `vite build` with VITE_USE_DEMO_DATA unset or "false".
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

const dir = join(import.meta.dirname, "..", "dist", "assets");
// Ids that exist only in src/demo/events.ts.
const markers = ["demo-event-1", "demo-robotics-society"];

if (process.env.VITE_USE_DEMO_DATA === "true") {
  console.log("check-no-demo: skipped, VITE_USE_DEMO_DATA is true");
  process.exit(0);
}

const offenders = readdirSync(dir)
  .filter((name) => name.endsWith(".js"))
  .filter((name) => {
    const text = readFileSync(join(dir, name), "utf8");
    return markers.some((marker) => text.includes(marker));
  });

if (offenders.length > 0) {
  console.error(`check-no-demo: demo data found in ${offenders.join(", ")}`);
  process.exit(1);
}
console.log("check-no-demo: no demo data in the build");
