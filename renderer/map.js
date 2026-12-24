// Shared by the Shorts (egg.html) and the long video (long.html): schematic map and code highlighting.
const DIRS = { N: [0, -1], NE: [.7, -.7], E: [1, 0], SE: [.7, .7], S: [0, 1], SW: [-.7, .7], W: [-1, 0], NW: [-.7, -.7] };
let pathLen = 1;

// Codes (4+ digits) and log-in names in CAPS stand out in the steps.
const highlight = (s) => s.replace(/\b(\d{4,}|[A-Z]{4,})\b/g, '<span class="code">$1</span>');

// Deterministic pseudo-random from the egg id, so every render of an egg looks the same.
function rng(seed) { let h = 2166136261; for (const c of seed) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  return () => { h = Math.imul(h ^ (h >>> 15), 2246822507); h = Math.imul(h ^ (h >>> 13), 3266489909); return ((h ^= h >>> 16) >>> 0) / 4294967296; }; }

function buildMap(c) {
  const $ = (s) => document.querySelector(s);
  const r = rng(c.id), [dx, dy] = DIRS[c.dir] || DIRS.N;
  const A = [480 - dx * 300, 480 - dy * 300], B = [480 + dx * 300, 480 + dy * 300];
  const n = [-dy, dx], bend = (r() - .5) * 360;
  const C1 = [A[0] + (B[0] - A[0]) * .33 + n[0] * bend, A[1] + (B[1] - A[1]) * .33 + n[1] * bend];
  const C2 = [A[0] + (B[0] - A[0]) * .66 - n[0] * bend * .6, A[1] + (B[1] - A[1]) * .66 - n[1] * bend * .6];
  let roads = "";
  for (let i = 0; i < 9; i++) {   // loose, generic street grid: decoration only, not real geography
    const x = 60 + i * 105 + (r() - .5) * 40, y = 60 + i * 105 + (r() - .5) * 40;
    roads += `<line x1="${x}" y1="20" x2="${x + (r() - .5) * 120}" y2="940" /><line x1="20" y1="${y}" x2="940" y2="${y + (r() - .5) * 120}" />`;
  }
  const water = r() > .5 ? `<path d="M0 ${700 + r() * 120} C 240 ${640 + r() * 80}, 520 ${780 + r() * 80}, 960 ${690 + r() * 120} L960 960 L0 960Z" fill="#123a6b" opacity=".7"/>` : "";
  $("#map svg").innerHTML = `
    <rect x="0" y="0" width="960" height="960" rx="36" fill="#0d1236" stroke="rgba(52,231,255,.6)" stroke-width="4"/>
    ${water}
    <g stroke="rgba(154,163,214,.22)" stroke-width="10" stroke-linecap="round">${roads}</g>
    <path id="route" d="M${A} C${C1} ${C2} ${B}" fill="none" stroke="${c.color}" stroke-width="16" stroke-linecap="round"
      stroke-dasharray="1 1" style="filter: drop-shadow(0 0 12px ${c.color})"/>
    <circle cx="${A[0]}" cy="${A[1]}" r="22" fill="#f4f1ff"/>
    <text x="${A[0]}" y="${A[1] + (A[1] > 700 ? -44 : 64)}" fill="#f4f1ff" font-size="36" font-weight="700" text-anchor="middle">${c.from}</text>
    <circle id="pulse" cx="${B[0]}" cy="${B[1]}" r="30" fill="none" stroke="${c.color}" stroke-width="6"/>
    <circle id="dest" cx="${B[0]}" cy="${B[1]}" r="26" fill="${c.color}"/>
    <text id="destLabel" x="${B[0]}" y="${B[1] + (B[1] > 700 ? -50 : 72)}" fill="${c.color}" font-size="40" font-weight="800" text-anchor="middle">★ ${c.to}</text>
    <g transform="translate(870 90)"><circle r="46" fill="rgba(11,15,42,.8)" stroke="#9aa3d6" stroke-width="3"/>
      <path d="M0 -34 L12 4 L0 -4 L-12 4Z" fill="#ff3fa4"/><text y="30" fill="#f4f1ff" font-size="26" font-weight="700" text-anchor="middle">N</text></g>`;
  const route = $("#route");
  pathLen = route.getTotalLength();
  route.style.strokeDasharray = `${pathLen}`;
}
