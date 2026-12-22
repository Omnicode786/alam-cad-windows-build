# ALAM CAD product artwork

The circuit-shaped A, lettering and editor glyphs were drawn for this fork. Forest green frames mark application identity, mint marks the tool glyph, and a trace ending in a pad is the common motif. The manager has an A; PCB has two routed traces; schematic has a resistor; 3D uses a wire-frame cube. They remain distinguishable without relying on colour alone. These are UI assets, not schematic or PCB colour definitions.

The original artwork, its generator and verification code are licensed under **GPL-3.0-or-later**. See the repository's [licensing overview](../../LICENSE.README) and [GPL text](../../LICENSE.GPLv3). Upstream format symbols, application/library identifiers and file type icons have deliberately not been re-identified as ALAM CAD inventions.

- [Primary mark](mark.svg) · [light splash](../bitmaps_png/png/splash.png) · [dark splash](../bitmaps_png/png/splash_dark.png).
- `python -I -B resources/alam-brand/verify.py` validates HTML-free SVG, PNG/ICO/ICNS structures, all asset hashes, app metadata and unchanged compatibility contracts. Standard library only.
- Artwork maintainers can run `python -B resources/alam-brand/generate.py` with Pillow and PySide6 (or PyQt5). The generator draws native-size artwork off-screen, without downloading fonts or artwork. The normal app build uses the committed resources; no new build-time dependency. `art-sha256.json` fingerprints raw binary bytes and canonical LF for text assets. When regenerating with a different rasterizer or library release, inspect the visual diff and update the manifest together.


The forest-green decorative PCB macro is original image-generated artwork, not engineering geometry or a manufacturing drawing. Its unmarked source is pcb-macro-master.png (SHA-256 8716923cebb72fd1c9774e73247ed632f0fe834be53a99f207aeea6bf6f05a78). Both splash variations embed a small raster copy beneath the original vector wordmark. Small editor icons remain crisp vectors or native-size icon resources. Use generate.py --splash-only to rebake just these two variations.
