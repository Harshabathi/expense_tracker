#!/usr/bin/env python3
"""Summarize a project's frontend stack from manifests and config files.

Usage: python detect_stack.py [project-root]

Reads files only (no network, no installs). Prints framework, language,
styling, UI libraries, data/state tools, testing/linting, package manager,
project instruction files, and useful npm scripts. Treat the output as a
starting point for reading the code, not a substitute for it.
"""
import json
import re
import sys
from pathlib import Path

SKIP_DIRS = {"node_modules", ".git", "dist", "build", ".next", ".nuxt", ".svelte-kit",
             "venv", ".venv", "__pycache__", "vendor", "coverage", ".turbo"}

# dependency name (or prefix ending in '/') -> (category, label)
JS_DEPS = {
    "next": ("framework", "Next.js"), "react": ("framework", "React"),
    "@remix-run/react": ("framework", "Remix"), "react-router": ("routing", "React Router"),
    "react-router-dom": ("routing", "React Router"), "@tanstack/react-router": ("routing", "TanStack Router"),
    "vue": ("framework", "Vue"), "nuxt": ("framework", "Nuxt"), "svelte": ("framework", "Svelte"),
    "@sveltejs/kit": ("framework", "SvelteKit"), "@angular/core": ("framework", "Angular"),
    "solid-js": ("framework", "Solid"), "astro": ("framework", "Astro"), "preact": ("framework", "Preact"),
    "htmx.org": ("framework", "htmx"), "alpinejs": ("framework", "Alpine.js"),
    "@hotwired/stimulus": ("framework", "Stimulus"), "@hotwired/turbo": ("framework", "Turbo"),
    "vite": ("build", "Vite"), "webpack": ("build", "webpack"), "typescript": ("language", "TypeScript"),
    "tailwindcss": ("styling", "Tailwind CSS"), "styled-components": ("styling", "styled-components"),
    "@emotion/react": ("styling", "Emotion"), "sass": ("styling", "Sass"),
    "@vanilla-extract/css": ("styling", "vanilla-extract"), "@pandacss/dev": ("styling", "Panda CSS"),
    "@mui/material": ("ui", "MUI"), "@chakra-ui/react": ("ui", "Chakra UI"), "@mantine/core": ("ui", "Mantine"),
    "antd": ("ui", "Ant Design"), "vuetify": ("ui", "Vuetify"), "primevue": ("ui", "PrimeVue"),
    "@angular/material": ("ui", "Angular Material"), "@radix-ui/": ("ui", "Radix UI"),
    "@headlessui/react": ("ui", "Headless UI"), "react-aria-components": ("ui", "React Aria"),
    "reka-ui": ("ui", "Reka UI"), "bits-ui": ("ui", "Bits UI"),
    "lucide-react": ("icons", "Lucide"), "lucide-vue-next": ("icons", "Lucide"),
    "@heroicons/react": ("icons", "Heroicons"), "react-icons": ("icons", "react-icons"),
    "framer-motion": ("motion", "Framer Motion"), "motion": ("motion", "Motion"),
    "@tanstack/react-query": ("data", "TanStack Query"), "@tanstack/vue-query": ("data", "TanStack Query"),
    "swr": ("data", "SWR"), "axios": ("data", "axios"), "@trpc/client": ("data", "tRPC"),
    "@apollo/client": ("data", "Apollo GraphQL"), "urql": ("data", "urql"),
    "zustand": ("state", "Zustand"), "@reduxjs/toolkit": ("state", "Redux Toolkit"),
    "jotai": ("state", "Jotai"), "pinia": ("state", "Pinia"), "mobx": ("state", "MobX"),
    "react-hook-form": ("forms", "React Hook Form"), "zod": ("forms", "Zod"), "yup": ("forms", "Yup"),
    "vee-validate": ("forms", "VeeValidate"), "formik": ("forms", "Formik"),
    "next-auth": ("auth", "NextAuth/Auth.js"), "@clerk/nextjs": ("auth", "Clerk"),
    "@supabase/supabase-js": ("auth", "Supabase"), "firebase": ("auth", "Firebase"),
    "vitest": ("testing", "Vitest"), "jest": ("testing", "Jest"),
    "@testing-library/react": ("testing", "Testing Library"), "@playwright/test": ("testing", "Playwright"),
    "cypress": ("testing", "Cypress"), "eslint": ("lint", "ESLint"), "prettier": ("lint", "Prettier"),
    "@biomejs/biome": ("lint", "Biome"), "stylelint": ("lint", "Stylelint"),
    "recharts": ("charts", "Recharts"), "chart.js": ("charts", "Chart.js"), "echarts": ("charts", "ECharts"),
}

PY_DEPS = {
    "flask": ("framework", "Flask (Jinja templates)"), "django": ("framework", "Django (templates)"),
    "fastapi": ("framework", "FastAPI"), "jinja2": ("framework", "Jinja2"),
    "pytest": ("testing", "pytest"), "pytest-flask": ("testing", "pytest-flask"),
    "ruff": ("lint", "Ruff"), "flake8": ("lint", "flake8"), "black": ("lint", "Black"),
    "django-htmx": ("framework", "htmx"),
}

INSTRUCTION_FILES = ["CLAUDE.md", "AGENTS.md", "CONTRIBUTING.md", ".cursorrules",
                     ".github/copilot-instructions.md", "README.md"]


def walk(root, max_depth=4):
    root = Path(root)
    stack = [(root, 0)]
    while stack:
        d, depth = stack.pop()
        try:
            entries = list(d.iterdir())
        except OSError:
            continue
        for e in entries:
            if e.is_dir():
                if e.name not in SKIP_DIRS and depth < max_depth:
                    stack.append((e, depth + 1))
            else:
                yield e


