import type { LoopExport } from '../types'

const n = (kind: 'lead' | 'agent' | 'gate' | 'human' | 'end', label: string, signal = '') => ({ kind, label, do: `${label} does its job.`, signal })

/** A trimmed loop.py export: one loop with a fail back-edge, a skip edge and a PR cycle. */
export const DATA: LoopExport = {
  nodes: {
    intake: n('lead', 'Intake'),
    research: n('agent', 'Research'),
    design: n('lead', 'Design'),
    implement: n('agent', 'Implement'),
    gates: n('gate', 'Gates'),
    pr: n('human', 'Draft PR', 'REVIEW READY'),
    ci: n('agent', 'CI round'),
    done: n('end', 'Merged'),
  },
  flows: {
    feature: {
      start: 'intake',
      skip: [],
      nodes: ['intake', 'research', 'design', 'implement', 'gates', 'pr', 'ci', 'done'],
      edges: [
        { from: 'intake', to: 'research', label: '' },
        { from: 'intake', to: 'design', label: 'small' },
        { from: 'research', to: 'design', label: 'clear' },
        { from: 'design', to: 'implement', label: '' },
        { from: 'implement', to: 'gates', label: '' },
        { from: 'gates', to: 'pr', label: 'pass' },
        { from: 'gates', to: 'implement', label: 'fail' },
        { from: 'pr', to: 'ci', label: 'event' },
        { from: 'pr', to: 'done', label: 'merged' },
        { from: 'ci', to: 'gates', label: 'code changed' },
      ],
    },
    fast: {
      start: 'intake',
      skip: ['research'],
      nodes: ['intake', 'design', 'implement', 'gates', 'pr', 'done'],
      edges: [
        { from: 'intake', to: 'design', label: '' },
        { from: 'intake', to: 'research', label: '' },
        { from: 'design', to: 'implement', label: '' },
        { from: 'implement', to: 'gates', label: '' },
        { from: 'gates', to: 'pr', label: 'pass' },
        { from: 'gates', to: 'implement', label: 'fail' },
        { from: 'pr', to: 'done', label: 'merged' },
      ],
    },
  },
  topics: [
    {
      topic: 'B-014',
      flow: 'feature',
      node: 'gates',
      history: [
        { node: 'intake', at: '2026-12-14T09:00' },
        { node: 'research', at: '2026-12-14T09:10' },
        { node: 'design', at: '2026-12-14T09:30' },
        { node: 'implement', at: '2026-12-14T10:00', wt: ['/shop/.worktrees/wt-b014'] },
        { node: 'gates', at: '2026-12-14T11:00', wt: ['/shop/.worktrees/wt-b014'] },
        { node: 'implement', at: '2026-12-14T11:05', wt: ['/shop/.worktrees/wt-b014'] },
        { node: 'gates', at: '2026-12-14T11:40', wt: ['/shop/.worktrees/wt-b014'] },
      ],
    },
  ],
}
