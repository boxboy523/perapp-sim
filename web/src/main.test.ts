import { describe, expect, it } from "vitest";

import { applicationTitle } from "./app";

describe("web application", () => {
  it("exposes its title", () => {
    expect(applicationTitle()).toBe("Per-app reclaim simulator");
  });
});
