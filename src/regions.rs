//! Booleans, round offsets and corners of flat regions. SolidCore has no 2D corner fillet, so
//! the rounds between straight lines are made here.

use std::f64::consts::TAU;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use solidcore_ops::prism::{
    offset_planar_regions, planar_regions_boolean, segment_point, EXTRUDE_TOLERANCE,
};
use solidcore_ops::BooleanOp;
use solidcore_record::{Region2, Seg2, Vec2};

use crate::planar::{ends, samples, Curve2D, Profile};
use crate::{kernel_error, repr_number, repr_point, KernelError};

/// Segments that meet at a smaller angle than this, in radians, meet smoothly.
const SMOOTH: f64 = 1e-7;
/// Points closer than this, in millimetres, are the same corner.
const CORNER_TOLERANCE: f64 = 1e-6;
/// Why a corner next to an arc or a spline is not rounded.
const CURVED: &str = "touches a curve; SolidCore rounds corners between straight lines only";

#[pyfunction]
fn _profile_boolean(
    py: Python<'_>,
    a: Vec<PyRef<'_, Profile>>,
    b: Vec<PyRef<'_, Profile>>,
    op: &str,
) -> PyResult<Vec<Profile>> {
    let kind = match op {
        "union" => BooleanOp::Union,
        "difference" => BooleanOp::Subtract,
        "intersection" => BooleanOp::Intersect,
        _ => {
            return Err(PyValueError::new_err(format!(
                "unknown profile boolean {op}"
            )))
        }
    };
    let regions = |profiles: &[PyRef<'_, Profile>]| {
        profiles
            .iter()
            .map(|p| p.region.clone())
            .collect::<Vec<_>>()
    };
    let (a, b) = (regions(&a), regions(&b));
    py.detach(|| planar_regions_boolean(&a, &b, kind, EXTRUDE_TOLERANCE))
        .map(|made| made.into_iter().map(Profile::of_region).collect())
        .map_err(|error| kernel_error(op, error))
}

fn dot(a: Vec2, b: Vec2) -> f64 {
    a.x * b.x + a.y * b.y
}

fn sharp(a: Vec2, b: Vec2) -> bool {
    (a.x * b.y - a.y * b.x).atan2(a.x * b.x + a.y * b.y).abs() > SMOOTH
}

#[pyfunction]
fn _profile_corners(profile: PyRef<'_, Profile>) -> Vec<(f64, f64)> {
    let mut found = Vec::new();
    for lp in profile.region.loops() {
        let n = lp.segs.len();
        for i in 0..n {
            let (_, _, _, arriving) = ends(&lp.segs[(i + n - 1) % n]);
            let (start, leaving, _, _) = ends(&lp.segs[i]);
            if sharp(arriving, leaving) {
                found.push((start.x, start.y));
            }
        }
    }
    found
}

#[pyfunction]
fn _profile_offset(
    py: Python<'_>,
    profile: PyRef<'_, Profile>,
    distance: f64,
) -> PyResult<Vec<Profile>> {
    let region = profile.region.clone();
    py.detach(|| offset_planar_regions(std::slice::from_ref(&region), distance))
        .map(|made| made.into_iter().map(Profile::of_region).collect())
        .map_err(|error| kernel_error("offset", error))
}

/// The arc that rounds the corner between two straight lines, tangent to both.
struct Round {
    corner: Vec2,
    arc: Seg2,
    /// Where the arc starts and ends, and what each line loses to it.
    start: Vec2,
    end: Vec2,
    setback: f64,
    center: Vec2,
    radius: f64,
}

