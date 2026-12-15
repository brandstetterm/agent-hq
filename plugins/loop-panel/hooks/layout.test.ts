import { describe, expect, test } from 'claude-code/testing'

import { DATA } from './fixture'
import { AHEAD_STYLE, CURRENT_STYLE, KIND_STYLE, START, VISITED_STYLE, cellRuns, layoutFlow, levelsOf, loopText, rowsToText, steps, toMermaid, topicOfSession } from './layout'
import { CHIP_STYLE, chipsFor, prChips, runsFor } from './gates'
import type { Chip } from './gates'
import type { GateRun, PullRequest, Topic } from '../types'

const textRows = (rows: ReturnType<typeof layoutFlow>['rows']) => rowsToText(rows).split('\n')
const rowOf = (lines: string[], word: string) => lines.findIndex(l => l.includes(word))

describe('levels', () => {
  test('level = longest forward path from Start; the skip edge does not shorten it', async () => {
    const { levels } = levelsOf(DATA.flows.feature!)
    expect(levels[START]).toBe(0)
    expect(levels.intake).toBe(1)
    expect(levels.research).toBe(2)
    expect(levels.design).toBe(3) // intake→design would say 2, research→design wins
    expect(levels.implement).toBe(4)
    expect(levels.gates).toBe(5)
    expect(levels.pr).toBe(6)
    expect(levels.ci).toBe(7)
    expect(levels.done).toBe(7)
  })

  test('back-edges are the edges to an earlier-or-equal level', async () => {
    const { levels, backEdges } = levelsOf(DATA.flows.feature!)
    expect(backEdges.map(e => `${e.from}>${e.to}`).sort()).toEqual(['ci>gates', 'gates>implement'])
    for (const e of DATA.flows.feature!.edges)
      expect(backEdges.includes(e)).toBe(levels[e.to]! <= levels[e.from]!)
  })

  test('edges to nodes outside the flow (skipped) are ignored', async () => {
    const { levels } = levelsOf(DATA.flows.fast!)
    expect(levels.research).toBeUndefined()
    expect(levels.design).toBe(2)
  })
})

