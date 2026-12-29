/// <reference types="node" />
import { readFileSync } from "node:fs";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DemoBadge } from "@/components/demo-badge";
import { features, isEnabled } from "@/lib/features";
import vercelJson from "../../vercel.json?raw";
const envExample = readFileSync(`${process.cwd()}/.env.example`, "utf8");

describe("feature flags", () => {
  it("keeps every paused feature off", () => {
    expect(Object.values(features).every((value) => value === false)).toBe(true);
    expect(isEnabled("finance")).toBe(false);
    expect(isEnabled("customRoles")).toBe(false);
  });
});

describe("demo badge", () => {
  it("renders the Demo data label", () => {
    render(<DemoBadge />);
    expect(screen.getByText("Demo data")).toBeTruthy();
  });
});

describe("deployment files", () => {
  it("rewrites all paths to index.html", () => {
    const config = JSON.parse(vercelJson) as {
      rewrites: { source: string; destination: string }[];
    };
    expect(config.rewrites).toContainEqual({ source: "/(.*)", destination: "/index.html" });
  });

  it("documents the demo flag in .env.example", () => {
    expect(envExample).toContain("VITE_USE_DEMO_DATA=");
  });
});
