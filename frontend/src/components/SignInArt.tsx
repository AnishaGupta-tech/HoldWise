/** Sign-in illustration: a destination, its flights and the booking pace against the expected range. Original artwork, no figures. */
export function SignInArt() {
  const windows = (x: number, y: number, columns: number, rows: number) =>
    Array.from({ length: columns * rows }, (_, i) => (
      <rect key={`${x}-${i}`} x={x + (i % columns) * 18} y={y + Math.floor(i / columns) * 20} width="9" height="11" rx="2"
        fill={(i * 7) % 5 < 2 ? "#ffc46b" : "#ffffff"} opacity={(i * 7) % 5 < 2 ? 1 : 0.75} />
    ));
  return (
    <svg className="signin-art" viewBox="0 0 560 320" role="img" aria-label="Hotels, a flight and a booking chart">
      <circle cx="430" cy="92" r="58" fill="#ffb257" opacity="0.55" />
      <circle cx="430" cy="92" r="36" fill="#f9963f" />
      {/* flight path and aircraft */}
      <path d="M22 118 C 120 18, 260 16, 372 62" fill="none" stroke="#307fe2" strokeWidth="2.5" strokeDasharray="2 9" strokeLinecap="round" />
      <circle cx="22" cy="118" r="6" fill="#fff" stroke="#307fe2" strokeWidth="3" />
      <g transform="translate(372 62) rotate(22)" fill="#1f66c1">
        <path d="M-24 -4 H14 C26 -4 26 4 14 4 H-24 Z" />
        <path d="M-4 -3 L-16 -24 H-8 L10 -3 Z M-4 3 L-16 24 H-8 L10 3 Z M-22 -3 L-29 -13 H-24 L-14 -3 Z" />
      </g>
      {/* skyline */}
      <rect x="54" y="150" width="86" height="140" rx="8" fill="#307fe2" />
      {windows(68, 166, 4, 5)}
      <rect x="146" y="112" width="70" height="178" rx="8" fill="#1f66c1" />
      {windows(159, 128, 3, 7)}
      <rect x="222" y="184" width="62" height="106" rx="8" fill="#f26b25" />
      {windows(232, 198, 3, 3)}
      <rect x="30" y="252" width="5" height="38" rx="2.5" fill="#3d7f4a" />
      <circle cx="32" cy="240" r="20" fill="#4f9d5d" />
      <rect x="10" y="288" width="540" height="4" rx="2" fill="#1d1f27" opacity="0.14" />
      {/* booking pace card */}
      <g transform="translate(286 154)">
        <rect x="6" y="10" width="250" height="140" rx="16" fill="#1d1f27" opacity="0.07" />
        <rect width="250" height="140" rx="16" fill="#fff" />
        <circle cx="22" cy="22" r="5" fill="#f26b25" />
        <rect x="34" y="18" width="84" height="8" rx="4" fill="#d9dae0" />
        <rect x="188" y="15" width="44" height="14" rx="7" fill="#e5f5e4" />
        <path d="M18 112 C 70 104, 100 82, 140 74 S 205 46, 232 38 V74 C 200 80, 176 96, 140 104 S 70 118, 18 118 Z" fill="#e9f2fd" />
        <path d="M18 115 C 70 111, 100 93, 140 89 S 205 63, 232 56" fill="none" stroke="#9cc3f0" strokeWidth="2" strokeDasharray="5 5" />
        <path d="M18 116 C 44 114, 58 102, 82 101 S 118 80, 142 79 S 172 66, 186 60" fill="none" stroke="#f26b25" strokeWidth="3.5" strokeLinecap="round" />
        <circle cx="186" cy="60" r="6" fill="#fff" stroke="#f26b25" strokeWidth="3.5" />
        <rect x="18" y="126" width="214" height="2" fill="#e9e9e5" />
      </g>
    </svg>
  );
}
