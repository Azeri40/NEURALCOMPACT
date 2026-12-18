import { motion } from 'motion/react';
import { RefreshCw, Trophy, WifiOff } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { ApiError } from '../api/client';
import { scoresApi, type LeaderboardEntry } from '../api/endpoints';
import { useAuth } from '../auth';

type State = { kind: 'loading' } | { kind: 'ready'; rows: LeaderboardEntry[] } | { kind: 'error'; message: string; offline: boolean };

/** Top players for a game. Pass a changing `refreshKey` to reload after a submission. */
export function Leaderboard({ game, refreshKey = 0 }: { game: string; refreshKey?: number }) {
  const { user } = useAuth();
  const [state, setState] = useState<State>({ kind: 'loading' });

  const load = useCallback(() => {
    setState({ kind: 'loading' });
    scoresApi
      .leaderboard(game, 10)
      .then((rows) => setState({ kind: 'ready', rows }))
      .catch((e: unknown) =>
        setState({
          kind: 'error',
          message: e instanceof Error ? e.message : 'Could not load the leaderboard',
          offline: e instanceof ApiError && e.offline,
        }),
      );
  }, [game]);

  useEffect(load, [load, refreshKey]);

  return (
    <div className="flex h-full flex-col rounded-[28px] border border-line bg-white p-6 sm:p-7">
      <div className="flex items-center justify-between">
        <p className="eyebrow flex items-center gap-2">
          <Trophy size={13} /> Leaderboard
        </p>
        <button onClick={load} className="grid h-8 w-8 place-items-center rounded-full text-mute transition-colors hover:bg-canvas hover:text-ink" aria-label="Refresh leaderboard">
          <RefreshCw size={14} className={state.kind === 'loading' ? 'animate-spin' : ''} />
        </button>
      </div>

      {state.kind === 'loading' && (
        <ul className="mt-6 space-y-3" aria-hidden="true">
          {Array.from({ length: 5 }, (_, i) => (
            <li key={i} className="h-10 animate-pulse rounded-xl bg-canvas" />
          ))}
        </ul>
      )}

      {state.kind === 'error' && (
        <div className="mt-6 flex flex-1 flex-col items-start justify-center gap-3 rounded-2xl bg-canvas p-5">
          <WifiOff size={18} className="text-mute" />
          <p className="text-sm font-semibold">{state.offline ? 'Backend offline' : 'Could not load scores'}</p>
          <p className="text-sm text-mute">{state.message}</p>
        </div>
      )}

      {state.kind === 'ready' && state.rows.length === 0 && (
        <div className="mt-6 flex flex-1 flex-col justify-center rounded-2xl bg-canvas p-5">
          <p className="text-lg font-semibold tracking-tight">No scores yet.</p>
          <p className="mt-1 text-sm text-mute">Finish a round while signed in to take the top spot.</p>
        </div>
      )}

      {state.kind === 'ready' && state.rows.length > 0 && (
        <ol className="mt-5 divide-y divide-line">
          {state.rows.map((row, i) => {
            const me = user?.id === row.userId;
            return (
              <motion.li
                key={row.userId}
                className={'flex items-center gap-4 py-3 ' + (me ? '-mx-3 rounded-xl bg-lime/40 px-3' : '')}
                initial={{ opacity: 0, x: -10 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ delay: i * 0.04 }}
              >
                <span
                  className={
                    'grid h-7 w-7 shrink-0 place-items-center rounded-full font-mono text-xs font-bold ' +
                    (row.rank === 1 ? 'bg-sun' : row.rank <= 3 ? 'bg-lime-soft' : 'bg-canvas text-mute')
                  }
                >
                  {row.rank}
                </span>
                <span className="min-w-0 flex-1 truncate font-semibold">
                  {row.displayName}
                  {me && <span className="ml-2 text-xs font-semibold text-ink/60">you</span>}
                </span>
                <span className="hidden font-mono text-xs text-mute sm:block">{Math.round(row.efficiency * 100)}%</span>
                <span className="font-mono font-semibold tabular-nums">{row.points.toLocaleString()}</span>
              </motion.li>
            );
          })}
        </ol>
      )}
    </div>
  );
}
