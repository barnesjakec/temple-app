import AsyncStorage from '@react-native-async-storage/async-storage';
import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from 'react';

type Saved = { fav: Record<string, true>; visited: Record<string, true>; best: number; bestNumbers: number };
type Store = Saved & {
  toggleFav: (id: string) => void;
  toggleVisited: (id: string) => void;
  recordScore: (score: number) => void;
  recordNumbersScore: (score: number) => void;
};

const KEY = 'templepedia:v1';
const empty: Saved = { fav: {}, visited: {}, best: 0, bestNumbers: 0 };
const Ctx = createContext<Store | null>(null);

export function StoreProvider({ children }: { children: ReactNode }) {
  const [saved, setSaved] = useState<Saved>(empty);

  useEffect(() => {
    AsyncStorage.getItem(KEY)
      .then((s) => s && setSaved({ ...empty, ...JSON.parse(s) }))
      .catch(() => {});
  }, []);

  const update = useCallback((fn: (s: Saved) => Saved) => {
    setSaved((prev) => {
      const next = fn(prev);
      AsyncStorage.setItem(KEY, JSON.stringify(next)).catch(() => {});
      return next;
    });
  }, []);

  const value = useMemo<Store>(() => {
    const flip = (m: Record<string, true>, id: string) => {
      const n = { ...m };
      if (n[id]) delete n[id];
      else n[id] = true;
      return n;
    };
    return {
      ...saved,
      toggleFav: (id) => update((s) => ({ ...s, fav: flip(s.fav, id) })),
      toggleVisited: (id) => update((s) => ({ ...s, visited: flip(s.visited, id) })),
      recordScore: (score) => update((s) => ({ ...s, best: Math.max(s.best, score) })),
      recordNumbersScore: (score) => update((s) => ({ ...s, bestNumbers: Math.max(s.bestNumbers, score) })),
    };
  }, [saved, update]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useStore() {
  const s = useContext(Ctx);
  if (!s) throw new Error('useStore outside StoreProvider');
  return s;
}
