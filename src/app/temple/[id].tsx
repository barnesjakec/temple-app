import { Image } from 'expo-image';
import { router, Stack, useLocalSearchParams } from 'expo-router';
import { SymbolView } from 'expo-symbols';
import { Pressable, ScrollView, Share, StyleSheet, View } from 'react-native';

import { Card, FactGrid, StatusPill, T } from '@/components/ui';
import { useStore } from '@/lib/store';
import { formatDate, getTemple, num, placeLabel, shortName, stageIndex, Temple, temples } from '@/lib/temples';
import { fonts, usePalette } from '@/lib/theme';

export default function TempleDetail() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const t = getTemple(id);
  const c = usePalette();
  if (!t) return <T style={{ padding: 16 }}>Temple not found.</T>;
  return (
    <ScrollView contentInsetAdjustmentBehavior="automatic" style={{ backgroundColor: c.bg }} contentContainerStyle={{ paddingBottom: 40 }}>
      <Stack.Screen options={{ title: shortName(t) }} />
      <Hero t={t} />
      <View style={{ padding: 16 }}>
        <T kind="h1">{t.name}</T>
        <View style={styles.between}>
          <T kind="mut" style={{ flexShrink: 1 }}>{placeLabel(t)}</T>
          <StatusPill t={t} />
        </View>
        <Actions t={t} />
        <FactGrid
          items={[
            ['Announced', formatDate(t.announced)],
            ['Groundbreaking', formatDate(t.groundbreaking)],
            ['Dedicated', formatDate(t.dedicated) ?? (t.dedicationScheduled ? `Planned ${formatDate(t.dedicationScheduled)}` : null)],
            ['Dedicated by', t.dedicatedBy],
            ['Floor area', num(t.floorAreaSqFt, ' sq ft')],
            ['Height', num(t.heightFt, ' ft')],
            ['Site', t.siteAreaAcres != null ? `${t.siteAreaAcres} acres` : null],
            ['Temple number', t.number != null ? `#${t.number}` : null],
          ]}
        />
        <T kind="h3" style={styles.h3}>Where it stands</T>
        <Stages t={t} />
        <Design t={t} />
        <Credits t={t} />
      </View>
    </ScrollView>
  );
}

function Hero({ t }: { t: Temple }) {
  const c = usePalette();
  const p = t.photo;
  if (!p) return <View style={[styles.hero, { backgroundColor: c.ph, alignItems: 'center', justifyContent: 'center' }]}><T kind="mut">No free photo yet</T></View>;
  const credit = [p.author, p.license].filter(Boolean).join(', ');
  return (
    <View>
      <Image source={{ uri: p.thumbUrl ?? p.url }} style={styles.hero} contentFit="cover" transition={200} />
      <View style={styles.credit}>
        <T style={{ color: '#fff', fontSize: 11 }} numberOfLines={1}>Photo: {credit || 'Wikimedia Commons'}</T>
      </View>
    </View>
  );
}

function Actions({ t }: { t: Temple }) {
  const c = usePalette();
  const { fav, visited, toggleFav, toggleVisited } = useStore();
  const btn = (label: string, sym: string, on: boolean, onPress: () => void) => (
    <Pressable key={label} onPress={onPress} style={[styles.act, { backgroundColor: c.fill }]} accessibilityState={{ selected: on }}>
      <SymbolView name={{ ios: sym, android: 'star', web: 'star' } as never} size={22} tintColor={on ? c.acc : c.ink} />
      <T style={{ fontSize: 12, color: on ? c.acc : c.ink, fontFamily: on ? fonts.bodyBold : fonts.body }}>{label}</T>
    </Pressable>
  );
  return (
    <View style={styles.acts}>
      {btn(fav[t.id] ? 'Saved' : 'Favorite', fav[t.id] ? 'star.fill' : 'star', !!fav[t.id], () => toggleFav(t.id))}
      {btn(visited[t.id] ? 'Visited' : 'Been here', visited[t.id] ? 'checkmark.circle.fill' : 'checkmark.circle', !!visited[t.id], () => toggleVisited(t.id))}
      {btn('Share', 'square.and.arrow.up', false, () =>
        Share.share({ message: `${t.name}, from Templepedia` }),
      )}
      {t.location ? btn('Map', 'mappin.and.ellipse', false, () => router.navigate({ pathname: '/map', params: { focus: t.id } })) : null}
    </View>
  );
}

