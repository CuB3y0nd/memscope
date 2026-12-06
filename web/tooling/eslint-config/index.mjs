import { defineConfig, globalIgnores } from "eslint/config";
import jsdoc from "eslint-plugin-jsdoc";
import hooks from "eslint-plugin-react-hooks";
import ts from "typescript-eslint";

const typescript = ["**/*.ts", "**/*.tsx"];

export default defineConfig(
  globalIgnores(["dist/**", "test-results/**", "playwright-report/**"]),
  {
    files: typescript,
    extends: [ts.configs.strictTypeChecked],
    languageOptions: { parserOptions: { projectService: true } },
    plugins: { jsdoc },
    rules: {
      "jsdoc/require-jsdoc": [
        "error",
        {
          publicOnly: true,
          contexts: [
            "TSTypeAliasDeclaration",
            "TSInterfaceDeclaration",
            "VariableDeclaration",
          ],
        },
      ],
      "jsdoc/require-description": "error",
    },
  },
  { files: ["src/**/*.tsx", "src/**/*.ts"], ...hooks.configs.flat.recommended },
);
