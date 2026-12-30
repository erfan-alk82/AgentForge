import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { GitHubConnections } from "./GitHubConnections";

afterEach(() => vi.restoreAllMocks());

const json = (body: unknown) =>
  new Response(JSON.stringify(body), { headers: { "content-type": "application/json" } });

describe("GitHubConnections", () => {
  it("adds a connection and clears the token from the page", async () => {
    const calls = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      if (String(input).endsWith("/settings/github/repos")) return json({ repos: [] });
      if (init?.method === "POST") return new Response(null, { status: 204 });
      return json({ connections: [], repos: {}, app: null });
    });
    render(<GitHubConnections />);
    await userEvent.click(await screen.findByText("More connections and GitHub App"));

    await userEvent.type(screen.getByLabelText("Connection name"), "company");
    const secret = screen.getByLabelText("Token of the other account");
    await userEvent.type(secret, "a-token-0000000000");
    await userEvent.click(screen.getByRole("button", { name: "Add connection" }));

    const sent = calls.mock.calls.find(([, init]) => init?.method === "POST");
    expect(JSON.parse(String(sent?.[1]?.body))).toEqual({
      name: "company",
      token: "a-token-0000000000",
    });
    expect(secret).toHaveValue("");
  });
});