describe('graph rows', () => {
  test('one pill row per level, top-down, Start first and the end last', async () => {
    const lines = textRows(layoutFlow(DATA, 'feature').rows)
    const order = ['▶ Start', 'Intake', 'Research', 'Design', 'Implement', 'Gates', 'Draft PR', 'Merged'].map(w => rowOf(lines, w))
    expect(order.every(i => i >= 0)).toBe(true)
    expect([...order].sort((a, b) => a - b)).toEqual(order)
    expect(rowOf(lines, 'CI round')).toBe(rowOf(lines, 'Merged')) // same level, side by side
    expect(lines.some(l => l.includes('▼'))).toBe(true)
  })

  test('lanes enter above their target; a line beside a pill is outgoing', async () => {
    const lines = textRows(layoutFlow(DATA, 'feature').rows)
    for (const word of ['Design', 'Implement', 'Gates']) expect(lines[rowOf(lines, word) - 1]).toMatch(/▼◀─|─▶▼/)
    expect(lines[rowOf(lines, 'Gates')]).toMatch(/Gates ──fail─|─fail── . Gates/)
    expect(lines[rowOf(lines, 'Gates')]).not.toMatch(/[◀]|▶/)
  })

  test('lanes use both sides and do not cross', async () => {
    const { rows } = layoutFlow(DATA, 'feature')
    const text = rowsToText(rows)
    expect(text).not.toContain('┼')
    expect(text).toContain('▼◀')
    expect(text).toContain('▶▼')
  })

  test('a flow that starts late shows only what its start reaches', async () => {
    const late = { ...DATA, flows: { late: { ...DATA.flows.feature!, start: 'ci' } } }
    const { rows, levels } = layoutFlow(late, 'late')
    expect(levels.ci).toBe(1)
    expect(levels.intake).toBeUndefined()
    expect(rowsToText(rows)).not.toContain('Intake')
  })

  test('gate chips sit under their step, the line goes on below them', async () => {
    const chips = { gates: [{ gate: 'tsc', status: 'pass' }, { gate: 'eslint', status: 'fail' }, { gate: 'vitest', status: 'running' }] as Chip[] }
    const { rows } = layoutFlow(DATA, 'feature', { highlight: 'gates', chips })
    const lines = textRows(rows)
    const at = rowOf(lines, 'Gates«')
    expect(lines[at + 1]).toMatch(/✓ tsc +✗ eslint/)
    expect(lines[at + 2]).toContain('◌ vitest')
    expect(lines[at + 3]).toContain('│ pass')
    expect(rows[at + 1]!.find(s => s.text.includes('✗'))!.color).toBe(CHIP_STYLE.fail.color)
  })

  test('edge labels sit next to their lines', async () => {
    const text = rowsToText(layoutFlow(DATA, 'feature').rows)
    for (const word of ['pass', 'fail', 'merged', 'clear', 'code changed']) expect(text).toContain(word)
  })

  test('the current node is highlighted, its width unchanged', async () => {
    const plain = layoutFlow(DATA, 'feature')
    const lit = layoutFlow(DATA, 'feature', { highlight: 'gates' })
    const seg = lit.rows.flat().filter(s => s.isCurrent)
    expect(seg).toHaveLength(1)
    expect(seg[0]!.nodeId).toBe('gates')
    expect(seg[0]!.text).toBe('»◆ Gates«')
    expect(lit.width).toBe(plain.width)
    expect(plain.rows.flat().some(s => s.isCurrent)).toBe(false)
  })

  test('around the current node, done steps are ticked and the rest are grey', async () => {
    const pill = (rows: ReturnType<typeof layoutFlow>['rows'], id: string) => rows.flat().find(s => s.nodeId === id)!
    const { rows } = layoutFlow(DATA, 'feature', { highlight: 'implement', path: ['intake', 'gates', 'implement'] })
    expect(pill(rows, 'implement').bg).toBe(CURRENT_STYLE.bg)
    expect([pill(rows, 'gates').text, pill(rows, 'gates').bg]).toEqual(['✓◆ Gates ', VISITED_STYLE.bg])
    expect(pill(rows, 'pr').bg).toBe(AHEAD_STYLE.bg)
    expect(pill(layoutFlow(DATA, 'feature').rows, 'pr').bg).toBe(KIND_STYLE.human.bg)
  })

  test('repeated steps and the ways back show how often', async () => {
    const path = ['intake', 'design', 'implement', 'gates', 'implement', 'gates', 'implement', 'gates', 'pr', 'ci', 'gates']
    const text = rowsToText(layoutFlow(DATA, 'feature', { highlight: 'gates', path }).rows)
    for (const word of ['»◆ Gates ×4«', '✓● Implement ×3', 'fail ×2', 'code changed ×1', '✓★ Design ']) expect(text).toContain(word)
    expect(text).not.toContain('┼')
    expect(loopText(DATA.flows.feature, path)).toBe('3 loops: fail ×2, code changed ×1')
    expect(loopText(DATA.flows.feature, ['intake', 'design'])).toBe('')
    expect(rowsToText(layoutFlow(DATA, 'feature', { path }).rows)).not.toContain('×')
  })

  test('a session follows the topic it moved last', async () => {
    const t = (topic: string, at: string, sid?: string) => ({ topic, flow: 'fast', node: 'gates', history: [{ node: 'gates', at }], sid })
    const topics = [t('B-1', '2026-12-15T08:00:00', 'me'), t('B-2', '2026-12-15T09:00:00', 'me'), t('B-3', '2026-12-15T10:00:00', 'other')]
    expect(topicOfSession(topics, 'me')?.topic).toBe('B-2')
    expect(topicOfSession(topics, 'nobody')).toBeUndefined()
    expect(topicOfSession([t('B-4', '2026-12-15T10:00:00')], null)).toBeUndefined()
  })

  test('pills carry their node id; lane labels shrink to fit a narrow pane', async () => {
    const wide = layoutFlow(DATA, 'feature')
    expect(wide.rows.flat().filter(s => s.nodeId).map(s => s.nodeId).sort()).toEqual(
      [START, ...DATA.flows.feature!.nodes].sort(),
    )
    const narrow = layoutFlow(DATA, 'feature', { maxWidth: wide.width - 4 })
    expect(narrow.width).toBeLessThan(wide.width)
  })

  test('an unknown flow lays out nothing', async () => {
    expect(layoutFlow(DATA, 'nope').rows).toEqual([])
  })
})

describe('text views', () => {
  test('steps are in level order with their next nodes', async () => {
    const s = steps(DATA, 'feature')
    expect(s.map(x => x.id)).toEqual(['intake', 'research', 'design', 'implement', 'gates', 'pr', 'ci', 'done'])
    expect(s.find(x => x.id === 'gates')!.next.map(e => e.label)).toEqual(['pass', 'fail'])
  })

  test('the Mermaid export holds every node, labelled edge and kind class', async () => {
    const m = toMermaid(DATA, 'feature')
    expect(m.startsWith('flowchart TD\n')).toBe(true)
    expect(m).toContain('start --> intake')
    expect(m).toContain('gates -->|"fail"| implement')
    expect(m).toContain('pr["Draft PR"]:::human')
    expect(m).toContain('classDef gate fill:#d1d5db')
    expect(m.match(/-->/g)).toHaveLength(DATA.flows.feature!.edges.length + 1)
    expect(toMermaid(DATA, 'fast')).not.toContain('research')
  })
})

