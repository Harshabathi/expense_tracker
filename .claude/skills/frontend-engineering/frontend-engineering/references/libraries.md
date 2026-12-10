# Libraries and tooling

The rule is to **use what the project has**. This file helps when the project has no tool for a job, or for greenfield work. Every entry is an option, not a requirement. Before adding anything, check whether the project, the framework or the browser already covers it, and whether the project's rules forbid new dependencies (some do, for example "vanilla JS only" or "no npm").

If you add a dependency, give the reason in one line in the report, and use the project's package manager (look at the lockfile: `pnpm-lock.yaml`, `yarn.lock`, `bun.lockb`, `package-lock.json`).

## Contents
1. If the project already has a UI system
2. React ecosystem options
3. Other frameworks
4. Server-rendered and no-build projects
5. Greenfield defaults

## 1. If the project already has a UI system

- **Component library** (MUI, Chakra, Mantine, Ant, Vuetify, PrimeVue, Angular Material): use its components and theme. Don't add shadcn or Radix alongside it.
- **shadcn/ui present** (`components.json`): add missing components with the project's shadcn CLI setup, then adjust them to the project's tokens. Extend existing `components/ui/*` variants rather than forking them.
- **Custom design system:** use it, and extend it in its own style.
- **Tailwind present:** use the theme's tokens (`bg-background`, `text-muted-foreground` or the project's names), and avoid arbitrary values like `p-[13px]`. Use the existing `cn()` helper for conditional classes.

## 2. React ecosystem options

Use these only when the project lacks a tool and the task really needs one:

| Need | Options | Notes |
|---|---|---|
| Styling | Tailwind CSS | Utility-first; pairs with shadcn/ui. |
| Components | shadcn/ui, built on Radix | Copied into the repo; you own and restyle them. |
| Accessible primitives | Radix UI, React Aria, Headless UI | For dialogs, menus, popovers, tabs, comboboxes. Don't hand-roll these. |
| Icons | Lucide | One icon set per project; don't mix sets. |
| Animation | Motion (formerly Framer Motion) | Only for interactions CSS can't do well (layout and shared-element transitions, gestures). CSS transitions cover most cases. |
| Forms | React Hook Form + Zod | Worth it for multi-field forms with validation; overkill for a single search box. |
| Server data | TanStack Query, SWR | Caching, refetching, mutations. Skip if the framework's loaders already handle data. |
| Client state | Zustand, or Context | Only for truly shared client state. |
| Tables | TanStack Table | Headless; style with the project's tokens. |
| Charts | Recharts, visx, ECharts | Lazy-load them. Follow the project's chart colors. |
| Dates | date-fns, or `Intl.DateTimeFormat` | `Intl` is often enough. |
| Toasts | Sonner | Or the component library's toast. |

## 3. Other frameworks

- **Vue/Nuxt:** Reka UI (Radix-style primitives), shadcn-vue, VeeValidate + Zod, VueUse, Pinia, `@vueuse/motion`.
- **Svelte/SvelteKit:** Bits UI, shadcn-svelte, Superforms + Zod, built-in transitions.
- **Angular:** Angular CDK and Material, Reactive Forms, signals.
- **Solid:** Kobalte, Corvu.

## 4. Server-rendered and no-build projects

For Flask, Django, Rails or Laravel templates, or plain HTML:

- Keep work in the templating system. Don't add a SPA framework for one widget.
- Use native elements first: `<dialog>` for modals, `<details>`/`<summary>` for disclosure, native form validation plus server validation, `<input type="date">`, the Popover API where supported.
- Small vanilla JS modules (IIFE or `type="module"`), attached with `defer` or at the end of `body`. Use event delegation for dynamic lists.
- Use CSS custom properties for tokens and plain CSS for layout (grid, flex, `clamp()`, container queries).
- Use what the project already ships with: htmx, Alpine, Stimulus or Turbo if present. Don't add them if the project forbids new packages.
- Charts without npm: inline SVG built server-side, or CSS bars, for simple cases. If the project allows a CDN script, ask before adding one.

## 5. Greenfield defaults

When there really is no codebase and the user hasn't chosen:

- An app with routing and data: React with TypeScript, using Vite (SPA) or Next.js (needs SEO, server rendering or server-side API routes), plus Tailwind and shadcn/ui.
- A single static page or embed: semantic HTML, a CSS file with custom properties, and vanilla JS.

State the choice and the reason in one line, and keep the setup minimal: no auth, state library or test runner until the task needs them.
