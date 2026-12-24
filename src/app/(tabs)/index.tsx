import { Image } from 'expo-image';
import { router } from 'expo-router';
import { useMemo, useState } from 'react';
import { Pressable, ScrollView, SectionList, StyleSheet, TextInput, View } from 'react-native';

import { StatusPill, T } from '@/components/ui';
import { useStore } from '@/lib/store';
import { placeLabel, shortName, StatusKey, statusGroup, Temple, temples } from '@/lib/temples';
import { fonts, usePalette } from '@/lib/theme';

type Filter = 'all' | 'saved' | StatusKey;
const FILTERS: [Filter, string][] = [
  ['all', 'All'],
  ['operating', 'Operating'],
  ['construction', 'Under construction'],
  ['announced', 'Announced'],
  ['renovation', 'Renovation'],
  ['saved', 'Favorites'],
];

export default function TempleList() {
  const c = usePalette();
  const { fav } = useStore();
  const [q, setQ] = useState('');
  const [f, setF] = useState<Filter>('all');

  const sections = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const rows = temples.filter((t) => {
      if (f === 'saved' ? !fav[t.id] : f !== 'all' && statusGroup(t) !== f) return false;
      return !needle || `${t.name} ${placeLabel(t)}`.toLowerCase().includes(needle);
    });
    const map = new Map<string, Temple[]>();
    for (const t of rows) {
      const L = shortName(t)[0].toUpperCase();
      map.set(L, [...(map.get(L) ?? []), t]);
    }
    return [...map.entries()].map(([title, data]) => ({ title, data }));
  }, [q, f, fav]);

  const count = sections.reduce((n, s) => n + s.data.length, 0);

  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      <View style={{ paddingHorizontal: 16, paddingTop: 8 }}>
        <View style={[styles.search, { backgroundColor: c.fill }]}>
          <TextInput
            value={q}
            onChangeText={setQ}
            placeholder="Search temples or cities"
            placeholderTextColor={c.mut}
            clearButtonMode="while-editing"
            autoCorrect={false}
            style={{ flex: 1, fontFamily: fonts.body, fontSize: 16, color: c.ink }}
          />
        </View>
      </View>
      <View>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.chips}>
          {FILTERS.map(([k, label]) => {
            const on = f === k;
            return (
              <Pressable
                key={k}
                onPress={() => setF(k)}
                accessibilityState={{ selected: on }}
                style={[styles.chip, { borderColor: on ? c.ink : c.line, backgroundColor: on ? c.ink : 'transparent' }]}>
                <T style={{ fontSize: 14, color: on ? c.bg : c.ink }}>{label}</T>
              </Pressable>
            );
          })}
        </ScrollView>
      </View>
      <T kind="small" style={{ paddingHorizontal: 16, paddingBottom: 6 }}>
        {count} {count === 1 ? 'temple' : 'temples'}
      </T>
      <SectionList
        sections={sections}
        keyExtractor={(t) => t.id}
        stickySectionHeadersEnabled
        keyboardShouldPersistTaps="handled"
        keyboardDismissMode="on-drag"
        initialNumToRender={20}
        renderSectionHeader={({ section }) => (
          <View style={{ backgroundColor: c.fill, paddingHorizontal: 16, paddingVertical: 3 }}>
            <T kind="small" style={{ fontFamily: fonts.bodySemi }}>{section.title}</T>
          </View>
        )}
        renderItem={({ item }) => <Row t={item} />}
        ListEmptyComponent={<T kind="mut" style={{ padding: 16 }}>No temples match.</T>}
      />
    </View>
  );
}

function Row({ t }: { t: Temple }) {
  const c = usePalette();
  return (
    <Pressable
      onPress={() => router.push(`/temple/${t.id}`)}
      style={({ pressed }) => [styles.row, { borderColor: c.line, backgroundColor: pressed ? c.fill : c.bg }]}>
      {t.photo?.thumbUrl || t.photo?.url ? (
        <Image source={{ uri: t.photo.thumbUrl ?? t.photo.url }} style={styles.thumb} contentFit="cover" transition={150} recyclingKey={t.id} />
      ) : (
        <View style={[styles.thumb, { backgroundColor: c.ph }]} />
      )}
      <View style={{ flex: 1 }}>
        <T style={{ fontFamily: fonts.bodySemi }} numberOfLines={1}>{shortName(t)}</T>
        <T kind="small" numberOfLines={1}>{placeLabel(t)}</T>
        <View style={{ marginTop: 2 }}>
          <StatusPill t={t} />
        </View>
      </View>
      <T kind="mut" style={{ fontSize: 20 }}>›</T>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  search: { height: 44, borderRadius: 12, paddingHorizontal: 12, justifyContent: 'center', flexDirection: 'row', alignItems: 'center' },
  chips: { gap: 8, paddingHorizontal: 16, paddingVertical: 10 },
  chip: { borderWidth: 1, borderRadius: 99, paddingHorizontal: 12, paddingVertical: 6 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 12, paddingHorizontal: 16, paddingVertical: 10, borderBottomWidth: StyleSheet.hairlineWidth },
  thumb: { width: 52, height: 52, borderRadius: 10 },
});
