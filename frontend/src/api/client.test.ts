import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, UNAUTHORIZED_EVENT, api, getToken, setToken } from "./client";

function fakeResponse(
  body: unknown,
  { status = 200, contentType = "application/json" }: { status?: number; contentType?: string } = {},
) {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: "status",
    headers: new Headers({ "content-type": contentType }),
    json: async () => body,
    text: async () => (typeof body === "string" ? body : JSON.stringify(body)),
    blob: async () => new Blob([JSON.stringify(body)]),
  } as unknown as Response;
}

function mockFetch(handler: (url: string, init?: RequestInit) => Response | Promise<Response>) {
  const fetchMock = vi.fn(handler);
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("ApiClient", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("stores and reads the bearer token", () => {
    expect(getToken()).toBeNull();
    setToken("abc");
    expect(getToken()).toBe("abc");
    setToken(null);
    expect(getToken()).toBeNull();
  });

  it("calls the right URL and parses JSON", async () => {
    const fetchMock = mockFetch(() => fakeResponse({ status: "ok" }));
    const result = await api.health();
    expect(result).toEqual({ status: "ok" });
    expect(fetchMock).toHaveBeenCalledWith("/api/health", expect.objectContaining({}));
  });

  it("adds the Authorization header when a token exists", async () => {
    setToken("secret-token");
    const fetchMock = mockFetch(() => fakeResponse({}));
    await api.stats();
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    const headers = init.headers as Headers;
    expect(headers.get("Authorization")).toBe("Bearer secret-token");
  });

  it("serializes POST bodies and encodes path parameters", async () => {
    const fetchMock = mockFetch(() => fakeResponse({ id: "p1" }));
    await api.createProject({ name: "n", objective: "o" });
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/projects");
    expect(init.method).toBe("POST");
    expect(init.body).toBe(JSON.stringify({ name: "n", objective: "o" }));

    await api.session("id with space");
    expect((fetchMock.mock.calls[1] as [string])[0]).toBe("/api/sessions/id with space");
    fetchMock.mockClear();
  });

  it("omits the query string when filtering is not requested", async () => {
    const fetchMock = mockFetch(() => fakeResponse([]));
    await api.approvals();
    expect((fetchMock.mock.calls[0] as [string])[0]).toBe("/api/approvals");
    await api.approvals("pending", "s1");
    expect((fetchMock.mock.calls[1] as [string])[0]).toBe("/api/approvals?status=pending&session_id=s1");
    await api.memory("s1", "noise effect", 3);
    expect((fetchMock.mock.calls[2] as [string])[0]).toBe(
      "/api/sessions/s1/memory?q=noise%20effect&k=3",
    );
  });

  it("maps HTTP errors to ApiError with the backend detail", async () => {
    mockFetch(() => fakeResponse({ detail: "unknown agent: NOPE" }, { status: 404 }));
    await expect(api.agent("NOPE")).rejects.toMatchObject({
      name: "ApiError",
      status: 404,
      message: "unknown agent: NOPE",
    });
  });

  it("dispatches the unauthorized event on 401", async () => {
    mockFetch(() => fakeResponse({ detail: "unauthorized" }, { status: 401 }));
    const listener = vi.fn();
    window.addEventListener(UNAUTHORIZED_EVENT, listener);
    await expect(api.stats()).rejects.toBeInstanceOf(ApiError);
    expect(listener).toHaveBeenCalledTimes(1);
    window.removeEventListener(UNAUTHORIZED_EVENT, listener);
  });

  it("maps network failures to status 0", async () => {
    mockFetch(() => Promise.reject(new TypeError("Failed to fetch")));
    const error = await api.health().catch((err: unknown) => err);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(0);
    expect((error as ApiError).isNetworkError).toBe(true);
  });

  it("rethrows aborts untouched", async () => {
    mockFetch(() => Promise.reject(new DOMException("aborted", "AbortError")));
    await expect(api.health()).rejects.toBeInstanceOf(DOMException);
  });

  it("returns plain text for non-JSON responses", async () => {
    mockFetch(() => fakeResponse("plain", { contentType: "text/plain" }));
    expect(await api.health()).toBe("plain");
  });

  it("returns JSON artifact content as text", async () => {
    mockFetch(() =>
      fakeResponse({
        artifact_id: "a1",
        kind: "report",
        sha256: "x",
        content: "# hello",
      }),
    );
    const result = await api.artifactContent("a1");
    expect(result.type).toBe("text");
    if (result.type === "text") expect(result.data.content).toBe("# hello");
  });

  it("returns binary artifact content as a blob", async () => {
    mockFetch(() => fakeResponse("bytes", { contentType: "application/octet-stream" }));
    const result = await api.artifactContent("a1");
    expect(result.type).toBe("binary");
  });
});
