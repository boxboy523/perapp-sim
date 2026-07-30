import eslint from "@eslint/js";
import globals from "globals";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["web/dist/**"] },
  eslint.configs.recommended,
  ...tseslint.configs.strict,
  {
    files: ["web/**/*.ts"],
    languageOptions: {
      globals: globals.browser,
    },
  },
);
