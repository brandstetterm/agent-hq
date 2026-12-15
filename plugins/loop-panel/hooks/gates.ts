// Pure: gate runs of a topic → what the gate steps of the graph show.

import type { GateRun, GateStatus, PullRequest, Topic } from '../types'

export type ChipStatus = GateStatus | 'stale' | 'note' | 'off'
export type Chip = { gate: string; status: ChipStatus }

/** A gate's short result on its chip: only a percentage fits, the rest is in the details. */
const short = (note: string | undefined) => note?.match(/^\d+ ?%/)?.[0] ?? ''

export const CHIP_STYLE: Record<ChipStatus, { glyph: string; color: string; meaning: string }> = {
  pass: { glyph: '✓', color: '#4ade80', meaning: 'green for the current commit' },
  fail: { glyph: '✗', color: '#f87171', meaning: 'red' },
  warn: { glyph: '!', color: '#fb923c', meaning: 'red, but this gate only reports' },
  running: { glyph: '◌', color: '#facc15', meaning: 'running now' },
  pending: { glyph: '·', color: '#9ca3af', meaning: 'has not run yet' },
  stale: { glyph: '↻', color: '#9ca3af', meaning: 'outdated: new commits since the run' },
  note: { glyph: '•', color: '#fbbf24', meaning: 'comments or reviews of others on the PR' },
  off: { glyph: '○', color: '#fb923c', meaning: 'nobody watches the PR: pr_watch.py is not running' },
}
const WORST_FIRST: ChipStatus[] = ['fail', 'warn', 'running', 'pending', 'stale', 'off', 'note', 'pass']

/** The runs a gate step shows, one per worktree: Handoff its own runs, Gates its own run for
 *  this commit, else the newest of either kind (a handoff run holds the same gates). */
export function runsFor(nodeId: string, topic: Topic | undefined): GateRun[] {
  const byWt = new Map<string, GateRun>()
  for (const run of topic?.gates ?? []) {
    if (nodeId === 'handoff' && run.kind !== 'handoff') continue
    const seen = byWt.get(run.wt)
    const isOwn = (r: GateRun) => nodeId !== 'handoff' && r.kind === 'gates' && !r.stale
    if (!seen || (isOwn(run) === isOwn(seen) ? run.at > seen.at : isOwn(run))) byWt.set(run.wt, run)
  }
  const drop = (r: GateRun) => ({ ...r, results: r.results.filter(x => x.when !== 'handoff') })
  return [...byWt.values()].map(r => (nodeId === 'handoff' ? r : drop(r)))
}

/** One chip per gate, the worst status over all worktrees. */
export function chipsFor(nodeId: string, topic: Topic | undefined): Chip[] {
  const worst = new Map<string, { status: ChipStatus; note: string }>()
  for (const run of runsFor(nodeId, topic))
    for (const r of run.results) {
      const status: ChipStatus = run.stale ? 'stale' : r.status
      const prev = worst.get(r.gate)
      if (!prev || WORST_FIRST.indexOf(status) < WORST_FIRST.indexOf(prev.status)) worst.set(r.gate, { status, note: short(r.note) })
    }
  return [...worst].map(([gate, { status, note }]) => ({ gate: note ? `${gate} ${note}` : gate, status }))
}

const sum = (prs: PullRequest[], count: (p: PullRequest) => number) => prs.reduce((n, p) => n + count(p), 0)

/** What the PR step shows: CI, conflict, comments and whether the PR is watched, over all open PRs. */
export function prChips(topic: Topic | undefined): Chip[] {
  const open = (topic?.pr?.prs ?? []).filter(p => p.state === 'OPEN')
  if (!open.length) return []
  const pass = sum(open, p => p.checks.pass.length)
  const fail = sum(open, p => p.checks.fail.length)
  const pending = sum(open, p => p.checks.pending.length)
  const comments = sum(open, p => p.comments)
  return [
    fail
      ? { gate: `CI ${fail} red`, status: 'fail' }
      : { gate: `CI ${pass}/${pass + pending}`, status: pending || !pass ? 'running' : 'pass' },
    open.some(p => p.isConflicting) ? { gate: 'conflict', status: 'fail' } : { gate: 'no conflict', status: 'pass' },
    comments ? { gate: `${comments} comment${comments > 1 ? 's' : ''}`, status: 'note' } : { gate: 'no comments', status: 'pass' },
    // While a round runs the watcher is off on purpose: it ended to wake the lead.
    ...(topic!.pr!.isWatching ? [{ gate: 'watched', status: 'pass' } as const]
      : topic!.node === 'pr' ? [{ gate: 'not watched', status: 'off' } as const] : []),
  ]
}

export const duration = (s: number | undefined) =>
  s === undefined ? '' : s < 60 ? `${Math.round(s)} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`
