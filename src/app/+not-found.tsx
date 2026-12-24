import { Link, Stack } from 'expo-router';
import { View } from 'react-native';

import { T } from '@/components/ui';
import { usePalette } from '@/lib/theme';

export default function NotFound() {
  const c = usePalette();
  return (
    <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', padding: 20, backgroundColor: c.bg, gap: 12 }}>
      <Stack.Screen options={{ title: 'Not found' }} />
      <T kind="h2">That page isn’t here.</T>
      <Link href="/">
        <T style={{ color: c.acc }}>Back to the temple list</T>
      </Link>
    </View>
  );
}
