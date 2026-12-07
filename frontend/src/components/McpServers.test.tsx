import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import type { McpServer } from "../api/types";
import { parseArgs, parseEnv, validateServer } from "./McpServerForm";
import { McpServers } from "./McpServers";

const SERVER: McpServer = {
  id: "s1",
  name: "files",
  command: "npx",
  args: ["-y", "server-files"],
  env_names: ["API_TOKEN"],
  enabled: true,
  tools: [{ name: "read", description: "Read a file", input_schema: {}, mode: "off" }],
  last_error: null,
  created_at: "2026-12-07T00:00:00Z",
  updated_at: "2026-12-07T00:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("MCP server form helpers", () => {
  it("parses arguments and environment lines", () => {
    expect(parseArgs(" -y \n\nserver ")).toEqual(["-y", "server"]);
    expect(parseEnv("A=1\nKEEP\n B = x=y ")).toEqual({
      env: { A: "1", KEEP: null, B: " x=y" },
    });
    expect(parseEnv("BAD NAME=1").error).toMatch(/not a valid/);
  });

  it("validates the name and command", () => {
    expect(validateServer("ok-name", "npx")).toBeNull();
    expect(validateServer("bad name", "npx")).toMatch(/Name/);
    expect(validateServer("ok", " ")).toMatch(/command/);
  });
});

describe("McpServers", () => {
  it("shows env names only and changes a tool mode", async () => {
    vi.spyOn(api, "listMcpServers").mockResolvedValue([SERVER]);
    const setModes = vi
      .spyOn(api, "setMcpToolModes")
      .mockResolvedValue({ ...SERVER, tools: [{ ...SERVER.tools[0], mode: "ask" }] });
    render(<McpServers />);

    const tool = await screen.findByRole("group", { name: /read/ });
    expect(screen.getByText("Environment: API_TOKEN")).toBeInTheDocument();
    expect(within(tool).getByRole("radio", { name: "Off" })).toBeChecked();

    await userEvent.click(within(tool).getByRole("radio", { name: "Ask" }));
    expect(setModes).toHaveBeenCalledWith("s1", { read: "ask" });
  });
});
