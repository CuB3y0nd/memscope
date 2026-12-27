import { defineConfig, mergeConfig } from "vite";
import { replayDemo } from "./demo/server.ts";
import workbench from "./vite.config.ts";

export default mergeConfig(
  workbench,
  defineConfig({
    plugins: [replayDemo()],
    server: { host: "127.0.0.1", port: 5712, open: false },
  }),
);
