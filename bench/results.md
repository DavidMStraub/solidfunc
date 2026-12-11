# Benchmark results

solidfunc 879003b, Python 3.14.7, x86_64.

**Passed:** solidcore 37/37, springrep 37/37, occt 37/37. A case passes when its volume, area and centroid are all within 1e-06 (relative) of the closed-form answer, or when it is refused as it should be.

## Accuracy

Correct significant digits of the least accurate measured value (15+ is full double precision; 6 is the pass mark).

| Case | solidcore | springrep | occt |
| --- | ---: | ---: | ---: |
| box | 15+ | 15+ | 15+ |
| cylinder | 15+ | 15+ | 15+ |
| sphere | 15+ | 15+ | 15+ |
| cone | 15+ | 15+ | 15+ |
| frustum | 15+ | 15+ | 15+ |
| torus | 15+ | 15+ | 15+ |
| extrude_triangle | 15+ | 15+ | 15+ |
| extrude_plate_with_hole | 15+ | 15+ | 15+ |
| revolve_tube | 15+ | 15+ | 15+ |
| revolve_quarter_tube | 15+ | 15+ | 14 |
| revolve_circle_to_torus | 15+ | 15+ | 15+ |
| sweep_straight | 15+ | 15+ | 15+ |
| sweep_mitred_corner | 15+ | 15+ | 15+ |
| loft_pyramid_frustum | 15+ | 15+ | 15+ |
| difference_drilled_cube | 15+ | 15+ | 15+ |
| difference_cross_drilled_cube | 15+ | 15+ | 11 |
| union_overlapping_boxes | 15+ | 15+ | 15+ |
| intersection_hemisphere | 15+ | 15+ | 15+ |
| transform_invariance | 15+ | 15+ | 15+ |
| difference_empty | ✓ | ✓ | ✓ |
| fillet_vertical_edges | 15+ | 15+ | 14 |
| fillet_all_edges | 14 | 14 | 13 |
| chamfer_top_edges | 15+ | 15+ | 15+ |
| shell_open_top | 15+ | 15+ | 15+ |
| shell_closed_void | 15+ | 15+ | 15+ |
| fillet_cylinder_rim | 15+ | 15+ | 15+ |
| chamfer_cylinder_rim | 7 | 15+ | 15+ |
| fillet_hole_rim | 15+ | 15+ | 15+ |
| napkin_ring | 15+ | 15+ | 14 |
| coplanar_cut | 15+ | 15+ | 15+ |
| union_stacked_cubes | 15+ | 15+ | 15+ |
| tangent_bite | 15+ | 15+ | 12 |
| union_100_studs | 14 | 14 | 14 |
| step_round_trip | 15+ | 15+ | 14 |
| refuse_fillet_too_large | refused | refused | refused |
| refuse_shell_too_thick | refused | refused | refused |
| refuse_revolve_crossing_axis | refused | refused | refused |

## Build time

Median of the timed builds, in milliseconds, on this machine.

| Case | solidcore | springrep | occt |
| --- | ---: | ---: | ---: |
| box | 2.1 | <1 | <1 |
| cylinder | 5.5 | <1 | <1 |
| sphere | 15 | <1 | <1 |
| cone | 8.6 | <1 | <1 |
| frustum | 9.8 | <1 | <1 |
| torus | 21 | <1 | <1 |
| extrude_triangle | 12 | <1 | <1 |
| extrude_plate_with_hole | 37 | <1 | <1 |
| revolve_tube | 15 | <1 | <1 |
| revolve_quarter_tube | 4.1 | <1 | <1 |
| revolve_circle_to_torus | 32 | <1 | <1 |
| sweep_straight | 17 | <1 | <1 |
| sweep_mitred_corner | 22 | 7.1 | 6.9 |
| loft_pyramid_frustum | 2.2 | <1 | 2.9 |
| difference_drilled_cube | 18 | 1.3 | 6.6 |
| difference_cross_drilled_cube | 148 | 25 | 77 |
| union_overlapping_boxes | 10 | 3.2 | 7.9 |
| intersection_hemisphere | 21 | <1 | 2.9 |
| transform_invariance | 6.6 | <1 | <1 |
| difference_empty | 7.7 | <1 | 2.9 |
| fillet_vertical_edges | 14 | <1 | 7.2 |
| fillet_all_edges | 61 | 3.7 | 14 |
| chamfer_top_edges | 28 | 1.6 | 5.0 |
| shell_open_top | 67 | 1.4 | 9.9 |
| shell_closed_void | 62 | <1 | 11 |
| fillet_cylinder_rim | 46 | <1 | 1.2 |
| chamfer_cylinder_rim | 659 | <1 | 1.1 |
| fillet_hole_rim | 88 | <1 | 3.7 |
| napkin_ring | 30 | 1.2 | 3.3 |
| coplanar_cut | 10 | 2.7 | 4.5 |
| union_stacked_cubes | 12 | 1.6 | 4.9 |
| tangent_bite | 26 | 1.4 | 4.6 |
| union_100_studs | 406 | 44 | 72 |
| step_round_trip | 38 | 3.6 | 22 |
| **total** | **1961** | **103** | **276** |

## Face counts

Where a kernel splits the boundary differently from the expected count (a kernel that merges what it can) or from another kernel. Every other case has the expected count on every kernel.

| Case | expected | solidcore | springrep | occt |
| --- | ---: | ---: | ---: | ---: |
| extrude_plate_with_hole | 7 | 8 | 7 | 7 |
| sweep_mitred_corner |  | 10 | 8 | 10 |
| fillet_hole_rim | 8 | 10 | 8 | 8 |
