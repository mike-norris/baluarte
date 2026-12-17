import { IconHome } from "@tabler/icons-react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ICON_SIZES, Icon, strokeFor } from "./Icon";

describe("Icon", () => {
  it("draws the same line at every size", () => {
    expect(strokeFor(ICON_SIZES.lg)).toBe(1.5);
    expect(strokeFor(ICON_SIZES.md)).toBe(1.8);
    expect(strokeFor(ICON_SIZES.sm)).toBe(2.25);
    // Small icons stop thickening so their details stay open.
    expect(strokeFor(ICON_SIZES.xs)).toBe(2.25);
    expect(strokeFor(ICON_SIZES.xl)).toBe(0.75);
  });

  it("is hidden from screen readers unless it has a label", () => {
    const { container } = render(<Icon icon={IconHome} size="md" />);
    const svg = container.querySelector("svg");

    expect(svg).toHaveAttribute("aria-hidden", "true");
    expect(svg).toHaveAttribute("width", "20");
    expect(svg).toHaveStyle({ strokeWidth: "1.8" });
  });

  it("is announced when it stands alone with a label", () => {
    render(<Icon icon={IconHome} label="Home" />);

    expect(screen.getByRole("img", { name: "Home" })).toBeInTheDocument();
  });

  it("takes Tabler's button spacing inside a button", () => {
    const { container } = render(<Icon icon={IconHome} size="md" inButton className="me-1" />);

    expect(container.querySelector("svg")).toHaveClass("icon", "me-1");
  });
});
