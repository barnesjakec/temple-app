import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Pressable, StyleSheet, useColorScheme, View } from 'react-native';
import MapView, { Callout, Marker, Region } from 'react-native-maps';

import { T } from '@/components/ui';
import { getTemple, placeLabel, shortName, StatusKey, statusGroup, statusMeta, temples } from '@/lib/temples';
import { fonts, usePalette } from '@/lib/theme';

const WORLD: Region = { latitude: 25, longitude: -40, latitudeDelta: 120, longitudeDelta: 160 };
const located = temples.filter((t) => t.location);

export default function MapScreen() {
  const c = usePalette();
  const dark = useColorScheme() === 'dark';
  const { focus } = useLocalSearchParams<{ focus?: string }>();
  const map = useRef<MapView>(null);
  const [globe, setGlobe] = useState(false);
  const [region, setRegion] = useState<Region>(WORLD);
  const [hidden, setHidden] = useState<Partial<Record<StatusKey, boolean>>>({});

  useEffect(() => {
    const t = focus ? getTemple(focus) : undefined;
    if (t?.location) {
      map.current?.animateToRegion({ latitude: t.location.lat, longitude: t.location.lon, latitudeDelta: 0.3, longitudeDelta: 0.3 }, 600);
    }
  }, [focus]);

  const shown = useMemo(() => located.filter((t) => !hidden[statusGroup(t)]), [hidden]);
  const inView = useMemo(() => {
    if (region.latitudeDelta > 40) return null;
    const { latitude: la, longitude: lo, latitudeDelta: dla, longitudeDelta: dlo } = region;
    return shown.filter((t) => {
      const { lat, lon } = t.location!;
      return Math.abs(lat - la) <= dla / 2 && Math.abs(lon - lo) <= dlo / 2;
    }).length;
  }, [region, shown]);

  const keys: StatusKey[] = ['operating', 'construction', 'announced', 'renovation'];

  return (
    <View style={{ flex: 1 }}>
      <MapView
        ref={map}
        style={StyleSheet.absoluteFill}
        initialRegion={WORLD}
        mapType={globe ? 'hybridFlyover' : 'standard'}
        onRegionChangeComplete={setRegion}
        showsUserLocation={false}
        rotateEnabled={false}>
        {shown.map((t) => {
          const m = statusMeta[statusGroup(t)];
          return (
            <Marker
              key={t.id}
              coordinate={{ latitude: t.location!.lat, longitude: t.location!.lon }}
              pinColor={dark ? m.dark : m.light}
              tracksViewChanges={false}>
              <Callout onPress={() => router.push(`/temple/${t.id}`)}>
                <View style={{ maxWidth: 220 }}>
                  <T style={{ fontFamily: fonts.bodyBold, color: '#16181d' }}>{shortName(t)}</T>
                  <T style={{ fontSize: 12, color: '#686864' }}>{placeLabel(t)}</T>
                  <T style={{ fontSize: 12, color: '#0b6e69', fontFamily: fonts.bodySemi, marginTop: 2 }}>Open temple page ›</T>
                </View>
              </Callout>
            </Marker>
          );
        })}
      </MapView>

      <View style={[styles.bar, { backgroundColor: c.bg + 'ee', borderColor: c.line }]}>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 10, flex: 1 }}>
          {keys.map((k) => {
            const m = statusMeta[k];
            const off = hidden[k];
            return (
              <Pressable key={k} onPress={() => setHidden((h) => ({ ...h, [k]: !h[k] }))} style={{ flexDirection: 'row', alignItems: 'center', gap: 4, opacity: off ? 0.35 : 1 }}>
                <View style={{ width: 9, height: 9, borderRadius: 5, backgroundColor: dark ? m.dark : m.light }} />
                <T style={{ fontSize: 12 }}>{m.label.replace(' or closed', '')}</T>
              </Pressable>
            );
          })}
        </View>
        <Pressable onPress={() => setGlobe((g) => !g)} style={[styles.globe, { borderColor: c.acc }]}>
          <T style={{ fontSize: 12, color: c.acc, fontFamily: fonts.bodySemi }}>{globe ? 'Street map' : 'Globe'}</T>
        </Pressable>
      </View>

      <View style={[styles.count, { backgroundColor: c.bg + 'ee', borderColor: c.line }]}>
        <T kind="small">{inView == null ? `${shown.length} temples on the map. Zoom in to explore an area.` : `${inView} temples in this area`}</T>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  bar: { position: 'absolute', top: 10, left: 10, right: 10, flexDirection: 'row', alignItems: 'center', gap: 8, borderWidth: 1, borderRadius: 14, padding: 10 },
  globe: { borderWidth: 1, borderRadius: 99, paddingHorizontal: 10, paddingVertical: 4 },
  count: { position: 'absolute', bottom: 12, alignSelf: 'center', borderWidth: 1, borderRadius: 99, paddingHorizontal: 12, paddingVertical: 6 },
});