/// The round between the line that arrives at `corner` along `arriving` and the one that leaves
/// it along `leaving`.
fn round(corner: Vec2, arriving: Vec2, leaving: Vec2, radius: f64) -> Round {
    let unit = |d: Vec2| d * d.x.hypot(d.y).recip();
    let (u, v) = (unit(arriving), unit(leaving));
    let turn = (u.x * v.y - u.y * v.x).atan2(u.x * v.x + u.y * v.y);
    let setback = radius * (turn.abs() / 2.0).tan();
    let start = corner - u * setback;
    // From the start of the arc to its center: across the line, to the side of the turn.
    let inward = Vec2::new(-u.y, u.x) * turn.signum();
    let center = start + inward * radius;
    Round {
        corner,
        arc: Seg2::Arc {
            center,
            radius,
            start: (-inward.y).atan2(-inward.x),
            sweep: turn,
        },
        start,
        end: corner + v * setback,
        setback,
        center,
        radius,
    }
}

impl Round {
    /// Whether no boundary runs through the area between the corner and the arc. Lines and arcs
    /// are decided exactly, splines and conics as dense polygons.
    fn is_clear(&self, region: &Region2) -> bool {
        region.loops().flat_map(|lp| &lp.segs).all(|seg| match seg {
            Seg2::Line { .. } | Seg2::Arc { .. } => !self.is_entered(seg),
            _ => {
                let mut points: Vec<Vec2> = samples(seg).into_iter().map(Vec2::from).collect();
                points.push(ends(seg).2);
                points
                    .windows(2)
                    .all(|p| !self.is_entered(&Seg2::Line { a: p[0], b: p[1] }))
            }
        })
    }

    /// How far `p` is inside the area between the corner and the arc: negative outside it.
    fn depth(&self, p: Vec2) -> f64 {
        let from_center = p - self.center;
        self.sides()
            .iter()
            .map(|&(on, inward)| dot(p - on, inward))
            .fold(from_center.x.hypot(from_center.y) - self.radius, f64::min)
    }

    /// The two lines and the arc's chord, each as a point and the unit normal towards the area.
    fn sides(&self) -> [(Vec2, Vec2); 3] {
        let unit = |d: Vec2| d * d.x.hypot(d.y).recip();
        let to_corner = unit(self.corner - self.center);
        [
            (self.start, unit(self.center - self.start)),
            (self.end, unit(self.center - self.end)),
            (self.start, to_corner),
        ]
    }

    /// Whether a line or an arc comes inside the area by more than the tolerance. The area's four
    /// bounds, moved in by the tolerance, cut the segment into pieces that are each inside or
    /// outside as a whole, so one point of each piece decides.
    fn is_entered(&self, seg: &Seg2) -> bool {
        let reach = self.radius + EXTRUDE_TOLERANCE;
        let mut cuts = vec![0.0, 1.0];
        match *seg {
            Seg2::Line { a, b } => {
                let (d, from) = (b - a, a - self.center);
                for (on, inward) in self.sides() {
                    cuts.push((EXTRUDE_TOLERANCE - dot(a - on, inward)) / dot(d, inward));
                }
                let (half, square) = (dot(from, d), dot(d, d));
                let root = (half * half - square * (dot(from, from) - reach * reach)).sqrt();
                cuts.extend([(-half - root) / square, (-half + root) / square]);
            }
            Seg2::Arc {
                center,
                radius,
                start,
                sweep,
            } => {
                // On the arc each bound reads `radius` cos(u - towards) = level.
                let mut cut = |along: Vec2, level: f64| {
                    let (towards, off) = (along.y.atan2(along.x), (level / radius).acos());
                    for u in [towards - off, towards + off] {
                        cuts.push(((u - start) * sweep.signum()).rem_euclid(TAU) / sweep.abs());
                    }
                };
                for (on, inward) in self.sides() {
                    cut(inward, EXTRUDE_TOLERANCE - dot(center - on, inward));
                }
                let from = center - self.center;
                let apart = from.x.hypot(from.y);
                cut(
                    from,
                    (reach * reach - apart * apart - radius * radius) / (2.0 * apart),
                );
            }
            _ => return false,
        }
        // A bound the segment never meets gives no number.
        cuts.retain(|t| (0.0..=1.0).contains(t));
        cuts.sort_by(f64::total_cmp);
        cuts.windows(2)
            .any(|t| self.depth(segment_point(seg, (t[0] + t[1]) / 2.0)) > EXTRUDE_TOLERANCE)
    }
}

