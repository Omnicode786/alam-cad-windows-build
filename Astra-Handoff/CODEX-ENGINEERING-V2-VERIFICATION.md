# Actual Codex engineering-profile verification

The four optional read-only engineering tools documented in [MCP-V2-VERIFICATION.md](MCP-V2-VERIFICATION.md) were exercised through a genuine Codex model turn on Windows, using the exact newly tested Python source and the delivered native ALAM CAD 11.0 CLI. The original installed release was not replaced.

| Tool | Actual result |
| --- | --- |
| `alam_cad_snapshot_info` | Returned enrolled public basic fixture revision. |
| `alam_cad_query_findings` | Native DRC outcome violations, 9 warnings / 0 errors; an error-only view returned zero, correctly retaining native exit 5. |
| `alam_cad_inspect_bom` | R1/R2/R3, each 10k, quantity 1, native R_1206_3216Metric. |
| `alam_cad_inspect_placements` | R1 197/-141 mm 0°, R2 198/-145 mm -90°, R3 204/-151 mm 0°; all front side in native exporter convention. |

The exact saved revision matched on all four calls. A separately copied, verified runtime profile was registered with startup and tool timeouts; it is read-only and explicitly scoped to the disposable public sample. The original MCP profile remains available. No production project, model, or file was modified; no live editing capability is implied. The code and test results are suitable for inclusion in a subsequent portable release, which requires its own rebuild and verification.
