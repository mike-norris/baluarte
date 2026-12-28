import { describe, expect, it } from "vitest";

import { fixLink, openLink, projectUrl } from "./links";

describe("provider links", () => {
  it("builds project addresses from the connection's address", () => {
    expect(projectUrl("https://gitlab.example.com/", "team/api")).toBe(
      "https://gitlab.example.com/team/api",
    );
    expect(projectUrl("https://github.com/acme", "acme/api")).toBe("https://github.com/acme/api");
  });

  it("points a Bitbucket repository's rules at its admin pages", () => {
    expect(projectUrl("https://bitbucket.org/acme", "acme/api")).toBe(
      "https://bitbucket.org/acme/api",
    );
    expect(
      fixLink(
        "gitlab.branch.default_protected",
        "bitbucket",
        "https://bitbucket.org/acme",
        "acme/api",
      ),
    ).toEqual({
      href: "https://bitbucket.org/acme/api/admin/branch-restrictions",
      label: "Fix in Bitbucket",
    });
    expect(
      fixLink("gitlab.labels.consistent", "bitbucket", "https://bitbucket.org/acme", "acme/api"),
    ).toBeNull();
  });

  it("points a failing rule at the settings page that fixes it", () => {
    expect(
      fixLink("gitlab.project.merge_request_approvals", "gitlab", "https://gl.test", "a/b"),
    ).toEqual({ href: "https://gl.test/a/b/-/settings/merge_requests", label: "Fix in GitLab" });
    expect(
      fixLink("gitlab.branch.default_protected", "github", "https://github.com/acme", "acme/api"),
    ).toEqual({ href: "https://github.com/acme/api/settings/rules", label: "Fix in GitHub" });
    expect(
      fixLink(
        "github.repository.security_features",
        "github",
        "https://github.com/acme",
        "acme/api",
      )?.href,
    ).toBe("https://github.com/acme/api/settings/security_analysis");
  });

  it("sends group and organization rules to the owner, not the project", () => {
    expect(
      fixLink("gitlab.group.two_factor_required", "gitlab", "https://gl.test", "team/sub/api")
        ?.href,
    ).toBe("https://gl.test/groups/team/sub/-/edit");
    expect(
      fixLink("gitlab.group.two_factor_required", "github", "https://github.com/acme", "acme/api")
        ?.href,
    ).toBe("https://github.com/organizations/acme/settings/security");
  });

  it("has no fix page for rules it cannot point at", () => {
    expect(
      fixLink("gitlab.project.access_tokens", "github", "https://github.com/a", "a/b"),
    ).toBeNull();
    expect(fixLink("unknown.rule", "gitlab", "https://gl.test", "a/b")).toBeNull();
    expect(openLink("gitlab", "https://gl.test", "a/b")).toEqual({
      href: "https://gl.test/a/b",
      label: "Open in GitLab",
    });
  });
});
