import { router, Tabs } from 'expo-router';
import { SymbolView } from 'expo-symbols';
import { Pressable, Text, View } from 'react-native';

import { LogoMark } from '@/components/Logo';
import { fonts, usePalette } from '@/lib/theme';

function HeaderLogo() {
  const c = usePalette();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel="Templepedia home"
      onPress={() => router.navigate('/')}
      style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
      <LogoMark size={32} acc={c.acc} />
      <Text style={{ fontFamily: fonts.head, fontSize: 21, color: c.ink }}>
        Temple<Text style={{ color: c.acc }}>pedia</Text>
      </Text>
      <View style={{ borderWidth: 1, borderColor: c.line, borderRadius: 99, paddingHorizontal: 7, paddingVertical: 1 }}>
        <Text style={{ fontFamily: fonts.bodySemi, fontSize: 11, color: c.mut }}>Unofficial</Text>
      </View>
    </Pressable>
  );
}

function InfoButton() {
  const c = usePalette();
  return (
    <Pressable accessibilityLabel="About this app" hitSlop={10} onPress={() => router.push('/about')} style={{ paddingHorizontal: 16 }}>
      <SymbolView name={{ ios: 'info.circle', android: 'info', web: 'info' }} size={22} tintColor={c.acc} />
    </Pressable>
  );
}

type Sym = { ios: string; android: string; web: string };
const icon = (s: Sym) =>
  function TabIcon({ color }: { color: import("react-native").ColorValue }) {
    return <SymbolView name={s as never} tintColor={color as string} size={24} />;
  };

export default function TabLayout() {
  const c = usePalette();
  return (
    <Tabs
      screenOptions={{
        tabBarActiveTintColor: c.acc,
        tabBarInactiveTintColor: c.mut,
        tabBarLabelStyle: { fontFamily: fonts.bodySemi, fontSize: 11 },
        headerTitle: () => <HeaderLogo />,
        headerTitleAlign: 'left',
        headerRight: () => <InfoButton />,
        headerShadowVisible: false,
      }}>
      <Tabs.Screen name="index" options={{ title: 'Temples', tabBarIcon: icon({ ios: 'list.bullet', android: 'list', web: 'list' }) }} />
      <Tabs.Screen name="map" options={{ title: 'Map', tabBarIcon: icon({ ios: 'globe.americas', android: 'public', web: 'public' }) }} />
      <Tabs.Screen name="superlatives" options={{ title: 'Superlatives', tabBarIcon: icon({ ios: 'chart.bar', android: 'bar_chart', web: 'bar_chart' }) }} />
      <Tabs.Screen name="guess" options={{ title: 'Guess', tabBarIcon: icon({ ios: 'questionmark.circle', android: 'help', web: 'help' }) }} />
    </Tabs>
  );
}
