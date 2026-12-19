// KAVACH TrustPack Cedar policies (blueprint §11, docs/contracts.md §4).
// Forbid overrides permit; with no applicable permit Cedar denies.

@id("workspace-reviewer")
permit (
  principal is User,
  action in [Action::"ImportPack", Action::"ViewAudit"],
  resource is Workspace
)
when { principal.role == "reviewer" };

@id("list")
permit (
  principal is User,
  action == Action::"ListPacks",
  resource is Workspace
)
when { principal.role == "reviewer" || principal.role == "reader" };

@id("read-current")
permit (
  principal is User,
  action in [Action::"ViewPack", Action::"QueryPack"],
  resource is Pack
)
when {
  resource.active &&
  resource.valid &&
  (principal.role == "reviewer" ||
   (principal.role == "reader" && resource.access == "public"))
};

@id("deny-invalid")
forbid (
  principal,
  action in [Action::"ViewPack", Action::"QueryPack"],
  resource is Pack
)
when { !resource.active || !resource.valid };
