# Benchmark results

solidfunc 90c1e23 (uncommitted changes), Python 3.14.7, x86_64.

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
| chamfer_cylinder_rim | 15+ | 15+ | 15+ |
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
| box | <1 | <1 | <1 |
| cylinder | <1 | <1 | <1 |
| sphere | <1 | <1 | <1 |
| cone | 2.0 | <1 | <1 |
| frustum | 2.6 | <1 | <1 |
| torus | <1 | <1 | <1 |
| extrude_triangle | 2.3 | <1 | <1 |
| extrude_plate_with_hole | 11 | <1 | <1 |
| revolve_tube | 3.0 | <1 | <1 |
| revolve_quarter_tube | 1.7 | <1 | <1 |
| revolve_circle_to_torus | 8.3 | <1 | <1 |
| sweep_straight | 3.4 | <1 | <1 |
| sweep_mitred_corner | 5.2 | 1.8 | 1.7 |
| loft_pyramid_frustum | <1 | <1 | <1 |
| difference_drilled_cube | 2.8 | <1 | 1.8 |
| difference_cross_drilled_cube | 40 | 5.3 | 28 |
| union_overlapping_boxes | 4.2 | <1 | 2.9 |
| intersection_hemisphere | 2.7 | <1 | 1.1 |
| transform_invariance | 1.3 | <1 | <1 |
| difference_empty | 1.7 | <1 | 1.1 |
| fillet_vertical_edges | 3.2 | <1 | 2.3 |
| fillet_all_edges | 14 | 1.6 | 4.9 |
| chamfer_top_edges | 6.0 | <1 | 2.2 |
| shell_open_top | 6.4 | <1 | 3.9 |
| shell_closed_void | 21 | <1 | 4.0 |
| fillet_cylinder_rim | 12 | <1 | <1 |
| chamfer_cylinder_rim | 9.8 | <1 | <1 |
| fillet_hole_rim | 23 | <1 | 1.5 |
| napkin_ring | 3.3 | <1 | 1.3 |
| coplanar_cut | 4.6 | <1 | 1.6 |
| union_stacked_cubes | 3.0 | <1 | 1.8 |
| tangent_bite | 4.2 | <1 | 1.6 |
| union_100_studs | 84 | 10 | 26 |
| step_round_trip | 14 | 1.3 | 9.0 |
| **total** | **300** | **27** | **100** |

## Face counts

Where a kernel splits the boundary differently from the expected count (a kernel that merges what it can) or from another kernel. Every other case has the expected count on every kernel.

| Case | expected | solidcore | springrep | occt |
| --- | ---: | ---: | ---: | ---: |
| extrude_plate_with_hole | 7 | 8 | 7 | 7 |
| sweep_mitred_corner |  | 10 | 8 | 10 |
| fillet_hole_rim | 8 | 10 | 8 | 8 |
