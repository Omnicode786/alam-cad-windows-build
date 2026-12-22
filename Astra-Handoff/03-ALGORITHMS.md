# KiCad PCB algorithms and numerical model

Source references below were verified against public upstream commit [21c0b5da](https://github.com/KiCad/kicad-source-mirror/tree/21c0b5da2e46631cec552301ff320019c7191379). Examples are explanations or proposed tests, not test results.

## Units and geometry

The [native format spec](https://dev-docs.kicad.org/en/file-formats/sexpr-intro/) describes PCB dimensions in millimeters. `include/base_units.h` defines 1,000,000 PCB internal units/mm and 10,000 schematic units/mm. Conversion is at the API/file boundary, not based on pixels or zoom. Integer storage does not imply globally exact math: `libs/kimath/src/geometry/seg.cpp::SEG::SquaredDistance` treats degenerate segments and crossing explicitly; otherwise it checks four endpoint-to-segment candidates, with widened values and rounding/floating operations in the point overload.

For round-ended straight copper traces the ideal physical gap is the finite centerline distance minus half the sum of trace widths. With widths 0.30 mm and 0.20 mm, a 0.20 mm copper clearance requires 0.45 mm center separation. This is not a replacement for the rule engine: effective item shapes, layer, net/tie behavior, holes, slots and numerical tolerance matter. The `SHAPE_ARC::ConvertToPolyline` approximation in `shape_arc.cpp` is tolerance controlled. Ideal chord sagitta is r(1−cos(Δθ/2)); a 5 mm radius and 0.01 mm sagitta imply Δθ ≤ 7.25°, at least 13 uniform chords for 90°. This is an error-bound example, not KiCad’s exact segment count. `shape_poly_set.cpp::SHAPE_POLY_SET::booleanOp` uses Clipper2 with integer coordinates, nonzero winding and polygon hierarchy; do not discard inner contours.

## Router and zone fill

Router tree: `pcbnew/router/`. `pns_node.h::NODE::Branch` and router update/commit in `pns_router.cpp` separate speculative edits from committed ones. `pns_kicad_iface.cpp::PNS_PCBNEW_RULE_RESOLVER::QueryConstraint` resolves context-specific rules. `pns_walkaround.cpp::WALKAROUND::singleStep` searches hull-walk candidates around a cluster with width/clearance offsets. “Shortest” is among tried local alternatives, not globally optimal copper. `pns_shove.cpp::SHOVE::shoveMainLoop` propagates movable obstacles on a work stack and may stop at incomplete/limited status; locked items are not carte blanche to redraw or ignore. An agent should disclose moved existing item IDs and either commit a verified edit or report why no route was committed.

`pcbnew/zone_filler.cpp::ZONE_FILLER::Fill`, `fillCopperZone`, `buildCopperItemClearances`, `buildThermalSpokes`, `subtractHigherPriorityZones`: authored boundaries are not filled polygons. A simple mental model is zone ∩ board minus offsets around forbidden geometry, then apply thermal/priority, minimum-web, cropping and island rules. DRC `pcbnew/drc/drc_rtree.h` uses spatial/layer candidates; `drc_provider_copper_clearance.cpp` resolves a constraint and checks effective shapes and tolerance. Box overlap alone says neither that copper touches nor that rules are violated.

## Connectivity vs. ratsnest vs. routing

`pcbnew/connectivity/connectivity_algo.cpp::CN_CONNECTIVITY_ALGO::SearchClusters` uses `KI_UNION_FIND` at this pin; older versions may use a different traversal. `pcbnew/ratsnest/ratsnest_data.cpp` builds candidate edges using Delaunay with collinear/coincident handling, then `RN_NET::kruskalMST` pre-unites already-connected edges and applies `KI_MST::FilterKruskal` to positive-weight candidates. Airwires are useful edit hints, not product copper, an obstacle-avoiding route or SI proof.

## Regression checklist

- Straight 0.19/0.20/0.21 mm gaps for 0.20 mm rule; explicitly measure exact-boundary policy. Include tangency, zero-length paths, acute corners, nested holes and negative coordinates.
- Same XY on different layers; add correct through via then wrong blind-via span. Assert connectivity and physical clearance separately.
- GND zone with thermal pad, another-net trace, keepout, cutout and isolated island; compare connectivity/area after refill, not serialized vertex order.
- Route across movable vs. locked existing geometry; reject collisions, compare IDs changed, and verify cancel/commit/undo boundaries.
- Apply common translation and rotation to an unconstrained fixture; distance/connectivity invariants should survive where no region-based rule applies.

Existing anchors: `qa/tests/pcbnew/test_pns_basics.cpp`, `test_zone_filler.cpp`, `test_connectivity_clusters.cpp::ClustersAndRatsnestMatchTheBoard`, `qa/tests/pcbnew/drc/test_drc_regressions.cpp` (same PCB QA root), and `qa/tools/pns/pns_log_player.h`.
