import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests run against a running stack (web + API + PostgreSQL), e.g.
 *   docker compose up -d   (or the local dev commands in README.md)
 * and demo data from `python -m app.cli seed-demo` (admin used to provision devices).
 */
export default defineConfig({
  testDir: "./tests/e2e",
  timeout: 90_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    locale: "sw-TZ",
    trace: "off",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "mobile", use: { ...devices["Pixel 7"] }, grep: /@mobile/ },
  ],
});
