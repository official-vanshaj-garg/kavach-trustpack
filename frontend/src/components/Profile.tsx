import type { UserInfo } from "../types/api";

export function demoProfile(user: UserInfo) {
  // These labels never determine the available actions.
  if (user.id === "reader-01" && user.role === "reader") return { name: "BAAZ (बाज़)", masked: "A••• R••", rank: "Sky Cadet", code: "KAV-DEMO-017" };
  if (user.id === "reviewer-01" && user.role === "reviewer") return { name: "DHRUV (ध्रुव)", masked: "N••• K••", rank: "Frost Lead", code: "KAV-DEMO-001" };
  return null;
}

export function About() {
  return (
    <p className="attribution">
      Inspired by the Indian Air Force’s public{" "}
      <a href="https://idex.gov.in//challenges-cpt/241" target="_blank" rel="noopener noreferrer">
        iDEX DISC 9 challenge 12 (external link)
      </a>{" "}on smartphone security. This independent winter preparedness prototype has no official endorsement or military deployment. It does not claim challenge compliance.
    </p>
  );
}
