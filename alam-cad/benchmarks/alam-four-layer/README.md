# CircuitDeck-16, Rev A — original ALAM CAD four-layer DAQ board

**Start here:** open `CircuitDeck-16.kicad_pro` in the delivered project directory. In the source checkout use `project/CircuitDeck-16.kicad_pro`. Use the included **OPEN-WITH-MODELS** launcher or point your editor's KiCad 3D-model path at the supplied official five-model folder; without this, an otherwise correctly fitted component can look missing in a bare portable installation. The native `review/full-assembly.glb` is self-contained. See `review/CircuitDeck-16-schematic.pdf`, `review/top-copper.svg`, `validation.json`, the individual ERC/DRC reports and `fabrication-review/`. Manufacturing outputs are review material, not a signed order.

This design is new; it does not derive its layout or topology from the earlier CM5 benchmark. ALAM CAD, Muzammil Alam and CubeIT are text on the top silkscreen, with no oversized logo. The design is for **benign, common-ground bench signals from 0 to 2.5 V only**. No mains, isolation, field wiring, overvoltage protection or safety function is provided.

## Architecture

Two Microchip MCP3208-CI/P converters give 16 **multiplexed**, not simultaneous, 12-bit single-ended inputs. J2 and J3 each serve eight channels: odd pins are ground and even pins 2–16 are channels zero through seven. There is a 47 Ω series resistor and 2.2 nF C0G charge-reservoir capacitor on each input. Two independent data outputs and separate, pulled-high chip selects avoid tying two general-purpose output pins together. One host MOSI and one 250 kHz initial SCLK feed both banks. The host firmware samples DO_A or DO_B as it selects a bank. This is **not** a drop-in single-MISO 16-channel SPI device. Pin 1 is indicated by the square plated pad / connector orientation; verify the top view before attaching a harness.

| J1 (top-view odd pin) | J1 (top-view even pin) |
|---|---|
| 1: externally regulated 3.3 V | 2: GND |
| 3: SCLK | 4: MOSI |
| 5: DO_A (from ADC A) | 6: CS_A_N |
| 7: DO_B (from ADC B) | 8: CS_B_N |
| 9: external 2.5 V precision reference | 10: GND |

U1 and U2 have identical verified schematic/footprint pin mapping: 1–8 CH0–CH7, 9 DGND, 10 CS/SHDN, 11 DIN, 12 DOUT, 13 CLK, 14 AGND, 15 VREF, 16 VDD. Both grounds connect to the common plane. Each ADC has separate local 100 nF supply and reference capacitors. A 1 µF supply capacitor and a 1 µF reference capacitor sit near J1. Reference and supply are independent and externally regulated; there is **no** onboard regulator. Do not apply VREF before VDD without checking the source sequencing. Do not drive inputs on an unpowered board.

## Electrical bounds and checks not replaceable by DRC

- Reference of 2.5 V gives a nominal LSB of 610.35 µV. Resolution is not system accuracy. The C grade has its own INL/offset/gain limits; reference noise, routing, grounding, output impedance and board leakage matter. No claim of measured ENOB, linearity or bandwidth.
- With a low-impedance source (design assumption ≤100 Ω), (100+47) Ω × 2.2 nF = **0.323 µs** nominal. Nine external RC time constants take about **2.91 µs**; the ADC's 1.5-clock acquisition at 250 kHz is **6 µs**. This is a first-order margin check only; the ADC sampling switch and capacitor, tolerances, charge sharing, coupling and actual source response require a step-and-code test. The local network is not an anti-alias filter for 16 scanned channels. Apply suitable external input band-limiting.
- At 24 clocks per read, 250 kHz yields a theoretical upper bound of 10.4k total reads/s. Alternating through 16 channels gives ~651 readings/s/channel **before** chip-select gaps and software overhead. Do not claim 16 simultaneous conversions or the silicon's maximum sampling rate.
- Budget two ADCs using the manufacturer's **5 V** maximum active IDD test value of 400 µA each, plus two 10 kΩ chip-select resistors at worst-case static low (about 0.66 mA combined at 3.3 V, ~0.67 mA with −1% tolerance): ~1.47 mA before transients/leakage. This is a planning estimate, **not** a guaranteed complete worst case at the proposed operating point. A 3.3 V bench source rated ≥10 mA plus short-circuit limiting gives startup margin; bound actual rail current on hardware. Dissipation attributable to 1.47 mA at 3.3 V is ~4.9 mW across the circuit. There is no LDO thermal budget. Source 2.5 V reference separately, low-noise, low output impedance, able to supply ≥1 mA and stable with at least the ~1.2 µF distributed load; check the reference vendor's allowable capacitive load including cable capacitance and transients. Per Microchip DS21298E the reference draws up to 150 µA per converter under its stated operating conditions; this is not a universal transient-current specification.
- Avoid 5 V host logic. Power on 3.3 V with CS high, establish 2.5 V reference, then start SCLK; use one CS low at a time. Begin by shorting an input to GND, then apply a traceable midscale and near-full-scale source; compare error at each channel, then compare adjacent channel steps and both banks at target rate. Never short the reference output to ground.

## Four-layer PCB / fabrication review

94 × 82 mm 4-layer FR-4, 4×3.2 mm NPTH mounting holes; no controlled impedance target. L1: placement/short analog lanes. L2: substantially uninterrupted GND. L3: wide feed/reference and shared digital longitudinal routes with remaining GND pour. L4: orthogonal host/data fanout and GND pour. Through-ground connections at input returns, local capacitors, headers and ADC ground pins; no split analog/digital ground. This is a deliberately low-speed board, not SI/PI signoff.

