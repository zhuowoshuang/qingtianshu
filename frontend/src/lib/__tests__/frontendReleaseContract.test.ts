import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const read = (path: string) => readFileSync(resolve(process.cwd(), path), "utf8");

describe("C端公网前端发布契约", () => {
  it("pins the supported Next and ESLint runtime without changing React", () => {
    const pkg = JSON.parse(read("package.json")) as {
      scripts: Record<string, string>;
      dependencies: Record<string, string>;
      devDependencies: Record<string, string>;
      overrides?: { postcss?: string };
    };

    expect(pkg.dependencies.next).toBe("16.2.10");
    expect(pkg.dependencies.sharp).toBe("0.34.5");
    expect(pkg.dependencies.react).toBe("^18.3.1");
    expect(pkg.dependencies["react-dom"]).toBe("^18.3.1");
    expect(pkg.devDependencies.eslint).toBe("9.39.5");
    expect(pkg.devDependencies["eslint-config-next"]).toBe("16.2.10");
    expect(pkg.devDependencies.postcss).toBe("8.5.16");
    expect(pkg.scripts.lint).toBe("eslint .");
    expect(pkg.overrides?.postcss).toBe("$postcss");
  });

  it("keeps the standalone runtime on a Node version supported by Next 16", () => {
    const dockerfile = read("Dockerfile");
    const baseImages = [...dockerfile.matchAll(/^FROM\s+(node:[^\s]+)/gm)].map((match) => match[1]);

    expect(baseImages).toEqual([
      "node:20.19-alpine",
      "node:20.19-alpine",
      "node:20.19-alpine",
    ]);
  });

  it("adds defense-in-depth browser headers without setting local HSTS", () => {
    const nextConfig = read("next.config.js");

    expect(nextConfig).toContain("async headers()");
    expect(nextConfig).toContain('key: "X-Content-Type-Options"');
    expect(nextConfig).toContain('key: "X-Frame-Options"');
    expect(nextConfig).toContain('key: "Referrer-Policy"');
    expect(nextConfig).toContain('key: "Permissions-Policy"');
    expect(nextConfig).toContain('key: "Content-Security-Policy"');
    expect(nextConfig).not.toContain('key: "Strict-Transport-Security"');
  });

  it("uses the asynchronous dynamic params contract required by Next 16", () => {
    const reportRedirect = read("src/app/reports/[id]/page.tsx");

    expect(reportRedirect).toContain("params: Promise<{ id: string }>");
    expect(reportRedirect).toContain("const { id } = await params");
    expect(reportRedirect).not.toContain("params.id");
  });

  it("disables only React Compiler lint rules while the compiler is not enabled", () => {
    const eslintConfig = read("eslint.config.mjs");
    const disabledCompilerRules = [
      "react-hooks/set-state-in-effect",
      "react-hooks/preserve-manual-memoization",
      "react-hooks/refs",
      "react-hooks/static-components",
      "react-hooks/purity",
    ];

    for (const rule of disabledCompilerRules) {
      expect(eslintConfig).toContain(`\"${rule}\": \"off\"`);
    }
    expect(eslintConfig).not.toContain('"react-hooks/rules-of-hooks": "off"');
    expect(eslintConfig).not.toContain('"react-hooks/exhaustive-deps": "off"');
  });

  it("keeps font imports before Tailwind expands into CSS rules", () => {
    const globalCss = read("src/app/globals.css");
    const firstTailwindDirective = globalCss.indexOf("@tailwind base");
    const fontImports = [
      '@import "@fontsource/jetbrains-mono/400.css";',
      '@import "@fontsource/jetbrains-mono/500.css";',
      '@import "@fontsource/jetbrains-mono/700.css";',
    ];

    expect(firstTailwindDirective).toBeGreaterThan(0);
    for (const fontImport of fontImports) {
      const importPosition = globalCss.indexOf(fontImport);
      expect(importPosition).toBeGreaterThanOrEqual(0);
      expect(importPosition).toBeLessThan(firstTailwindDirective);
    }
  });
});
