import { expect, request, test, type APIRequestContext, type Page } from "@playwright/test";

/**
 * Farmer login -> create batch -> receive simulated measurement -> warning generated ->
 * view dashboard -> acknowledge warning.
 * All data is fictional; the device is registered as a simulator so data is labelled.
 */
const BASE = process.env.E2E_BASE_URL ?? "http://localhost:3000";
const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? "demo-admin@example.com";
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? "Demo-kavu-2026";
const PASSWORD = "E2e-farmer-2026";

async function csrfApi(email: string, password: string): Promise<APIRequestContext> {
  const ctx = await request.newContext({ baseURL: BASE });
  const res = await ctx.post("/api/v1/auth/login", { data: { identifier: email, password } });
  expect(res.ok(), await res.text()).toBeTruthy();
  const state = await ctx.storageState();
  const csrf = state.cookies.find((c) => c.name === "ks_csrf")!.value;
  await ctx.dispose();
  return request.newContext({ baseURL: BASE, storageState: state, extraHTTPHeaders: { "X-CSRF-Token": csrf } });
}

async function registerFarmer(): Promise<{ email: string; id: string }> {
  const ctx = await request.newContext({ baseURL: BASE });
  const email = `e2e-${Date.now()}@example.com`;
  const res = await ctx.post("/api/v1/auth/register", {
    data: { full_name: "Mkulima wa Majaribio (fictional)", email, password: PASSWORD, region: "Iringa" },
  });
  expect(res.status(), await res.text()).toBe(201);
  const body = await res.json();
  await ctx.dispose();
  return { email, id: body.user.id };
}

