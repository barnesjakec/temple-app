import * as WebBrowser from 'expo-web-browser';
import { Pressable, ScrollView } from 'react-native';

import { Card, T } from '@/components/ui';
import { formatDate, generatedAt, temples } from '@/lib/temples';
import { fonts, usePalette } from '@/lib/theme';

export default function About() {
  const c = usePalette();
  const photos = temples.filter((t) => t.photo).length;
  const link = (label: string, url: string) => (
    <Pressable onPress={() => WebBrowser.openBrowserAsync(url)}>
      <T style={{ color: c.acc, fontFamily: fonts.bodySemi, marginVertical: 4 }}>{label} ›</T>
    </Pressable>
  );
  return (
    <ScrollView style={{ backgroundColor: c.bg }} contentContainerStyle={{ padding: 16, gap: 8, paddingBottom: 40 }}>
      <T kind="h1">About Templepedia</T>
      <Card>
        <T>
          <T style={{ fontFamily: fonts.bodyBold }}>Unofficial app.</T> Not affiliated with or endorsed by The Church of Jesus Christ of Latter-day Saints.
        </T>
      </Card>
      <T kind="h3" style={{ marginTop: 12 }}>Where the information comes from</T>
      <T>
        Temple details for {temples.length} temples come from Wikipedia (CC BY-SA 4.0). {photos} photos come from Wikimedia Commons, each credited on its temple page with its photographer and license. Silhouettes in the game are adapted from those photos under the same licenses.
      </T>
      <T kind="mut">Data updated: {formatDate(generatedAt?.slice(0, 10)) ?? 'unknown'}</T>
      {link('Wikipedia list of temples', 'https://en.wikipedia.org/wiki/List_of_temples_of_The_Church_of_Jesus_Christ_of_Latter-day_Saints')}
      {link('CC BY-SA 4.0 license', 'https://creativecommons.org/licenses/by-sa/4.0/')}
      <T kind="h3" style={{ marginTop: 12 }}>Privacy</T>
      <T>Templepedia collects nothing. Favorites, visited temples and game scores stay on this phone.</T>
    </ScrollView>
  );
}
