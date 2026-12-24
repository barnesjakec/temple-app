import { useColorScheme } from 'react-native';

const light = {
  bg: '#ffffff',
  ink: '#16181d',
  mut: '#686864',
  line: '#dedcd6',
  fill: '#f1f0ec',
  ph: '#e3e1db',
  acc: '#0b6e69',
  sun: '#ffd166',
  ok: '#1d7f45',
  bad: '#c0392b',
};
const dark: typeof light = {
  bg: '#1b1c1f',
  ink: '#f1f1ee',
  mut: '#a3a39e',
  line: '#34353a',
  fill: '#26272b',
  ph: '#323338',
  acc: '#4fc7bf',
  sun: '#ffd166',
  ok: '#5bd08b',
  bad: '#ff7d6e',
};

export type Palette = typeof light;

export function usePalette(): Palette {
  return useColorScheme() === 'dark' ? dark : light;
}

export const fonts = {
  head: 'Fredoka_600SemiBold',
  headBold: 'Fredoka_700Bold',
  body: 'Nunito_400Regular',
  bodySemi: 'Nunito_600SemiBold',
  bodyBold: 'Nunito_700Bold',
};
