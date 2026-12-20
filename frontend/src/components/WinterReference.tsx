import { CloudSun, Droplets, PackageOpen, Shirt, Wind } from "lucide-react";
import { SourceAction } from "./SourceAction";
import type { PackSummary } from "../types/api";

const topics = [
  ["prepare", "Prepare", PackageOpen],
  ["layers", "Clothing", Shirt],
  ["exposure", "Cold wind", Wind],
  ["supplies", "Supplies", Droplets],
  ["warnings", "Warnings", CloudSun],
] as const;

export function WinterReference({ pack }: { pack: PackSummary }) {
  return <section className="quick" aria-labelledby="winter-heading">
    <div className="spread section-heading">
      <h2 id="winter-heading">Winter Quick Reference</h2>
      <small>Signed guide · v{pack.version}</small>
    </div>
    <div className="quick-grid">
      {topics.map(([docId, label, Icon]) =>
        <SourceAction key={docId} className="quick-item" target={{ packId: pack.id, version: pack.version, docId }}>
          <Icon size={20} aria-hidden="true" />{label}
        </SourceAction>)}
    </div>
  </section>;
}
