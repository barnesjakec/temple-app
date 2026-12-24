import { Image } from 'expo-image';
import { router } from 'expo-router';
import { useState } from 'react';
import { Pressable, ScrollView, StyleSheet, View } from 'react-native';

import { T } from '@/components/ui';
import { silhouettes } from '@/data/silhouettes';
import { useStore } from '@/lib/store';
import { getTemple, shortName, Temple } from '@/lib/temples';
import { fonts, usePalette } from '@/lib/theme';

const ROUND = 10;
const LEVELS = ['easy', 'easy', 'easy', 'medium', 'medium', 'medium', 'medium', 'hard', 'hard', 'hard'] as const;
const pool: Temple[] = Object.keys(silhouettes).map((id) => getTemple(id)!).filter(Boolean);

const shuffle = <X,>(a: X[]) => {
  const b = [...a];
  for (let i = b.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [b[i], b[j]] = [b[j], b[i]];
  }
  return b;
};

type Q = { t: Temple; level: string; options: Temple[] };

function newRound(): Q[] {
  const used = new Set<string>();
  return LEVELS.map((level) => {
    const candidates = shuffle(pool.filter((t) => !used.has(t.id)));
    const t = candidates.find((x) => x.game?.difficulty === level) ?? candidates[0];
    used.add(t.id);
    // Hard questions use lookalikes (same design group or same country) as wrong answers when there are any.
    const others = pool.filter((o) => o.id !== t.id);
    const near =
      level === 'hard'
        ? others.filter((o) => (t.game.lookalikeGroup && o.game.lookalikeGroup === t.game.lookalikeGroup) || o.country === t.country)
        : [];
    const wrong = shuffle(near).slice(0, 3);
    for (const o of shuffle(others)) {
      if (wrong.length >= 3) break;
      if (!wrong.includes(o)) wrong.push(o);
    }
    return { t, level, options: shuffle([t, ...wrong]) };
  });
}

export default function Guess() {
  const c = usePalette();
  const { best, bestNumbers, recordScore } = useStore();
  const [qs, setQs] = useState<Q[] | null>(null);
  const [i, setI] = useState(0);
  const [score, setScore] = useState(0);
  const [picked, setPicked] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  const start = () => {
    setQs(newRound());
    setI(0);
    setScore(0);
    setPicked(null);
    setDone(false);
  };

  if (!qs) {
    return (
      <ScrollView style={{ backgroundColor: c.bg }} contentContainerStyle={styles.pad}>
        <T kind="mut">Two games. Each round has 10 questions that start easy and get harder, shuffled every time you play.</T>
        <View style={[styles.game, { borderColor: c.line }]}>
          <T kind="h2">Guess the Temple</T>
          <View style={[styles.sil, { backgroundColor: '#fff', borderColor: c.line, height: 160 }]}>
            {pool[0] ? <Image source={silhouettes[pool[0].id]} style={styles.silImg} contentFit="contain" /> : null}
          </View>
          <T>See a silhouette, pick the temple from four names.</T>
          <T kind="mut">Best score: {best} of {ROUND}</T>
          <Btn label="Play Guess the Temple" onPress={start} />
          <T kind="small">{pool.length} temples in this game so far. More are added as better photos are found.</T>
        </View>
        <View style={[styles.game, { borderColor: c.line }]}>
          <T kind="h2">Temple Numbers</T>
          <T>How many temples are in a state or country, or were dedicated in a decade? Pick the right number from four.</T>
          <T kind="mut">Best score: {bestNumbers} of 10</T>
          <Btn label="Play Temple Numbers" onPress={() => router.push('/numbers')} />
        </View>
      </ScrollView>
    );
  }

  if (done) {
    return (
      <View style={[styles.pad, { flex: 1, justifyContent: 'center', alignItems: 'center', backgroundColor: c.bg }]}>
        <T kind="mut">Round complete</T>
        <T style={{ fontFamily: fonts.headBold, fontSize: 56, color: c.ink }}>{score} of {ROUND}</T>
        <T kind="mut">Best score: {Math.max(best, score)}</T>
        <Btn label="Play again with new temples" onPress={start} />
        <Btn label="Back to the games" ghost onPress={() => setQs(null)} />
      </View>
    );
  }

  const q = qs[i];
  const answered = picked !== null;
  const next = () => {
    if (i + 1 >= ROUND) {
      recordScore(score);
      setDone(true);
    } else {
      setI(i + 1);
      setPicked(null);
    }
  };

  return (
    <ScrollView style={{ backgroundColor: c.bg }} contentContainerStyle={styles.pad}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
        <T style={{ fontFamily: fonts.head }}>Question {i + 1} of {ROUND}</T>
        <T style={{ fontFamily: fonts.head, color: c.acc, textTransform: 'capitalize' }}>{q.level}</T>
      </View>
      <View style={[styles.track, { backgroundColor: c.ph }]}>
        <View style={{ width: `${((i + (answered ? 1 : 0)) / ROUND) * 100}%`, height: '100%', backgroundColor: c.acc, borderRadius: 4 }} />
      </View>
      <View style={[styles.sil, { backgroundColor: '#fff', borderColor: c.line }]}>
        <Image source={silhouettes[q.t.id]} style={styles.silImg} contentFit="contain" />
      </View>
      {q.options.map((o) => {
        const right = o.id === q.t.id;
        const mine = o.id === picked;
        const border = answered && right ? c.ok : answered && mine ? c.bad : c.line;
        return (
          <Pressable
            key={o.id}
            disabled={answered}
            onPress={() => {
              setPicked(o.id);
              if (right) setScore((s) => s + 1);
            }}
            style={[styles.ans, { borderColor: border, backgroundColor: answered && right ? c.ok + '1a' : answered && mine ? c.bad + '1a' : c.bg }]}>
            <T style={{ fontFamily: fonts.bodySemi }}>{shortName(o)}</T>
          </Pressable>
        );
      })}
      {answered ? <Btn label={i + 1 < ROUND ? 'Next question' : 'See my score'} onPress={next} /> : null}
    </ScrollView>
  );
}

function Btn({ label, onPress, ghost }: { label: string; onPress: () => void; ghost?: boolean }) {
  const c = usePalette();
  return (
    <Pressable onPress={onPress} style={({ pressed }) => [styles.btn, { backgroundColor: ghost ? 'transparent' : c.acc, borderColor: c.acc, opacity: pressed ? 0.8 : 1 }]}>
      <T style={{ fontFamily: fonts.head, color: ghost ? c.acc : '#fff', fontSize: 17 }}>{label}</T>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  pad: { padding: 16, gap: 14, paddingBottom: 40 },
  sil: { height: 230, borderRadius: 16, borderWidth: 1, alignItems: 'center', justifyContent: 'center', padding: 12 },
  silImg: { width: '100%', height: '100%' },
  track: { height: 8, borderRadius: 4, overflow: 'hidden' },
  ans: { borderWidth: 2, borderRadius: 12, paddingVertical: 14, paddingHorizontal: 14 },
  game: { borderWidth: 1, borderRadius: 16, padding: 14, gap: 10 },
  btn: { borderWidth: 2, borderRadius: 14, paddingVertical: 14, alignItems: 'center', alignSelf: 'stretch' },
});