fn near(a: (f64, f64), b: (f64, f64)) -> bool {
    (a.0 - b.0).hypot(a.1 - b.1) <= CORNER_TOLERANCE
}

fn refused(corner: Vec2, reason: &str) -> PyErr {
    KernelError::new_err(format!(
        "fillet: the corner at {} {reason}",
        repr_point(&[corner.x, corner.y])
    ))
}

/// One boundary with the corners at `at` rounded. The rounds are added to `rounds`.
fn round_loop(
    curves: &[Curve2D],
    at: &[(f64, f64)],
    radius: f64,
    rounds: &mut Vec<Round>,
) -> PyResult<Vec<Curve2D>> {
    let n = curves.len();
    // The round at the start of each curve.
    let mut starts: Vec<Option<Round>> = Vec::with_capacity(n);
    for (i, curve) in curves.iter().enumerate() {
        if !at.iter().any(|&p| near(p, curve.start)) {
            starts.push(None);
            continue;
        }
        let corner = Vec2::new(curve.start.0, curve.start.1);
        let (Some((a, b)), Some((c, d))) = (curves[(i + n - 1) % n].as_line(), curve.as_line())
        else {
            return Err(refused(corner, CURVED));
        };
        // Where another corner of the region is at this point, this one may be smooth.
        starts.push(sharp(b - a, d - c).then(|| round(corner, b - a, d - c, radius)));
    }

    let mut made = Vec::with_capacity(2 * n);
    for (i, curve) in curves.iter().enumerate() {
        let (first, last) = (&starts[i], &starts[(i + 1) % n]);
        if let Some(round) = first {
            made.push(Curve2D::of_segment(round.arc));
        }
        let (Some((a, b)), Some(round)) = (curve.as_line(), first.as_ref().or(last.as_ref()))
        else {
            made.push(curve.clone());
            continue;
        };
        let lost: f64 = [first, last].into_iter().flatten().map(|r| r.setback).sum();
        let left = (b - a).x.hypot((b - a).y) - lost;
        if left.is_nan() || left < -EXTRUDE_TOLERANCE {
            return Err(refused(
                round.corner,
                &format!(
                    "has no room for radius {}: a side next to it is too short",
                    repr_number(radius)
                ),
            ));
        }
        // Two rounds can use up a side and meet.
        if left > EXTRUDE_TOLERANCE {
            made.push(Curve2D::of_segment(Seg2::Line {
                a: first.as_ref().map_or(a, |r| r.end),
                b: last.as_ref().map_or(b, |r| r.start),
            }));
        }
    }
    rounds.extend(starts.into_iter().flatten());
    Ok(made)
}

#[pyfunction]
fn _profile_fillet(
    profile: PyRef<'_, Profile>,
    corners: Vec<(f64, f64)>,
    radius: f64,
) -> PyResult<Profile> {
    let mut rounds = Vec::new();
    let loops = profile
        .loops
        .iter()
        .map(|curves| round_loop(curves, &corners, radius, &mut rounds))
        .collect::<PyResult<Vec<_>>>()?;
    // A kink inside a spline is a corner too, but not one between two curves.
    for &(x, y) in &corners {
        if !rounds
            .iter()
            .any(|r| near((x, y), (r.corner.x, r.corner.y)))
        {
            return Err(refused(Vec2::new(x, y), CURVED));
        }
    }
    if let Some(round) = rounds.iter().find(|r| !r.is_clear(&profile.region)) {
        return Err(refused(
            round.corner,
            &format!(
                "has no room for radius {}: the arc would cross the outline or a hole",
                repr_number(radius)
            ),
        ));
    }
    Profile::of_loops(loops)
        .ok_or_else(|| KernelError::new_err("fillet: the profile has no boundary"))
}

pub(super) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(_profile_boolean, module)?)?;
    module.add_function(wrap_pyfunction!(_profile_corners, module)?)?;
    module.add_function(wrap_pyfunction!(_profile_offset, module)?)?;
    module.add_function(wrap_pyfunction!(_profile_fillet, module)?)?;
    Ok(())
}
