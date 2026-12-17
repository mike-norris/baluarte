import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { AboutPage } from "./AboutPage";

describe("AboutPage", () => {
  it("names the company and how to reach it", () => {
    render(<AboutPage />);
    expect(screen.getByRole("heading", { name: "Open Range Labs, LLC" })).toBeInTheDocument();
    expect(screen.getByText("Acworth, GA")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "openrangelabs@outlook.com" })).toHaveAttribute(
      "href",
      "mailto:openrangelabs@outlook.com",
    );
    expect(screen.getByRole("link", { name: "GitHub (opens in a new tab)" })).toHaveAttribute(
      "href",
      "https://github.com/mike-norris",
    );
    expect(screen.getByRole("link", { name: "LinkedIn (opens in a new tab)" })).toHaveAttribute(
      "href",
      "https://www.linkedin.com/in/mikednorris",
    );
  });
});
