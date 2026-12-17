import { AnimatePresence, motion, useMotionValueEvent, useScroll } from 'motion/react';
import { ArrowUpRight, Menu, Search, UserRound, X } from 'lucide-react';
import { useEffect, useState, type ReactNode } from 'react';
import { Link, NavLink, useLocation } from 'react-router-dom';
import { useAuth } from '../auth';
import { nav, project } from '../data';
import { useCommandPalette } from './CommandPalette';
import { AIAcademyBadge, Logo } from './Logo';

function initials(name: string) {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]!.toUpperCase())
    .join('');
}

/** Sign-in button, or the signed-in user's avatar linking to their account. */
function AccountButton() {
  const { user } = useAuth();
  if (!user)
    return (
      <Link to="/join" className="btn-ink px-4 py-2.5 text-[13px]">
        <UserRound size={15} /> Sign in
      </Link>
    );
  return (
    <Link
      to="/join"
      className="flex items-center gap-2 rounded-full border border-line bg-white py-1 pr-3.5 pl-1 text-[13px] font-semibold transition-colors hover:border-ink/30"
      title="Your account"
    >
      <span className="grid h-8 w-8 place-items-center rounded-full bg-lime text-xs font-bold">{initials(user.displayName)}</span>
      <span className="max-w-[110px] truncate">{user.displayName.split(' ')[0]}</span>
    </Link>
  );
}

function SearchButton() {
  const { open } = useCommandPalette();
  const mac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform);
  return (
    <button
      onClick={open}
      className="flex h-10 items-center gap-2 rounded-full border border-line bg-white px-3 text-mute transition-colors hover:border-ink/30 hover:text-ink"
      aria-label="Open command palette"
    >
      <Search size={15} />
      <kbd className="font-mono text-[11px] font-semibold">{mac ? '⌘K' : 'Ctrl K'}</kbd>
    </button>
  );
}

export function Header() {
  const [open, setOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const { scrollY } = useScroll();
  useMotionValueEvent(scrollY, 'change', (v) => setScrolled(v > 12));
  const { pathname } = useLocation();
  useEffect(() => setOpen(false), [pathname]);
  useEffect(() => {
    document.body.style.overflow = open ? 'hidden' : '';
  }, [open]);

  return (
    <header
      className={
        'sticky top-0 z-50 transition-[background-color,border-color] duration-500 ' +
        (scrolled || open ? 'border-b border-line bg-white/85 backdrop-blur-xl' : 'border-b border-transparent bg-canvas/0')
      }
    >
      <div className="wrap flex h-[72px] items-center justify-between gap-6">
        <NavLink to="/" aria-label="CompactAI home" className="shrink-0">
          <Logo />
        </NavLink>

        <nav className="hidden items-center gap-1 rounded-full border border-line bg-white/70 p-1 xl:flex" aria-label="Primary">
          {nav.map(({ label, path }) => (
            <NavLink key={path} to={path} end={path === '/'} className="relative rounded-full px-3.5 py-2 text-[13px] font-semibold">
              {({ isActive }) => (
                <>
                  {isActive && (
                    <motion.span layoutId="nav-pill" className="absolute inset-0 rounded-full bg-ink" transition={{ type: 'spring', stiffness: 420, damping: 36 }} />
                  )}
                  <span className={'relative transition-colors ' + (isActive ? 'text-white' : 'text-mute hover:text-ink')}>{label}</span>
                </>
              )}
            </NavLink>
          ))}
        </nav>

        <div className="hidden items-center gap-2 xl:flex">
          <SearchButton />
          <AccountButton />
        </div>

        <div className="flex items-center gap-2 xl:hidden">
          <AccountButton />
          <button
            className="grid h-11 w-11 place-items-center rounded-full border border-line bg-white"
            onClick={() => setOpen(!open)}
            aria-label={open ? 'Close menu' : 'Open menu'}
            aria-expanded={open}
          >
            {open ? <X size={18} /> : <Menu size={18} />}
          </button>
        </div>
      </div>

      <AnimatePresence>
        {open && (
          <motion.nav
            className="fixed inset-x-0 top-[73px] bottom-0 overflow-y-auto bg-white xl:hidden"
            initial={{ opacity: 0, y: -12 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -12 }}
            transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}
            aria-label="Mobile"
          >
            <div className="wrap flex min-h-full flex-col py-6">
              {nav.map(({ label, path }, i) => (
                <motion.div key={path} initial={{ opacity: 0, x: -16 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.04 * i }}>
                  <NavLink
                    to={path}
                    end={path === '/'}
                    className={({ isActive }) =>
                      'flex items-center justify-between border-b border-line py-4 text-3xl font-semibold tracking-tight ' + (isActive ? 'text-ink' : 'text-mute')
                    }
                  >
                    {({ isActive }) => (
                      <>
                        {label}
                        {isActive ? <span className="h-3 w-3 rounded-full bg-lime" /> : <ArrowUpRight size={20} />}
                      </>
                    )}
                  </NavLink>
                </motion.div>
              ))}
              <div className="mt-auto pt-10">
                <AIAcademyBadge />
              </div>
            </div>
          </motion.nav>
        )}
      </AnimatePresence>
    </header>
  );
}

export function Footer() {
  return (
    <footer className="mt-28 border-t border-line bg-white">
      <div className="wrap grid gap-12 py-14 md:grid-cols-12">
        <div className="md:col-span-5">
          <Logo />
          <p className="mt-5 max-w-sm text-sm leading-relaxed text-mute">{project.title}</p>
        </div>
        <nav className="grid grid-cols-2 gap-x-8 gap-y-3 text-sm font-semibold md:col-span-4" aria-label="Footer">
          {nav.map(({ label, path }) => (
            <NavLink key={path} to={path} className="text-mute transition-colors hover:text-ink">
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="md:col-span-3 md:justify-self-end">
          <AIAcademyBadge />
        </div>
      </div>
      <div className="wrap flex flex-wrap justify-between gap-4 border-t border-line py-6 text-xs text-mute">
        <span>© 2026 CompactAI · {project.team}</span>
        <span>Research prototype · Java microservices backend</span>
      </div>
    </footer>
  );
}

/** Route-level transition: content lifts in, a thin lime bar sweeps across the top. */
export function PageTransition({ children }: { children: ReactNode }) {
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'instant' as ScrollBehavior });
  }, [pathname]);
  return (
    <AnimatePresence mode="wait">
      <motion.main
        key={pathname}
        initial={{ opacity: 0, y: 16, filter: 'blur(4px)' }}
        animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
        exit={{ opacity: 0, y: -10, filter: 'blur(4px)' }}
        transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
      >
        <motion.div
          className="fixed top-0 left-0 z-[60] h-[3px] w-full origin-left bg-lime"
          initial={{ scaleX: 0, opacity: 1 }}
          animate={{ scaleX: 1, opacity: 0 }}
          transition={{ scaleX: { duration: 0.6, ease: [0.22, 1, 0.36, 1] }, opacity: { delay: 0.5, duration: 0.3 } }}
        />
        {children}
      </motion.main>
    </AnimatePresence>
  );
}
