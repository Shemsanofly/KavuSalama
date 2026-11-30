import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { routerMock, renderWithProviders } from "../test-utils";
import { CachedDataNotice } from "@/components/common/states";
import { MonitoringStatusBadge, SourceBadge } from "@/components/common/status";
import { LoginForm } from "@/features/auth/login-form";
import { BatchForm } from "@/features/batches/batch-form";
import { PasswordInput } from "@/components/ui/password-input";
import { passwordRules, passwordScore, PasswordStrength } from "@/features/auth/password-strength";
import { RegisterForm } from "@/features/auth/register-form";
import { SessionProvider } from "@/lib/session";

function json(status: number, body: unknown) {
  return Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } }));
}

describe("status components", () => {
  it("renders monitoring status in Kiswahili by default, never as 'safe'", () => {
    renderWithProviders(<MonitoringStatusBadge status="PROCEED_WITH_CHECKS" withHint />);
    expect(screen.getByText("Kigezo cha unyevu kimefikiwa")).toBeInTheDocument();
    expect(screen.getByText(/ukaguzi mwingine/)).toBeInTheDocument();
    expect(document.body.textContent?.toLowerCase()).not.toContain("safe");
  });

  it("labels simulated data explicitly", () => {
    renderWithProviders(<SourceBadge source="DEVICE" simulated />);
    expect(screen.getByText("Majaribio")).toBeInTheDocument();
  });

  it("tells the user when data is cached", () => {
    renderWithProviders(<CachedDataNotice cachedAt={Date.UTC(2026, 10, 19, 8, 0)} />);
    expect(screen.getByRole("status")).toHaveTextContent(/huenda si ya sasa/i);
  });
});

