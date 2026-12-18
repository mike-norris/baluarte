import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import * as custom from "./customIcons";
import { Icon } from "./Icon";

const files = import.meta.glob<string>("./custom-icons/*.svg", {
  query: "?raw",
  import: "default",
  eager: true,
});

function exportName(path: string): string {
  const name = path.replace("./custom-icons/", "").replace(".svg", "");
  return `Icon${name.replace(/(?:^|-)(\w)/g, (_, letter: string) => letter.toUpperCase())}`;
}

describe("custom icons", () => {
  it("exports one icon per file", () => {
    expect(Object.keys(files).map(exportName).sort()).toEqual(Object.keys(custom).sort());
  });

  it.each(Object.entries(files))(
    "%s draws its paths, sized and stroked like Tabler",
    (path, svg) => {
      const glyph = custom[exportName(path) as keyof typeof custom];
      const expected = [...svg.matchAll(/<path d="([^"]+)"/g)].map(([, d]) => d);
      const { container } = render(<Icon icon={glyph} size="md" />);
      const drawn = container.querySelector("svg");

      expect(expected.length).toBeGreaterThan(0);
      expect(drawn).toHaveAttribute("viewBox", "0 0 24 24");
      expect(drawn).toHaveAttribute("fill", "none");
      expect(drawn).toHaveAttribute("aria-hidden", "true");
      expect(drawn).toHaveStyle({ strokeWidth: "1.8" });
      expect([...container.querySelectorAll("path")].map((node) => node.getAttribute("d"))).toEqual(
        expected,
      );
    },
  );
});
