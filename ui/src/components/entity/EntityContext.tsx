// Global entity-drawer state. Any component can call `useOpenEntity()` to
// open the drawer with a (kind, id) pair, and the drawer at the app root
// reads from this context.

import { createContext, useCallback, useContext, useMemo, useState } from 'react';

export type EntityKind =
  | 'customer' | 'service' | 'pop' | 'device' | 'link'
  | 'incident' | 'change';

export interface OpenEntity {
  kind: EntityKind;
  id: string;
}

interface Ctx {
  active: OpenEntity | null;
  open: (kind: EntityKind, id: string) => void;
  close: () => void;
}

const EntityCtx = createContext<Ctx | null>(null);

export function EntityProvider({ children }: { children: React.ReactNode }) {
  const [active, setActive] = useState<OpenEntity | null>(null);
  const open = useCallback((kind: EntityKind, id: string) => {
    setActive({ kind, id });
  }, []);
  const close = useCallback(() => setActive(null), []);
  const value = useMemo(() => ({ active, open, close }), [active, open, close]);
  return <EntityCtx.Provider value={value}>{children}</EntityCtx.Provider>;
}

export function useOpenEntity(): Ctx {
  const c = useContext(EntityCtx);
  if (!c) throw new Error('useOpenEntity outside EntityProvider');
  return c;
}
