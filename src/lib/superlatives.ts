import { formatDate, generatedAt, num, placeLabel, shortName, Temple, temples } from './temples';

// Only temples already dedicated as of the data date count for dates and waits,
// so a scheduled future dedication doesn't show up as the newest.
const today = (generatedAt ?? new Date().toISOString()).slice(0, 10);
const done = (t: Temple) => !!t.dedicated && t.dedicated <= today;

export type Ranked = { id: string; label: string; sub: string; value: string };
export type Superlative = {
  key: string;
  group: 'Size' | 'Time' | 'Place';
  title: string;
  note: string;
  top: Ranked[];
};

type Def = {
  key: string;
  group: Superlative['group'];
  title: string;
  note: string;
  get: (t: Temple) => number | null | undefined;
  dir: 'desc' | 'asc';
  fmt: (t: Temple, v: number) => string;
  only?: (t: Temple) => boolean;
};

const days = (d: number) => {
  const y = d / 365.25;
  return y >= 1 ? `${y.toFixed(1)} years` : `${Math.round(d)} days`;
};

const DEFS: Def[] = [
  { key: 'tallest', group: 'Size', title: 'Tallest', note: 'Height to the top of the spire or statue, where Wikipedia lists it.', get: (t) => t.heightFt, dir: 'desc', fmt: (_, v) => `${num(v)} ft` },
  { key: 'shortest', group: 'Size', title: 'Shortest', note: 'Height where Wikipedia lists it.', get: (t) => t.heightFt, dir: 'asc', fmt: (_, v) => `${num(v)} ft` },
  { key: 'largest', group: 'Size', title: 'Largest', note: 'Floor area.', get: (t) => t.floorAreaSqFt, dir: 'desc', fmt: (_, v) => `${num(v)} sq ft` },
  { key: 'smallest', group: 'Size', title: 'Smallest', note: 'Floor area.', get: (t) => t.floorAreaSqFt, dir: 'asc', fmt: (_, v) => `${num(v)} sq ft` },
  { key: 'most-rooms', group: 'Size', title: 'Most sealing rooms', note: 'Sealing rooms listed on Wikipedia.', get: (t) => t.sealingRooms, dir: 'desc', fmt: (_, v) => `${v} rooms` },
  { key: 'biggest-site', group: 'Size', title: 'Biggest grounds', note: 'Site area in acres.', get: (t) => t.siteAreaAcres, dir: 'desc', fmt: (_, v) => `${v.toLocaleString('en-US')} acres` },
  { key: 'oldest', group: 'Time', title: 'Oldest', note: 'Earliest dedication date.', get: (t) => (t.dedicated ? Date.parse(t.dedicated) : null), dir: 'asc', fmt: (t) => formatDate(t.dedicated) ?? '', only: done },
  { key: 'newest', group: 'Time', title: 'Newest', note: 'Latest dedication date.', get: (t) => (t.dedicated ? Date.parse(t.dedicated) : null), dir: 'desc', fmt: (t) => formatDate(t.dedicated) ?? '', only: done },
  { key: 'longest-wait', group: 'Time', title: 'Longest wait', note: 'From announcement to dedication.', get: (t) => t.daysAnnouncedToDedicated, dir: 'desc', fmt: (_, v) => days(v), only: done },
  { key: 'shortest-wait', group: 'Time', title: 'Shortest wait', note: 'From announcement to dedication.', get: (t) => t.daysAnnouncedToDedicated, dir: 'asc', fmt: (_, v) => days(v), only: (t) => done(t) && (t.daysAnnouncedToDedicated ?? 0) > 0 },
  { key: 'fastest-built', group: 'Time', title: 'Fastest built', note: 'From groundbreaking to dedication.', get: (t) => t.daysGroundbreakingToDedicated, dir: 'asc', fmt: (_, v) => days(v), only: (t) => done(t) && (t.daysGroundbreakingToDedicated ?? 0) > 0 },
  { key: 'rededicated', group: 'Time', title: 'Rededicated most', note: 'Times rededicated after renovation.', get: (t) => t.rededicationCount || null, dir: 'desc', fmt: (_, v) => (v === 1 ? 'Once' : `${v} times`) },
  { key: 'northernmost', group: 'Place', title: 'Northernmost', note: 'By latitude.', get: (t) => t.location?.lat, dir: 'desc', fmt: (_, v) => `${v.toFixed(2)}° N` },
  { key: 'southernmost', group: 'Place', title: 'Southernmost', note: 'By latitude.', get: (t) => t.location?.lat, dir: 'asc', fmt: (_, v) => `${Math.abs(v).toFixed(2)}° ${v < 0 ? 'S' : 'N'}` },
  { key: 'highest', group: 'Place', title: 'Highest elevation', note: 'Ground elevation at the temple site.', get: (t) => t.elevationM, dir: 'desc', fmt: (_, v) => `${num(v * 3.28084)} ft` },
  { key: 'lowest', group: 'Place', title: 'Lowest elevation', note: 'Ground elevation at the temple site.', get: (t) => t.elevationM, dir: 'asc', fmt: (_, v) => `${num(v * 3.28084)} ft` },
  { key: 'most-remote', group: 'Place', title: 'Most remote', note: 'Farthest from the next nearest temple.', get: (t) => t.nearestTemple?.km, dir: 'desc', fmt: (_, v) => `${num(v * 0.621371)} mi to the next` },
  { key: 'closest', group: 'Place', title: 'Closest together', note: 'Nearest neighboring temple.', get: (t) => t.nearestTemple?.km, dir: 'asc', fmt: (_, v) => `${(v * 0.621371).toFixed(1)} mi apart` },
  { key: 'farthest-slc', group: 'Place', title: 'Farthest from Salt Lake', note: 'Straight-line distance from the Salt Lake Temple.', get: (t) => t.kmFromSaltLake, dir: 'desc', fmt: (_, v) => `${num(v * 0.621371)} mi` },
];

function build(d: Def): Superlative {
  const rows = temples
    .filter((t) => (d.only ? d.only(t) : true))
    .map((t) => ({ t, v: d.get(t) }))
    .filter((r): r is { t: Temple; v: number } => r.v != null && Number.isFinite(r.v))
    .sort((a, b) => (d.dir === 'desc' ? b.v - a.v : a.v - b.v))
    .slice(0, 10);
  return { key: d.key, group: d.group, title: d.title, note: d.note, top: rows.map((r) => ({ id: r.t.id, label: shortName(r.t), sub: placeLabel(r.t), value: d.fmt(r.t, r.v) })) };
}

function mostInCountry(): Superlative {
  const counts = new Map<string, Temple[]>();
  for (const t of temples) {
    if (!t.country) continue;
    counts.set(t.country, [...(counts.get(t.country) ?? []), t]);
  }
  const top = [...counts.entries()].sort((a, b) => b[1].length - a[1].length).slice(0, 10);
  return {
    key: 'most-in-country',
    group: 'Place',
    title: 'Most in one country',
    note: 'Every temple in the list, any status. Tap a row to open that country’s first temple.',
    top: top.map(([c, ts]) => ({ id: ts[0].id, label: c, sub: `First: ${shortName(ts[0])}`, value: `${ts.length} temples` })),
  };
}

let cache: Superlative[] | null = null;
export function allSuperlatives(): Superlative[] {
  if (!cache) cache = [...DEFS.map(build), mostInCountry()].filter((s) => s.top.length > 0);
  return cache;
}
export const getSuperlative = (k: string) => allSuperlatives().find((s) => s.key === k);
