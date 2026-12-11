import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [tailwindcss()],
  build: {
    rolldownOptions: {
      onLog(level, log, next) {
        // This bundle renders entirely in the browser. Dependencies also ship
        // React Server Component directives that this application does not use.
        if (
          level === "warn" &&
          log.code === "MODULE_LEVEL_DIRECTIVE" &&
          log.id?.includes("node_modules/") &&
          log.message.includes('"use client"')
        )
          return;
        next(level, log);
      },
    },
  },
});
