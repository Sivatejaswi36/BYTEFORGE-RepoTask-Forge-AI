import { describe, expect, it, vi, afterEach } from "vitest";
import { ApiClientError, apiClient, getApiBaseUrl } from "../services/apiClient";

describe("apiClient", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("uses /api/v1 default base URL", () => {
    expect(getApiBaseUrl()).toBe("/api/v1");
  });

  it("parses structured backend ErrorResponse into ApiClientError", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error: {
            code: "AI_PROVIDER_NOT_CONFIGURED",
            message: "No LLM provider is configured.",
            details: {},
          },
          request_id: null,
          timestamp: "2026-11-28T00:00:00Z",
        }),
        { status: 503, headers: { "Content-Type": "application/json" } }
      )
    );

    await expect(
      apiClient.generateTasks({
        repository_id: "11111111-1111-1111-1111-111111111111",
        target_count: 2,
        difficulty_filter: [],
        category_filter: [],
        focus_paths: [],
      })
    ).rejects.toMatchObject({
      name: "ApiClientError",
      status: 503,
      code: "AI_PROVIDER_NOT_CONFIGURED",
      message: "No LLM provider is configured.",
    });
  });

  it("normalizes network failures into BACKEND_UNREACHABLE", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new Error("Failed to fetch"));
    let caught: unknown;
    try {
      await apiClient.getHealth();
    } catch (err) {
      caught = err;
    }
    expect(caught).toBeInstanceOf(ApiClientError);
    expect((caught as ApiClientError).code).toBe("BACKEND_UNREACHABLE");
  });
});
