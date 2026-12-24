import Svg, { Circle, Path, Rect } from 'react-native-svg';

export function LogoMark({ size = 36, acc = '#0b6e69' }: { size?: number; acc?: string }) {
  return (
    <Svg width={size} height={size} viewBox="0 0 48 48">
      <Rect x={1} y={1} width={46} height={46} rx={14} fill={acc} />
      <Circle cx={36} cy={13} r={4} fill="#ffd166" />
      <Path d="M8 38c5-3 11-3 16 0c5-3 11-3 16 0V20c-5-3-11-3-16 0c-5-3-11-3-16 0z" fill="#fff" />
      <Path d="M24 20v18" stroke={acc} strokeWidth={2} />
      <Path d="M15 31v-6h4v6M29 31v-6h4v6" fill="none" stroke={acc} strokeWidth={2} strokeLinejoin="round" />
      <Path d="M24 6l3 10h-6z" fill="#fff" />
    </Svg>
  );
}