describe('pull requests', () => {
  const pr = (over: Partial<PullRequest> = {}): PullRequest => ({
    number: 7, url: 'https://x.y/7', title: 't', state: 'OPEN', isDraft: true, isConflicting: false, review: '', head: 'h', comments: 0, at: '2026-12-15T08:00:00',
    checks: { pass: ['a', 'b'], fail: [], pending: [] }, ...over,
  })
  const chips = (prs: PullRequest[], isWatching = true) =>
    prChips({ topic: 'B-1', flow: 'fast', node: 'pr', history: [], pr: { isWatching, error: '', prs } }).map(c => `${c.status} ${c.gate}`)

  test('CI, conflict, comments and the watcher, summed over the open PRs', async () => {
    expect(chips([pr()])).toEqual(['pass CI 2/2', 'pass no conflict', 'pass no comments', 'pass watched'])
    expect(chips([pr({ checks: { pass: ['a'], fail: [], pending: ['b'] } })], false)).toEqual(['running CI 1/2', 'pass no conflict', 'pass no comments', 'off not watched'])
    expect(chips([pr({ checks: { pass: [], fail: ['lint'], pending: ['b'] }, comments: 1 }), pr({ isConflicting: true, comments: 1 })])).toEqual([
      'fail CI 1 red', 'fail conflict', 'note 2 comments', 'pass watched',
    ])
    expect(chips([pr({ checks: { pass: [], fail: [], pending: [] } })])[0]).toBe('running CI 0/0')
  })

  test('nothing without an open PR', async () => {
    expect(chips([pr({ state: 'MERGED' })])).toEqual([])
    expect(prChips(undefined)).toEqual([])
    const during = prChips({ topic: 'B-1', flow: 'fast', node: 'ci', history: [], pr: { isWatching: false, error: '', prs: [pr()] } })
    expect(during.map(c => c.gate)).toEqual(['CI 2/2', 'no conflict', 'no comments'])
  })
})

test('symbols stand alone, text and lines stay together', async () => {
  expect(cellRuns('»◆ Gates«')).toEqual(['»', '◆', ' Gates«'])
  expect(cellRuns('▶▼')).toEqual(['▶', '▼'])
  expect(cellRuns('──fail─┐')).toEqual(['──fail─┐'])
})

describe('gate runs', () => {
  const run = (wt: string, kind: GateRun['kind'], at: string, status: 'pass' | 'fail', stale = false): GateRun => ({
    wt, kind, at, head: 'abc', state: 'done', stale, results: [{ gate: 'tsc', status }, ...(kind === 'handoff' ? [{ gate: 'env-suite', status: 'pass' as const, when: 'handoff' as const }] : [])],
  })
  const topic = (gates: GateRun[]): Topic => ({ topic: 'B-1', flow: 'fast', node: 'gates', history: [], gates })

  test('Gates keeps its own result while a handoff run goes on; without one it shows the handoff run', async () => {
    const t = topic([run('wp1', 'gates', '10:00', 'fail'), run('wp1', 'handoff', '11:00', 'pass')])
    expect(chipsFor('gates', t)).toEqual([{ gate: 'tsc', status: 'fail' }])
    const stale = topic([run('wp1', 'gates', '10:00', 'fail', true), run('wp1', 'handoff', '11:00', 'pass')])
    expect(chipsFor('gates', stale)).toEqual([{ gate: 'tsc', status: 'pass' }])
    expect(chipsFor('handoff', t).map(c => c.gate)).toEqual(['tsc', 'env-suite'])
    expect(runsFor('handoff', topic([run('wp1', 'gates', '10:00', 'pass')]))).toEqual([])
    expect(chipsFor('gates', undefined)).toEqual([])
  })

  test('a project gate shows its percentage, only at the step it runs for; report mode warns', async () => {
    const r = run('wp1', 'handoff', '1', 'pass')
    const t = topic([{ ...r, results: [{ gate: 'tsc', status: 'pass' }, { gate: 'mutation', status: 'warn', when: 'handoff', note: '87 % (27/31)' }] }])
    expect(chipsFor('handoff', t)).toEqual([{ gate: 'tsc', status: 'pass' }, { gate: 'mutation 87 %', status: 'warn' }])
    expect(chipsFor('gates', t).map(c => c.gate)).toEqual(['tsc'])
  })

  test('the worst worktree counts; results of an older commit are outdated, not green', async () => {
    expect(chipsFor('gates', topic([run('wp1', 'gates', '1', 'pass'), run('wp2', 'gates', '1', 'fail')]))[0]!.status).toBe('fail')
    expect(chipsFor('gates', topic([run('wp1', 'gates', '1', 'pass', true)]))[0]!.status).toBe('stale')
  })
})
