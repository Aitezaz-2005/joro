import { defineConfig, devices } from "@playwright/test";

// Integration run of the organization tenancy flow: real FastAPI Backend, real PostgreSQL TEST database,
// mocked Supabase Auth boundary. Run it with `npm run test:e2e:integration`.
//
// Requirements:
//   JORO_TEST_DATABASE_URL  a SEPARATE local or test PostgreSQL with the migrations applied
//                           (see docs/TEST_DATABASE.md). Never the hosted Supabase project.
//   JORO_E2E_BACKEND_COMMAND (optional) command that starts the Backend in ../backend. Default: uv run uvicorn.
//   JORO_E2E_PYTHON          (optional) Python used to seed the test users. Default: python.
// Both servers are started and stopped by Playwright for the duration of the run.

const databaseUrl = process.env.JORO_TEST_DATABASE_URL;
if (!databaseUrl) {
  throw new Error(
    "Set JORO_TEST_DATABASE_URL to a separate local or test database (docs/TEST_DATABASE.md).",
  );
}
if (/supabase\.(co|com|net)/i.test(databaseUrl)) {
  throw new Error(
    "JORO_TEST_DATABASE_URL points at a Supabase-hosted database. Use a local or test database.",
  );
}

process.env.JORO_E2E_REAL_API = "1";

const WEB_PORT = 4174;
// Not 8000, so the run never collides with a Backend you already started for development.
const API_PORT = Number(process.env.JORO_E2E_API_PORT ?? 8010);
const WEB_URL = `http://localhost:${WEB_PORT}`;
const API_URL = `http://localhost:${API_PORT}`;
// Test-only HS256 key for the throw-away Backend this config starts. Not a real secret.
const JWT_SECRET = "e2e-only-secret-with-enough-length-0123456789-abcdef"; // gitleaks:allow
process.env.JORO_E2E_JWT_SECRET = JWT_SECRET;
process.env.JORO_E2E_API_URL = API_URL;

export default defineConfig({
  testDir: "./e2e",
  testMatch: [
    "organization-tenancy.spec.ts",
    "events-registration-attendance.spec.ts",
    "core-flow-live.spec.ts",
  ],
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 180_000, // the real Backend flow takes about a minute
  reporter: [["list"], ["html", { outputFolder: "playwright-report-integration", open: "never" }]],
  use: { baseURL: WEB_URL, trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command:
        process.env.JORO_E2E_BACKEND_COMMAND ??
        `uv run uvicorn app.main:app --host 127.0.0.1 --port ${API_PORT}`,
      cwd: "../backend",
      url: `${API_URL}/health/live`,
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        ENVIRONMENT: "test",
        DATABASE_URL: databaseUrl.replace(/^postgres(ql)?:\/\//, "postgresql+asyncpg://"),
        ALLOWED_ORIGINS: WEB_URL,
        LOG_LEVEL: "WARNING",
        SUPABASE_URL: "http://localhost:54321",
        JWT_ALGORITHMS: "HS256",
        SUPABASE_JWT_SECRET: JWT_SECRET,
        RATE_LIMIT_WRITE_PER_MINUTE: "1000",
        RATE_LIMIT_READ_PER_MINUTE: "1000",
      },
    },
    {
      // A separate output folder keeps the normal `dist` untouched. Explicit VITE_ values override
      // frontend/.env, so this build never points at the hosted project.
      command: `npx vite build --outDir dist-e2e --emptyOutDir && npx vite preview --outDir dist-e2e --port ${WEB_PORT} --strictPort`,
      url: WEB_URL,
      reuseExistingServer: false,
      timeout: 180_000,
      env: {
        VITE_API_BASE_URL: API_URL,
        VITE_SUPABASE_URL: "http://localhost:54321",
        VITE_SUPABASE_ANON_KEY: "e2e-placeholder-anon-key",
      },
    },
  ],
});
