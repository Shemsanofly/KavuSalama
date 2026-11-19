import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { routerMock, renderWithProviders } from "../test-utils";
import { CachedDataNotice } from "@/components/common/states";
import { MonitoringStatusBadge, SourceBadge } from "@/components/common/status";
import { LoginForm } from "@/features/auth/login-form";
import { BatchForm } from "@/features/batches/batch-form";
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
    await user.type(screen.getByLabelText("Barua pepe au namba ya simu"), "0712345678");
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
    await user.type(screen.getByLabelText("Barua pepe au namba ya simu"), "officer@example.com");
    await user.type(screen.getByLabelText("Nenosiri"), "Officer-pass-1");
    await user.click(screen.getByRole("button", { name: "Ingia" }));
    await waitFor(() => expect(routerMock.replace).toHaveBeenCalledWith("/batches"));
  });
});
