//! Booleans, round offsets and corners of flat regions. SolidCore has no 2D corner fillet, so
//! the rounds between straight lines are made here.

use std::f64::consts::TAU;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use solidcore_ops::boolean::boolean;
use solidcore_ops::prism::{
    extrude_planar_regions, offset_planar_regions, planar_faces_on, planar_regions_boolean,
    region_area, segment_point, EXTRUDE_TOLERANCE,
};
use solidcore_ops::{Body, BooleanOp, Error};
use solidcore_record::{Loop2, Plane, Region2, Seg2, Vec2};

use crate::modeling::{plane, Frame};
use crate::planar::{ends, samples, Curve2D, Profile};
use crate::{kernel_error, repr_number, repr_point, KernelError, Shape};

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

/// The flat faces of `body` on `plane`, in the plane's coordinates. The edges of a face that a
/// boolean cut can be off the plane by more than the tolerance profiles join to, and the kernel
/// leaves out such a face without an error, so the tolerance grows until no face is missing.
fn faces_on(body: &Body, plane: &Plane) -> Result<Vec<Region2>, Error> {
    let order = body.own_order();
    let along = |a: [f64; 3], b: [f64; 3]| a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    let (x, y, origin): ([f64; 3], [f64; 3], [f64; 3]) =
        (plane.x.into(), plane.y.into(), plane.origin.into());
    let (mut expected, mut area) = (0, 0.0);
    for face in 0..order.faces.len() {
        let Some(facing) = body.face_plane_normal(&order, face)? else {
            continue;
        };
        let facing: [f64; 3] = facing.value;
        if along(facing, x).abs().max(along(facing, y).abs()) < 1e-9 {
            let center: [f64; 3] = body.face_centroid(&order, face, 1e-6)?.centroid;
            if (along(center, facing) - along(origin, facing)).abs() < 1e-6 {
                expected += 1;
                area += body.face_area(&order, face, 1e-6)?;
            }
        }
    }
    for tolerance in [EXTRUDE_TOLERANCE, 1e-6, 1e-5, 1e-4] {
        let faces = planar_faces_on(body, &order, plane, tolerance)?;
        if faces.len() >= expected {
            let mut regions: Vec<_> = faces.into_iter().flat_map(|face| face.regions).collect();
            let mut read = 0.0;
            for region in &mut regions {
                join(&mut region.outer);
                region.holes.iter_mut().for_each(join);
                read += region_area(region)?.value.abs();
            }
            if (read - area).abs() <= 1e-4 * area {
                return Ok(regions);
            }
        }
    }
    Err(Error::Unsupported("a cut face that cannot be read"))
}

/// Close the gaps between a loop's segments: at an arc's end where only one of two neighbours is
/// an arc, halfway otherwise.
fn join(lp: &mut Loop2) {
    let n = lp.segs.len();
    if n < 2 {
        return;
    }
    let is_arc = |seg: &Seg2| matches!(seg, Seg2::Arc { .. });
    let joints: Vec<Vec2> = (0..n)
        .map(|i| {
            let (a, b) = (&lp.segs[i], &lp.segs[(i + 1) % n]);
            let (end, start) = (ends(a).2, ends(b).0);
            match (is_arc(a), is_arc(b)) {
                (true, false) => end,
                (false, true) => start,
                _ => (end + start) * 0.5,
            }
        })
        .collect();
    for (i, seg) in lp.segs.iter_mut().enumerate() {
        stretch(seg, joints[(i + n - 1) % n], joints[i]);
    }
}

/// Move the ends of a segment by a small distance. An arc is turned and scaled as a whole.
fn stretch(seg: &mut Seg2, from: Vec2, to: Vec2) {
    let (first, _, last, _) = ends(seg);
    if first == from && last == to {
        return;
    }
    match seg {
        Seg2::Line { a, b } | Seg2::Conic { a, b, .. } => (*a, *b) = (from, to),
        Seg2::Cubic { p0, p3, .. } => (*p0, *p3) = (from, to),
        Seg2::Bezier { n, p } => (p[0], p[usize::from(*n)]) = (from, to),
        Seg2::Arc {
            center,
            radius,
            start,
            ..
        } => {
            let (old, new) = (last - first, to - from);
            let square = dot(old, old);
            if square < 1e-6 * *radius * *radius {
                return; // nearly a whole turn: the chord gives no direction
            }
            let (scale, turn) = (
                dot(old, new) / square,
                (old.x * new.y - old.y * new.x) / square,
            );
            let arm = *center - first;
            *center = from + Vec2::new(arm.x * scale - arm.y * turn, arm.x * turn + arm.y * scale);
            *radius *= scale.hypot(turn);
            *start += turn.atan2(scale);
        }
    }
}

/// Where `plane` cuts `body`. The kernel's own `plane_section_regions` refuses many sections of
/// solids made by booleans, whose curves miss each other by about 1e-6 mm, and with a tolerance
/// that joins them can be wrong where a section curve crosses itself. So the body is cut in two
/// and the cut face read.
fn section(body: &Body, plane: &Plane) -> Result<Vec<Region2>, Error> {
    let (lower, upper) = body.bounds()?;
    let origin = [plane.origin.x, plane.origin.y, plane.origin.z];
    // Farther from the plane's origin than any point of the body.
    let reach = (0..3)
        .map(|i| {
            (lower[i] - origin[i])
                .abs()
                .max((upper[i] - origin[i]).abs())
        })
        .fold(1.0, f64::hypot);
    let square = Region2 {
        outer: Loop2::polygon(&[
            Vec2::new(-reach, -reach),
            Vec2::new(reach, -reach),
            Vec2::new(reach, reach),
            Vec2::new(-reach, reach),
        ]),
        holes: Vec::new(),
    };
    let side = |from: f64, to: f64| {
        let block = extrude_planar_regions(plane, std::slice::from_ref(&square), from, to)?;
        match boolean(body.copy()?, block, BooleanOp::Intersect)? {
            Some(half) => faces_on(&half, plane),
            None => Ok(Vec::new()),
        }
    };
    let mut areas = side(0.0, reach)?;
    if !faces_on(body, plane)?.is_empty() {
        // The plane lies along a face, so each side may hold only some of the section.
        areas.extend(side(-reach, 0.0)?);
    }
    // Areas can overlap, or meet where the plane touches a surface from inside.
    match areas.split_first() {
        Some((first, rest)) if !rest.is_empty() => planar_regions_boolean(
            std::slice::from_ref(first),
            rest,
            BooleanOp::Union,
            EXTRUDE_TOLERANCE,
        ),
        _ => Ok(areas),
    }
}

#[pyfunction]
fn _section(py: Python<'_>, shape: &Shape, frame: Frame) -> PyResult<Vec<Profile>> {
    py.detach(|| section(&shape.body, &plane(frame)))
        .map(|made| made.into_iter().map(Profile::of_region).collect())
        .map_err(|error| kernel_error("section", error))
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
    module.add_function(wrap_pyfunction!(_section, module)?)?;
    module.add_function(wrap_pyfunction!(_profile_fillet, module)?)?;
    Ok(())
}
