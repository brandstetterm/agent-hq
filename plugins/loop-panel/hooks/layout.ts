// Pure graph layout for the loop panel: a flow of loop.py → rows of styled segments.
//
// Layered layout: back-edges are found by a DFS over the flow's node list (its pipeline order), the
// rest is a DAG; a node's level is the longest forward path to it from the virtual `Start` node
// (which points at the flow's `start`). A back-edge is then exactly an edge to an earlier-or-equal
// level. Each level is one pill row; edges between neighbouring levels run through the connector rows
// below it (`│`, a branching bus, `▼`). Every other edge (a skip or a back-edge) runs in a coloured lane
// beside the graph, one lane per TARGET, so edges to the same step join. Each target's lane goes left or
// right, whichever crosses the fewest other lines; among equals the sides alternate. Lanes leave a pill
// at its side (a second one from below it) and enter above the target, next to its `▼`: a line beside
// a pill is always outgoing.

import type { Edge, Flow, Kind, LoopExport, Topic } from '../types'
import { CHIP_STYLE } from './gates'
import type { Chip } from './gates'

export type Segment = {
  text: string
  /** Set on a pill's cells: the node it draws (`__start` for the Start marker). */
  nodeId?: string
  color?: string
  bg?: string
  bold?: boolean
  dim?: boolean
  /** The pill of the highlighted (current) node. */
  isCurrent?: boolean
}

export type GraphLayout = {
  levels: Record<string, number>
  backEdges: Edge[]
  rows: Segment[][]
  width: number
}

export const START = '__start'

export const KIND_STYLE: Record<Kind, { glyph: string; bg: string; fg: string; meaning: string }> = {
  lead: { glyph: '★', bg: '#3b82f6', fg: '#ffffff', meaning: 'the lead itself (main session)' },
  agent: { glyph: '●', bg: '#a855f7', fg: '#ffffff', meaning: 'a subagent the lead delegates to' },
  gate: { glyph: '◆', bg: '#d1d5db', fg: '#111827', meaning: 'checked by gates.py: left only with green gates' },
  human: { glyph: '◐', bg: '#f97316', fg: '#111827', meaning: 'the owner decides: the turn may end here' },
  end: { glyph: '⚑', bg: '#16a34a', fg: '#ffffff', meaning: 'end of the loop (merged)' },
}
const START_STYLE = { bg: '#6b7280', fg: '#ffffff' }
export const CURRENT_STYLE = { bg: '#facc15', fg: '#111827' }
// Around a current node the other pills step back: done ones green with ✓, the rest grey.
export const VISITED_STYLE = { bg: '#14532d', fg: '#bbf7d0' }
export const AHEAD_STYLE = { bg: '#374151', fg: '#9ca3af' }
// Lines and their labels sit on the surface's own background: mid tones that read on light and dark.
const LINE_COLOR = '#7d8590'
const CURRENT_LINE = '#ca8a04'
const LANE_COLORS = ['#3b82f6', '#e11d48', '#0891b2', '#a855f7', '#059669', '#db2777']

// ── levels ──────────────────────────────────────────────────────────────────────────────────────

/** Edges of a flow between nodes it holds (no self-loops), in its own order. */
export function flowEdges(flow: Flow): Edge[] {
  const has = new Set(flow.nodes)
  return flow.edges.filter(e => has.has(e.from) && has.has(e.to) && e.from !== e.to)
}

/** The flow without the nodes its start never reaches (pr-maintenance starts late). */
export function reachable(flow: Flow): Flow {
  const seen = new Set<string>()
  const todo = [flow.start]
  while (todo.length) {
    const n = todo.pop()!
    if (seen.has(n)) continue
    seen.add(n)
    for (const e of flowEdges(flow)) if (e.from === n) todo.push(e.to)
  }
  return { ...flow, nodes: flow.nodes.filter(n => seen.has(n)) }
}

