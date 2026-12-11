# Benchmark results

solidfunc bbdcc6c (uncommitted changes), Python 3.14.7, x86_64. A case passes when every measured value is within 1e-06 (relative) of its closed-form answer; the cell gives the worst relative error and the median build time.

| Case | Group | solidcore | springrep | occt |
| --- | --- | --- | --- | --- |
| box | primitive | ✓ 1e-17 · 2 ms | ✓ 5e-19 | ✓ 2e-16 |
| cylinder | primitive | ✓ 3e-16 · 6 ms | ✓ 1e-16 | ✓ 3e-16 |
| sphere | primitive | ✓ 2e-16 · 13 ms | ✓ 2e-16 | ✓ 2e-16 |
| cone | primitive | ✓ 4e-16 · 7 ms | ✓ 3e-16 | ✓ 6e-17 |
| frustum | primitive | ✓ 5e-16 · 9 ms | ✓ 5e-16 | ✓ 2e-16 |
| torus | primitive | ✓ 2e-17 · 19 ms | ✓ 4e-16 | ✓ 4e-16 |
| extrude_triangle | sketch | ✓ 6e-17 · 8 ms | ✓ 1e-16 | ✓ 1e-16 |
| extrude_plate_with_hole | sketch | ✓ 2e-16 · 35 ms | ✓ 2e-16 | ✓ 3e-16 · 1 ms |
| revolve_tube | sketch | ✓ 1e-16 · 11 ms | ✓ 3e-16 | ✓ 4e-16 |
| revolve_quarter_tube | sketch | ✓ 5e-16 · 4 ms | ✓ 3e-16 | ✓ 1e-14 |
| revolve_circle_to_torus | sketch | ✓ 1e-16 · 31 ms | ✓ 4e-16 | ✓ 4e-16 |
| sweep_straight | sketch | ✓ 2e-16 · 25 ms | ✓ 1e-16 | ✓ 3e-16 · 1 ms |
| sweep_mitred_corner | sketch | ✓ 0e+00 · 15 ms | ✓ 2e-16 · 8 ms | ✓ 0e+00 · 5 ms |
| loft_pyramid_frustum | sketch | ✓ 5e-16 · 2 ms | ✓ 0e+00 | ✓ 0e+00 · 2 ms |
| difference_drilled_cube | boolean | ✓ 1e-16 · 24 ms | ✓ 3e-16 · 2 ms | ✓ 2e-16 · 7 ms |
| difference_cross_drilled_cube | boolean | ✓ 1e-16 · 153 ms | ✓ 6e-18 · 25 ms | ✓ 5e-12 · 78 ms |
| union_overlapping_boxes | boolean | ✓ 4e-18 · 10 ms | ✓ 2e-16 · 3 ms | ✓ 2e-16 · 8 ms |
| intersection_hemisphere | boolean | ✓ 3e-17 · 25 ms | ✓ 2e-16 · 1 ms | ✓ 2e-16 · 3 ms |
| transform_invariance | boolean | ✓ 9e-16 · 6 ms | ✓ 3e-16 | ✓ 3e-16 |
| difference_empty | boolean | ✓ · 6 ms | ✓ | ✓ · 3 ms |
| fillet_vertical_edges | finishing | ✓ 1e-16 · 13 ms | ✓ 7e-18 · 1 ms | ✓ 8e-15 · 7 ms |
| fillet_all_edges | finishing | ✓ 1e-15 · 65 ms | ✓ 1e-15 · 4 ms | ✓ 1e-14 · 14 ms |
| chamfer_top_edges | finishing | ✓ 0e+00 · 31 ms | ✓ 0e+00 · 2 ms | ✓ 0e+00 · 5 ms |
| shell_open_top | finishing | ✓ 1e-16 · 68 ms | ✓ 3e-16 · 2 ms | ✓ 4e-16 · 11 ms |
| shell_closed_void | finishing | ✓ 3e-18 · 69 ms | ✓ 1e-16 | ✓ 9e-16 · 12 ms |
| fillet_cylinder_rim | harder | ✓ 1e-16 · 51 ms | ✓ 3e-16 · 1 ms | ✓ 5e-16 · 1 ms |
| chamfer_cylinder_rim | harder | ✓ 5e-08 · 722 ms | ✓ 3e-16 | ✓ 3e-16 · 1 ms |
| fillet_hole_rim | harder | ✓ 3e-16 · 123 ms | ✓ 0e+00 · 1 ms | ✓ 0e+00 · 4 ms |
| napkin_ring | harder | ✓ 3e-16 · 31 ms | ✓ 2e-16 · 1 ms | ✓ 5e-15 · 4 ms |
| coplanar_cut | harder | ✓ 1e-17 · 11 ms | ✓ 2e-16 · 3 ms | ✓ 2e-16 · 5 ms |
| union_stacked_cubes | harder | ✓ 5e-18 · 9 ms | ✓ 2e-16 · 2 ms | ✓ 2e-16 · 5 ms |
| tangent_bite | harder | ✓ 2e-16 · 22 ms | ✓ 4e-16 · 2 ms | ✓ 4e-13 · 5 ms |
| union_100_studs | harder | ✓ 5e-15 · 448 ms | ✓ 5e-15 · 47 ms | ✓ 6e-15 · 76 ms |
| step_round_trip | exchange | ✓ 1e-16 · 33 ms | ✓ 9e-18 · 4 ms | ✓ 6e-15 · 26 ms |
| refuse_fillet_too_large | refusal | ✓ refused | ✓ refused | ✓ refused |
| refuse_shell_too_thick | refusal | ✓ refused | ✓ refused | ✓ refused |
| refuse_revolve_crossing_axis | refusal | ✓ refused | ✓ refused | ✓ refused |
| **passed** | | 37/37 | 37/37 | 37/37 |

