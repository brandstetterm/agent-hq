---
name: react
description: React UI layer for TypeScript repos with any bundler (Vite, webpack, Rsbuild, Next.js, …) — component structure, Testing Library rules, design-system tokens, accessibility (WCAG 2.2 AA), light/dark mode, UI-check mode, dev server and React pitfalls. Builds on `stack-typescript:typescript` (load that first); `stack-nextjs:nextjs` builds on this one. Loaded by agent-hq roles (implementer, test-writer, reviewer, ui-verifier, pr-shepherd, archivist) when their brief names it.
---

# Stack: React (UI layer)

**Builds on `stack-typescript:typescript` — load it first.** Its rules, toolchain table (`<pm>`, `<x>`), gates,
worktree and pitfalls all apply; this skill only adds the React UI layer. **The repo's own rule files** (profile
`repos[].rules`) win where they are more specific or differ. Placeholders as in the base skill (`<wt>`, `<git root>`,
`<base>`, `<port>`).

## Coding conventions
- **Components:** function components only, one exported component per file (small private helpers may stay). Props
  are a named `type <Name>Props`; no `React.FC`. Variants of a component are a discriminated union of props, not a pile
  of optional booleans. Keep components small: lift data loading and logic into hooks, keep rendering declarative.
- **Hooks:** follow the rules of hooks; custom hooks start with `use` and return a typed object or tuple (`as const`).
  Effects only for synchronizing with external systems (subscriptions, DOM APIs, network the repo does not route
  through a data library) — never to derive state from props/state (compute during render) or to react to events
  (do it in the handler). Every effect with a subscription, timer or request returns a cleanup.
- **State:** the closest owner wins; lift only as far as needed. Use the repo's state and data-fetching libraries
  (e.g. a store, SWR, React Query) — never introduce a second one. Server data is not copied into local state.
- **Lists:** stable keys from the data (`id`), never array indexes for lists that reorder, filter or insert.
- **Memoization** (`useMemo`, `useCallback`, `memo`) only where the repo's rules, a React Compiler setup or a measured
  problem call for it.
- **Events:** type handlers with React's event types (`React.ChangeEvent<HTMLInputElement>`); no `any` events.
- **Reuse before writing:** search the repo's shared UI and hook folders first; extend an existing component instead
  of forking it. No new abstraction without a second user.
- **Design system and styling:** use the design system's components and tokens (colors, spacing, radii, typography,
  shadows); never raw hex/rgb values or ad-hoc pixel spacing where a token exists. Use the UI library's own
  props/variants instead of overriding its internals with CSS or deep selectors. Follow the repo's styling approach
  (CSS modules, utility classes, CSS-in-JS) — one per component.
- **Light/dark:** every color comes from a token or theme variable that has both modes; check new UI in both.
- **User-visible errors** go through the repo's error/notification layer (toast, inline error, error boundary), never
  `console.error` alone. Loading, empty and error states are part of every data-driven view.
- **Accessibility (WCAG 2.2 AA basics):**
  - Semantic elements first (`button`, `a`, `nav`, `main`, headings in order); no clickable `div`.
  - Every input has a label; icon-only buttons have an accessible name (`aria-label`); images have `alt` (empty for
    decoration).
  - Full keyboard reachability, a visible focus indicator, focus moved into and restored from dialogs/menus.
  - Text contrast ≥ 4.5:1 (3:1 for large text and UI component boundaries), in both light and dark mode.
  - Target size ≥ 24×24 px; no information conveyed by color alone; respect `prefers-reduced-motion`.
  - Status changes that matter are announced (`role="status"` / `aria-live`), not only shown.

## Testing
- **Testing Library** (`@testing-library/react`) on top of the base skill's runner; use the repo's render helper
  (providers, theme, router) instead of bare `render`.
- **Query like a user:** `getByRole` (with `name`) first, then `getByLabelText`, `getByText`; `getByTestId` only when
  nothing accessible exists. No `container.querySelector`.
- **Interact with `@testing-library/user-event`** (`const user = userEvent.setup(); await user.click(...)`), not
  `fireEvent`, unless an event user-event cannot produce.
- **Assert what the user sees** or what leaves the component (callbacks, requests). No snapshot, class-name, style or
  DOM-structure assertions; no testing of hook internals or component state.
- **Mocking:** mock boundaries (network, timers, browser APIs) and **your own child components** when testing a parent.
  Never mock the UI library, third-party component libraries or icon wrappers — render them for real. Chart/canvas
  libraries that cannot render in jsdom are the usual exception.
