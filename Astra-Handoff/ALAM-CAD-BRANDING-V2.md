# ALAM CAD green identity: next source build

**Status:** implemented in the fork. Local source/asset acceptance: 12 verification groups passed. The already installed Windows candidate, its shortcut, and any currently open editor were **not** changed. This report does not claim that a new Windows binary was linked, a Linux bundle launched, or the macOS app signed.

## What now changes for the person using it

- Project manager and first-run welcome identify ALAM CAD. Launcher names and the welcome heading pick an accessible forest-green or mint accent on light/dark backgrounds. Medium-contrast/custom backgrounds fall back to black or white when neither brand colour reaches 4.5:1. The same rule was checked over all 256 grayscale backgrounds. Shared toolbars and active dock captions use green highlights, with a Windows high-contrast fallback. The Help/About action and project-manager guidance identify ALAM CAD. System controls and OS chrome are not repainted globally.
- The schematic, PCB, symbol, footprint, Gerber, calculator, drawing-sheet, 3D, and library browser identities are branded in window title and/or About sources. The main board/schematic titles retain the document name, dirty state and translated tool role. The About description identifies ALAM CAD as an independent KiCad-based application, and links/credits for upstream remain labeled. No engineering algorithms were rebranded as separate inventions.
- The optional Windows shell-previews prompt now explicitly names **ALAM CAD File Explorer Previews** and distinguishes thumbnail registration from the in-app 3D viewer and from installing component models. This is a wording change only: it does not modify a registry, auto-approve preview setup, or mask a failing GUI test.
- Upstream version notifications and their wizard/preferences labels now explicitly say **upstream KiCad**, not “your ALAM CAD update”. This does not introduce a new updater, repoint downloads, change update preferences, or alter network behavior.
- Windows executable/DLL version resources, Linux desktop entry display names and AppStream, and macOS display-name templates identify ALAM CAD. Linux metadata identifies the fork's website/source and no longer presents upstream screenshots or bug/donation links as belonging to this fork.

## Icons and splash

[Original mark](../resources/alam-brand/mark.svg) · [splash preview](../resources/bitmaps_png/png/splash.png). Both splash variants combine an original generated PCB macro background with vector-drawn lettering, not a font download. Eleven different tool glyphs share one green visual family. On the manager's icon, two hollow terminal pads form the feet of the circuit-shaped A. Document/file-type icons remain independent of application branding, so design files retain their familiar associations.

**408 assets:** 294 PNG, 93 SVG, 10 multi-resolution Windows ICO, 9 macOS ICNS, 2 legacy XPM. Regular, small, dark/light, nightly and system launcher art is baked into the *existing* resource keys. Normal builds already use the PNGs in `resources/images.tar.gz`, Windows RC icon references, Linux hicolor install and macOS bundle staging. There is no runtime dependency on the artwork maintainer tooling.

**Do not transplant only the C++ source.** The package build must include the binary assets and the new `include/alam_cad_branding.h`; the runnable v1 binary does not acquire these via MCP. The [complete path manifest](ALAM-CAD-BRANDING-V2-FILES.json) lists all files for this pass; [asset digests](../resources/alam-brand/art-sha256.json) identify all 408 baked sources/outputs. `pcbnew/pcb_edit_frame.cpp` also contains independently owned native editing changes; merge its reviewed hunks from the same integrated checkpoint.

## Verification and limits

Run from the repository root:

```text
python -I -B resources/alam-brand/verify.py
```

All twelve checks passed on the connected Windows machine. Checks include all 408 file hashes, SVG parser/title, distinct tool identities, all 294 PNG streams/dimensions, all 70 embedded Windows icon images and all 99 ICNS chunks, compatibility launcher commands, AppStream attribution and license, platform display names, and accessible foreground selection. The regenerated 620 × 300 splash was visually inspected. These are source/asset tests, not a visual assessment of an installed v2. The wider regression results on the original candidate apply to that earlier binary only.

The historical `.kicad_*` formats, extension handlers, library syntax, IPC schemas/field names, named component IDs, OS bundle IDs, command-line basenames and original engineering colour semantics remain unchanged by this work. No system theme, user settings, saved board, component library or OS registration was edited. A shared bundle ID/executable name intentionally **does not** establish conflict-free side-by-side installation with upstream KiCad. Source copyright, license, contributors and upstream help remain; the full third-party license bundle must accompany published binaries.

**Remaining acceptance:** fresh Windows package displaying correct installed file/taskbar and both editor titles, runtime launch on native Linux/macOS if claimed, dark/light and high-DPI GUI inspection, checking model-provisioning diagnostics separately from the logo. OS titlebar chrome, external installers not in this repo, engineering layer/DRC colors, upstream reference documentation, compatibility IDs, and existing third-party icons are not all replaced. “Fully rebranded” must not mean removing legally or technically meaningful references to KiCad.
