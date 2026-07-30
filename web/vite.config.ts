import { fileURLToPath, URL } from "node:url";

import { defineConfig } from "vitest/config";

export default defineConfig({
  root: fileURLToPath(new URL(".", import.meta.url)),
  server: {
    allowedHosts: ["server"],
  },
  test: {
    environment: "node",
  },
});