describe("BatchForm", () => {
  it("validates required fields and rejects future harvest dates", async () => {
    const onSubmit = vi.fn();
    renderWithProviders(<BatchForm submitLabel="Sajili kundi" onSubmit={onSubmit} />);
    const user = userEvent.setup();
    const date = screen.getByLabelText("Tarehe ya mavuno");
    await user.clear(date);
    await user.type(date, "2099-01-01");
    await user.click(screen.getByRole("button", { name: "Sajili kundi" }));
    expect(await screen.findByText("Tarehe haiwezi kuwa ya baadaye")).toBeInTheDocument();
    expect(screen.getAllByText("Sehemu hii inahitajika").length).toBeGreaterThan(0);
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("submits normalised values", async () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    renderWithProviders(<BatchForm submitLabel="Sajili kundi" onSubmit={onSubmit} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/Kiasi/), "12");
    await user.type(screen.getByLabelText("Mahali pa kuhifadhi"), "  Ghala la nyumbani ");
    await user.click(screen.getByRole("button", { name: "Sajili kundi" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalled());
    expect(onSubmit.mock.calls[0][0]).toMatchObject({
      quantity_value: 12,
      quantity_unit: "BAGS_100KG",
      storage_location: "Ghala la nyumbani",
      notes: null,
    });
  });
});

describe("LoginForm", () => {
  const fetchMock = vi.fn();
  beforeEach(() => {
    fetchMock.mockReset();
    routerMock.replace.mockReset();
    vi.stubGlobal("fetch", fetchMock);
  });
  afterEach(() => vi.unstubAllGlobals());

  it("shows a translated error for wrong credentials", async () => {
    fetchMock.mockImplementation((url: string) =>
      url.endsWith("/auth/me")
        ? json(401, { error: { code: "not_authenticated", message: "x" } })
        : json(401, { error: { code: "invalid_credentials", message: "x" } }),
    );
    renderWithProviders(
      <SessionProvider>
        <LoginForm />
      </SessionProvider>,
    );
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Namba ya simu"), "0712345678");
    await user.type(screen.getByLabelText("Nenosiri"), "wrong-pass1");
    await user.click(screen.getByRole("button", { name: "Ingia" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Barua pepe/simu au nenosiri si sahihi.");
  });

  it("redirects officers to their shared batches after login", async () => {
    const officer = { id: "o1", full_name: "Neema", role: "OFFICER", preferred_language: "sw", notification_preferences: {} };
    fetchMock.mockImplementation((url: string) =>
      url.endsWith("/auth/me")
        ? json(401, { error: { code: "not_authenticated", message: "x" } })
        : json(200, { user: officer, expires_at: "2026-11-20T00:00:00Z" }),
    );
    renderWithProviders(
      <SessionProvider>
        <LoginForm />
      </SessionProvider>,
    );
    const user = userEvent.setup();
    await user.click(screen.getByRole("radio", { name: "Barua pepe" }));
    await user.type(screen.getByLabelText("Barua pepe"), "officer@example.com");
    await user.type(screen.getByLabelText("Nenosiri"), "Officer-pass-1");
    await user.click(screen.getByRole("button", { name: "Ingia" }));
    await waitFor(() => expect(routerMock.replace).toHaveBeenCalledWith("/batches"));
  });
});

describe("PasswordInput", () => {
  it("toggles visibility with an accessible eye button", async () => {
    renderWithProviders(<PasswordInput id="pw" aria-label="Nenosiri" defaultValue="Siri-1234" />);
    const user = userEvent.setup();
    const input = screen.getByLabelText("Nenosiri") as HTMLInputElement;
    expect(input.type).toBe("password");
    const toggle = screen.getByRole("button", { name: "Onyesha nenosiri" });
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    expect(toggle).toHaveAttribute("aria-controls", "pw");
    await user.click(toggle);
    expect(input.type).toBe("text");
    expect(screen.getByRole("button", { name: "Ficha nenosiri" })).toHaveAttribute("aria-pressed", "true");
    await user.click(screen.getByRole("button", { name: "Ficha nenosiri" }));
    expect(input.type).toBe("password");
  });

  it("warns when Caps Lock is on", () => {
    renderWithProviders(<PasswordInput id="pw2" aria-label="Nenosiri" />);
    const input = screen.getByLabelText("Nenosiri");
    const event = new KeyboardEvent("keyup", { key: "A", bubbles: true });
    Object.defineProperty(event, "getModifierState", { value: (k: string) => k === "CapsLock" });
    input.dispatchEvent(event);
    return waitFor(() => expect(screen.getByText("Caps Lock imewashwa")).toBeInTheDocument());
  });
});

describe("password strength", () => {
  it("mirrors the API rules", () => {
    expect(passwordRules("short1")).toEqual({ length: false, mix: true });
    expect(passwordRules("longpassword")).toEqual({ length: true, mix: false });
    expect(passwordRules("Mahindi2026")).toEqual({ length: true, mix: true });
    expect(passwordScore("abc")).toBeLessThanOrEqual(1);
    expect(passwordScore("Mahindi2026")).toBeGreaterThanOrEqual(2);
    expect(passwordScore("Mahindi-Salama-2026")).toBe(4);
  });

  it("shows a checklist including password match", () => {
    renderWithProviders(<PasswordStrength password="Mahindi2026" confirm="Mahindi2026" />);
    expect(screen.getByText("Angalau herufi 8")).toBeInTheDocument();
    expect(screen.getByText("Manenosiri yanalingana")).toBeInTheDocument();
    expect(screen.getByText(/Uimara wa nenosiri/)).toBeInTheDocument();
  });
});

describe("RegisterForm (two steps)", () => {
  const fetchMock = vi.fn();
  beforeEach(() => {
    fetchMock.mockReset();
    routerMock.replace.mockReset();
    vi.stubGlobal("fetch", fetchMock);
  });
  afterEach(() => vi.unstubAllGlobals());

  it("validates step 1, then requires the disclaimer acknowledgement before submitting", async () => {
    fetchMock.mockImplementation((url: string) =>
      url.endsWith("/auth/me")
        ? json(401, { error: { code: "not_authenticated", message: "x" } })
        : json(201, { user: { id: "u1", full_name: "Asha", role: "FARMER", preferred_language: "sw", notification_preferences: {} }, expires_at: "2026-12-01T00:00:00Z" }),
    );
    renderWithProviders(
      <SessionProvider>
        <RegisterForm />
      </SessionProvider>,
    );
    const user = userEvent.setup();
    expect(screen.getByText("Hatua 1 kati ya 2")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Endelea" }));
    expect(await screen.findByText("Weka barua pepe au namba ya simu.")).toBeInTheDocument();
    expect(screen.getByTestId("register-step-details")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Jina kamili"), "Asha Mkulima");
    await user.type(screen.getByLabelText("Namba ya simu"), "0712 345 678");
    await user.selectOptions(screen.getByLabelText(/Mkoa/), "Iringa");
    await user.click(screen.getByRole("button", { name: "Endelea" }));
    expect(await screen.findByTestId("register-step-security")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Nenosiri"), "Mahindi2026");
    await user.type(screen.getByLabelText("Rudia nenosiri"), "Mahindi2026");
    await user.click(screen.getByRole("button", { name: "Jisajili" }));
    expect(await screen.findByText("Thibitisha kuwa umeelewa ili kuendelea.")).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith("/auth/register"))).toBe(false);

    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "Jisajili" }));
    await waitFor(() => expect(routerMock.replace).toHaveBeenCalledWith("/dashboard"));
    const [, init] = fetchMock.mock.calls.find(([u]) => String(u).endsWith("/auth/register"))!;
    expect(JSON.parse(init.body)).toMatchObject({ full_name: "Asha Mkulima", phone: "0712 345 678", region: "Iringa", email: null, preferred_language: "sw" });
    expect(JSON.parse(init.body)).not.toHaveProperty("accept");
    expect(JSON.parse(init.body)).not.toHaveProperty("confirm");
  });
});
