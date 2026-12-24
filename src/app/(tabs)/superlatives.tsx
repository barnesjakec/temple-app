import { router } from 'expo-router';
import { Pressable, ScrollView, StyleSheet, View } from 'react-native';

import { T } from '@/components/ui';
import { allSuperlatives, Superlative } from '@/lib/superlatives';
import { fonts, usePalette } from '@/lib/theme';

const GROUPS: Superlative['group'][] = ['Size', 'Time', 'Place'];

export default function Superlatives() {
  const c = usePalette();
  const all = allSuperlatives();
  return (
    <ScrollView style={{ backgroundColor: c.bg }} contentContainerStyle={{ padding: 16, paddingBottom: 40 }}>
      <T kind="mut">Worked out from the temple data on Wikipedia. More lists, like design and community picks, come later.</T>
      {GROUPS.map((g) => (
        <View key={g}>
          <T kind="h2" style={{ marginTop: 20, marginBottom: 10 }}>{g}</T>
          <View style={styles.grid}>
            {all
              .filter((s) => s.group === g)
              .map((s) => (
                <Pressable
                  key={s.key}
                  onPress={() => router.push(`/superlative/${s.key}`)}
                  style={({ pressed }) => [styles.card, { borderColor: c.line, backgroundColor: pressed ? c.fill : c.bg }]}>
                  <T style={{ fontFamily: fonts.head, color: c.acc, fontSize: 13 }}>{s.title}</T>
                  <T style={{ fontFamily: fonts.bodyBold, fontSize: 15, marginTop: 4 }} numberOfLines={2}>{s.top[0].label}</T>
                  <T kind="small" numberOfLines={1}>{s.top[0].value}</T>
                </Pressable>
              ))}
          </View>
        </View>
      ))}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 10 },
  card: { width: '48.5%', borderWidth: 1, borderRadius: 14, padding: 12, minHeight: 96 },
});
