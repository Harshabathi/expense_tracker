# Codebase reconnaissance

The aim is to learn the project's real conventions in a few minutes, so new code looks like it was written by the same team. Read code rather than guessing from file names.

## Contents
1. Universal first pass
2. Where to look, by framework
3. Styling system detection
4. Data, API and auth patterns
5. Monorepos
6. What to write down before coding

## 1. Universal first pass

1. Run `python scripts/detect_stack.py <root>` (the path is relative to this skill) for a summary.
2. Read `package.json` (or `composer.json`, `Gemfile`, `pyproject.toml` for server-rendered apps), focusing on dependencies and scripts. The scripts tell you how to lint, type-check, test and build.
3. Read the README, `CONTRIBUTING`, `CLAUDE.md`, `AGENTS.md`, `.cursorrules` or similar. They often state conventions directly.
4. List the source tree two or three levels deep (`find src -maxdepth 3 -type d`, or `ls -R` on a small tree).
5. Open two or three files most similar to the task: a comparable page, form or list. These are your templates.
6. Search for existing primitives before creating any: `grep -ril "export.*Button\|export.*Modal\|export.*Toast" src`, and look in `components/ui`, `shared`, `common`, `lib`, `utils`, `hooks`, `composables`.
7. Check lint, format and TypeScript config (`eslint.config.*`, `.eslintrc*`, `.prettierrc*`, `biome.json`, `tsconfig.json`) for strictness, path aliases (`@/…`) and import ordering.

## 2. Where to look, by framework

| Stack | Routing | Notes |
|---|---|---|
| Next.js (App Router) | `app/**/page.tsx`, `layout.tsx`, `loading.tsx`, `error.tsx` | Server components by default; `"use client"` only where interactivity is needed. Check for server actions and route handlers in `app/api`. |
| Next.js (Pages) | `pages/` | Data via `getServerSideProps`/`getStaticProps` or client fetching. |
| Remix / React Router 7 | `app/routes/` | Loaders and actions handle data. Don't add client fetching where a loader fits. |
| Vite + React | `src/main.tsx`, router config (`createBrowserRouter`, TanStack Router) | Check for TanStack Query, Zustand, Redux Toolkit. |
| Vue 3 / Nuxt | `src/router`, or Nuxt `pages/` | Note `<script setup>` vs the Options API, Pinia stores, composables in `composables/`, Nuxt auto-imports. |
| SvelteKit | `src/routes/+page.svelte`, `+page.ts`, `+page.server.ts` | Svelte 5 runes (`$state`, `$props`) vs Svelte 4 stores; check the version. |
| Angular | `app.routes.ts` or routing modules | Standalone vs NgModule components, signals vs RxJS, services for HTTP. |
| Astro | `src/pages/` | Islands; know which UI framework the components use. |
| Server-rendered (Rails, Django, Laravel, PHP) | Templates in `views/`, `templates/`, `resources/views` | Check for Hotwire/Stimulus, htmx, Alpine and Livewire. Keep work in the templating system. |
| Plain HTML/CSS/JS | Entry HTML files | Look for a build step, CSS methodology (BEM?) and any component pattern. |

## 3. Styling system detection

Find out which of these the project uses, and use only that:

- **Tailwind:** a `tailwind.config.*` file or `@import "tailwindcss"` / `@theme` in CSS (v4). Read the theme for custom colors, spacing and fonts. Check for a `cn()` / `clsx` / `tailwind-merge` helper.
- **shadcn/ui:** `components.json` and `components/ui/*`. These components are owned source code, so extend them in place and keep their variants.
- **CSS Modules:** `*.module.css` / `*.module.scss` next to components.
- **CSS-in-JS:** styled-components, Emotion, Stitches, vanilla-extract or Panda. Find the theme object.
- **Component library:** MUI, Chakra, Mantine, Ant Design, Vuetify, PrimeVue, Angular Material and similar. Use its components and theme tokens; don't restyle them with raw CSS.
- **Plain CSS / Sass:** look for a variables or tokens file (`_variables.scss`, `:root { --… }`).

Wherever the design tokens live (CSS variables, a Tailwind theme, a theme object), new UI should consume them. Raw hex values and arbitrary pixel spacing scattered through components are a sign the design system is being bypassed.

## 4. Data, API and auth patterns

- Find the API client: `lib/api`, `services/`, `api/`, a configured axios or ky instance, generated clients (OpenAPI, tRPC, GraphQL codegen). New calls should go through it.
- Find out how the project handles loading and error. Is there a shared `<Spinner>`, `<ErrorState>`, toast system or error boundary?
- Look for request and response types: shared types, Zod schemas, generated types.
- For auth, note how the current user is read (context, store, session hook, server session) and how protected routes are guarded. Reuse that pattern.
- Check environment variables: `.env.example`, `NEXT_PUBLIC_` / `VITE_` / `PUBLIC_` prefixes. Anything with a public prefix ships to the browser.

## 5. Monorepos

`pnpm-workspace.yaml`, `turbo.json`, `nx.json` or a `workspaces` field in `package.json` means the repo has several packages. Find the app you're working in and any shared `ui` or `design-system` package. Shared components belong there only if other apps should use them.

## 6. What to write down before coding

Keep a short mental (or scratch) note of:

- The framework and version, the language and its strictness.
- The styling approach, the token source, and the existing primitives to reuse.
- Routing, the data-fetching and state patterns, and the API client.
- The lint, type-check, test and build commands.
- The template files you're mirroring.

If any of these is unclear after a reasonable look, say so in the plan rather than guessing silently.