/** Levels (Start = 0) and back-edges of a flow. */
export function levelsOf(flow: Flow): { levels: Record<string, number>; backEdges: Edge[] } {
  const edges = flowEdges(flow)
  const out = new Map<string, Edge[]>(flow.nodes.map(n => [n, []]))
  for (const e of edges) out.get(e.from)!.push(e)

  // DFS from the start, in pipeline order: an edge to a node still on the stack closes a cycle.
  const state = new Map<string, 'open' | 'done'>()
  const cyc = new Set<Edge>()
  const visit = (n: string) => {
    state.set(n, 'open')
    for (const e of out.get(n)!) {
      const s = state.get(e.to)
      if (s === 'open') cyc.add(e)
      else if (!s) visit(e.to)
    }
    state.set(n, 'done')
  }
  for (const n of [flow.start, ...flow.nodes]) if (out.has(n) && !state.has(n)) visit(n)

  // Longest path over the DAG (Kahn order), Start → flow.start.
  const fwd = edges.filter(e => !cyc.has(e))
  const preds = new Map<string, string[]>(flow.nodes.map(n => [n, []]))
  for (const e of fwd) preds.get(e.to)!.push(e.from)
  if (flow.nodes.includes(flow.start)) preds.get(flow.start)!.push(START)
  const levels: Record<string, number> = { [START]: 0 }
  const indeg = new Map(flow.nodes.map(n => [n, preds.get(n)!.filter(p => p !== START).length]))
  const queue = flow.nodes.filter(n => indeg.get(n) === 0)
  while (queue.length) {
    const n = queue.shift()!
    levels[n] = Math.max(1, ...preds.get(n)!.map(p => levels[p]! + 1))
    for (const e of fwd) {
      if (e.from !== n) continue
      indeg.set(e.to, indeg.get(e.to)! - 1)
      if (indeg.get(e.to) === 0) queue.push(e.to)
    }
  }
  const backEdges = edges.filter(e => levels[e.to]! <= levels[e.from]!)
  return { levels, backEdges }
}

// ── grid ────────────────────────────────────────────────────────────────────────────────────────

const U = 1
const D = 2
const L = 4
const R = 8
const BOX: Record<number, string> = {
  [U | D]: '│', [L | R]: '─', [D | R]: '┌', [D | L]: '┐', [U | R]: '└', [U | L]: '┘',
  [U | D | R]: '├', [U | D | L]: '┤', [D | L | R]: '┬', [U | L | R]: '┴', [U | D | L | R]: '┼',
  [U]: '│', [D]: '│', [L]: '─', [R]: '─',
}

type Cell = { mask: number; owner?: string; color?: string; ch?: string; seg?: Omit<Segment, 'text'>; isLabel?: boolean }

class Grid {
  cells: Cell[][]
  /** Cells where lines to different steps meet. */
  crossings = 0
  /** The step the lines being drawn lead to. */
  owner = ''
  readonly h: number
  readonly w: number
  constructor(h: number, w: number) {
    this.h = h
    this.w = w
    this.cells = Array.from({ length: h }, () => Array.from({ length: w }, () => ({ mask: 0 })))
  }
  at(r: number, x: number): Cell | undefined {
    return this.cells[r]?.[x]
  }
  add(r: number, x: number, m: number, color: string) {
    const c = this.at(r, x)
    if (!c) return
    if (c.owner !== undefined && c.owner !== this.owner) this.crossings++
    c.mask |= m
    c.owner = this.owner
    c.color = color
  }
  hline(r: number, x0: number, x1: number, color: string) {
    const [a, b] = x0 < x1 ? [x0, x1] : [x1, x0]
    for (let x = a; x <= b; x++) this.add(r, x, (x > a ? L : 0) | (x < b ? R : 0), color)
  }
  vline(x: number, r0: number, r1: number, color: string) {
    const [a, b] = r0 < r1 ? [r0, r1] : [r1, r0]
    for (let r = a; r <= b; r++) this.add(r, x, (r > a ? U : 0) | (r < b ? D : 0), color)
  }
  put(r: number, x: number, ch: string, seg?: Omit<Segment, 'text'>) {
    const c = this.at(r, x)
    if (c) Object.assign(c, { ch, seg })
  }
  isFree(r: number, x0: number, len: number, allowHorizontal = false): boolean {
    for (let x = x0 - 1; x <= x0 + len; x++) {
      const c = this.at(r, x)
      if (!c) return false
      const edge = x === x0 - 1 || x === x0 + len
      if (c.seg?.nodeId || c.isLabel) return false
      // the label's own cells and one cell either side: empty, or plain horizontal line where allowed
      if (c.ch && !(edge && allowHorizontal)) return false
      if (c.mask && !(allowHorizontal && (c.mask & (U | D)) === 0)) return false
    }
    return true
  }
  label(r: number, x: number, text: string, color: string) {
    for (let i = 0; i < text.length; i++) {
      const c = this.at(r, x + i)
      if (c) Object.assign(c, { ch: text[i], isLabel: true, mask: 0, color })
    }
  }
}