- Async UI: `findBy*` / `waitFor` instead of fixed waits; `waitForElementToBeRemoved` for loaders.
- Hooks: test through a component that uses them, or `renderHook` for reusable hooks.
- jsdom has no layout: positions, sizes, overflow and visual contrast belong to the ui-verifier in a real browser.

## Gates
As in `stack-typescript:typescript`, section Gates. Additionally at handoff: the integration tests of the affected
area when the WP changes page-level components, routing or global providers, and the production build
(`<pm> run build`) when the WP changes bundler config, routes or global styles.

## Worktree
As in `stack-typescript:typescript`, section Worktree.

## Dev server
- **Vite:** `<pm> run dev -- --port <port> --strictPort > "${TMPDIR:-/tmp}/dev-<port>.log" 2>&1 & echo $!`
  (pnpm/bun/yarn may drop the `--`). The default port is in `vite.config.*` (`server.port`, else 5173); `--strictPort`
  fails instead of silently moving to another port.
- **Other bundlers:** read the `dev`/`start` script in `package.json` and its config for the port flag or `PORT` env;
  same log-file-and-PID pattern.
- Env from the profile's `[devserver.env.<repo key>]`. If the app's auth needs a redirect URL, set it to the agent's
  port in the worktree's env file before starting (otherwise login breaks on any non-default port).
- Stop **only your own PID**; never `pkill`/`killall`; never `devserver.protected_ports`.
- **Cache cleanup:** after deleting temporary harness/repro pages, stop the server, delete the bundler cache
  (`node_modules/.vite`, or the folder the bundler uses), then restart.

**UI-check mode** (lead prepares it before the ui-verifier starts and names it in the brief):
- A separate worktree `<worktree.dir>/<ID>-uiv` on the WP branch, server started with the auth bypass/mock env from
  the profile's `ui_check` settings.
- Feature flags needed for the check are switched on by a **local patch** in the uiv worktree only; fixtures and mock
  data live there too. Never commit them, never put them on the WP branch.
- Mocked auth hides auth paths: if the WP touches auth, login or permission code, the lead puts that on the risk card
  and recommends a local run with real login.
- **ui-verifier hints:** check the design source (profile `ui_check.design_source`) at the same viewport; measure
  geometry with the browser (bounding boxes, computed styles), not by eye; screenshot light and dark mode; walk every
  state the WP adds (loading, empty, error, disabled, long text, narrow viewport); tab through new controls and note
  focus order and visible focus; read contrast of new colors from computed styles.

## Pre-PR review round
As in `stack-typescript:typescript` (its checklist), plus for UI diffs:
- No effect that derives state or reacts to an event; every subscription/timer/request effect cleans up.
- Stable keys; no new state duplicating server data or props.
- Tokens only, both color modes, design-system components reused.
- Accessible names, labels, keyboard path and focus handling for every new control.
- Tests query by role and use user-event; no snapshot/class assertions; own children mocked, UI library real.

## Known pitfalls
- **StrictMode double effects** in development: effects mount, clean up and mount again. A missing cleanup shows up as
  double requests or duplicated listeners — fix the cleanup, never remove StrictMode.
- **Stale closures:** a callback or interval captures old state. Use the functional updater (`setN(n => n + 1)`), list
  the dependency, or keep the latest value in a ref.
- **Effect dependency loops:** objects/arrays/functions created during render change every render; move them inside
  the effect, memoize them, or depend on primitives. Never silence `react-hooks/exhaustive-deps`.
- **Index keys** reuse DOM and state of the wrong row after reorder/filter → stable ids.
- **Race conditions** in fetch effects: ignore results of outdated requests (abort controller or an `ignore` flag).
- **State updates after unmount / during render** → warnings and loops; derive instead of `setState` in render.
- `act(...)` warnings in tests mean an un-awaited update: await the user-event call or use `findBy*`.
- jsdom lacks `matchMedia`, `ResizeObserver`, `IntersectionObserver`, `scrollIntoView` — use the repo's test setup
  stubs, do not add per-test copies.

## Entry points
- The mount point: `createRoot(...).render(...)` in `src/main.tsx` / `src/index.tsx` (Vite: `index.html` script tag).
- Router definitions (`createBrowserRouter`, `<Routes>`/`<Route>`, or a file-based `routes/` folder) — one route per screen.
- Top-level providers and layout components wrapped around the router (state, data fetching, auth).