async function login(page: Page, email: string) {
  await page.goto("/login");
  await page.getByRole("radio", { name: "Barua pepe" }).click();
  await page.getByLabel("Barua pepe", { exact: true }).fill(email);
  await page.getByLabel("Nenosiri", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Ingia" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
}

async function createBatch(page: Page, location: string): Promise<string> {
  await page.goto("/batches/new");
  await page.getByLabel(/Kiasi/).fill("8");
  await page.getByLabel("Mahali pa kuhifadhi").fill(location);
  await page.getByRole("button", { name: "Sajili kundi" }).click();
  await expect(page).toHaveURL(/\/batches\/[0-9a-f-]{36}$/);
  await expect(page.getByText(location).first()).toBeVisible();
  return page.url().split("/").pop()!;
}

test("farmer receives a simulated measurement warning and acknowledges it", async ({ page }) => {
  const farmer = await registerFarmer();
  await login(page, farmer.email);
  await expect(page.getByRole("heading", { name: /Habari/ })).toBeVisible();

  const batchId = await createBatch(page, "Ghala la majaribio E2E");

  // Administrator provisions a simulator device for this farmer and pairs it.
  const admin = await csrfApi(ADMIN_EMAIL, ADMIN_PASSWORD);
  const code = `E2E-${Date.now().toString(36).toUpperCase()}`;
  const dev = await admin.post("/api/v1/devices", {
    data: { device_code: code, name: "E2E simulator", is_simulator: true, owner_id: farmer.id },
  });
  expect(dev.status(), await dev.text()).toBe(201);
  const { device, api_key } = await dev.json();
  const pair = await admin.post(`/api/v1/devices/${device.id}/assign`, { data: { batch_id: batchId } });
  expect(pair.ok(), await pair.text()).toBeTruthy();

  // The simulated device sends a reading above the moisture criterion.
  const sim = await request.newContext({ baseURL: BASE });
  const telemetry = await sim.post("/api/v1/telemetry/measurements", {
    headers: { "X-Device-Key": api_key },
    data: {
      event_id: `${code}-0001`,
      device_id: code,
      measured_at: new Date().toISOString(),
      temperature_c: 30.4,
      relative_humidity_pct: 66,
      grain_moisture_pct: 17.2,
      simulated: true,
    },
  });
  expect(telemetry.status(), await telemetry.text()).toBe(201);
  const ingest = await telemetry.json();
  expect(ingest.is_simulated).toBe(true);
  expect(ingest.evaluations[0].rule_code).toBe("MOISTURE_ABOVE_CRITERION");

  // Dashboard shows the stored measurement, the warning and simulated labelling.
  await page.goto("/dashboard");
  await expect(page.getByText("Baadhi ya data hapa ni ya majaribio", { exact: false })).toBeVisible();
  await expect(page.getByRole("link", { name: /Tahadhari hai\s*1/ })).toBeVisible();
  await expect(page.getByRole("cell", { name: /17\.2%/ })).toBeVisible();
  await expect(page.getByText("Endelea kukausha").first()).toBeVisible();

  // Batch detail recommends continued drying, not "safe".
  await page.goto(`/batches/${batchId}`);
  await expect(page.getByText("Endelea kukausha nafaka, kisha pima unyevu tena", { exact: false })).toBeVisible();

  // Acknowledge the warning with a note.
  await page.goto("/alerts");
  const item = page.getByTestId("alert-item").first();
  await expect(item).toContainText("Unyevu wa nafaka uko juu ya kigezo cha kuhifadhi");
  await item.click();
  const detail = page.getByTestId("alert-detail");
  await detail.getByLabel(/Rekodi hatua uliyochukua/).fill("Nimeanika mahindi kwenye turubai.");
  await detail.getByRole("button", { name: "Nimeona" }).click();
  await expect(detail.getByText("Imepokelewa").first()).toBeVisible();
  await expect(detail.getByText("Nimeanika mahindi kwenye turubai.")).toBeVisible();

  // Switching to English works throughout.
  await page.getByRole("button", { name: "EN" }).first().click();
  await expect(detail.getByText("Acknowledged").first()).toBeVisible();

  await admin.dispose();
  await sim.dispose();
});

test("batch created offline is queued and synchronised on reconnect", async ({ page, context }) => {
  const farmer = await registerFarmer();
  await login(page, farmer.email);
  await page.goto("/batches/new");
  await expect(page.getByLabel("Mahali pa kuhifadhi")).toBeVisible();

  await context.setOffline(true);
  await expect(page.getByTestId("sync-indicator").first()).toContainText("Nje ya mtandao");
  await page.getByLabel("Mahali pa kuhifadhi").fill("Ghala bila mtandao");
  await page.getByRole("button", { name: "Sajili kundi" }).click();
  // Durable signals (the toast may vanish when the offline navigation reloads the page).
  await expect(page.getByTestId("sync-indicator").first()).toContainText("1");
  await page.goto("/batches").catch(() => undefined); // served from the service worker cache
  await expect(page.getByTestId("queued-batches")).toContainText("Ghala bila mtandao");

  await context.setOffline(false);
  await page.goto("/batches");
  await expect(page.getByTestId("batch-card").filter({ hasText: "Ghala bila mtandao" })).toBeVisible({ timeout: 45_000 });
  await expect(page.getByTestId("queued-batches")).toHaveCount(0);

  // Reloading while offline: the service worker serves the app shell and the list comes from
  // this device's IndexedDB copy, explicitly labelled as cached.
  await page.waitForFunction(() => navigator.serviceWorker?.controller !== null);
  await context.setOffline(true);
  await page.reload();
  await expect(page.getByTestId("offline-banner")).toBeVisible();
  await expect(page.getByTestId("batch-card").filter({ hasText: "Ghala bila mtandao" })).toBeVisible();
  await expect(page.getByText(/Data iliyohifadhiwa kwenye kifaa hiki tangu/)).toBeVisible();
  await context.setOffline(false);
});

test("farmer cannot open another farmer's batch @mobile", async ({ page }) => {
  const owner = await registerFarmer();
  await login(page, owner.email);
  const batchId = await createBatch(page, "Ghala binafsi");
  await page.context().clearCookies();
  const intruder = await registerFarmer();
  await login(page, intruder.email);
  await page.goto(`/batches/${batchId}`);
  await expect(page.getByRole("alert").filter({ hasText: "Haikupatikana au huna ruhusa" })).toBeVisible();
});

test("new farmer registers through the two-step form @mobile", async ({ page }) => {
  const phone = `07${String(Date.now()).slice(-8)}`;
  await page.goto("/register");
  await expect(page.getByText("Hatua 1 kati ya 2")).toBeVisible();
  await page.getByLabel("Jina kamili").fill("Mkulima Mpya (fictional)");
  await page.getByLabel("Namba ya simu").fill(phone);
  await page.getByLabel(/^Mkoa/).selectOption("Morogoro");
  await page.getByRole("button", { name: "Endelea" }).click();

  const password = page.getByLabel("Nenosiri", { exact: true });
  await password.fill("Mahindi2026");
  // Eye toggle reveals and hides the password.
  await expect(password).toHaveAttribute("type", "password");
  await page.getByRole("button", { name: "Onyesha nenosiri" }).first().click();
  await expect(password).toHaveAttribute("type", "text");
  await page.getByRole("button", { name: "Ficha nenosiri" }).first().click();
  await expect(password).toHaveAttribute("type", "password");

  await page.getByLabel("Rudia nenosiri").fill("Mahindi2026");
  await expect(page.getByTestId("password-strength")).toContainText("Manenosiri yanalingana");
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Jisajili" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await expect(page.getByRole("heading", { name: /Habari/ })).toBeVisible();

  // ...and can sign in again with the phone number.
  await page.context().clearCookies();
  await page.goto("/login");
  await page.getByLabel("Namba ya simu").fill(phone);
  await page.getByLabel("Nenosiri", { exact: true }).fill("Mahindi2026");
  await page.getByRole("button", { name: "Ingia" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
});

test("moisture assessment with a handheld meter flags uneven drying", async ({ page }) => {
  const farmer = await registerFarmer();
  await login(page, farmer.email);
  const batchId = await createBatch(page, "Ghala la tathmini E2E");
  await page.goto(`/assessment?batch=${batchId}`);
  await expect(page.getByRole("heading", { name: "Tathmini ya unyevu wa nafaka" })).toBeVisible();
  await page.getByLabel(/Sampuli 1/).fill("12.6");
  await page.getByLabel(/Sampuli 2/).fill("13.0");
  await page.getByLabel(/Sampuli 3/).fill("15.4");
  await expect(page.getByTestId("sample-summary")).toContainText("13.7%"); // live average preview
  await page.getByRole("button", { name: "Hifadhi tathmini" }).click();
  const result = page.getByTestId("assessment-result");
  await expect(result).toContainText("Unyevu unatofautiana kati ya sampuli");
  await expect(result).toContainText("Endelea kukausha nafaka");
  await page.goto("/alerts");
  await expect(page.getByTestId("alert-item").filter({ hasText: "Unyevu unatofautiana" })).toBeVisible();
});

// ---- Farmers with unreliable internet -------------------------------------------------------

test("offline moisture assessment shows provisional advice, then syncs", async ({ page, context }) => {
  const farmer = await registerFarmer();
  await login(page, farmer.email);
  const batchId = await createBatch(page, "Ghala la ushauri bila mtandao");
  const rulesPack = page.waitForResponse((r) => r.url().includes("/api/v1/rules/offline-pack") && r.ok());
  await page.goto(`/assessment?batch=${batchId}`);
  await rulesPack; // the phone keeps the server's rules for offline advice
  await expect(page.getByRole("heading", { name: "Tathmini ya unyevu wa nafaka" })).toBeVisible();
  await page.waitForFunction(() => navigator.serviceWorker?.controller !== null);

  await context.setOffline(true);
  await page.getByLabel(/Sampuli 1/).fill("13.0");
  await page.getByLabel(/Sampuli 2/).fill("13.2");
  await page.getByLabel(/Sampuli 3/).fill("15.6");
  await page.getByRole("button", { name: "Hifadhi tathmini" }).click();
  await expect(page.getByText("Ushauri wa awali — bila mtandao")).toBeVisible();
  await expect(page.getByTestId("provisional-notice")).toContainText("umehesabiwa kwenye simu");
  const result = page.getByTestId("assessment-result");
  await expect(result).toContainText("Endelea kukausha nafaka");
  await expect(result).toContainText("13.93%");

  await context.setOffline(false);
  await expect(page.getByTestId("sync-indicator").first()).not.toContainText("1", { timeout: 45_000 });
  await page.goto("/alerts");
  await expect(page.getByTestId("alert-item").filter({ hasText: "Unyevu wa nafaka uko juu" })).toBeVisible({
    timeout: 30_000,
  });
});

test("alert acknowledged offline is queued and recorded with the phone's time", async ({ page, context }) => {
  const farmer = await registerFarmer();
  const api = await csrfApi(farmer.email, PASSWORD);
  const batch = await (await api.post("/api/v1/batches", { data: { harvest_date: new Date().toISOString().slice(0, 10), quantity_value: 5, quantity_unit: "BAGS_100KG", storage_location: "Ghala E2E tahadhari" } })).json();
  const m = await api.post(`/api/v1/batches/${batch.id}/measurements/manual`, {
    data: { measured_at: new Date().toISOString(), grain_moisture_pct: 16.0, moisture_method: "calibrated_meter" },
  });
  expect(m.status(), await m.text()).toBe(201);
  const alert = (await (await api.get("/api/v1/alerts")).json()).items[0];

  await login(page, farmer.email);
  await page.goto(`/alerts?id=${alert.id}`);
  await expect(page.getByRole("button", { name: "Nimeona" })).toBeVisible();
  await page.waitForFunction(() => navigator.serviceWorker?.controller !== null);

  await context.setOffline(true);
  await page.getByRole("button", { name: "Nimeona" }).click();
  await expect(page.getByTestId("alert-queued")).toContainText("itatumwa ukiwa mtandaoni");
  await expect(page.getByRole("button", { name: "Nimeona" })).toHaveCount(0);

  await context.setOffline(false);
  await expect
    .poll(async () => (await (await api.get(`/api/v1/alerts/${alert.id}`)).json()).status, { timeout: 45_000 })
    .toBe("ACKNOWLEDGED");
  await page.reload();
  await expect(page.getByText("ilirekodiwa bila mtandao")).toBeVisible();
  await api.dispose();
});

test("settings explain the SMS commands for basic phones", async ({ page }) => {
  const farmer = await registerFarmer();
  const api = await csrfApi(farmer.email, PASSWORD);
  const channels = await (await api.get("/api/v1/notifications/channels")).json();
  await api.dispose();
  test.skip(!channels.sms_commands?.available, "inbound SMS is not enabled on this stack");
  await login(page, farmer.email);
  await page.goto("/settings");
  const card = page.getByTestId("sms-commands");
  await expect(card).toContainText("Tumia SMS bila intaneti");
  await expect(card).toContainText("KAVU MZ-1 13.2 13.8");
  if (channels.sms_commands.number) await expect(card).toContainText(channels.sms_commands.number);
});

test("batch pages are prepared in the background and open offline @mobile", async ({ page, context }) => {
  const farmer = await registerFarmer();
  const api = await csrfApi(farmer.email, PASSWORD);
  const res = await api.post("/api/v1/batches", {
    data: { harvest_date: new Date().toISOString().slice(0, 10), quantity_value: 3, quantity_unit: "BAGS_100KG", storage_location: "Ghala lililoandaliwa" },
  });
  const batch = await res.json();
  await api.dispose();

  await login(page, farmer.email); // the batch page itself is never opened online
  await expect
    .poll(() => page.evaluate(async (id) => Boolean(await caches.match(`/batches/${id}`)), batch.id), {
      timeout: 30_000,
    })
    .toBe(true);
  await page.waitForTimeout(1_500); // let the page's scripts finish caching

  await context.setOffline(true);
  await page.goto(`/batches/${batch.id}`);
  await expect(page.getByText("Ghala lililoandaliwa").first()).toBeVisible();
  await expect(page.getByTestId("offline-banner")).toBeVisible();
  await context.setOffline(false);
});
