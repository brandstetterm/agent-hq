// agent-hq for OpenCode: passes tool calls to hooks/guard.py and the end of a turn to hooks/loop_stop.py, the same
// scripts Claude Code and Codex run. Written by `hq.py harness install opencode`.
// Fails open like the scripts: an error here never blocks a tool call.
import { spawn } from "node:child_process"

const ROOT = "__ROOT__"
const GUARDS = ["__GUARDS__"]
const TOOLS = { bash: "Bash", read: "Read" }

const ask = (script, args, input, cwd) =>
  new Promise((resolve) => {
    const p = spawn("python3", [script, ...args], { cwd, stdio: ["pipe", "pipe", "ignore"] })
    const timer = setTimeout(() => p.kill(), 15000)
    let out = ""
    p.stdout.on("data", (d) => (out += d))
    p.stdin.on("error", () => {})
    p.on("error", () => resolve(null))
    p.on("close", () => {
      clearTimeout(timer)
      try {
        resolve(JSON.parse(out))
      } catch {
        resolve(null)
      }
    })
    p.stdin.end(JSON.stringify(input))
  })

export const AgentHQ = async ({ client, directory }) => {
  const roles = new Map() // session -> agent that runs in it
  const nudged = new Set() // sessions sent on once: their next stop passes

  const toolInput = (tool, args) =>
    tool === "bash"
      ? { command: args.command }
      : { file_path: args.filePath, offset: args.offset ?? undefined, limit: args.limit ?? undefined }

  const turnEnded = async (id) => {
    if (nudged.delete(id)) return
    const session = (await client.session.get({ path: { id } })).data
    if (!session || session.parentID) return // a subagent reports to its lead
    const last = (await client.session.messages({ path: { id } })).data?.at(-1)
    if (last?.info?.role !== "assistant" || last.info.error) return // stopped by the owner or by an error
    const text = last.parts.filter((p) => p.type === "text").map((p) => p.text).join("\n")
    const answer = await ask(`${ROOT}/hooks/loop_stop.py`, [], { hook_event_name: "Stop", session_id: id, cwd: directory, last_assistant_message: text }, directory)
    if (answer?.decision !== "block") return
    nudged.add(id)
    await client.session.promptAsync({ path: { id }, body: { agent: last.info.mode, parts: [{ type: "text", text: answer.reason }] } })
  }

  return {
    "chat.message": async (input) => {
      if (input.agent) roles.set(input.sessionID, input.agent)
    },
    "shell.env": async (input, output) => {
      if (input.sessionID) output.env.AGENT_HQ_SESSION_ID = input.sessionID
    },
    "tool.execute.before": async (input, output) => {
      const tool = TOOLS[input.tool]
      if (!tool) return
      const role = roles.get(input.sessionID)
      const call = {
        hook_event_name: "PreToolUse",
        session_id: input.sessionID,
        cwd: output.args.workdir || directory,
        tool_name: tool,
        tool_input: toolInput(input.tool, output.args),
        agent_type: role,
      }
      for (const guard of GUARDS) {
        const decision = (await ask(guard, ["--harness", "opencode"], call, directory))?.hookSpecificOutput
        if (decision?.permissionDecision === "deny") throw new Error(decision.permissionDecisionReason)
      }
    },
    event: async ({ event }) => {
      if (event.type !== "session.idle") return
      try {
        await turnEnded(event.properties.sessionID)
      } catch {
        // the turn ends
      }
    },
  }
}
