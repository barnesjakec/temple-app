import { Fredoka_600SemiBold, Fredoka_700Bold } from '@expo-google-fonts/fredoka';
import { Nunito_400Regular, Nunito_600SemiBold, Nunito_700Bold } from '@expo-google-fonts/nunito';
import { useFonts } from 'expo-font';
import { DarkTheme, DefaultTheme, Stack, ThemeProvider } from 'expo-router';
import * as SplashScreen from 'expo-splash-screen';
import { useEffect } from 'react';
import { useColorScheme } from 'react-native';
import 'react-native-reanimated';

import { StoreProvider } from '@/lib/store';
import { fonts, usePalette } from '@/lib/theme';

export { ErrorBoundary } from 'expo-router';

export const unstable_settings = { anchor: '(tabs)' };

SplashScreen.preventAutoHideAsync();

export default function RootLayout() {
  const [loaded, error] = useFonts({ Fredoka_600SemiBold, Fredoka_700Bold, Nunito_400Regular, Nunito_600SemiBold, Nunito_700Bold });
  useEffect(() => {
    if (loaded || error) SplashScreen.hideAsync();
  }, [loaded, error]);
  if (!loaded && !error) return null;
  return (
    <StoreProvider>
      <Nav />
    </StoreProvider>
  );
}

function Nav() {
  const scheme = useColorScheme();
  const c = usePalette();
  const base = scheme === 'dark' ? DarkTheme : DefaultTheme;
  const theme = { ...base, colors: { ...base.colors, primary: c.acc, background: c.bg, card: c.bg, text: c.ink, border: c.line } };
  return (
    <ThemeProvider value={theme}>
      <Stack
        screenOptions={{
          headerTintColor: c.acc,
          headerTitleStyle: { fontFamily: fonts.head, color: c.ink },
          headerBackButtonDisplayMode: 'minimal',
          // Solid header so page content starts below it, not under it.
          headerTransparent: false,
          headerStyle: { backgroundColor: c.bg },
          headerShadowVisible: false,
        }}>
        <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
        <Stack.Screen name="temple/[id]" options={{ title: '' }} />
        <Stack.Screen name="superlative/[key]" options={{ title: '' }} />
        <Stack.Screen name="numbers" options={{ title: 'Temple Numbers' }} />
        <Stack.Screen name="about" options={{ title: 'About', presentation: 'modal' }} />
      </Stack>
    </ThemeProvider>
  );
}
