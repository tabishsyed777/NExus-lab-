import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AppProvider } from "../context/AppContext";
import { Toasts } from "../components/Toasts";
import { ApprovalsPage } from "./ApprovalsPage";

function fakeResponse(body: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: "status",
    headers: new Headers({ "content-type": "application/json" }),
    json: async () => body,
    text: async () => JSON.stringify(body),
  } as unknown as Response;
}

const pendingApproval = {
  id: "a1",
  session_id: "s1",
  kind: "experiment",
  title: "Approve the pre-registered experiment",
  payload: { spec_hash: "abc" },
  status: "pending",
  requested_by: "ORCHESTRATOR",
  decided_by: null,
  decision_note: null,
  decided_at: null,
  created_at: "2026-01-01T00:00:00Z",
};

describe("ApprovalsPage", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("lists pending approvals and decides one through the API", async () => {
    let approvals: unknown[] = [pendingApproval];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/health")) {
        return fakeResponse({
          status: "ok",
          app: "NEXUS LAB",
          version: "0.1.0",
          environment: "test",
          emergency_stop: false,
        });
      }
      if (url.endsWith("/api/controls")) return fakeResponse({ emergency_stop: false });
      if (url.includes("/api/approvals?status=pending")) return fakeResponse(approvals);
      if (url.includes("/api/approvals/a1/decide") && init?.method === "POST") {
        approvals = [];
        return fakeResponse({ ...pendingApproval, status: "approved" });
      }
      return fakeResponse({ detail: `unexpected ${url}` }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const user = userEvent.setup();
    render(
      <AppProvider>
        <MemoryRouter>
          <ApprovalsPage />
        </MemoryRouter>
        <Toasts />
      </AppProvider>,
    );

    expect(await screen.findByText("Approve the pre-registered experiment")).toBeInTheDocument();
    await user.click(screen.getAllByRole("button", { name: /^Approve$/ })[0]);

    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Approve" }));

    const decideCall = fetchMock.mock.calls.find(([url]) => String(url).includes("/decide"));
    expect(decideCall).toBeTruthy();
    expect(await screen.findByText("Approval granted")).toBeInTheDocument();
    expect(String((decideCall![1] as RequestInit).body)).toContain("human:workspace");
  });
});
