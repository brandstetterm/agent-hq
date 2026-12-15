import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register, Timer } from 'claude-code'

import type { LoopExport, Tab, View } from '../types'
import { AHEAD_STYLE, CURRENT_STYLE, KIND_STYLE, START, VISITED_STYLE, flowEdges, cellRuns, layoutFlow, loopText, reachable, steps, toMermaid, topicOfSession } from './layout'
import type { Segment } from './layout'
import { CHIP_STYLE, chipsFor, duration, prChips, runsFor } from './gates'
import type { Chip } from './gates'

const PANE = 'loop-panel'
const REFRESH_MS = 5_000
const FLOW_ORDER = ['feature', 'fast', 'bugfix', 'pr-maintenance']

// Read-only by design: nothing here writes loop state (steering only via chat).
const data = atom({ plugin: 'loop-panel', key: 'data' } as const, null, { shape: 'export-1' })
const error = atom({ plugin: 'loop-panel', key: 'error' } as const, null)
const isOpen = atom({ plugin: 'loop-panel', key: 'isOpen' } as const, false)
const tab = atom({ plugin: 'loop-panel', key: 'tab' } as const, 'machines' as Tab)
const view = atom({ plugin: 'loop-panel', key: 'view' } as const, 'graph' as View)
const flow = atom({ plugin: 'loop-panel', key: 'flow' } as const, 'feature')
const topic = atom({ plugin: 'loop-panel', key: 'topic' } as const, null)
const node = atom({ plugin: 'loop-panel', key: 'node' } as const, null)
const isFollowing = atom({ plugin: 'loop-panel', key: 'isFollowing' } as const, true)

async function refresh($: EngineInterface) {
  try {
    const res = await $.process.run(['python3', `${$.plugin.root}/scripts/export.py`], { timeoutMs: 20_000 })
    if (res.exitCode !== 0) throw new Error(res.stderr.trim().split('\n').pop() || `export.py exited ${res.exitCode}`)
    const next = JSON.parse(res.stdout) as LoopExport
    await update($, data, () => next)
    await update($, error, () => null)
    if (await read($, isFollowing)) {
      const own = topicOfSession(next.topics, await $.session.id())
      await update($, topic, () => own?.topic ?? null)
      if (own && next.flows[own.flow]) await update($, flow, () => own.flow)
    }
    const current = await read($, flow)
    if (!next.flows[current]) await update($, flow, () => Object.keys(next.flows)[0] ?? current)
  } catch (err) {
    await update($, error, () => String(err instanceof Error ? err.message : err).slice(0, 200))
  }
}

let timer: Timer | null = null
function poll($: EngineInterface) {
  timer ??= $.clock.every(REFRESH_MS, () => void refresh($))
}
// Called by the Close button too: a mod's own $.ui.close does not reach its ui.close hook.
async function stop($: EngineInterface) {
  timer?.cancel()
  timer = null
  await update($, isOpen, () => false)
}

const flowIds = (d: LoopExport) => [
  ...FLOW_ORDER.filter(f => d.flows[f]),
  ...Object.keys(d.flows).filter(f => !FLOW_ORDER.includes(f)),
]