/** `bottom`: the last row of the pill and its gate chips. */
type Pill = { id: string; text: string; x0: number; x1: number; cx: number; row: number; bottom: number }

const CHIP_COLS = 2
const CHIP_BG = '#1f2937'

type Progress = 'current' | 'visited' | 'ahead' | null
const times = (n: number | undefined) => (n && n > 1 ? ` ×${n}` : '')
const pillText = (glyph: string, label: string, progress: Progress) =>
  progress === 'current' ? `»${glyph} ${label}«` : `${progress === 'visited' ? '✓' : ' '}${glyph} ${label} `

/** How often a topic's way went back over each back-edge of its flow (`from>to`), in the flow's order. */
export function loopsOf(flow: Flow | undefined, path: readonly string[]): Array<{ edge: Edge; count: number }> {
  if (!flow) return []
  return levelsOf(reachable(flow))
    .backEdges.map(edge => ({ edge, count: path.filter((n, i) => n === edge.to && path[i - 1] === edge.from).length }))
    .filter(l => l.count > 0)
}

/** `3 loops: fail ×2, code changed ×1`, or nothing while the topic went straight on. */
export function loopText(flow: Flow | undefined, path: readonly string[]): string {
  const loops = loopsOf(flow, path)
  const total = loops.reduce((n, l) => n + l.count, 0)
  if (!total) return ''
  return `${total} loop${total > 1 ? 's' : ''}: ${loops.map(l => `${l.edge.label || `${l.edge.from} → ${l.edge.to}`} ×${l.count}`).join(', ')}`
}

/** The topic a session works on: the one it moved last, or undefined. */
export const topicOfSession = (topics: Topic[], sid: string | null): Topic | undefined =>
  sid
    ? topics
        .filter(t => t.sid === sid)
        .sort((a, b) => (b.history.at(-1)?.at ?? '').localeCompare(a.history.at(-1)?.at ?? ''))[0]
    : undefined

export type LayoutOptions = {
  /** The node to highlight (a selected topic's current node). */
  highlight?: string | null
  /** The nodes the topic went through, in order and with repeats; only used with `highlight`. */
  path?: readonly string[]
  /** Gate results drawn under their step. */
  chips?: Record<string, Chip[]>
  /** Columns available; lane labels shrink or drop to fit. */
  maxWidth?: number
}

// The pane redraws every few seconds with mostly the same input; choosing the sides tries many layouts.
let last: { key: string; layout: GraphLayout } | undefined

export function layoutFlow(data: LoopExport, flowId: string, opts: LayoutOptions = {}): GraphLayout {
  const key = JSON.stringify([flowId, data.flows[flowId], data.nodes, opts])
  if (last?.key !== key) last = { key, layout: chooseLayout(data, flowId, opts) }
  return last.layout
}

function chooseLayout(data: LoopExport, flowId: string, opts: LayoutOptions): GraphLayout {
  if (!data.flows[flowId]) return { levels: {}, backEdges: [], rows: [], width: 0 }
  const flow = reachable(data.flows[flowId]!)
  const { levels } = levelsOf(flow)
  const targets = flow.nodes
    .filter(n => flowEdges(flow).some(e => e.to === n && levels[n] !== levels[e.from]! + 1) || (n === flow.start && levels[n]! > 1))
    .sort((a, b) => levels[a]! - levels[b]!)
  const maxWidth = opts.maxWidth ?? Infinity
  let narrowest: Candidate | undefined
  for (const cap of [Infinity, 8, 0]) {
    let best: (Candidate & { cost: number }) | undefined
    for (let bits = 0; bits < 2 ** targets.length; bits++) {
      const sideOf = (i: number): Side => ((bits >> i) & 1 ? 'right' : 'left')
      const sides = new Map(targets.map((t, i) => [t, sideOf(i)]))
      const c = layoutWithCap(data, flowId, opts, sides, cap)
      if (!narrowest || c.width < narrowest.width) narrowest = c
      if (c.width > maxWidth) continue
      const repeats = targets.filter((_, i) => i > 0 && sideOf(i) === sideOf(i - 1)).length
      const cost = c.crossings * 10_000 + repeats * 1_000 + c.width
      if (!best || cost < best.cost) best = { ...c, cost }
    }
    if (best) return best
  }
  return narrowest!
}

