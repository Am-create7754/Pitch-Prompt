"""Phase 8: the visualization engine. `Analytics / Match Intelligence -> Visualization
Specification -> Renderer -> Plotly/SVG/static output` (docs/ARCHITECTURE.md "Phase
8"). Chart-building code (`builders.py`) never calculates a cricket statistic -- every
number in a `VisualizationSpec` is read from an already-computed `analytics`/
`match_intelligence` result (CLAUDE.md rule 1/14).

Public entry points: `spec.VisualizationSpec` (the provider-independent contract),
`builders.*` (spec builders), `plotly_renderer.render` (spec -> `plotly.graph_objects.
Figure`), `recommender.recommend` (given a result, suggest chart types),
`report.build_match_report` (the Phase 8 mini match HTML report).
"""
