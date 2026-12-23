# ALAM CAD

ALAM CAD is a KiCad-based electronics design application with a green interface, an MCP bridge for coding agents, and native schematic and PCB checks. This repository contains **both the editable application source and its Windows build system**. It is an independent fork, not an official KiCad release.

| What you want | Where to go |
| --- | --- |
| Current V2 source, including the branding-header fix | [`alam-cad-v2`](https://github.com/Omnicode786/alam-cad-windows-build/tree/alam-cad-v2) |
| Earlier stable source baseline | [`alam-cad-source`](https://github.com/Omnicode786/alam-cad-windows-build/tree/alam-cad-source) |
| Windows x64 build and verification | [V2 workflow](.github/workflows/windows-v2.yml) · [source lock](ci-v2/source-lock.json) · [workflow runs](https://github.com/Omnicode786/alam-cad-windows-build/actions/workflows/windows-v2.yml) |
| MCP code, edit contracts, diagnostics and examples | [ALAM CAD modules](https://github.com/Omnicode786/alam-cad-windows-build/tree/alam-cad-v2/alam-cad) · [capability and architecture guide](https://github.com/Omnicode786/alam-cad-windows-build/tree/alam-cad-v2/Astra-Handoff) |
| Four-layer reference PCB | [CircuitDeck-16 source and checks](https://github.com/Omnicode786/alam-cad-windows-build/tree/alam-cad-v2/alam-cad/benchmarks/alam-four-layer) |

## Clone on Ubuntu or Windows

A plain clone checks out this CI branch (`main`), not the application. For the **V2 application**, use:

```sh
git clone --branch alam-cad-v2 https://github.com/Omnicode786/alam-cad-windows-build.git alam-cad
cd alam-cad
git rev-parse HEAD
```

No account is required to clone. Avoid shallow clones: the source validator uses the preserved upstream tree. On Ubuntu, follow the [Ubuntu dependency and build guide](https://github.com/Omnicode786/alam-cad-windows-build/blob/alam-cad-v2/README-UBUNTU.md) **after cloning**. Its introductory clone example selects the older stable branch; keep your V2 checkout for V2. For the earlier stable version, use `--branch alam-cad-source` instead. Build Linux natively; the Windows archive is not a Linux executable. A successful Windows build is not evidence that the Linux GUI was tested.

## Reproduce or download the Windows candidate

The owner-triggered Windows workflow reads the app revision and tree from the lock in its *own workflow commit*. For [run #2](https://github.com/Omnicode786/alam-cad-windows-build/actions/runs/51364096944), see the [exact application source](https://github.com/Omnicode786/alam-cad-windows-build/tree/2e96aca73c6c306e298b89a2ffd540e86725e63c), [build scripts](https://github.com/Omnicode786/alam-cad-windows-build/tree/7b5d29a89a1c49c03e7c8287d5b08db5af05cfb4/ci-v2) and [lock](https://github.com/Omnicode786/alam-cad-windows-build/blob/7b5d29a89a1c49c03e7c8287d5b08db5af05cfb4/ci-v2/source-lock.json). To inspect these side by side in the clone above without changing its checked-out branch:

```sh
git worktree add --detach ../alam-cad-ci 7b5d29a89a1c49c03e7c8287d5b08db5af05cfb4
git show 2e96aca73c6c306e298b89a2ffd540e86725e63c:LICENSE.README
```

A run may upload an unsigned diagnostic candidate **before** verification finishes. Use the run page to check that **both** the build/native QA job and independent clean-Windows smoke job succeeded. Only then download that run's `ALAM-CAD-v2-win-x64-…` artifact (while retained), extract the **entire** portable package, and keep the executables with their runtime files. No installer, signing, or passing result is implied by the presence of an artifact.

## Upstream and licenses

ALAM CAD retains [KiCad upstream](https://gitlab.com/kicad/code/kicad) attribution. Most of the source is GPL-3.0-or-later; component, artwork and documentation licenses may differ. See the [full license text](https://github.com/Omnicode786/alam-cad-windows-build/blob/2e96aca73c6c306e298b89a2ffd540e86725e63c/LICENSE), [component notices](https://github.com/Omnicode786/alam-cad-windows-build/blob/2e96aca73c6c306e298b89a2ffd540e86725e63c/LICENSE.README), per-file headers and any bundled notices for the specific revision you distribute. Standard symbol, footprint and 3D model libraries have separate sources and licensing; see the Ubuntu guide for staging them. The included example boards are design and test references, not certification for fabrication.