type Side = 'left' | 'right'
type Candidate = GraphLayout & { crossings: number }

const cut = (s: string, cap: number) => (s.length <= cap ? s : cap <= 1 ? '' : `${s.slice(0, cap - 1)}…`)

function layoutWithCap(data: LoopExport, flowId: string, opts: LayoutOptions, sides: Map<string, Side>, cap: number): Candidate {
  const highlight = opts.highlight ?? null
  const path = highlight ? opts.path ?? [] : []
  const visited = new Set(path)
  const visits = (n: string) => path.filter(p => p === n).length
  const chips = opts.chips ?? {}
  const flow = reachable(data.flows[flowId]!)
  const { levels, backEdges } = levelsOf(flow)
  const loops = new Map(loopsOf(flow, path).map(l => [`${l.edge.from}>${l.edge.to}`, l.count]))
  const edges: Edge[] = [
    ...(flow.nodes.includes(flow.start) ? [{ from: START, to: flow.start, label: '' }] : []),
    ...flowEdges(flow).map(e => {
      const n = loops.get(`${e.from}>${e.to}`)
      return n ? { ...e, label: `${e.label} ×${n}`.trim() } : e
    }),
  ]
  const lv = (n: string) => levels[n] ?? 0
  const isShort = (e: Edge) => lv(e.to) === lv(e.from) + 1
  const isOn = (side: Side) => (e: Edge) => !isShort(e) && sides.get(e.to) === side

  // Per level: nodes in pipeline order, those with left lanes first, right ones last.
  const maxLevel = Math.max(0, ...Object.values(levels))
  const byLevel: string[][] = Array.from({ length: maxLevel + 1 }, () => [])
  byLevel[0]!.push(START)
  for (const n of flow.nodes) if (levels[n] !== undefined) byLevel[lv(n)]!.push(n)
  const score = (n: string) =>
    edges.reduce((s, e) => (e.from === n || e.to === n ? s + (isOn('right')(e) ? 1 : isOn('left')(e) ? -1 : 0) : s), 0)
  for (const row of byLevel) row.sort((a, b) => score(a) - score(b))

  const progressOf = (n: string): Progress =>
    !highlight ? null : n === highlight ? 'current' : visited.has(n) ? 'visited' : 'ahead'

  const textOf = (n: string) => {
    if (n === START) return ' ▶ Start '
    const node = data.nodes[n]
    return pillText(node ? KIND_STYLE[node.kind].glyph : '?', `${node?.label ?? n}${times(visits(n))}`, progressOf(n))
  }

  const chipW = Math.max(0, ...Object.values(chips).flat().map(c => c.gate.length + 4)) // ` ✓ name `
  const chipRows = (n: string) => Math.ceil((chips[n]?.length ?? 0) / CHIP_COLS)
  const chipBlockW = (n: string) => chipW * Math.min(CHIP_COLS, chips[n]?.length ?? 0)
  const slotW = (n: string) => Math.max(textOf(n).length, chipBlockW(n))

  // Rows: a pill row per level (plus its gate chips), then 2 connector rows (3 when the short edges below it branch).
  const GAP = 2
  const levelWidth = (ns: string[]) => ns.reduce((w, n) => w + slotW(n), 0) + GAP * (ns.length - 1)
  const centerW = Math.max(...byLevel.map(levelWidth))
  const pillRow: number[] = []
  const pills = new Map<string, Pill>()
  let row = 0
  // Horizontal centres first (row-independent), to know which levels branch.
  const cxOf = new Map<string, Pill>()
  for (const ns of byLevel) {
    let x = Math.floor((centerW - levelWidth(ns)) / 2)
    for (const n of ns) {
      const t = textOf(n)
      const cx = x + Math.floor((slotW(n) - 1) / 2)
      const x0 = cx - Math.floor((t.length - 1) / 2)
      cxOf.set(n, { id: n, text: t, x0, x1: x0 + t.length - 1, cx, row: 0, bottom: 0 })
      x += slotW(n) + GAP
    }
  }
  for (let l = 0; l <= maxLevel; l++) {
    pillRow[l] = row
    for (const n of byLevel[l]!) pills.set(n, { ...cxOf.get(n)!, row, bottom: row + chipRows(n) })
    const ns = byLevel[l]!
    const isPassing = ns.some((n, i) =>
      edges.some(e => e.from === n && ((i > 0 && isOn('left')(e)) || (i < ns.length - 1 && isOn('right')(e)))),
    )
    const branches = edges.some(e => isShort(e) && lv(e.from) === l && cxOf.get(e.from)!.cx !== cxOf.get(e.to)!.cx)
    row += (branches ? 4 : 3) + (isPassing ? 1 : 0) + Math.max(0, ...byLevel[l]!.map(chipRows))
  }
  const height = row // one spare row: a lane may leave from below the last pill

  // Lanes: one per target, interval colouring, shorter spans nearer the graph.
  const assign = (list: Edge[]) => {
    const lanes: Array<Array<[number, number]>> = []
    const at = new Map<string, { lane: number; color: string }>()
    const targets = [...new Set(list.map(e => e.to))].map(to => {
      const from = list.filter(e => e.to === to).map(e => pills.get(e.from)!)
      const entry = pills.get(to)!.row - 1
      return { to, a: Math.min(entry, ...from.map(p => p.row)), b: Math.max(entry, ...from.map(p => p.bottom + 1)) }
    })
    targets.sort((p, q) => p.b - p.a - (q.b - q.a))
    targets.forEach(({ to, a, b }) => {
      let i = lanes.findIndex(iv => iv.every(([c, d]) => b < c || a > d))
      if (i < 0) i = lanes.push([]) - 1
      lanes[i]!.push([a, b])
      at.set(to, { lane: i, color: LANE_COLORS[[...sides.keys()].indexOf(to) % LANE_COLORS.length]! })
    })
    return { at, count: lanes.length }
  }
  const leftEdges = edges.filter(isOn('left'))
  const rightEdges = edges.filter(isOn('right'))
  const left = assign(leftEdges)
  const right = assign(rightEdges)
  const labelOf = (e: Edge) => cut(e.label, cap)
  const maxLabel = (list: Edge[]) => Math.max(0, ...list.map(e => labelOf(e).length))
  const gapL = left.count ? maxLabel(leftEdges) + 4 : 0
  const gapR = right.count ? maxLabel(rightEdges) + 4 : 0
  const shortLabel = maxLabel(edges.filter(isShort)) + 3
  const outerL = left.count * 2 + maxLabel(leftEdges) + 1
  const outerR = right.count * 2 + maxLabel(rightEdges) + 1
  const ox = outerL + gapL + shortLabel // centre column origin
  const width = ox + centerW + shortLabel + gapR + outerR
  for (const p of pills.values()) {
    p.x0 += ox
    p.x1 += ox
    p.cx += ox
  }
  const leftLaneX = (i: number) => ox - gapL - 1 - 2 * i
  const rightLaneX = (i: number) => ox + centerW + gapR + 2 * i

  const g = new Grid(height, width)
  type Pending = { text: string; color: string; tries: Array<[number, number, boolean]> }
  const pending: Pending[] = []
  // The ways on from the current node are drawn last, in its colour: they stay on top.
  const currentLast = (list: Edge[]) => [...list].sort((p, q) => +(p.from === highlight) - +(q.from === highlight))
  const colorOf = (e: Edge, base: string) => (highlight && e.from === highlight ? CURRENT_LINE : base)

  // Short edges: down from the source, a bus row when they branch, ▼ above the target.
  for (const e of currentLast(edges.filter(isShort))) {
    const s = pills.get(e.from)!
    const t = pills.get(e.to)!
    const color = colorOf(e, LINE_COLOR)
    const arrow = t.row - 1
    g.owner = e.to
    if (s.cx === t.cx) g.vline(s.cx, s.bottom + 1, arrow, color)
    else {
      const bus = arrow - 1
      g.vline(s.cx, s.bottom + 1, bus, color)
      g.hline(bus, s.cx, t.cx, color)
      g.vline(t.cx, bus, arrow, color)
    }
    g.put(arrow, t.cx, '▼', { color })
    const text = e.label
    if (text)
      pending.push({
        text,
        color,
        tries:
          s.cx === t.cx
            ? [[s.bottom + 1, s.cx + 2, false], [s.bottom + 1, s.cx - text.length - 1, false], [arrow, t.cx + 2, false], [arrow, t.cx - text.length - 1, false]]
            : [[arrow, t.cx + 2, false], [arrow, t.cx - text.length - 1, false], [s.bottom + 1, s.cx + 2, false]],
      })
  }

  const isBlockedOn = (side: Side, s: Pill) =>
    [...pills.values()].some(p => p.row === s.row && (side === 'left' ? p.x1 < s.x0 : p.x0 > s.x1))

  // Lanes: out of the pill's side (or from below it), along the target's lane, in beside the target's ▼.
  const drawLanes = (list: Edge[], side: 'left' | 'right') => {
    const { at } = side === 'left' ? left : right
    const isL = side === 'left'
    for (const e of currentLast(list)) {
      const s = pills.get(e.from)!
      const t = pills.get(e.to)!
      const { lane, color: base } = at.get(e.to)!
      const color = colorOf(e, base)
      const x = isL ? leftLaneX(lane) : rightLaneX(lane)
      const isUp = t.row <= s.row
      // Going up, the nearest lane takes the pill's own row; going down, the farthest: they never cross.
      const siblings = list
        .filter(o => o.from === e.from)
        .sort((p, q) => (at.get(p.to)!.lane - at.get(q.to)!.lane) * (isUp ? 1 : -1))
      const isBlocked = isBlockedOn(side, s)
      const isBelow = isBlocked || siblings.indexOf(e) > 0
      g.owner = e.to
      // past a neighbour's own line down, one row lower, so that it reads as a crossing
      const out = isBelow ? s.bottom + (isBlocked ? 2 : 1) : s.row
      const sx = isBelow ? (isL ? s.x0 + 1 : s.x1 - 1) : isL ? s.x0 - 1 : s.x1 + 1
      const entry = t.row - 1
      const tx = t.cx + (isL ? -1 : 1)
      g.hline(out, sx, x, color)
      g.add(out, sx, isBelow ? U : isL ? R : L, color) // the line touches the pill
      if (out > s.bottom + 1) g.vline(sx, s.bottom + 1, out, color)
      g.vline(x, out, entry, color)
      g.hline(entry, x, tx, color)
      g.put(entry, tx, isL ? '▶' : '◀', { color })
      const text = labelOf(e)
      if (!text) continue
      const nearPill = isL ? s.x0 - 2 - text.length : s.x1 + 3
      const tries: Pending['tries'] = [[out, nearPill, true], [out + 1, nearPill, false]]
      const step = isL ? -1 : 1
      for (let c = nearPill + step; isL ? c > x + 1 : c + text.length < x - 1; c += step) tries.push([out, c, true])
      const dir = isUp ? -1 : 1
      for (let r = out + dir; r !== entry; r += dir) tries.push([r, isL ? x - text.length - 1 : x + 2, false])
      pending.push({ text, color, tries })
    }
  }
  drawLanes(leftEdges, 'left')
  drawLanes(rightEdges, 'right')

  // Pills over the lines, then labels into free cells.
  for (const p of pills.values()) {
    const node = data.nodes[p.id]
    const isCurrent = p.id === highlight
    const progress = progressOf(p.id)
    const kindStyle = node ? KIND_STYLE[node.kind] : START_STYLE
    const st =
      p.id === START || !progress
        ? kindStyle
        : { current: CURRENT_STYLE, visited: VISITED_STYLE, ahead: AHEAD_STYLE }[progress]
    for (let i = 0; i < p.text.length; i++)
      g.put(p.row, p.x0 + i, p.text[i]!, { nodeId: p.id, bg: st.bg, color: st.fg, bold: isCurrent || undefined, isCurrent: isCurrent || undefined })
  }
  for (const [id, list] of Object.entries(chips)) {
    const p = pills.get(id)
    if (!p) continue
    const x0 = p.cx - Math.floor((chipBlockW(id) - 1) / 2)
    for (let k = 0; k < chipRows(id) * CHIP_COLS; k++) {
      const c = list[k]
      const st = c && CHIP_STYLE[c.status]
      const text = (c && st ? ` ${st.glyph} ${c.gate}` : '').padEnd(chipW)
      for (let i = 0; i < text.length && (list.length > 1 || k === 0); i++)
        g.put(p.row + 1 + Math.floor(k / CHIP_COLS), x0 + (k % CHIP_COLS) * chipW + i, text[i]!, { bg: CHIP_BG, color: st?.color, bold: c?.status === 'fail' || undefined })
    }
  }
  for (const { text, color, tries } of pending) {
    const spot = tries.find(([r, x, h]) => g.isFree(r, x, text.length, h))
    if (spot) g.label(spot[0], spot[1], text, color)
  }

  return { levels, backEdges, crossings: g.crossings, ...toRows(g) }
}

