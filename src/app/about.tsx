import * as WebBrowser from 'expo-web-browser';
import { Pressable, ScrollView } from 'react-native';

import { Card, T } from '@/components/ui';
import { formatDate, generatedAt, temples } from '@/lib/temples';
import { fonts, usePalette } from '@/lib/theme';

/** Same wording goes in the App Store description. */
export const UNOFFICIAL_NOTICE =
  'Templepedia is an unofficial app. It is not made, sponsored or endorsed by The Church of Jesus Christ of Latter-day Saints, and it is not connected with the Church in any way.';
/** Set once the privacy policy has a public address. */
const PRIVACY_URL: string | null = null;

export default function About() {
  const c = usePalette();
  const photos = temples.filter((t) => t.photo).length;
  const link = (label: string, url: string) => (
    <Pressable onPress={() => WebBrowser.openBrowserAsync(url)}>
      <T style={{ color: c.acc, fontFamily: fonts.bodySemi, marginVertical: 4 }}>{label} ›</T>
    </Pressable>
  );
  return (
    <ScrollView contentInsetAdjustmentBehavior="automatic" style={{ backgroundColor: c.bg }} contentContainerStyle={{ padding: 16, gap: 8, paddingBottom: 40 }}>
      <T kind="h1">About Templepedia</T>
      <T kind="h3" style={{ marginTop: 12 }}>About the creator</T>
      <T>Templepedia was made for Luke by his dad.</T>
      <T>
        Luke is on the autism spectrum, and he loves temples. He loves learning facts about them and finding where each one is in the world. Templepedia puts all of that in one calm, self-contained app that he can explore at church, on the go, or anywhere else.
      </T>
      <T>It&apos;s made for Luke, and for anyone like him who loves temples and wants to learn more about them.</T>
      <T>
        If you&apos;d like to learn more about temples and why they&apos;re sacred, we invite you to visit The Church of Jesus Christ of Latter-day Saints at{' '}
        <T
          accessibilityRole="link"
          onPress={() => WebBrowser.openBrowserAsync('https://www.churchofjesuschrist.org')}
          style={{ color: c.acc, fontFamily: fonts.bodySemi, textDecorationLine: 'underline' }}>
          churchofjesuschrist.org
        </T>{' '}
        to learn about temples and how families can be together forever.
      </T>
      <Card>
        <T>{UNOFFICIAL_NOTICE}</T>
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
      {PRIVACY_URL ? link('Privacy policy', PRIVACY_URL) : null}
    </ScrollView>
  );
}
