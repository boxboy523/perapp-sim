import { fileURLToPath, URL } from "node:url";

import { defineConfig } from "vitest/config";

export default defineConfig({
  root: fileURLToPath(new URL(".", import.meta.url)),
  build: {
    rollupOptions: {
      input: {
        main: fileURLToPath(new URL("index.html", import.meta.url)),
        multiUser: fileURLToPath(new URL("multi-user.html", import.meta.url)),
        sensitivity: fileURLToPath(
          new URL("sensitivity.html", import.meta.url),
        ),
      },
    },
  },
  server: {
    allowedHosts: ["server"],
  },
  test: {
    environment: "node",
  },
});
