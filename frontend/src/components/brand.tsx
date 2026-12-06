/* The product name lives here. "Holdwise" is a working name, not yet trademark checked. */
export const PRODUCT = "Holdwise";
export const TAGLINE = "Inventory investment desk";

export function Mark({ size = 32 }: { size?: number }) {
  return <img src="/mark.svg" width={size} height={size} alt="" />;
}

export function Wordmark() {
  return (
    <span className="wordmark">
      <Mark />
      <span><b>{PRODUCT}</b><small>{TAGLINE}</small></span>
    </span>
  );
}

const paths = {
  portfolio: "M4 5h7v7H4zM13 5h7v4h-7zM13 11h7v8h-7zM4 14h7v5H4z",
  radar: "M12 3a9 9 0 1 0 9 9M12 7a5 5 0 1 0 5 5M12 12l7-7",
  allocator: "M4 7h10M18 7h2M4 17h3M11 17h9M16 4.500v5M9 14.500v5",
  ledger: "M6 3h12v18H6zM9 8h6M9 12h6M9 16h3",
  replay: "M4 18l5-6 4 3 7-9M4 20h16",
  models: "M5 20V10M12 20V4M19 20v-7",
  out: "M10 5H5v14h5M14 8l4 4-4 4M18 12H9",
};

export function Icon({ name }: { name: keyof typeof paths }) {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={paths[name]} />
    </svg>
  );
}
