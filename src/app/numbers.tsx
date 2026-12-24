import { Stack } from 'expo-router';
import { useState } from 'react';
import { Pressable, ScrollView, StyleSheet, View } from 'react-native';

import { Card, T } from '@/components/ui';
import { NumQ, newNumbersRound, numbersDataDate } from '@/lib/numbersQuiz';
import { useStore } from '@/lib/store';
import { formatDate } from '@/lib/temples';
import { fonts, usePalette } from '@/lib/theme';

export default function TempleNumbers() {
  const c = usePalette();
  const { bestNumbers, recordNumbersScore } = useStore();
  const [qs, setQs] = useState<NumQ[]>(() => newNumbersRound());
  const [i, setI] = useState(0);
  const [score, setScore] = useState(0);
  const [picked, setPicked] = useState<number | null>(null);
  const [done, setDone] = useState(false);

  const restart = () => {
    setQs(newNumbersRound());
    setI(0);
    setScore(0);
    setPicked(null);
    setDone(false);
  };

  if (done) {
    return (
      <ScrollView contentInsetAdjustmentBehavior="automatic" style={{ backgroundColor: c.bg }} contentContainerStyle={[styles.pad, { flexGrow: 1, justifyContent: 'center', alignItems: 'center' }]}>
        <Stack.Screen options={{ title: 'Temple Numbers' }} />
        <T kind="mut">Round complete</T>
        <T style={{ fontFamily: fonts.headBold, fontSize: 56, color: c.ink }}>{score} of {qs.length}</T>
        <T kind="mut">Best score: {Math.max(bestNumbers, score)}</T>
        <Btn label="Play again with new questions" onPress={restart} />
      </ScrollView>
    );
  }

  const q = qs[i];
  if (!q) return <T style={{ padding: 16 }}>No questions available.</T>;
  const answered = picked !== null;
  const right = picked === q.answer;
  const next = () => {
    if (i + 1 >= qs.length) {
      recordNumbersScore(score);
      setDone(true);
    } else {
      setI(i + 1);
      setPicked(null);
    }
  };

  return (
    <ScrollView contentInsetAdjustmentBehavior="automatic" style={{ backgroundColor: c.bg }} contentContainerStyle={styles.pad}>
      <Stack.Screen options={{ title: 'Temple Numbers' }} />
      <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
        <T style={{ fontFamily: fonts.head }}>Question {i + 1} of {qs.length}</T>
        <T style={{ fontFamily: fonts.head, color: c.acc, textTransform: 'capitalize' }}>{q.level}</T>
      </View>
      <View style={[styles.track, { backgroundColor: c.ph }]}>
        <View style={{ width: `${((i + (answered ? 1 : 0)) / qs.length) * 100}%`, height: '100%', backgroundColor: c.acc, borderRadius: 4 }} />
      </View>
      <T kind="h1" style={{ marginTop: 8 }}>{q.question}</T>
      <T kind="small">{q.rule}</T>
      <View style={styles.grid}>
        {q.options.map((n) => {
          const isRight = n === q.answer;
          const mine = n === picked;
          const border = answered && isRight ? c.ok : answered && mine ? c.bad : c.line;
          return (
            <Pressable
              key={n}
              disabled={answered}
              onPress={() => {
                setPicked(n);
                if (n === q.answer) setScore((s) => s + 1);
              }}
              style={[styles.opt, { borderColor: border, backgroundColor: answered && isRight ? c.ok + '1a' : answered && mine ? c.bad + '1a' : c.bg }]}>
              <T style={{ fontFamily: fonts.headBold, fontSize: 30 }}>{n}</T>
            </Pressable>
          );
        })}
      </View>
      {answered ? (
        <Card tint={right}>
          <T style={{ fontFamily: fonts.bodyBold }}>{right ? 'Right!' : `It's ${q.answer}.`}</T>
          {q.examples.length ? (
            <T kind="mut">
              {q.answer > q.examples.length ? 'Including ' : ''}
              {q.examples.join(', ')}
              {q.answer > q.examples.length ? ' and more.' : '.'}
            </T>
          ) : null}
          <T kind="small">From Wikipedia data updated {formatDate(numbersDataDate)}.</T>
        </Card>
      ) : null}
      {answered ? <Btn label={i + 1 < qs.length ? 'Next question' : 'See my score'} onPress={next} /> : null}
    </ScrollView>
  );
}

function Btn({ label, onPress }: { label: string; onPress: () => void }) {
  const c = usePalette();
  return (
    <Pressable onPress={onPress} style={({ pressed }) => [styles.btn, { backgroundColor: c.acc, borderColor: c.acc, opacity: pressed ? 0.8 : 1 }]}>
      <T style={{ fontFamily: fonts.head, color: '#fff', fontSize: 17 }}>{label}</T>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  pad: { padding: 16, gap: 14, paddingBottom: 40 },
  track: { height: 8, borderRadius: 4, overflow: 'hidden' },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 10 },
  opt: { width: '48%', flexGrow: 1, borderWidth: 2, borderRadius: 14, paddingVertical: 18, alignItems: 'center' },
  btn: { borderWidth: 2, borderRadius: 14, paddingVertical: 14, alignItems: 'center', alignSelf: 'stretch' },
});
