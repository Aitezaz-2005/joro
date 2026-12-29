import { defineConfig, devices } from "@playwright/test";

// Demo-mode walk and design screenshots (spec 08-frontend-first). Builds the app with
// VITE_USE_DEMO_DATA=true into dist-demo, so the normal dist stays demo-free.
// Run with `npm run test:e2e:demo`. The Supabase Auth boundary and the Joro API are mocked in the
// specs; no backend or hosted service is used.
const PORT = 4175;
const BASE_URL = `http://localhost:${PORT}`;

export default defineConfig({
  testDir: "./e2e",
  testMatch: ["demo-walk.spec.ts", "design-check.spec.ts"],
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 180_000,
  reporter: [["list"], ["html", { outputFolder: "playwright-report-demo", open: "never" }]],
  use: { baseURL: BASE_URL, trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: `npx vite build --outDir dist-demo --emptyOutDir && npx vite preview --outDir dist-demo --port ${PORT} --strictPort`,
    url: BASE_URL,
    reuseExistingServer: false,
    timeout: 180_000,
    env: {
      VITE_USE_DEMO_DATA: "true",
      VITE_API_BASE_URL: "http://localhost:8010",
      VITE_SUPABASE_URL: "http://localhost:54321",
      VITE_SUPABASE_ANON_KEY: "e2e-placeholder-anon-key",
    },
  },
});
