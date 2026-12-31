import { render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { routeHref } from "../hooks/useHashRoute";
import { BrandMark } from "./BrandMark";

afterEach(() => vi.unstubAllGlobals());

it("keeps the web wordmark accessible and linked to the new task route", () => {
  render(<BrandMark />);
  expect(screen.getByRole("link", { name: "AgentForge" })).toHaveAttribute("href", routeHref.newTask);
  expect(screen.getByRole("img", { name: "AgentForge" })).toHaveAttribute("src", "/brand/light.svg");
});

it("uses the same wordmark inside the desktop shell", () => {
  vi.stubGlobal("agentForgeNative", true);
  render(<BrandMark />);
  expect(screen.getByRole("img", { name: "AgentForge" })).toHaveAttribute("src", "/brand/light.svg");
});
