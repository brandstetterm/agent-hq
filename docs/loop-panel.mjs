// Draws docs/img/loop-panel.png's source: the panel's own layout with an example topic, as HTML on stdout.
// node --experimental-strip-types docs/loop-panel.mjs > loop-panel.html   (Node >= 22.15), then screenshot it at 1280 px.
import { execFileSync } from 'node:child_process'
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs'
import { registerHooks } from 'node:module'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

registerHooks({ resolve: (s, c, next) => next(/^\.\.?\/\w+$/.test(s) ? `${s}.ts` : s, c) })
const root = new URL('..', import.meta.url).pathname
const { layoutFlow, loopText } = await import(`${root}plugins/loop-panel/hooks/layout.ts`)
const { chipsFor, prChips } = await import(`${root}plugins/loop-panel/hooks/gates.ts`)

const shop = mkdtempSync(join(tmpdir(), 'shop-'))
mkdirSync(join(shop, '.agent-hq'))
writeFileSync(join(shop, '.agent-hq/profile.toml'), '[project]\nname = "Acme Shop"\nowner = "Alex"\n[work]\nroot = "notes"\n')
const data = JSON.parse(execFileSync('python3', [`${root}plugins/agent-hq/scripts/loop.py`, 'export'], { cwd: shop, encoding: 'utf8' }))

const path = ['intake', 'research', 'decision', 'design', 'tests', 'implement', 'gates', 'implement', 'gates', 'review', 'implement', 'gates']
const r = (gate, status, more) => ({ gate, status, when: 'wp', ...more })
const run = { wt: 'B-014-wp01', kind: 'gates', head: '3f2a9c1', at: '1', state: 'running', stale: false,
  results: [r('types', 'pass'), r('eslint', 'pass'), r('tests', 'running'), r('mutation', 'pending')] }
const topic = { topic: 'B-014', flow: 'feature', node: 'gates', history: path.map(node => ({ node, at: '' })), gates: [run] }
for (const n of path) if (!data.nodes[n]) throw new Error(`no step ${n}`)

const { rows } = layoutFlow(data, 'feature', { highlight: 'gates', path, chips: { gates: chipsFor('gates', topic), pr: prChips(topic) } })
const esc = s => s.replace(/&/g, '&amp;').replace(/</g, '&lt;')
const cell = s => `<span style="${s.color ? `color:${s.color};` : ''}${s.bg ? `background:${s.bg};` : ''}${s.bold ? 'font-weight:700' : ''}">${[...s.text].map(c => `<i>${esc(c)}</i>`).join('')}</span>`
console.log(`<!doctype html><meta charset="utf-8"><title>Loop panel</title><style>
body{margin:0;background:#0d1117;color:#e6edf3;display:flex;justify-content:center;width:1280px;padding:32px 0;font:15px/20px "JetBrains Mono",Menlo,monospace}
p{margin:0 0 18px;text-align:center}b{color:#facc15}div{height:20px;white-space:pre}i{font-style:normal;display:inline-block;width:9px;height:20px;text-align:center;overflow:visible;vertical-align:top}span{display:inline-block;height:20px}
</style><main><p><b>B-014 @ Gates</b> · feature · ${loopText(data.flows.feature, path)}</p>${rows.map(x => `<div>${x.map(cell).join('')}</div>`).join('')}</main>`)
