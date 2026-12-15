export type Kind = 'lead' | 'agent' | 'gate' | 'human' | 'end'
export type LoopNode = { kind: Kind; label: string; do: string; signal: string }
export type Edge = { from: string; to: string; label: string }
export type Flow = { start: string; skip: string[]; nodes: string[]; edges: Edge[] }
export type HistoryEntry = { node: string; at: string; wt?: string[] }
/** `warn`: red, but the gate only reports (mode = "report" in the profile). */
export type GateStatus = 'pending' | 'running' | 'pass' | 'fail' | 'warn'
export type GateResult = { gate: string; status: GateStatus; seconds?: number; tail?: string; note?: string; when?: 'wp' | 'handoff' }
/** The last run of gates.py in one worktree; `stale`: new commits since. */
export type GateRun = {
  wt: string
  kind: 'gates' | 'handoff'
  head: string
  at: string
  state: 'running' | 'done' | 'aborted'
  stale: boolean
  results: GateResult[]
}
export type PullRequest = {
  number: number
  url: string
  title: string
  state: 'OPEN' | 'MERGED' | 'CLOSED'
  isDraft: boolean
  isConflicting: boolean
  review: string
  head: string
  checks: { pass: string[]; fail: string[]; pending: string[] }
  /** Comments and reviews of others. */
  comments: number
  at: string
}
/** The topic's pull requests as pr_watch.py last saw them. */
export type PrWatch = { isWatching: boolean; error: string; prs: PullRequest[] }
export type Topic = { topic: string; flow: string; node: string; history: HistoryEntry[]; sid?: string; gates?: GateRun[]; pr?: PrWatch | null }
export type LoopExport = { nodes: Record<string, LoopNode>; flows: Record<string, Flow>; topics: Topic[]; /** When this was read, local time. */ at?: string; stateDir?: string }

export type Tab = 'machines' | 'work' | 'types'
export type View = 'graph' | 'steps'

declare module 'claude-code' {
  interface PluginState {
    'loop-panel': {
      data: Shaped<LoopExport | null>
      error: string | null
      /** Survives a reload of the mod, unlike its timer: session.start polls again when true. */
      isOpen: boolean
      tab: Tab
      view: View
      flow: string
      topic: string | null
      /** True until the person picks a flow or topic: the panel shows this session's topic. */
      isFollowing: boolean
      node: string | null
    }
  }
}
