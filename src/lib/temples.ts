import raw from '../../data/temples.json';

export type Photo = {
  url: string;
  thumbUrl?: string | null;
  pageUrl?: string | null;
  author?: string | null;
  license?: string | null;
  licenseUrl?: string | null;
};

export type Temple = {
  id: string;
  name: string;
  number: number | null;
  status: string;
  statusLabel: string;
  floorAreaSqFt: number | null;
  siteAreaAcres: number | null;
  dedicated: string | null;
  dedicatedBy: string | null;
  dedicationScheduled: string | null;
  heightFt: number | null;
  sealingRooms: number | null;
  ordinanceRooms: number | null;
  endowmentRooms: number | null;
  announced: string | null;
  groundbreaking: string | null;
  wikipediaUrl: string | null;
  location: { lat: number; lon: number } | null;
  photo: Photo | null;
  exteriorFinish: string | null;
  architect: string | null;
  architecturalStyle: string | null;
  style: string | null;
  openHouse: string | null;
  country: string | null;
  city: string | null;
  region: string | null;
  elevationM: number | null;
  nearestTemple: { id: string; km: number } | null;
  daysAnnouncedToDedicated: number | null;
  daysGroundbreakingToDedicated: number | null;
  rededicationCount: number | null;
  kmFromSaltLake: number | null;
  game: { eligible: boolean; difficulty: 'easy' | 'medium' | 'hard' | string; lookalikeGroup: string | null };
};

type Raw = { generatedAt: string; temples: Temple[] };
const data = raw as unknown as Raw;

export const generatedAt = data.generatedAt;

/** Wikipedia infoboxes sometimes give a flag, map or Church logo instead of a temple photo. */
const NOT_A_PHOTO = /(\.svg$|flag_of|_logo|logo_de|_map\.)/i;

/** Fixes known data slips before the app shows them. */
function clean(t: Temple): Temple {
  const photo = t.photo && !NOT_A_PHOTO.test(decodeURIComponentSafe(t.photo.url)) ? t.photo : null;
  // Announced temples often carry the announcer's name in the "dedicated by" field.
  const dedicatedBy = t.dedicated ? t.dedicatedBy : null;
  return photo === t.photo && dedicatedBy === t.dedicatedBy ? t : { ...t, photo, dedicatedBy };
}

function decodeURIComponentSafe(s: string) {
  try {
    return decodeURIComponent(s);
  } catch {
    return s;
  }
}

export const temples: Temple[] = data.temples.map(clean).sort((a, b) =>
  shortName(a).localeCompare(shortName(b)),
);

const byId = new Map(temples.map((t) => [t.id, t]));
export const getTemple = (id: string) => byId.get(id);

/** "Aba Nigeria Temple" -> "Aba Nigeria" for lists and buttons. */
export function shortName(t: Pick<Temple, 'name'>) {
  return t.name.replace(/\s+Temple$/i, '');
}

export function placeLabel(t: Temple) {
  return [t.city, t.region, t.country].filter(Boolean).join(', ');
}

export type StatusKey = 'operating' | 'construction' | 'announced' | 'renovation' | 'other';

export function statusGroup(t: Temple): StatusKey {
  switch (t.status) {
    case 'operating':
      return 'operating';
    case 'construction':
    case 'dedication_scheduled':
      return 'construction';
    case 'announced':
      return 'announced';
    case 'renovation':
    case 'closed':
      return 'renovation';
    default:
      return 'other';
  }
}

export const statusMeta: Record<StatusKey, { label: string; light: string; dark: string }> = {
  operating: { label: 'Operating', light: '#1d7f45', dark: '#5bd08b' },
  construction: { label: 'Under construction', light: '#b8621a', dark: '#f0a55b' },
  announced: { label: 'Announced', light: '#2f5fcf', dark: '#7fa3ff' },
  renovation: { label: 'Renovation or closed', light: '#7b4bb7', dark: '#c19bf0' },
  other: { label: 'Other', light: '#686864', dark: '#a3a39e' },
};

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export function formatDate(iso: string | null | undefined) {
  if (!iso) return null;
  const m = /^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?/.exec(iso);
  if (!m) return iso;
  const [, y, mo, d] = m;
  if (!mo) return y;
  if (!d) return `${MONTHS[+mo - 1]} ${y}`;
  return `${MONTHS[+mo - 1]} ${+d}, ${y}`;
}

export const yearOf = (iso: string | null | undefined) => (iso ? +iso.slice(0, 4) : null);

export function num(n: number | null | undefined, unit = '') {
  if (n == null) return null;
  return `${Math.round(n).toLocaleString('en-US')}${unit}`;
}

/** Which stage of the journey a temple has reached, 0..3. */
export function stageIndex(t: Temple) {
  if (t.dedicated && statusGroup(t) !== 'construction') return 3;
  if (statusGroup(t) === 'construction') return 2;
  if (t.groundbreaking) return 1;
  return 0;
}
