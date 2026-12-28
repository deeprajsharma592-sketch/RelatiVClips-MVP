import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const FORBIDDEN_PATTERNS = [
  /clip-cloud/i,
  /projectStorage/,
  /clip-studio/i,
  /\bvault\b/i,
  /folderHelper|FolderPicker|folderStorage/i,
];

function collectSourceFiles(dir: string): string[] {
  const out: string[] = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      out.push(...collectSourceFiles(full));
    } else if (/\.(ts|tsx|js|jsx|mjs)$/.test(entry.name) && !entry.name.endsWith(".test.ts")) {
      out.push(full);
    }
  }
  return out;
}

describe("Charter §1 two-product boundary guard", () => {
  it("keeps edit-workspace and edit-studio free of Clips, Vault, projectStorage, and folder imports", () => {
    const roots = [
      path.resolve(process.cwd(), "src/components/edit-workspace"),
      path.resolve(process.cwd(), "src/lib/edit-studio"),
    ];
    const violations: string[] = [];
    for (const root of roots) {
      for (const file of collectSourceFiles(root)) {
        const text = readFileSync(file, "utf8");
        const importLines = text
          .split(/\r?\n/)
          .filter((line) => /^\s*(import|export)\b.*from\s+["']/.test(line));
        for (const line of importLines) {
          for (const pattern of FORBIDDEN_PATTERNS) {
            if (pattern.test(line)) {
              violations.push(`${path.relative(process.cwd(), file)}: ${line.trim()}`);
            }
          }
        }
      }
    }
    expect(violations).toEqual([]);
  });
});