## Face counts

How each kernel splits the boundary into faces; **bold** differs from the count expected of a kernel that merges what it can.

| Case | expected | solidcore | springrep | occt |
| --- | --- | --- | --- | --- |
| box | 6 | 6 | 6 | 6 |
| cylinder | 3 | 3 | 3 | 3 |
| sphere | 1 | 1 | 1 | 1 |
| cone | 2 | 2 | 2 | 2 |
| frustum | 3 | 3 | 3 | 3 |
| torus | 1 | 1 | 1 | 1 |
| extrude_triangle | 5 | 5 | 5 | 5 |
| extrude_plate_with_hole | 7 | **8** | 7 | 7 |
| revolve_tube | 4 | 4 | 4 | 4 |
| revolve_quarter_tube | 6 | 6 | 6 | 6 |
| revolve_circle_to_torus |  | 1 | 1 | 1 |
| sweep_straight |  | 3 | 3 | 3 |
| sweep_mitred_corner |  | 10 | 8 | 10 |
| loft_pyramid_frustum | 6 | 6 | 6 | 6 |
| difference_drilled_cube | 7 | 7 | 7 | 7 |
| difference_cross_drilled_cube |  | 12 | 12 | 12 |
| union_overlapping_boxes | 6 | 6 | 6 | 6 |
| intersection_hemisphere | 2 | 2 | 2 | 2 |
| transform_invariance | 6 | 6 | 6 | 6 |
| difference_empty |  |  |  |  |
| fillet_vertical_edges | 10 | 10 | 10 | 10 |
| fillet_all_edges | 26 | 26 | 26 | 26 |
| chamfer_top_edges | 10 | 10 | 10 | 10 |
| shell_open_top | 11 | 11 | 11 | 11 |
| shell_closed_void | 12 | 12 | 12 | 12 |
| fillet_cylinder_rim | 4 | 4 | 4 | 4 |
| chamfer_cylinder_rim | 4 | 4 | 4 | 4 |
| fillet_hole_rim | 8 | **10** | 8 | 8 |
| napkin_ring | 2 | 2 | 2 | 2 |
| coplanar_cut | 6 | 6 | 6 | 6 |
| union_stacked_cubes | 6 | 6 | 6 | 6 |
| tangent_bite | 6 | 6 | 6 | 6 |
| union_100_studs | 206 | 206 | 206 | 206 |
| step_round_trip | 10 | 10 | 10 | 10 |