/** Grid → rows of merged segments, with empty columns on both sides trimmed. */
function toRows(g: Grid): { rows: Segment[][]; width: number } {
  const glyph = (c: Cell) => c.ch ?? (c.mask ? BOX[c.mask] ?? '┼' : ' ')
  const used = (c: Cell) => glyph(c) !== ' ' || !!c.seg?.bg
  let lo = g.w
  let hi = -1
  for (const r of g.cells)
    r.forEach((c, x) => {
      if (used(c)) {
        lo = Math.min(lo, x)
        hi = Math.max(hi, x)
      }
    })
  if (hi < 0) return { rows: [], width: 0 }
  const rows = g.cells.map(r => {
    const out: Segment[] = []
    let end = hi
    while (end >= lo && !used(r[end]!)) end--
    for (let x = lo; x <= end; x++) {
      const c = r[x]!
      const ch = glyph(c)
      const style: Omit<Segment, 'text'> = c.seg
        ? c.seg
        : c.isLabel
          ? { color: c.color }
          : ch === ' '
            ? {}
            : { color: c.color ?? LINE_COLOR }
      const prev = out[out.length - 1]
      const { text: _t, ...prevStyle } = prev ?? { text: '' }
      if (prev && JSON.stringify(prevStyle) === JSON.stringify(style)) prev.text += ch
      else out.push({ text: ch, ...style })
    }
    return out
  })
  while (rows.length && !rows.at(-1)!.length) rows.pop()
  return { rows, width: hi - lo + 1 }
}

