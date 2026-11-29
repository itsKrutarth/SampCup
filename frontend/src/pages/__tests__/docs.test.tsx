import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { Auth } from "../../lib/auth";
import { fail, JUDGE, mockApi, PLAYER, renderAt } from "../../test/utils";
import { Markup } from "../Guidelines";

const VOLUNTEER: Auth = {
  token: "t-vol",
  kind: "staff",
  name: "water1",
  role: "volunteer",
  court: null,
};
const GUIDELINES = [
  "# Referee Guidelines",
  "## Calling Score",
  "- Serving team score → Receiving team score → Server number (Example: “3–2–1.”)",
  "## What to Watch For",
  "- **Foot Faults:** Server cannot step on or over the baseline.",
].join("\n");

describe("rules", () => {
  it("shows the official rules to everyone, word for word", async () => {
    mockApi({});
    renderAt("/rules");
    expect(
      await screen.findByRole("heading", { name: "Official Rules" }),
    ).toBeInTheDocument();
    const menu = screen.getByRole("navigation", { name: "Main" });
    expect(within(menu).getByRole("link", { name: "Rules" })).toHaveAttribute(
      "href",
      "/rules",
    );
    expect(
      within(menu)
        .getAllByRole("link")
        .map((a) => a.getAttribute("aria-label")),
    ).toEqual(["Home", "Rules", "Schedule", "Standings", "Bracket", "Join"]); // next to Home; no guidelines for the public
    expect(
      screen.queryByRole("link", { name: "Guidelines" }),
    ).not.toBeInTheDocument();
    const scoring = screen.getByRole("region", { name: "3. Scoring" });
    expect(scoring).toHaveTextContent(
      "Games are played to 11 points, win by 2, or until the 10-minute timer expires. If the timer runs out and the score is tied, the next point wins.",
    );
    const serving = screen.getByRole("region", { name: "2. Serving" });
    expect(within(serving).getByText("Drop serve")).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { level: 2 })).toHaveLength(9);
    expect(screen.getByText("No trash talk")).toBeInTheDocument();
  });

  it("players see the rules tab, not the guidelines", async () => {
    mockApi({ "GET /player/me": fail(500, "later") });
    renderAt("/rules", PLAYER);
    const menu = await screen.findByRole("navigation", { name: "Main" });
    expect(
      within(menu).getByRole("link", { name: "Rules" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Guidelines" }),
    ).not.toBeInTheDocument();
  });
});

describe("volunteer guidelines", () => {
  it("are only for a staff login", async () => {
    mockApi({});
    renderAt("/guidelines");
    expect(
      await screen.findByRole("heading", { name: "Staff login" }),
    ).toBeInTheDocument();
  });

  it("show judges the guidelines an admin pasted, as written", async () => {
    const { sent } = mockApi({ "GET /crew/guidelines": { text: GUIDELINES } });
    renderAt("/guidelines", JUDGE);
    expect(
      await screen.findByRole("heading", { name: "Referee Guidelines" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "What to Watch For" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Foot Faults:").tagName).toBe("STRONG");
    expect(
      screen.getByText(/Serving team score → Receiving team score/),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Guidelines" })).toHaveAttribute(
      "href",
      "/guidelines",
    );
    expect(screen.getByRole("link", { name: "Judge" })).toBeInTheDocument();
    expect(sent("GET", "/crew/guidelines")[0].headers).toEqual({
      Authorization: "Bearer t-judge",
    });
  });

  it("give a volunteer login only the guidelines", async () => {
    mockApi({ "GET /crew/guidelines": { text: "" } });
    renderAt("/judge", VOLUNTEER);
    expect(await screen.findByText(/No guidelines yet/)).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Guidelines" })).toHaveLength(1); // the account tab
    expect(
      screen.queryByRole("link", { name: "Judge" }),
    ).not.toBeInTheDocument();
  });

  it("sends a volunteer to the guidelines after logging in", async () => {
    mockApi({
      "POST /auth/staff-login": {
        token: "t-vol",
        kind: "staff",
        user: {
          username: "water1",
          display_name: "water1",
          role: "volunteer",
          court: null,
          must_change_password: false,
        },
      },
      "GET /crew/guidelines": { text: GUIDELINES },
    });
    const user = userEvent.setup();
    renderAt("/staff");
    await user.type(await screen.findByLabelText("Username"), "water1");
    await user.type(screen.getByLabelText("Password or PIN"), "water-mine");
    await user.click(screen.getByRole("button", { name: "Log in" }));
    expect(
      await screen.findByRole("heading", { name: "Volunteer guidelines" }),
    ).toBeInTheDocument();
  });

  it("turn a pasted paragraph into a paragraph", () => {
    render(<Markup text={"Plain words here\n\n- one\n- two"} />);
    expect(screen.getByText("Plain words here").tagName).toBe("P");
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
  });
});