def add(found, cat, label):
    found.setdefault(cat, [])
    if label not in found[cat]:
        found[cat].append(label)


def scan_package_json(path, found, scripts):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    deps = {}
    for key in ("dependencies", "devDependencies", "peerDependencies"):
        deps.update(data.get(key) or {})
    for name, version in deps.items():
        for key, (cat, label) in JS_DEPS.items():
            if name == key or (key.endswith("/") and name.startswith(key)):
                ver = str(version).lstrip("^~>=") if not key.endswith("/") else ""
                add(found, cat, f"{label} {ver}".strip())
    for k, v in (data.get("scripts") or {}).items():
        if re.search(r"lint|type|check|test|build|dev|format|e2e", k):
            scripts[f"{path.parent.name}:{k}" if scripts.get("_multi") else k] = v
    if data.get("workspaces"):
        add(found, "monorepo", "npm/yarn workspaces")


def scan_requirements(path, found):
    try:
        text = path.read_text(encoding="utf-8").lower()
    except OSError:
        return
    for line in text.splitlines():
        name = re.split(r"[=<>~!\[; ]", line.strip(), maxsplit=1)[0]
        if name in PY_DEPS:
            cat, label = PY_DEPS[name]
            ver = re.search(r"==\s*([\w.]+)", line)
            add(found, cat, f"{label} {ver.group(1)}" if ver else label)


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    if not root.is_dir():
        sys.exit(f"Not a directory: {root}")

    found, scripts, notes = {}, {}, []
    files = list(walk(root))
    names = {f.name for f in files}
    rel = [f.relative_to(root).as_posix() for f in files]

    pkgs = [f for f in files if f.name == "package.json"]
    if len(pkgs) > 1:
        scripts["_multi"] = True
    for p in pkgs:
        scan_package_json(p, found, scripts)
    scripts.pop("_multi", None)
    for f in files:
        if f.name in ("requirements.txt", "pyproject.toml", "Pipfile"):
            scan_requirements(f, found)
    if "Gemfile" in names:
        add(found, "framework", "Ruby (check Gemfile for Rails/Hotwire)")
    if "composer.json" in names:
        add(found, "framework", "PHP (check composer.json for Laravel/Livewire)")

    # Config-file signals
    checks = [
        (r"(^|/)tailwind\.config\.", "styling", "Tailwind config"),
        (r"(^|/)components\.json$", "ui", "shadcn/ui (components.json)"),
        (r"(^|/)tsconfig\.json$", "language", "TypeScript (tsconfig.json)"),
        (r"\.module\.s?css$", "styling", "CSS Modules"),
        (r"\.scss$", "styling", "Sass/SCSS files"),
        (r"(^|/)(pnpm-workspace\.yaml|turbo\.json|nx\.json|lerna\.json)$", "monorepo", "monorepo config"),
        (r"(^|/)(eslint\.config\.\w+|\.eslintrc(\.\w+)?)$", "lint", "ESLint config"),
        (r"(^|/)(\.prettierrc(\.\w+)?|prettier\.config\.\w+)$", "lint", "Prettier config"),
        (r"(^|/)biome\.jsonc?$", "lint", "Biome config"),
        (r"(^|/)playwright\.config\.", "testing", "Playwright config"),
        (r"(^|/)cypress\.config\.", "testing", "Cypress config"),
    ]
    for pattern, cat, label in checks:
        if any(re.search(pattern, r) for r in rel):
            add(found, cat, label)

    templates = [r for r in rel if re.search(r"(^|/)templates/.*\.html$", r)]
    if templates:
        add(found, "framework", f"server templates ({len(templates)} files in templates/)")
    css = [r for r in rel if r.endswith(".css")]
    js = [r for r in rel if re.search(r"\.(m?js|jsx|ts|tsx|vue|svelte)$", r)]
    if css and not any(k in found.get("styling", []) for k in ("Tailwind CSS",)):
        tokens = []
        for r in css[:20]:
            try:
                text = (root / r).read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if ":root" in text and "--" in text:
                tokens.append(r)
        add(found, "styling", f"plain CSS ({len(css)} files)")
        if tokens:
            add(found, "styling", "CSS custom-property tokens in " + ", ".join(tokens))
    if not pkgs and js:
        notes.append("No package.json: JS is likely vanilla / no build step.")

    # Breakpoints in CSS
    bps = set()
    for r in css[:40]:
        try:
            text = (root / r).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        bps.update(re.findall(r"@media[^{]*\((?:max|min)-width:\s*([\d.]+(?:px|rem|em))", text))
    if bps:
        add(found, "breakpoints", ", ".join(sorted(bps, key=lambda s: float(re.sub(r"[a-z]", "", s)))))

    # Package manager
    for lock, pm in (("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn"), ("bun.lockb", "bun"),
                     ("bun.lock", "bun"), ("package-lock.json", "npm")):
        if lock in names:
            add(found, "package manager", pm)

    instr = [p for p in INSTRUCTION_FILES if (root / p).exists()]
    for d in (".claude/specs", ".claude/commands", "docs"):
        if (root / d).is_dir():
            instr.append(d + "/")

    print(f"Project: {root}")
    order = ["framework", "language", "build", "routing", "styling", "breakpoints", "ui", "icons",
             "motion", "data", "state", "forms", "auth", "charts", "testing", "lint",
             "package manager", "monorepo"]
    if not found:
        print("  No recognizable frontend stack found.")
    for cat in order:
        if cat in found:
            print(f"  {cat:16} {'; '.join(found[cat])}")
    if scripts:
        print("  scripts:")
        for k, v in scripts.items():
            print(f"    {k}: {v}")
    if instr:
        print("  project instructions (read these, they override defaults): " + ", ".join(instr))
    for n in notes:
        print("  note: " + n)


if __name__ == "__main__":
    main()
