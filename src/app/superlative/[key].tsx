import { router, Stack, useLocalSearchParams } from 'expo-router';
import { Pressable, ScrollView, StyleSheet, View } from 'react-native';

import { T } from '@/components/ui';
import { getSuperlative } from '@/lib/superlatives';
import { fonts, usePalette } from '@/lib/theme';

export default function SuperlativeDetail() {
  const { key } = useLocalSearchParams<{ key: string }>();
  const s = getSuperlative(key);
  const c = usePalette();
  if (!s) return <T style={{ padding: 16 }}>List not found.</T>;
  return (
    <ScrollView contentInsetAdjustmentBehavior="automatic" style={{ backgroundColor: c.bg }} contentContainerStyle={{ padding: 16, paddingBottom: 40 }}>
      <Stack.Screen options={{ title: s.title }} />
      <T kind="h1">{s.title}</T>
      <T kind="mut" style={{ marginTop: 4, marginBottom: 12 }}>{s.note}</T>
      {s.top.map((r, i) => (
        <Pressable
          key={`${r.id}-${i}`}
          onPress={() => router.push(`/temple/${r.id}`)}
          style={({ pressed }) => [styles.row, { borderColor: c.line, backgroundColor: pressed ? c.fill : c.bg }]}>
          <View style={[styles.rank, { backgroundColor: i === 0 ? c.acc : c.fill }]}>
            <T style={{ fontFamily: fonts.head, color: i === 0 ? '#fff' : c.ink }}>{i + 1}</T>
          </View>
          <View style={{ flex: 1 }}>
            <T style={{ fontFamily: fonts.bodySemi }} numberOfLines={1}>{r.label}</T>
            {r.sub ? <T kind="small" numberOfLines={1}>{r.sub}</T> : null}
          </View>
          <T style={{ fontFamily: fonts.bodyBold, fontSize: 14 }}>{r.value}</T>
        </Pressable>
      ))}
      <T kind="small" style={{ marginTop: 12 }}>Only temples with this figure on Wikipedia are ranked, so a few may be missing.</T>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: 12, paddingVertical: 10, borderBottomWidth: StyleSheet.hairlineWidth },
  rank: { width: 32, height: 32, borderRadius: 16, alignItems: 'center', justifyContent: 'center' },
});