/** Plain-text credits. Nothing here is tappable: the app has no links that leave it. */
function Credits({ t }: { t: Temple }) {
  const article = wikiTitle(t.wikipediaUrl);
  const p = t.photo;
  const photoCredit = p ? [p.author, p.license].filter(Boolean).join(', ') : '';
  return (
    <View style={{ marginTop: 20, gap: 4 }}>
      <T kind="small">
        Details from the Wikipedia article {article ? `\u201c${article}\u201d` : 'on this temple'}, used under the Creative Commons Attribution-ShareAlike license (CC BY-SA).
      </T>
      {p ? (
        <T kind="small">Photo: {photoCredit || 'unknown author'}, via Wikimedia Commons.</T>
      ) : null}
      <T kind="small">Templepedia is unofficial and not affiliated with the Church.</T>
    </View>
  );
}

function wikiTitle(url: string | null): string | null {
  if (!url) return null;
  const last = url.split('/wiki/')[1];
  if (!last) return null;
  try {
    return decodeURIComponent(last.split('#')[0]).replace(/_/g, ' ');
  } catch {
    return last.replace(/_/g, ' ');
  }
}

const STAGES = ['Announced', 'Groundbreaking', 'Construction', 'Dedicated'];
function Stages({ t }: { t: Temple }) {
  const c = usePalette();
  const idx = stageIndex(t);
  return (
    <View style={{ flexDirection: 'row', gap: 4 }}>
      {STAGES.map((s, i) => (
        <View key={s} style={{ flex: 1, borderTopWidth: 4, borderColor: i <= idx ? c.acc : c.ph, paddingTop: 6 }}>
          <T style={{ fontSize: 11, color: i <= idx ? c.ink : c.mut, fontFamily: i <= idx ? fonts.bodySemi : fonts.body }}>{s}</T>
        </View>
      ))}
    </View>
  );
}

function Design({ t }: { t: Temple }) {
  const c = usePalette();
  const ext = t.exteriorFinish;
  const same = ext ? temples.filter((o) => o.exteriorFinish && o.exteriorFinish.toLowerCase() === ext.toLowerCase()).length : 0;
  return (
    <>
      <T kind="h3" style={styles.h3}>Design</T>
      {ext && same > 0 && same <= 10 ? (
        <Card tint>
          <T style={{ fontFamily: fonts.head, color: c.acc, fontSize: 13 }}>What makes it unique</T>
          <T style={{ marginTop: 4 }}>
            {same === 1 ? `The only temple listed with a ${ext.toLowerCase()} exterior.` : `One of only ${same} temples listed with a ${ext.toLowerCase()} exterior.`}
          </T>
          <T kind="small">Worked out by comparing every temple in the data</T>
        </Card>
      ) : null}
      <FactGrid
        items={[
          ['Exterior', ext],
          ['Architect', t.architect],
          ['Style', t.architecturalStyle ?? t.style],
          ['Sealing rooms', t.sealingRooms != null ? String(t.sealingRooms) : null],
          ['Instruction rooms', (t.ordinanceRooms ?? t.endowmentRooms) != null ? String(t.ordinanceRooms ?? t.endowmentRooms) : null],
          ['Open house', t.openHouse],
          ['Elevation', t.elevationM != null ? num(t.elevationM * 3.28084, ' ft') : null],
          ['Nearest temple', t.nearestTemple ? `${num(t.nearestTemple.km * 0.621371)} mi` : null],
        ]}
      />
    </>
  );
}

const styles = StyleSheet.create({
  hero: { width: '100%', height: 240 },
  credit: { position: 'absolute', left: 8, bottom: 8, maxWidth: '90%', backgroundColor: 'rgba(0,0,0,0.55)', borderRadius: 6, paddingHorizontal: 8, paddingVertical: 3 },
  between: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 8, marginTop: 4, flexWrap: 'wrap' },
  acts: { flexDirection: 'row', gap: 8, marginVertical: 16 },
  act: { flex: 1, alignItems: 'center', gap: 4, paddingVertical: 10, borderRadius: 12 },
  h3: { marginTop: 24, marginBottom: 10 },
});
