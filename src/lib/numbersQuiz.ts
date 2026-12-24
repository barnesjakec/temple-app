// "Temple Numbers": count questions built from data/temples.json, so every
// answer matches what the app shows. Counts follow the data refresh.
import { generatedAt, shortName, Temple, temples } from './temples';

export type NumQ = {
  key: string;
  question: string;
  rule: string; // which temples the count includes, shown under the question
  answer: number;
  options: number[];
  examples: string[]; // a few of the temples counted, shown after answering
  level: 'easy' | 'medium' | 'hard';
};

const today = (generatedAt ?? new Date().toISOString()).slice(0, 10);
const isDedicated = (t: Temple) => !!t.dedicated && t.dedicated <= today;
const US = 'United States';

const DEDICATED_RULE = 'Counts temples that have been dedicated, including any closed now for renovation.';
const ALL_RULE = 'Counts every temple on the list: dedicated, under construction and announced.';

const shuffle = <X,>(a: X[]) => {
  const b = [...a];
  for (let i = b.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [b[i], b[j]] = [b[j], b[i]];
  }
  return b;
};

/** Three wrong answers near the right one, never below 0 (or 1 when the answer is at least 1). */
export function nearOptions(answer: number): number[] {
  const step = Math.max(1, Math.round(answer * 0.2));
  const floor = answer >= 1 ? 1 : 0;
  const pool = new Set<number>();
  for (const k of [1, 2, 3, -1, -2, -3]) {
    const v = answer + k * step;
    if (v >= floor && v !== answer) pool.add(v);
  }
  // Keep the right answer from always sitting in the middle: mix higher and lower picks.
  const wrong = shuffle([...pool]).slice(0, 3);
  return shuffle([answer, ...wrong]);
}

const THE = /^(Philippines|United Kingdom|Netherlands|Bahamas|Dominican Republic|Czech Republic|United Arab Emirates|Marshall Islands|Democratic Republic of the Congo|Republic of the Congo|Central African Republic)$/;
const place = (name: string) => (THE.test(name) ? `the ${name}` : name);

function groupBy(list: Temple[], key: (t: Temple) => string | null | undefined) {
  const m = new Map<string, Temple[]>();
  for (const t of list) {
    const k = key(t);
    if (!k) continue;
    m.set(k, [...(m.get(k) ?? []), t]);
  }
  return m;
}

function level(answer: number): NumQ['level'] {
  if (answer <= 4) return 'easy';
  if (answer <= 12) return 'medium';
  return 'hard';
}

function make(key: string, question: string, rule: string, counted: Temple[]): NumQ {
  const answer = counted.length;
  return {
    key,
    question,
    rule,
    answer,
    options: nearOptions(answer),
    examples: counted.slice(0, 4).map(shortName),
    level: level(answer),
  };
}

/** Every question the data supports right now. */
export function allNumberQuestions(): NumQ[] {
  const qs: NumQ[] = [];
  const dedicated = temples.filter(isDedicated);

  // US states
  const statesAll = groupBy(temples.filter((t) => t.country === US), (t) => t.region);
  const statesDed = groupBy(dedicated.filter((t) => t.country === US), (t) => t.region);
  for (const [state, all] of statesAll) {
    const ded = statesDed.get(state) ?? [];
    if (ded.length >= 1) qs.push(make(`state-ded-${state}`, `How many dedicated temples are in ${state}?`, DEDICATED_RULE, ded));
    if (all.length >= 2 && all.length !== ded.length)
      qs.push(make(`state-all-${state}`, `How many temples does ${state} have in all?`, ALL_RULE, all));
  }

  // Countries (outside the US, which is covered by states)
  const countriesAll = groupBy(temples.filter((t) => t.country !== US), (t) => t.country);
  const countriesDed = groupBy(dedicated.filter((t) => t.country !== US), (t) => t.country);
  for (const [country, all] of countriesAll) {
    const ded = countriesDed.get(country) ?? [];
    if (ded.length >= 1) qs.push(make(`country-ded-${country}`, `How many dedicated temples are in ${place(country)}?`, DEDICATED_RULE, ded));
    if (all.length >= 2 && all.length !== ded.length)
      qs.push(make(`country-all-${country}`, `How many temples does ${place(country)} have in all?`, ALL_RULE, all));
  }

  // Decades of dedication
  const decades = groupBy(dedicated, (t) => `${Math.floor(+t.dedicated!.slice(0, 4) / 10) * 10}`);
  for (const [decade, list] of decades) {
    const current = +decade === Math.floor(+today.slice(0, 4) / 10) * 10;
    const q = current ? `How many temples have been dedicated so far in the ${decade}s?` : `How many temples were dedicated in the ${decade}s?`;
    if (list.length >= 2) qs.push(make(`decade-${decade}`, q, 'Counts temples by the year of their first dedication.', list));
  }

  // Announcements by year, recent years
  // Leaves out the data's own year, which isn't over yet.
  const thisYear = +today.slice(0, 4);
  const announced = groupBy(
    temples.filter((t) => t.announced && +t.announced.slice(0, 4) >= 2000 && +t.announced.slice(0, 4) < thisYear),
    (t) => t.announced!.slice(0, 4),
  );
  for (const [year, list] of announced) {
    if (list.length >= 2) qs.push(make(`announced-${year}`, `How many new temples were announced in ${year}?`, 'Counts temples by the year they were announced, whatever their status now.', list));
  }

  return qs;
}

/** A round of 10: easy first, then medium, then hard, each picked at random. */
export function newNumbersRound(size = 10): NumQ[] {
  const all = shuffle(allNumberQuestions());
  const want: NumQ['level'][] = ['easy', 'easy', 'easy', 'medium', 'medium', 'medium', 'medium', 'hard', 'hard', 'hard'].slice(0, size) as NumQ['level'][];
  const used = new Set<string>();
  const round: NumQ[] = [];
  for (const lv of want) {
    const q = all.find((x) => x.level === lv && !used.has(x.key)) ?? all.find((x) => !used.has(x.key));
    if (!q) break;
    used.add(q.key);
    round.push({ ...q, options: nearOptions(q.answer) });
  }
  return round;
}

export const numbersDataDate = today;
