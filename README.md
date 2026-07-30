# Per-app reclaim simulator

This repository will compare application-level memory reclaim policies by replaying
mobile application launch traces. The project is currently at the initial scaffold
stage: it contains development tooling and smoke tests, but no simulation model,
policy implementation, LSApp parser, or event visualizer yet.

## Development environment

[Nix](https://nixos.org/) with flakes enabled is the only host prerequisite. Enter
the reproducible development shell and install the JavaScript dependencies:

```sh
nix develop
npm install
```

The shell provides Python 3.12, Node.js, and all Python development dependencies.
Python imports resolve directly from the repository while the shell is active.

## Checks

Run the Python checks from the repository root:

```sh
ruff format --check simulator
ruff check simulator
mypy simulator
pytest
```

Run the TypeScript checks and smoke test with:

```sh
npm run format:check
npm run lint
npm run typecheck
npm test
npm run build
```

To start the Vite development server:

```sh
npm run dev
```

The development URL is printed by Vite, normally `http://localhost:5173`.

## Layout

- `simulator/`: Python package and Python tests
- `web/`: strict-mode vanilla TypeScript/Vite application
- `flake.nix`: reproducible Python and Node.js development environment

Simulation, workload, policy, event logging, and visualization modules will be
introduced separately in later milestones.
