import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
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
  tools: [{ name: "read", description: "Read a file", input_schema: {}, mode: "off", read_only: false }],
  record_outcomes: false,
  last_error: null,
  created_at: "2026-12-07T00:00:00Z",
  updated_at: "2026-12-07T00:00:00Z",
};

beforeEach(() => {
  vi.spyOn(api, "projectmemPreset").mockResolvedValue({ available: true });
});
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

  it("marks a tool read-only for planners and reviewers", async () => {
    vi.spyOn(api, "listMcpServers").mockResolvedValue([SERVER]);
    const mark = vi.spyOn(api, "setMcpToolReadOnly").mockResolvedValue(SERVER);
    render(<McpServers />);

    await userEvent.click(await screen.findByRole("checkbox", { name: "Read-only" }));
    expect(mark).toHaveBeenCalledWith("s1", { read: true });
  });

  it("adds the projectmem preset", async () => {
    vi.spyOn(api, "listMcpServers").mockResolvedValue([]);
    const add = vi.spyOn(api, "addProjectmemPreset").mockResolvedValue(SERVER);
    render(<McpServers />);

    await userEvent.click(await screen.findByRole("button", { name: "Add projectmem" }));
    expect(add).toHaveBeenCalledOnce();
  });

  it("explains how to install projectmem when it is missing", async () => {
    vi.spyOn(api, "listMcpServers").mockResolvedValue([]);
    vi.spyOn(api, "projectmemPreset").mockResolvedValue({ available: false });
    render(<McpServers />);

    expect(await screen.findByText("uv pip install projectmem==0.3.7")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add projectmem" })).toBeDisabled();
  });

  it("offers outcome recording only for servers with memory tools, off by default", async () => {
    const memory: McpServer = {
      ...SERVER,
      tools: [{ ...SERVER.tools[0], name: "record_fix" }],
    };
    vi.spyOn(api, "listMcpServers").mockResolvedValue([memory]);
    const update = vi.spyOn(api, "updateMcpServer").mockResolvedValue(memory);
    render(<McpServers />);

    const toggle = await screen.findByRole("switch", { name: "Record task outcomes" });
    expect(toggle).not.toBeChecked();
    await userEvent.click(toggle);
    expect(update).toHaveBeenCalledWith("s1", expect.objectContaining({ record_outcomes: true }));
  });
});
