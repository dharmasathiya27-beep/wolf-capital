import { existsSync } from "node:fs";
import { cp, mkdir } from "node:fs/promises";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const frontendDirectory = fileURLToPath(new URL("../", import.meta.url));
const standaloneDirectory = join(frontendDirectory, ".next", "standalone");
const serverFile = join(standaloneDirectory, "server.js");

if (!existsSync(serverFile)) {
  throw new Error("The production build is missing. Run npm run build first.");
}

const environmentFile = join(frontendDirectory, ".env.local");
if (existsSync(environmentFile)) process.loadEnvFile(environmentFile);

// The documented local start command binds to loopback. Docker runs its own entry point.
process.env.HOSTNAME = "127.0.0.1";
process.env.NODE_ENV = "production";

await mkdir(join(standaloneDirectory, ".next"), { recursive: true });
await cp(
  join(frontendDirectory, ".next", "static"),
  join(standaloneDirectory, ".next", "static"),
  { recursive: true, force: true },
);

const publicDirectory = join(frontendDirectory, "public");
if (existsSync(publicDirectory)) {
  await cp(publicDirectory, join(standaloneDirectory, "public"), {
    recursive: true,
    force: true,
  });
}

await import(pathToFileURL(serverFile).href);
