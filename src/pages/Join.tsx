import { AnimatePresence, motion } from 'motion/react';
import { ArrowRight, Eye, EyeOff, Loader2, LogOut, WifiOff } from 'lucide-react';
import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { ApiError } from '../api/client';
import { authApi } from '../api/endpoints';
import { useAuth } from '../auth';
import { GateKeeperAmbient } from '../game/GateKeeper';

type Mode = 'register' | 'login';
const ease = [0.22, 1, 0.36, 1] as const;

function initials(name: string) {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]!.toUpperCase())
    .join('');
}

export default function Join() {
  const { user } = useAuth();
  const [members, setMembers] = useState<number | null>(null);

  useEffect(() => {
    authApi
      .stats()
      .then((s) => setMembers(s.total))
      .catch(() => setMembers(null));
  }, [user]);

  return (
    <section className="wrap grid gap-6 pt-10 pb-6 md:pt-14 lg:grid-cols-12 lg:gap-10">
      <div className="relative flex min-h-[340px] flex-col justify-between overflow-hidden rounded-[36px] bg-ink p-7 text-white sm:p-10 lg:col-span-6 lg:min-h-[640px]">
        <GateKeeperAmbient className="absolute inset-0 opacity-90" />
        <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-[#141414] via-[#141414]/40 to-transparent" />
        <p className="eyebrow relative text-white/50">CompactAI account</p>
        <div className="relative">
          <motion.h1
            className="display text-[clamp(44px,5.6vw,84px)]"
            initial={{ opacity: 0, y: 30 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.9, ease }}
          >
            Join the <span className="text-lime">lab.</span>
          </motion.h1>
          <p className="mt-4 max-w-sm text-white/65">Save experiments, keep your Physics Lab high scores and climb the leaderboard.</p>
          {members !== null && members > 0 && (
            <p className="mt-6 inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/5 px-3 py-1.5 text-xs font-semibold backdrop-blur">
              <span className="h-2 w-2 animate-pulse rounded-full bg-lime" />
              {members.toLocaleString()} {members === 1 ? 'researcher has' : 'researchers have'} joined
            </p>
          )}
        </div>
      </div>

      <div className="flex items-center lg:col-span-6">
        <div className="w-full">{user ? <Account /> : <AuthForm />}</div>
      </div>
    </section>
  );
}

function Account() {
  const { user, logout } = useAuth();
  if (!user) return null;
  return (
    <motion.div className="rounded-[32px] border border-line bg-white p-7 sm:p-10" initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, ease }}>
      <div className="flex items-center gap-4">
        <span className="grid h-16 w-16 place-items-center rounded-2xl bg-lime text-xl font-bold tracking-tight">{initials(user.displayName)}</span>
        <div>
          <p className="text-2xl font-semibold tracking-tight">{user.displayName}</p>
          <p className="text-sm text-mute">{user.email}</p>
        </div>
      </div>
      <dl className="mt-8 grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-line bg-line text-sm">
        <div className="bg-white p-4">
          <dt className="eyebrow">Affiliation</dt>
          <dd className="mt-1 font-semibold">{user.affiliation ?? '—'}</dd>
        </div>
        <div className="bg-white p-4">
          <dt className="eyebrow">Member since</dt>
          <dd className="mt-1 font-semibold">{new Date(user.createdAt).toLocaleDateString(undefined, { dateStyle: 'medium' })}</dd>
        </div>
      </dl>
      <div className="mt-8 flex flex-wrap gap-3">
        <Link to="/lab" className="btn-ink">
          Play Gate Keeper <ArrowRight size={16} />
        </Link>
        <button onClick={logout} className="btn-ghost">
          <LogOut size={15} /> Sign out
        </button>
      </div>
    </motion.div>
  );
}

