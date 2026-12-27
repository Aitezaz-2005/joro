import { fileURLToPath, URL } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv, type Plugin } from "vite";
import { EnvError, parseEnv } from "./src/lib/env";

/** Fails the build and dev-server start when VITE_ variables are invalid. Reports names only. */
function validateEnvPlugin(): Plugin {
  return {
    name: "joro-validate-env",
    configResolved(config) {
      const raw = loadEnv(config.mode, config.envDir || config.root, "VITE_");
      try {
        parseEnv(raw);
      } catch (error) {
        if (error instanceof EnvError) {
          throw new Error(error.message);
        }
        throw error;
      }
    },
  };
}

export default defineConfig({
  plugins: [react(), tailwindcss(), validateEnvPlugin()],
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
});