/** A text split so that every symbol outside ASCII and line drawing stands alone. */
export const cellRuns = (text: string): string[] => text.match(/[\x20-\x7e\u00a0-\u00ff\u2500-\u257f]+|[^]/gu) ?? []

/** Plain text of the rows (tests, previews). */
export const rowsToText = (rows: Segment[][]) => rows.map(r => r.map(s => s.text).join('')).join('\n')

// ── text views ──────────────────────────────────────────────────────────────────────────────────

/** Nodes in level order, each with its outgoing edges: the Steps view. */
export function steps(data: LoopExport, flowId: string): Array<{ id: string; level: number; next: Edge[] }> {
  if (!data.flows[flowId]) return []
  const flow = reachable(data.flows[flowId]!)
  const { levels } = levelsOf(flow)
  const edges = flowEdges(flow)
  return flow.nodes
    .map((id, i) => ({ id, i, level: levels[id] ?? 0, next: edges.filter(e => e.from === id) }))
    .sort((a, b) => a.level - b.level || a.i - b.i)
    .map(({ id, level, next }) => ({ id, level, next }))
}

const mid = (id: string) => id.replace(/[^A-Za-z0-9_]/g, '_')
const q = (s: string) => s.replace(/"/g, '#quot;')

/** A Mermaid flowchart of one flow, coloured by kind. */
export function toMermaid(data: LoopExport, flowId: string): string {
  if (!data.flows[flowId]) return ''
  const flow = reachable(data.flows[flowId]!)
  const lines = ['flowchart TD', '  start(("Start"))']
  for (const id of flow.nodes) {
    const node = data.nodes[id]
    lines.push(`  ${mid(id)}["${q(node?.label ?? id)}"]:::${node?.kind ?? 'lead'}`)
  }
  lines.push(`  start --> ${mid(flow.start)}`)
  for (const e of flowEdges(flow)) lines.push(`  ${mid(e.from)} -->${e.label ? `|"${q(e.label)}"|` : ''} ${mid(e.to)}`)
  for (const [kind, st] of Object.entries(KIND_STYLE)) lines.push(`  classDef ${kind} fill:${st.bg},color:${st.fg}`)
  return `${lines.join('\n')}\n`
}
