import { ReactNode } from 'react';
import { StyleSheet, Text, TextProps, useColorScheme, View } from 'react-native';
import { Temple, statusGroup, statusMeta } from '@/lib/temples';
import { fonts, usePalette } from '@/lib/theme';

export function T({ style, kind = 'body', ...p }: TextProps & { kind?: 'body' | 'mut' | 'h1' | 'h2' | 'h3' | 'small' }) {
  const c = usePalette();
  const base = {
    body: { fontFamily: fonts.body, fontSize: 16, color: c.ink },
    mut: { fontFamily: fonts.body, fontSize: 14, color: c.mut },
    small: { fontFamily: fonts.body, fontSize: 13, color: c.mut },
    h1: { fontFamily: fonts.head, fontSize: 28, color: c.ink, lineHeight: 32 },
    h2: { fontFamily: fonts.head, fontSize: 22, color: c.ink },
    h3: { fontFamily: fonts.head, fontSize: 17, color: c.ink },
  }[kind];
  return <Text {...p} style={[base, style]} />;
}

export function StatusPill({ t }: { t: Temple }) {
  const dark = useColorScheme() === 'dark';
  const m = statusMeta[statusGroup(t)];
  const color = dark ? m.dark : m.light;
  return (
    <View style={styles.pill}>
      <View style={[styles.dot, { backgroundColor: color }]} />
      <Text style={{ color, fontFamily: fonts.bodySemi, fontSize: 12 }}>{t.statusLabel || m.label}</Text>
    </View>
  );
}

export function Card({ children, tint }: { children: ReactNode; tint?: boolean }) {
  const c = usePalette();
  return (
    <View
      style={[
        styles.card,
        { borderColor: tint ? c.acc : c.line, backgroundColor: tint ? c.acc + '14' : 'transparent' },
      ]}>
      {children}
    </View>
  );
}

export function FactGrid({ items }: { items: [string, string | null | undefined][] }) {
  const c = usePalette();
  const shown = items.filter(([, v]) => v != null && v !== '');
  if (!shown.length) return null;
  return (
    <View style={[styles.grid, { borderColor: c.line, backgroundColor: c.line }]}>
      {shown.map(([k, v]) => (
        <View key={k} style={[styles.cell, { backgroundColor: c.bg }]}>
          <T kind="small">{k}</T>
          <T style={{ fontFamily: fonts.bodyBold, fontSize: 16 }}>{v}</T>
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  pill: { flexDirection: 'row', alignItems: 'center', gap: 5 },
  dot: { width: 8, height: 8, borderRadius: 4 },
  card: { borderWidth: 1, borderRadius: 12, padding: 12, marginBottom: 10 },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 1, borderWidth: 1, borderRadius: 12, overflow: 'hidden' },
  cell: { width: '49.8%', flexGrow: 1, paddingVertical: 10, paddingHorizontal: 12 },
});