function AuthForm() {
  const { register, login } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = params.get('next')?.startsWith('/') ? params.get('next')! : '/';

  const [mode, setMode] = useState<Mode>('register');
  const [form, setForm] = useState({ displayName: '', email: '', password: '', affiliation: '' });
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<{ message: string; offline: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [showPassword, setShowPassword] = useState(false);

  const set = (key: keyof typeof form) => (value: string) => {
    setForm((f) => ({ ...f, [key]: value }));
    setFieldErrors(({ [key]: _, ...rest }) => rest);
  };

  const switchMode = (m: Mode) => {
    setMode(m);
    setError(null);
    setFieldErrors({});
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === 'register') await register(form);
      else await login(form.email, form.password);
      navigate(next, { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        setFieldErrors(err.fields);
        setError({ message: err.message, offline: err.offline });
      } else {
        setError({ message: 'Something went wrong. Please try again.', offline: false });
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-lg">
      <div className="inline-flex rounded-full border border-line bg-white p-1" role="tablist" aria-label="Account">
        {(['register', 'login'] as const).map((m) => (
          <button key={m} role="tab" aria-selected={mode === m} onClick={() => switchMode(m)} className="relative rounded-full px-5 py-2 text-sm font-semibold">
            {mode === m && <motion.span layoutId="auth-pill" className="absolute inset-0 rounded-full bg-ink" transition={{ type: 'spring', stiffness: 420, damping: 36 }} />}
            <span className={'relative transition-colors ' + (mode === m ? 'text-white' : 'text-mute hover:text-ink')}>{m === 'register' ? 'Create account' : 'Sign in'}</span>
          </button>
        ))}
      </div>

      <AnimatePresence mode="wait">
        <motion.h2
          key={mode}
          className="display mt-8 text-[clamp(34px,3.6vw,52px)]"
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -8 }}
          transition={{ duration: 0.35, ease }}
        >
          {mode === 'register' ? 'Create your account.' : 'Welcome back.'}
        </motion.h2>
      </AnimatePresence>

      <form onSubmit={submit} className="mt-8 space-y-4" noValidate>
        <AnimatePresence initial={false}>
          {mode === 'register' && (
            <motion.div key="name" initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.35, ease }} className="overflow-hidden">
              <Field label="Full name" error={fieldErrors.displayName}>
                <input className="field" autoComplete="name" value={form.displayName} onChange={(e) => set('displayName')(e.target.value)} placeholder="Ada Lovelace" required />
              </Field>
            </motion.div>
          )}
        </AnimatePresence>

        <Field label="Email" error={fieldErrors.email}>
          <input className="field" type="email" autoComplete="email" value={form.email} onChange={(e) => set('email')(e.target.value)} placeholder="you@lab.org" required />
        </Field>

        <Field label="Password" hint={mode === 'register' ? 'At least 8 characters' : undefined} error={fieldErrors.password}>
          <div className="relative">
            <input
              className="field pr-12"
              type={showPassword ? 'text' : 'password'}
              autoComplete={mode === 'register' ? 'new-password' : 'current-password'}
              value={form.password}
              onChange={(e) => set('password')(e.target.value)}
              required
            />
            <button
              type="button"
              onClick={() => setShowPassword((v) => !v)}
              className="absolute top-1/2 right-3 grid h-8 w-8 -translate-y-1/2 place-items-center rounded-lg text-mute hover:text-ink"
              aria-label={showPassword ? 'Hide password' : 'Show password'}
            >
              {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
            </button>
          </div>
        </Field>

        <AnimatePresence initial={false}>
          {mode === 'register' && (
            <motion.div key="aff" initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.35, ease }} className="overflow-hidden">
              <Field label="Affiliation" hint="Optional" error={fieldErrors.affiliation}>
                <input className="field" autoComplete="organization" value={form.affiliation} onChange={(e) => set('affiliation')(e.target.value)} placeholder="University, lab or company" />
              </Field>
            </motion.div>
          )}
        </AnimatePresence>

        <AnimatePresence>
          {error && (
            <motion.div
              initial={{ opacity: 0, y: -6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              className={'flex items-start gap-3 rounded-2xl px-4 py-3 text-sm ' + (error.offline ? 'bg-sun-pale' : 'bg-[#fdecea] text-[#8a2a1c]')}
              role="alert"
            >
              {error.offline && <WifiOff size={16} className="mt-0.5 shrink-0" />}
              {error.message}
            </motion.div>
          )}
        </AnimatePresence>

        <button type="submit" className="btn-ink w-full py-3.5" disabled={busy}>
          {busy ? <Loader2 size={16} className="animate-spin" /> : null}
          {mode === 'register' ? 'Create account' : 'Sign in'}
          {!busy && <ArrowRight size={16} />}
        </button>
        <p className="text-center text-xs text-mute">Passwords are hashed with BCrypt and never stored in plain text.</p>
      </form>
    </div>
  );
}

function Field({ label, hint, error, children }: { label: string; hint?: string; error?: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1.5 flex items-baseline justify-between text-sm font-semibold">
        {label}
        {hint && !error && <span className="text-xs font-medium text-mute">{hint}</span>}
        {error && <span className="text-xs font-semibold text-[#b3402c]">{error}</span>}
      </span>
      {children}
    </label>
  );
}
