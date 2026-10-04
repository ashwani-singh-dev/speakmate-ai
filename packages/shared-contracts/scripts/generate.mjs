// Regenerates openapi.json (from the FastAPI app, no server needed) and src/schema.ts.
// With --check, fails if the committed files are out of date.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const pkg = resolve(here, "..");
const apiDir = resolve(pkg, "../../apps/api");
const check = process.argv.includes("--check");

const env = { ...process.env };
delete env.VIRTUAL_ENV;
const openapi = execFileSync("uv", ["run", "--quiet", "python", "scripts/export_openapi.py"], {
  cwd: apiDir,
  env,
  encoding: "utf8",
  maxBuffer: 32 * 1024 * 1024,
});

const outDir = check ? mkdtempSync(join(tmpdir(), "speakmate-contracts-")) : pkg;
const jsonPath = join(outDir, "openapi.json");
const schemaPath = join(outDir, check ? "schema.ts" : "src/schema.ts");
writeFileSync(jsonPath, openapi);
execFileSync(
  resolve(pkg, "node_modules/.bin/openapi-typescript"),
  [jsonPath, "-o", schemaPath, "--root-types", "--root-types-no-schema-prefix", "--alphabetize"],
  { stdio: "inherit" },
);

if (check) {
  const same =
    readFileSync(jsonPath, "utf8") === readFileSync(join(pkg, "openapi.json"), "utf8") &&
    readFileSync(schemaPath, "utf8") === readFileSync(join(pkg, "src/schema.ts"), "utf8");
  if (!same) {
    console.error("Contracts are out of date. Run `pnpm contracts:generate` and commit the result.");
    process.exit(1);
  }
  console.log("Contracts are up to date.");
}
