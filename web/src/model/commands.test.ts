import { describe, expect, it } from "vitest";

import { parsePlaygroundCommand } from "./commands";

describe("parsePlaygroundCommand", () => {
  it("parses navigation and policy commands", () => {
    expect(parsePlaygroundCommand("next 3")).toEqual({
      name: "next",
      count: 3,
    });
    expect(parsePlaygroundCommand("policy perapp")).toEqual({
      name: "policy",
      policy: "perapp",
    });
  });

  it("rejects invalid commands", () => {
    expect(() => parsePlaygroundCommand("goto -1")).toThrow("non-negative");
    expect(() => parsePlaygroundCommand("evict app-a")).toThrow("Unknown");
  });
});
