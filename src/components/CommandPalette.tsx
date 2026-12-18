import {templates} from '../lab';
import { AnimatePresence, motion } from 'motion/react';
import { ArrowRight, CornerDownLeft, Search } from 'lucide-react';
import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { nav } from '../data';
import { useAuth } from '../auth';
import { useMascot } from '../fizi/FiziMascot';

interface Command {
  id: string;
  label: string;
  group: string;
  hint?: string;
  run: () => void;
}

const Ctx = createContext<{ open: () => void } | null>(null);

export function useCommandPalette() {
  const v = useContext(Ctx);
  if (!v) throw new Error('useCommandPalette must be used inside CommandPaletteProvider');
  return v;
}

/** ⌘K / Ctrl+K launcher for pages and account actions. */
export function CommandPaletteProvider({ children }: { children: ReactNode }) {
  const [isOpen, setOpen] = useState(false);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setOpen((v) => !v);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const api = useMemo(() => ({ open: () => setOpen(true) }), []);
  return (
    <Ctx.Provider value={api}>
      {children}
      <AnimatePresence>{isOpen && <Palette onClose={() => setOpen(false)} />}</AnimatePresence>
    </Ctx.Provider>
  );
}

function Palette({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const { user, logout } = useAuth();
  const mascot = useMascot();
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  const commands = useMemo<Command[]>(() => {
    const go = (path: string) => () => navigate(path);
    const list: Command[] = nav.map(({ label, path }) => ({ id: path, label, group: 'Pages', hint: path, run: go(path) }));
    for (const [key,[name,model]] of Object.entries(templates)) list.push({id:key,label:name+' · '+model,group:'Device templates',run:go('/devices/'+key)});
    list.push({ id: 'play', label: 'Play Gate Keeper', group: 'Physics Lab', hint: '60 s round', run: go('/lab') });
    if (mascot.mode === 'shown') list.push({ id: 'fizi-hide', label: 'Hide Fizi mascot', group: 'Fizi', run: () => mascot.setMode('hidden') });
    else list.push({ id: 'fizi-show', label: 'Show Fizi mascot', group: 'Fizi', run: () => mascot.setMode('shown') });
    if (user) {
      list.push({ id: 'account', label: `Account · ${user.displayName}`, group: 'Account', run: go('/join') });
      list.push({ id: 'logout', label: 'Sign out', group: 'Account', run: logout });

    }
    return list;
  }, [navigate, user, logout, mascot]);

  const results = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return commands;
    return commands.filter((c) => (c.label + ' ' + c.group + ' ' + (c.hint ?? '')).toLowerCase().includes(q));
  }, [commands, query]);

  useEffect(() => setActive(0), [query]);
  useEffect(() => {
    inputRef.current?.focus();
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = prev;
    };
  }, []);

  const run = (c: Command | undefined) => {
    if (!c) return;
    onClose();
    c.run();
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') onClose();
    else if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActive((i) => Math.min(results.length - 1, i + 1));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActive((i) => Math.max(0, i - 1));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      run(results[active]);
    }
  };

  let lastGroup = '';
  return (
    <motion.div className="fixed inset-0 z-[80] flex items-start justify-center bg-ink/30 px-4 pt-[14vh] backdrop-blur-sm" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onMouseDown={onClose}>
      <motion.div
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        className="w-full max-w-xl overflow-hidden rounded-[24px] border border-line bg-white shadow-[0_30px_80px_-20px_rgba(0,0,0,0.35)]"
        initial={{ y: -16, scale: 0.97 }}
        animate={{ y: 0, scale: 1 }}
        exit={{ y: -8, scale: 0.98, opacity: 0 }}
        transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
        onMouseDown={(e) => e.stopPropagation()}
        onKeyDown={onKeyDown}
      >
        <div className="flex items-center gap-3 border-b border-line px-5">
          <Search size={18} className="text-mute" />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Jump to a page or action…"
            className="h-14 flex-1 bg-transparent text-base outline-none placeholder:text-mute/70"
            aria-label="Search commands"
          />
          <kbd className="rounded-md border border-line px-1.5 py-0.5 font-mono text-[11px] text-mute">esc</kbd>
        </div>
        <ul className="max-h-[50vh] overflow-y-auto p-2" role="listbox">
          {results.length === 0 && <li className="px-4 py-8 text-center text-sm text-mute">No matches for “{query}”.</li>}
          {results.map((c, i) => {
            const header = c.group !== lastGroup ? c.group : null;
            lastGroup = c.group;
            return (
              <li key={c.id}>
                {header && <p className="eyebrow px-3 pt-3 pb-1.5">{header}</p>}
                <button
                  role="option"
                  aria-selected={i === active}
                  onMouseMove={() => setActive(i)}
                  onClick={() => run(c)}
                  className={'flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-sm font-semibold transition-colors ' + (i === active ? 'bg-lime/50' : '')}
                >
                  <ArrowRight size={14} className={'transition-opacity ' + (i === active ? 'opacity-100' : 'opacity-25')} />
                  <span className="flex-1">{c.label}</span>
                  {c.hint && <span className="font-mono text-xs font-medium text-mute">{c.hint}</span>}
                  {i === active && <CornerDownLeft size={14} className="text-mute" />}
                </button>
              </li>
            );
          })}
        </ul>
      </motion.div>
    </motion.div>
  );
}
