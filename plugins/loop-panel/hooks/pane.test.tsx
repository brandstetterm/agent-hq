import { expect, mock, test } from 'claude-code/testing'
import type { On } from 'claude-code'

import type { LoopExport } from '../types'
import { DATA } from './fixture'

const PANE = {
  plugin: 'loop-panel',
  component: 'Pane',
  requestId: 'loop-panel',
  props: { title: 'Loop', isFocused: false, bodyColumns: 100, placement: 'dock', scroll: { offset: 0, bodyRows: 60 }, view: {} },
} as const

const engine = (on: On, copied: string[], runs: string[][], data: LoopExport = DATA) => {
  const clock = mock.clock(on, { now: 0 })
  on('session.start', (_$, e) => ({ cwd: e.cwd }))
  on('command.register', (_$, e) => ({ value: { command: e.name } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('ui.toast', () => ({ value: undefined }))
  on('ui.copy', (_$, e) => {
    copied.push(e.text)
    return { value: { isCopied: true } }
  })
  on('process.run', (_$, e) => {
    runs.push([...e.argv])
    return { value: { exitCode: 0, stdout: JSON.stringify(data), stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  return clock
}

test('/loop-panel opens the Loop pane with the feature graph; Work picks a topic and highlights its node', async ($, on) => {
  const copied: string[] = []
  const runs: string[][] = []
  engine(on, copied, runs)
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true } as never)
  await $.command.run({ command: 'loop-panel', args: '' } as never)
  expect(runs[0]!.at(-1)).toContain('/scripts/export.py')

  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...PANE, surface } as never)
    const drawn = surface === 'terminal' ? 'Text' : 'Box' // off the terminal a segment is a row of cells
    expect(await ui.find({ type: 'Text', text: /› ○ feature/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /· 8 steps/ })).toBeDefined()
    expect(await ui.find({ type: drawn, text: /▶ Start/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /Click a step for its details/ })).toBeDefined()

    await ui.press({ key: 'node-gates' })
    expect(await ui.find({ type: 'Text', text: /Next: Draft PR \(pass\), Implement \(fail\)/ })).toBeDefined()
    await ui.press({ key: 'node-gates' })

    await ui.press({ key: 'tab-work' })
    expect(await ui.find({ type: 'Text', text: /2026-12-14T11:40  Gates  wt-b014/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /2026-12-14T09:00/ })).toBeUndefined() // last 5 only
    await ui.press({ key: 'topic-B-014' })
    expect(await ui.find({ type: drawn, text: /»◆ Gates ×2«/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /Selected: B-014 @ Gates/ })).toBeDefined()

    await ui.press({ key: 'steps' })
    expect(await ui.find({ type: 'Text', text: /Gates \[gate\] → Draft PR \(pass\), Implement \(fail\)/ })).toBeDefined()
    await ui.press({ key: 'steps' })

    await ui.press({ key: 'export' })
    await ui.press({ key: 'tab-types' })
    expect(await ui.find({ type: 'Text', text: /checked by gates.py: left/ })).toBeDefined()
    await ui.press({ key: 'tab-machines' })
    await ui.unmount()
  }
  expect(copied[0]).toContain('flowchart TD')
  expect(copied[0]).toContain('gates -->|"fail"| implement')
})

test('a failing export shows the error instead of a graph', async ($, on) => {
  on('session.start', (_$, e) => ({ cwd: e.cwd }))
  on('command.register', (_$, e) => ({ value: { command: e.name } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('process.run', () => ({ value: { exitCode: 1, stdout: '', stderr: 'boom: no profile', isStdoutTruncated: false, isStderrTruncated: false } }))
  mock.clock(on, { now: 0 })
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true } as never)
  await $.command.run({ command: 'loop-panel', args: '' } as never)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' } as never)
  expect(await ui.find({ type: 'Text', text: /Could not read the loop: boom: no profile/ })).toBeDefined()
  await ui.unmount()
})

test("opening the pane selects this session's topic; picking a flow stops following", async ($, on) => {
  engine(on, [], [], { ...DATA, at: '2026-12-15T10:12:05', topics: DATA.topics.map(t => ({ ...t, sid: 'me' })) })
  on('session.id', () => ({ value: 'me' }))
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true } as never)
  await $.command.run({ command: 'loop-panel', args: '' } as never)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' } as never)
  expect(await ui.find({ type: 'Text', text: /Selected: B-014 @ Gates · since 11:40 · this session/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /»◆ Gates ×2«/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /✓● Implement ×2/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^1 loop: fail ×1$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /updated 10:12:05/ })).toBeDefined()
  await ui.press({ key: 'flow-fast' })
  await ui.press({ key: 'refresh' })
  expect(await ui.find({ type: 'Text', text: /› ○ fast/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /this session/ })).toBeUndefined()
  await ui.unmount()
})

test('an open pane refreshes by itself, and stops once closed', async ($, on) => {
  const runs: string[][] = []
  const clock = engine(on, [], runs)
  on('ui.close', () => ({ value: undefined }))
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true } as never)
  await clock.advance(20_000)
  expect(runs).toHaveLength(0) // closed: no polling
  await $.command.run({ command: 'loop-panel', args: '' } as never)
  await clock.advance(5_000)
  await clock.advance(5_000)
  expect(runs).toHaveLength(3)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' } as never)
  await ui.press({ key: 'tab-close' })
  await clock.advance(20_000)
  expect(runs).toHaveLength(3)
})

test('after a reload of the mod a still open pane polls again', async ($, on) => {
  const runs: string[][] = []
  const clock = engine(on, [], runs)
  // What a reload leaves behind: fresh module variables, `isOpen` still set in the session's state.
  on('state.get', { plugin: 'loop-panel', key: 'isOpen' }, () => ({ value: { value: true, version: 1 } }))
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true } as never)
  expect(runs).toHaveLength(1)
  await clock.advance(5_000)
  expect(runs).toHaveLength(2)
})

test('the PR step shows its pull requests, on every surface; off the terminal the graph is a grid of cells', async ($, on) => {
  const pr = {
    number: 7, url: 'https://github.com/o/r/pull/7', title: 'fix: x', state: 'OPEN' as const, isDraft: true, isConflicting: false, review: '', head: 'h',
    checks: { pass: ['build'], fail: ['lint'], pending: [] }, comments: 1, at: '2026-12-15T08:12:00',
  }
  engine(on, [], [], { ...DATA, topics: DATA.topics.map(t => ({ ...t, sid: 'me', node: 'pr', pr: { isWatching: false, error: '', prs: [pr] } })) })
  on('session.id', () => ({ value: 'me' }))
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true } as never)
  await $.command.run({ command: 'loop-panel', args: '' } as never)
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...PANE, surface } as never)
    const drawn = surface === 'terminal' ? 'Text' : 'Box'
    for (const text of [/✗ CI 1 red/, /• 1 comment/, /○ not watched/]) expect(await ui.find({ type: drawn, text })).toBeDefined()
    await ui.press({ key: 'node-pr' })
    expect(await ui.find({ type: 'Link', text: /#7 fix: x/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /draft · CI 1 ok, 0 running, 1 red · checked 08:12/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /✗ lint/ })).toBeDefined()
    const cell = await ui.find({ key: 'cell-pr' } as never)
    if (surface === 'terminal') expect(cell).toBeUndefined()
    else expect((cell as unknown as { props: { width: number } }).props.width).toBe('»◐ Draft PR«'.length)
    await ui.press({ key: 'node-pr' })
    await ui.unmount()
  }
})