export const register: Register = on => {

  on('session.start', async ($, e, next) => {
    await $.command.register({ name: 'loop-panel', description: 'Loop panel: the Build loop as a graph, topics and node kinds (read-only)' })
    // A reload of the mod (its files changed) stops the timer but leaves the pane open.
    if (await read($, isOpen)) {
      poll($)
      void refresh($)
    }
    return next(e)
  })

  on('command.run', { command: 'loop-panel' }, async $ => {
    await $.ui.open({ id: PANE, title: 'Loop' })
    await update($, isOpen, () => true)
    await update($, isFollowing, () => true)
    await refresh($)
    poll($)
    return { text: 'Opened the Loop panel.' }
  })

  on('ui.close', async ($, e, next) => {
    if (e.id === PANE) await stop($)
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    if (await read($, isOpen)) void refresh($)
    return next(e)
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Button, Link } = $.ui.resolve(e)
    const d = await read($, data)
    const err = await read($, error)
    const current = await read($, tab)
    const columns = Math.max(20, (e.props.bodyColumns ?? 80) - 1)

    const setTab = (t: Tab) => () => update($, tab, () => t)
    const tabs = (
      <Box key="tabs" flexDirection="row" gap={1}>
        <Button key="tab-machines" label="Machines" hotkey="m" variant={current === 'machines' ? 'primary' : undefined} onPress={setTab('machines')} />
        <Button key="tab-work" label="Work" hotkey="w" variant={current === 'work' ? 'primary' : undefined} onPress={setTab('work')} />
        <Button key="tab-types" label="Node types" hotkey="t" variant={current === 'types' ? 'primary' : undefined} onPress={setTab('types')} />
        <Button key="tab-close" label="Close" role="dismiss" onPress={async () => {
          await stop($)
          await $.ui.close({ id: PANE })
        }} />
      </Box>
    )
    if (!d)
      return (
        <Box flexDirection="column">
          {tabs}
          <Text color={err ? 'red' : undefined} dimColor={!err}>
            {err ? `Could not read the loop: ${err}` : 'Loading…'}
          </Text>
        </Box>
      )
    const foot = err ? <Text color="red">Last refresh failed: {err}</Text> : null

    // ── Node types ──
    if (current === 'types')
      return (
        <Box flexDirection="column">
          {tabs}
          <Box marginTop={1} flexDirection="column">
            {Object.entries(KIND_STYLE).map(([kind, st]) => (
              <Box key={`kind-${kind}`} flexDirection="row" gap={1}>
                <Text backgroundColor={st.bg} color={st.fg}>{` ${st.glyph} ${kind} `}</Text>
                <Text>{st.meaning}</Text>
              </Box>
            ))}
            <Box flexDirection="row" gap={1} marginTop={1}>
              <Text backgroundColor={CURRENT_STYLE.bg} color={CURRENT_STYLE.fg} bold>
                {'»● Step«'}
              </Text>
              <Text>where the topic stands now</Text>
            </Box>
            <Box flexDirection="row" gap={1}>
              <Text backgroundColor={VISITED_STYLE.bg} color={VISITED_STYLE.fg}>{'✓● Step '}</Text>
              <Text>the topic has been here</Text>
            </Box>
            <Box flexDirection="row" gap={1}>
              <Text backgroundColor={AHEAD_STYLE.bg} color={AHEAD_STYLE.fg}>{' ● Step '}</Text>
              <Text>not reached yet</Text>
            </Box>
            <Box flexDirection="column" marginTop={1} marginBottom={1}>
              {Object.entries(CHIP_STYLE).map(([status, st]) => (
                <Text key={`chip-${status}`} color={st.color}>{`${st.glyph} ${st.meaning}`}</Text>
              ))}
            </Box>
            <Text dimColor>Lines beside the graph skip steps or go back · one colour per target · yellow = ways on from the current step · ×N = how often</Text>
          </Box>
        </Box>
      )

    const selTopic = await read($, topic)

    // ── Work ──
    if (current === 'work')
      return (
        <Box flexDirection="column">
          {tabs}
          {foot}
          <Box marginTop={1} flexDirection="column">
            {d.topics.length === 0 && <Text dimColor>No topics in the loop. Start one with /agent-hq:build-lead.</Text>}
            {d.topics.map(t => (
              <Box key={`topic-${t.topic}`} flexDirection="column" marginBottom={1}>
                <Button
                  key={`topic-${t.topic}`}
                  plain
                  onPress={async () => {
                    await update($, isFollowing, () => false)
                    await update($, topic, () => t.topic)
                    if (d.flows[t.flow]) await update($, flow, () => t.flow)
                    await update($, node, () => null)
                    await update($, view, () => 'graph')
                    await update($, tab, () => 'machines')
                  }}
                >
                  <Text bold={t.topic === selTopic}>{`${t.topic === selTopic ? '›' : ' '} ${t.topic}`}</Text>
                  <Text dimColor>{` ${t.flow} · at `}</Text>
                  <Text>{d.nodes[t.node]?.label ?? t.node}</Text>
                  <Text dimColor>{[loopText(d.flows[t.flow], t.history.map(h => h.node))].map(l => (l ? ` · ${l}` : '')).join('')}</Text>
                </Button>
                {t.history.slice(-5).map((entry, i) => (
                  <Text key={`h-${t.topic}-${i}`} dimColor wrap="truncate-end">
                    {`    ${entry.at}  ${d.nodes[entry.node]?.label ?? entry.node}${entry.wt?.length ? `  ${entry.wt.map(w => w.split('/').pop()).join(', ')}` : ''}`}
                  </Text>
                ))}
              </Box>
            ))}
          </Box>
        </Box>
      )

    // ── Machines ──
    const flowId = await read($, flow)
    const f = d.flows[flowId]
    const sel = d.topics.find(t => t.topic === selTopic)
    const highlight = sel && sel.flow === flowId ? sel.node : null
    const picked = await read($, node)
    const mode = await read($, view)
    const following = await read($, isFollowing)

    const loops = sel ? loopText(d.flows[sel.flow], sel.history.map(h => h.node)) : ''
    const header = (
      <Box key="head" flexDirection="row" gap={1}>
        <Text bold={!!sel} color={sel ? CURRENT_STYLE.bg : undefined}>
          {sel
            ? `Selected: ${sel.topic} @ ${d.nodes[sel.node]?.label ?? sel.node} · since ${sel.history.at(-1)?.at.slice(11, 16) ?? '?'}${following ? ' · this session' : ''}`
            : 'Selected: none'}
        </Text>
        <Button key="refresh" label="Refresh" hotkey="r" plain onPress={() => refresh($)} />
        {d.at ? <Text dimColor>{`updated ${d.at.slice(11, 19)}`}</Text> : null}
      </Box>
    )
    const flowList = (
      <Box key="flows" flexDirection="column" marginTop={1}>
        {flowIds(d).map(id => (
          <Button
            key={`flow-${id}`}
            plain
            onPress={async () => {
              await update($, isFollowing, () => false)
              await update($, flow, () => id)
              await update($, node, () => null)
            }}
          >
            <Text bold={id === flowId}>{`${id === flowId ? '›' : ' '} ○ ${id}`}</Text>
            <Text dimColor>{` · ${reachable(d.flows[id]!).nodes.length} steps`}</Text>
          </Button>
        ))}
      </Box>
    )

    // Off the terminal the text is proportional: there the graph sits in a `mono` Box, every segment is as
    // wide as its characters, and a symbol the face may lack gets a cell of its own, so nothing can shift.
    const isGrid = e.surface !== 'terminal'
    const styled = (s: Segment, text: string, key: string) => (
      <Text key={key} color={s.color} backgroundColor={s.bg} bold={s.bold} dimColor={s.dim}>
        {text}
      </Text>
    )
    const segment = (s: Segment, r: number, i: number) => {
      const key = `s-${r}-${i}`
      const text = isGrid ? (
        <Box key={key} flexDirection="row" width={s.text.length} flexShrink={0}>
          {cellRuns(s.text).map((run, k) => (
            <Box key={`${key}-${k}`} width={run.length} flexShrink={0} backgroundColor={s.bg}>
              {styled(s, run, `${key}-${k}-t`)}
            </Box>
          ))}
        </Box>
      ) : (
        styled(s, s.text, key)
      )
      if (!s.nodeId || s.nodeId === START) return text
      const id = s.nodeId
      const pill = (
        <Button key={`node-${id}`} plain onPress={() => update($, node, prev => (prev === id ? null : id))}>
          {text}
        </Button>
      )
      return isGrid ? (
        <Box key={`cell-${id}`} width={s.text.length} flexShrink={0}>
          {pill}
        </Box>
      ) : (
        pill
      )
    }
    const chips: Record<string, Chip[]> = {}
    if (highlight)
      for (const id of f?.nodes ?? []) {
        const list = id === 'pr' ? prChips(sel) : d.nodes[id]?.kind === 'gate' ? chipsFor(id, sel) : []
        if (list.length) chips[id] = list
      }
    const laid = f ? layoutFlow(d, flowId, { highlight, path: sel?.history.map(h => h.node), chips, maxWidth: columns }) : null
    const indent = mode === 'graph' && laid ? Math.max(0, Math.floor((columns - laid.width) / 2)) : 0
    const graph = laid
      ? laid.rows.map((row, r) => (
          <Box key={`row-${r}`} flexDirection="row">
            {row.length ? row.map((s, i) => segment(s, r, i)) : <Text> </Text>}
          </Box>
        ))
      : [<Text key="noflow" dimColor>{`No flow ${flowId}.`}</Text>]

    const label = (id: string) => (id === START ? 'Start' : (d.nodes[id]?.label ?? id))
    const stepList = f
      ? steps(d, flowId).map(s => (
          <Text key={`step-${s.id}`} wrap="truncate-end" bold={s.id === highlight}>
            {`${String(s.level).padStart(2)}  ${label(s.id)} [${d.nodes[s.id]?.kind ?? '?'}]${s.next.length ? ' → ' : ''}${s.next
              .map(e => `${label(e.to)}${e.label ? ` (${e.label})` : ''}`)
              .join(', ')}`}
          </Text>
        ))
      : []

    const pickedNode = picked ? d.nodes[picked] : undefined
    const gateRuns =
      picked && pickedNode?.kind === 'gate' && highlight
        ? runsFor(picked, sel).map(run => (
            <Box key={`run-${run.wt}`} flexDirection="column" marginTop={1}>
              <Text dimColor>
                {`${run.wt} · ${run.head.slice(0, 9)} · ${run.at.slice(11, 16)}${run.kind === 'handoff' ? ' · handoff run' : ''}${run.state === 'done' ? '' : ` · ${run.state}`}${run.stale ? ' · outdated: new commits since' : ''}`}
              </Text>
              {run.results.map(r => (
                <Box key={`gate-${run.wt}-${r.gate}`} flexDirection="column">
                  <Text color={CHIP_STYLE[r.status].color}>{`${CHIP_STYLE[r.status].glyph} ${r.gate.padEnd(12)} ${duration(r.seconds)}${r.note ? ` · ${r.note}` : ''}`}</Text>
                  {(r.status === 'fail' || r.status === 'warn') && r.tail ? <Text dimColor>{r.tail}</Text> : null}
                </Box>
              ))}
            </Box>
          ))
        : null
    const prs =
      picked === 'pr' && highlight && sel?.pr ? (
        <Box key="prs" flexDirection="column" marginTop={1}>
          {sel.pr.prs.map(p => (
            <Box key={`pr-${p.number}`} flexDirection="column">
              <Link href={p.url} label={`#${p.number} ${p.title}`} />
              <Text dimColor>
                {`${p.state === 'OPEN' ? (p.isDraft ? 'draft' : 'ready') : p.state.toLowerCase()} · CI ${p.checks.pass.length} ok, ${p.checks.pending.length} running, ${p.checks.fail.length} red${p.review ? ` · ${p.review.toLowerCase().replace('_', ' ')}` : ''} · checked ${p.at.slice(11, 16)}`}
              </Text>
              {p.checks.fail.map(name => (
                <Text key={`red-${p.number}-${name}`} color={CHIP_STYLE.fail.color}>{`${CHIP_STYLE.fail.glyph} ${name}`}</Text>
              ))}
            </Box>
          ))}
          {sel.pr.error ? <Text color={CHIP_STYLE.fail.color}>{`Last poll failed: ${sel.pr.error}`}</Text> : null}
        </Box>
      ) : null
    const details =
      picked && pickedNode && f ? (
        <Box key="details" flexDirection="column" marginTop={1} borderStyle="round" paddingX={1}>
          <Text bold>{`${KIND_STYLE[pickedNode.kind].glyph} ${pickedNode.label}  `}<Text dimColor>{`${picked} · ${pickedNode.kind}`}</Text></Text>
          <Text>{pickedNode.do}</Text>
          {pickedNode.signal ? <Text color="#f97316">{`Signal: ${pickedNode.signal}`}</Text> : null}
          <Text dimColor>
            {`Next: ${
              flowEdges(f)
                .filter(e => e.from === picked)
                .map(e => `${label(e.to)}${e.label ? ` (${e.label})` : ''}`)
                .join(', ') || '—'
            }`}
          </Text>
          {gateRuns}
          {prs}
        </Box>
      ) : null

    const exportGraph = async (press: { surface?: string }) => {
      const text = toMermaid(d, flowId)
      const copied = await $.ui.copy({ text, surface: press.surface as never }).catch(() => ({ isCopied: false as const }))
      if (copied.isCopied) return $.ui.toast(`Copied the ${flowId} flow as Mermaid.`)
      const path = `${d.stateDir ?? '.agent-hq/.state'}/loop-${flowId}.mmd`
      await $.fs.write(path, text)
      $.ui.toast(`Wrote ${path}`)
    }

    return (
      <Box flexDirection="column">
        {tabs}
        {header}
        {loops ? <Text key="loops">{loops}</Text> : null}
        {foot}
        {flowList}
        <Box key="title" marginTop={1}>
          <Text bold>{flowId}</Text>
          <Text dimColor>{f ? ` · start ${label(f.start)}${f.skip.length ? ` · skips ${f.skip.join(', ')}` : ''}` : ''}</Text>
        </Box>
        <Box key="graph" mono flexDirection="column" marginTop={1} paddingLeft={indent}>
          {mode === 'steps' ? stepList : graph}
        </Box>
        {mode === 'graph' && <Text dimColor>Click a step for its details.</Text>}
        {details}
        <Box key="actions" flexDirection="row" gap={1} marginTop={1}>
          <Button key="steps" label={mode === 'steps' ? 'Graph' : 'Steps'} hotkey="s" onPress={() => update($, view, v => (v === 'steps' ? 'graph' : 'steps'))} />
          <Button key="export" label="Export graph" hotkey="e" onPress={exportGraph} />
        </Box>
      </Box>
    )
  })
}
