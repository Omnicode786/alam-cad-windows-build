# PCB engineering: workflow, math, and acceptance

These examples teach the engineering handoff; they are not universal design limits or evidence of a fabricated or tested board. Use approved part datasheets, fabrication stackup and manufacturing rules for the exact job.

## Schematic to fabrication

1. Capture functional, mechanical, supply, timing, thermal, test and process requirements. Verify each **orderable part**, package variant, pin-to-pad map, mating orientation and land pattern against its datasheet. ERC checks declared electrical connectivity, not whether a connector is backwards or a part tolerates the applied voltage.
2. Update PCB from Schematic (F8 in the usual default keymap), review the change list, then define a closed `Edge.Cuts` outline. Import approved stackup and explicit recipe-specific trace, drill, annular ring, spacing and edge constraints. Net-class dimensions can be routing defaults rather than minimum rules. Review rule priorities and deliberately introduce a subminimum trace to prove the desired check fires.
3. Place mounting holes and connectors first, then sensitive devices, high-current loops, reference planes and test points. Route critical nets first. Refill zones before checking; an outline alone is not a copper pour.
4. Review ERC, DRC, board-to-schematic parity and every exclusion. Reopen exported CAM layers and drills and check origin, mask, drills, slots, internal cutouts and polarity. Match BOM and pick-and-place by reference, variant, DNP, rotation and side; verify enclosure and connector access. Nothing in this audit orders fabrication.

## Physical math

- **Trace resistance:** R = ρℓ/(wt); nominal Cu at 20 °C, ρ ≈ 1.72×10⁻⁸ Ωm, 50 mm length, 0.50 mm width and 35 µm thickness give about 49 mΩ one way, or 49 mV and 49 mW at 1 A. Include return, via and connector resistance, copper tolerance and temperature. This is not a current-rating or temperature-rise signoff.
- **Power integrity:** target impedance ≈ ΔV_allowed/ΔI across the relevant band. A 30 mV budget and 0.5 A step imply 60 mΩ. For a 1 µs response interval, an ideal estimate C ≥ ΔI·Δt/ΔV gives 16.7 µF effective capacitance; include DC bias, ESR/ESL and L·di/dt, then probe at the load. Layout the current return intentionally.
- **Thermal:** 5 V → 3.3 V at 0.25 A in a linear regulator dissipates about 0.425 W plus quiescent losses. ΔT ≈ Pθ is useful only with representative thermal resistance for the actual PCB and environment. Measure at worst planned load and ambient.
- **Signal integrity:** rise time vs. flight time matters, not just clock frequency. Ask the fab for finished copper geometry and pressed dielectric thickness/Dk. Keep a continuous reference, plan return paths at layer transitions, and tune only interfaces with real timing/impedance constraints. At 6 ps/mm illustrative delay, 5 mm mismatch contributes 30 ps before package/via skew. KiCad stackup/tuning and geometric checks do not certify an eye, fabricated impedance or EMC.

## Paper fixture: I²C thermometer carrier

Use the LM75BD SO8 package, not the similarly named TSSOP part. Strap A2:A0 low for 7-bit address 0x48. With 3.3 V, assumed 3 mA at 0.4 V, 100 pF total bus capacitance, and 300 ns rise-time budget at 400 kHz, Rmin ≈ (3.3−0.4)/.003 = 0.97 kΩ, Rmax ≈ 300 ns/(0.8473·100 pF) = 3.54 kΩ. A 2.2 kΩ effective pull-up per line predicts ~186 ns rise. At 200 pF it becomes ~373 ns, an electrical failure ERC/DRC will not catch. Account for host pull-ups in parallel and instrument loading. Bench acceptance: inspect polarity/continuity, power from a current-limited source, check 3.3 V, ACK at 0x48 and a valid temperature read, then probe rise time and low voltage at the far end. Negative fixtures: deliberately stale board netlist, under-minimum rule width, and excessive bus capacitance.

## Primary sources

- [KiCad PCB Editor manual](https://docs.kicad.org/10.0/en/pcbnew/pcbnew.html), [Getting Started](https://docs.kicad.org/10.0/en/getting_started_in_kicad/getting_started_in_kicad.html), [CLI manual](https://docs.kicad.org/10.0/en/cli/cli.html)
- [NXP UM10204 I²C specification](https://www.nxp.com/docs/en/user-guide/UM10204.pdf) and [LM75B datasheet](https://www.nxp.com/docs/en/data-sheet/LM75B.pdf)
- [NIST copper wire tables](https://nvlpubs.nist.gov/nistpubs/Legacy/circ/nbscircular31e4.pdf), [IPC-2152 scope](https://www.ipc.org/TOC/IPC-2152.pdf)
- [TI power-distribution design](https://www.ti.com/lit/pdf/sprac76), [TI package thermal metrics](https://www.ti.com/lit/pdf/spra953), [ADI switcher PCB layout](https://www.analog.com/en/resources/app-notes/an-136.html), [ADI microstrip and stripline](https://www.analog.com/media/en/training-seminars/tutorials/mt-094.pdf)
- [Example fabrication capabilities](https://jlcpcb.com/capabilities/Capabilities), [example assembler BOM/CPL workflow](https://jlcpcb.com/help/article/how-to-generate-the-bom-and-centroid-file-from-kicad); these are vendor-specific.