Geometry follows the published [JLCPCB 1.6 mm JLC04161H-7628 reference stack](https://jlcpcb.com/features/4-layer-pcb): 35 / 210.4 / 15.2 / 1065 / 15.2 / 210.4 / 35 µm, top copper / 7628 prepreg / inner copper / core / inner copper / prepreg / bottom copper. Those tabulated plies sum to 1.5862 mm; nominal finished thickness is 1.6 mm, not certified press-out. Confirm availability, final laminate/plating/mask/tolerance, copper weights and finish with the selected fabricator. Signal tracks 0.24 mm (rule min 0.23), power/reference/GND tracks 0.40 mm (rule min 0.38), min clearance 0.20 mm, copper-to-edge 0.35 mm, vias 0.70/0.35 mm, min via annular ring 0.15 mm, drill-to-copper 0.25 mm, hole-to-hole 0.28 mm, minimum silkscreen stroke 0.13 mm and min silk clearance 0.12 mm. No blind/buried/microvias. Default ignored KiCad DRC and ERC categories were explicitly set to **warning**, not suppressed, and the native reports contain zero ignored checks. The native zone refill is **saved**; the second DRC checks the reopened saved board, without another refill.

Supply the X2 Gerber set (4 copper, masks, pastes, front/back silkscreen, outline), separate plated/non-plated Excellon, native assembly positions and BOM for manual review. Two DIPs and three connectors are THT, 40 passives are SMT; agree assembly process, pin-1 orientation, centroid rotation convention, component lead-to-hole fit and actual part availability with the assembler. Native BOM groups by MPN/value/footprint and is verified back to one MPN per each fitted designator. Mounting holes are not BOM parts. The mechanical models are nominal KiCad library geometry, not full manufacturer tolerance envelopes. Inspect mating connectors, cable bend, standoff, screws and enclosure mechanically. No fabrication, purchase, electrical measurement, EMI testing, thermal test or soldered bring-up was performed. The CAD has passed its specified electronic design-file gates; release to manufacture still requires engineering and fabricator approval.

## Primary documentation and BOM discipline

- [Microchip MCP3208 product](https://www.microchip.com/en-us/product/MCP3208) and [Microchip DS21298E](https://ww1.microchip.com/downloads/en/devicedoc/21298e.pdf): pin diagram, electrical test conditions, acquisition model, SPI framing and PDIP package. Orderable part MCP3208-CI/P, not a generic 16-pin chip. The placed PDIP is 7.62 mm row spacing, 2.54 mm pitch.
- Samtec [TSW-108-07-G-D](https://www.samtec.com/products/tsw-108-07-g-d), [TSW-105-07-G-D](https://www.samtec.com/products/tsw-105-07-g-d): 2×8 and 2×5 straight, 2.54 mm through-hole headers. The open unkeyed headers need orientation control in assembly.
- Yageo [47 Ω RC0805FR-0747RL](https://yageogroup.com/component-documentation/download/specsheet/RC0805FR-0747RL) and [10 kΩ RC0805FR-0710KL](https://yageogroup.com/component-documentation/download/specsheet/RC0805FR-0710KL): 1%, 0805.
- KEMET [C0805C222J5GACTU](https://search.kemet.com/download/specsheet/C0805C222J5GACTU): 2200 pF, 5%, 50 V, C0G, 0805. Murata [GRM21BR71H104KA01 series](https://pim.murata.com/asset/pim4/ceramicCapacitorSMD/GRM21BR71H104KA01-01-EN_PDF_CERAMICCAPACITORSMD) (100 nF X7R) and [GRM21BR71C105KA01L](https://ds.murata.com/simsurfing/mlcc.html?oripartnumbers=%5B%22GRM21BR71C105KA01L%22%5D&partnumbers=%5B%22GRM21BR71C105KA01%22%5D) (1 µF X7R). Both 0805. Account for DC-bias capacitance and assembly tolerances. Model paths in this project map land-pattern families, **not** unique manufacturer 3D CAD.
- KiCad symbols/footprints plus 3D model notices retain their upstream licenses. See `PROVENANCE.md`. No third-party project hardware design was copied.

## Reproduce on a native build

Python 3.10+, matching ALAM CAD CLI, installed symbol/footprint libraries, and the five pinned official STEP types supplied by the model provisioning script. New output directory only:

```sh
python3 alam-cad/benchmarks/alam-four-layer/check.py --cli /path/to/alam/bin/kicad-cli --share /path/to/alam/share/kicad --models /path/to/pinned/model-root --full --out /new/directory/CircuitDeck-16
```

On Windows use the bundled `mcp-python\python.exe`, `bin\kicad-cli.exe` and `share\kicad` with the same arguments. A configuration sandbox is used; no customer project, personal configuration or live editor is touched. The schematic and initial routing are deterministic **generated** design files; the released native engine independently loads them, extracts the netlist, fills copper, saves, reopens, runs ERC/DRC/parity, plots Gerbers and drills, exports the schematic/BOM/centroids and builds a component-complete 3D scene. This is not a claim that all placement/routing was performed through a live MCP editor. The isolated fault variant narrows a specific real trace and breaks one schematic input label; the exact DRC, ERC and parity witnesses must appear. No fault data is saved in the deliverable. See JSON evidence for per-call timings and binary identity.

## Editable reviewed design

Open `project/CircuitDeck-16.kicad_pro`. The project contains the checked design, design intent, upstream library license notices and validation summary. The downloadable review ZIP additionally contains the 3D model subset and derived manufacturing outputs. To reproduce outputs from the pinned libraries and inspect fault controls, use the native validation driver above. A rule-clean prototype is not fabrication approval.
