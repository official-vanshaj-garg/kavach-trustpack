export function ShieldLogo() {
  return (
    <svg className="shield" viewBox="0 0 48 54" width="44" height="50" fill="none" aria-hidden="true">
      <path d="M24 3 44 10v14c0 11-8 20-20 27C12 44 4 35 4 24V10Z" stroke="currentColor" strokeWidth="3.2" strokeLinejoin="round"/>
      <path d="m8 32 13-19 6 9 4-5 10 15-10-8-4 5-6-8Z" fill="currentColor"/>
      <path d="m14 32 9 4 13-8-13 15Z" fill="#91B9DF"/>
    </svg>
  );
}

export function Brand() {
  return (
    <div className="brand">
      <ShieldLogo />
      <div>KAVACH<small>Field Companion</small></div>
    </div>
  );
}
