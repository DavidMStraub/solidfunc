//! Bindings for XY curves, connected paths and filled profiles.

use std::f64::consts::TAU;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyTuple;
use solidcore_ops::prism::{
    extrude_planar_regions, loop_placement, region_area, LoopPlacement, EXTRUDE_TOLERANCE,
};
use solidcore_ops::sweep::{self, Curve};
use solidcore_ops::{boolean::boolean, spline, Body, BooleanOp, Error, Result};
use solidcore_record::{Loop2, Plane, Region2, Seg2, Vec2, MAX_BEZIER_CTRL};

use crate::{kernel_error, repr_count, repr_number, repr_point, Shape};

/// A planar NURBS curve: control points (x, y, weight) and clamped knots.
#[derive(Clone)]
struct Nurbs2 {
    degree: usize,
    knots: Vec<f64>,
    points: Vec<[f64; 3]>,
    kind: &'static str,
}

/// A directed XY curve. Its start and end are (x, y) coordinates in mm.
#[pyclass(frozen, module = "solidfunc.planar")]
#[derive(Clone)]
pub(super) struct Curve2D {
    /// The kernel's profile segments, end to end: one, or a spline's or an ellipse's pieces.
    segments: Vec<Seg2>,
    /// The whole curve where it is not one segment.
    nurbs: Option<Nurbs2>,
    #[pyo3(get)]
    pub(super) start: (f64, f64),
    #[pyo3(get)]
    end: (f64, f64),
}

#[pymethods]
impl Curve2D {
    fn __repr__(&self) -> String {
        let kind = match (&self.nurbs, self.segments.first()) {
            (Some(nurbs), _) => nurbs.kind.to_string(),
            (None, Some(Seg2::Arc { radius, .. })) => format!("arc r={}", repr_number(*radius)),
            _ => "line".to_string(),
        };
        format!(
            "<Curve2D {kind}, {} to {}>",
            repr_point(&[self.start.0, self.start.1]),
            repr_point(&[self.end.0, self.end.1])
        )
    }
}

/// An ordered chain of connected XY curves.
#[pyclass(frozen, module = "solidfunc.planar")]
pub(super) struct Path2D {
    pub(super) curves: Vec<Curve2D>,
    #[pyo3(get)]
    is_closed: bool,
}

#[pymethods]
impl Path2D {
    fn __repr__(&self) -> String {
        let state = if self.is_closed { "closed" } else { "open" };
        format!(
            "<Path2D {state}, {}>",
            repr_count(self.curves.len(), "curve")
        )
    }

    /// Get the curves in traversal order.
    #[getter]
    fn curves<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyTuple>> {
        PyTuple::new(py, self.curves.iter().cloned())
    }
}

impl Curve2D {
    /// One of the kernel's segments as a curve.
    pub(super) fn of_segment(segment: Seg2) -> Curve2D {
        let (start, _, end, _) = ends(&segment);
        Curve2D {
            segments: vec![segment],
            nurbs: None,
            start: (start.x, start.y),
            end: (end.x, end.y),
        }
    }

    /// The ends of a straight line, `None` for any other curve.
    pub(super) fn as_line(&self) -> Option<(Vec2, Vec2)> {
        match (&self.nurbs, self.segments.as_slice()) {
            (None, &[Seg2::Line { a, b }]) => Some((a, b)),
            _ => None,
        }
    }

    /// This curve on `plane`, as one spatial curve.
    pub(super) fn placed(&self, plane: &Plane) -> Option<Curve> {
        let Some(nurbs) = &self.nurbs else {
            return Curve::from_seg2(self.segments.first()?, plane);
        };
        let (o, x, y) = (plane.origin, plane.x, plane.y);
        let points = nurbs
            .points
            .iter()
            .map(|&[u, v, w]| {
                [
                    o.x + u * x.x + v * y.x,
                    o.y + u * x.y + v * y.y,
                    o.z + u * x.z + v * y.z,
                    w,
                ]
            })
            .collect();
        Some(Curve::Nurbs {
            degree: nurbs.degree,
            points,
            knots: nurbs.knots.clone(),
        })
    }
}

impl Path2D {
    pub(super) fn as_loop(&self) -> PyResult<Loop2> {
        if !self.is_closed {
            return Err(PyValueError::new_err(
                "profile boundaries must be closed paths",
            ));
        }
        Ok(Loop2 {
            segs: self
                .curves
                .iter()
                .flat_map(|curve| curve.segments.iter().copied())
                .collect(),
        })
    }
}

/// An opaque filled region in the XY plane, optionally with holes.
#[pyclass(frozen, module = "solidfunc")]
pub(super) struct Profile {
    pub(super) region: Region2,
    /// The outer boundary, then the holes, as drawn: a spline or an ellipse as one curve, where
    /// `region` has its pieces.
    pub(super) loops: Vec<Vec<Curve2D>>,
}

impl Profile {
    /// Every boundary on `plane`, the outer one first, each curve whole.
    pub(super) fn placed(&self, plane: &Plane) -> Result<Vec<Vec<Curve>>> {
        self.loops
            .iter()
            .map(|curves| {
                curves
                    .iter()
                    // `arc()` already refuses the zero-sweep arcs the kernel cannot place.
                    .map(|curve| {
                        curve.placed(plane).ok_or(Error::Refused {
                            operation: "profile placement",
                            reason: "a profile curve cannot be placed; this is a solidfunc bug",
                        })
                    })
                    .collect()
            })
            .collect()
    }

    /// The profile of a region the kernel made, each segment one curve.
    pub(super) fn of_region(region: Region2) -> Profile {
        let curves = |lp: &Loop2| lp.segs.iter().copied().map(Curve2D::of_segment).collect();
        Profile {
            loops: region.loops().map(curves).collect(),
            region,
        }
    }

    /// The profile of closed boundaries that are known to fit together, the outer one first.
    pub(super) fn of_loops(loops: Vec<Vec<Curve2D>>) -> Option<Profile> {
        let mut segments = loops.iter().map(|curves| Loop2 {
            segs: curves
                .iter()
                .flat_map(|curve| curve.segments.iter().copied())
                .collect(),
        });
        let region = Region2 {
            outer: segments.next()?,
            holes: segments.collect(),
        };
        Some(Profile { region, loops })
    }

    fn has_freeform(&self) -> bool {
        self.loops.iter().flatten().any(|c| c.nurbs.is_some())
    }
}

#[pymethods]
impl Profile {
    #[getter]
    fn hole_count(&self) -> usize {
        self.region.holes.len()
    }

    fn __repr__(&self) -> String {
        match self.region.holes.len() {
            0 => "<Profile>".into(),
            holes => format!("<Profile with {}>", repr_count(holes, "hole")),
        }
    }
}

fn same_point(a: (f64, f64), b: (f64, f64)) -> bool {
    (a.0 - b.0).hypot(a.1 - b.1) <= EXTRUDE_TOLERANCE
}

#[pyfunction]
fn _line(start: (f64, f64), end: (f64, f64)) -> PyResult<Curve2D> {
    if [start.0, start.1, end.0, end.1]
        .iter()
        .any(|x| !x.is_finite())
        || start == end
    {
        return Err(PyValueError::new_err(
            "line needs distinct, finite endpoints",
        ));
    }
    Ok(Curve2D {
        segments: vec![Seg2::Line {
            a: Vec2::new(start.0, start.1),
            b: Vec2::new(end.0, end.1),
        }],
        nurbs: None,
        start,
        end,
    })
}

#[pyfunction]
fn _arc(center: [f64; 2], radius: f64, start: f64, sweep: f64) -> PyResult<Curve2D> {
    if !(center.iter().all(|x| x.is_finite())
        && radius.is_finite()
        && radius > 0.0
        && start.is_finite()
        && sweep.abs() > 0.0
        && sweep.abs() <= TAU)
    {
        return Err(PyValueError::new_err("arc needs a finite center and angles, a positive finite radius, and a nonzero sweep of at most one turn"));
    }
    let start = start.rem_euclid(TAU);
    let [x, y] = center;
    let point = |angle: f64| (x + radius * angle.cos(), y + radius * angle.sin());
    let first = point(start);
    let last = if sweep.abs() == TAU {
        first
    } else {
        point(start + sweep)
    };
    if [first.0, first.1, last.0, last.1]
        .iter()
        .any(|x| !x.is_finite())
    {
        return Err(PyValueError::new_err("arc endpoints must be finite"));
    }
    Ok(Curve2D {
        segments: vec![Seg2::Arc {
            center: Vec2::from(center),
            radius,
            start,
            sweep,
        }],
        nurbs: None,
        start: first,
        end: last,
    })
}

/// An ellipse as four exact conic arcs, a quarter each, from its own +X point.
#[pyfunction]
fn _ellipse(center: [f64; 2], radius_x: f64, radius_y: f64, rotation: f64) -> Curve2D {
    let (sin, cos) = rotation.sin_cos();
    let at = |x: f64, y: f64| {
        let (x, y) = (x * radius_x, y * radius_y);
        [center[0] + x * cos - y * sin, center[1] + x * sin + y * cos]
    };
    let w = std::f64::consts::FRAC_1_SQRT_2;
    let ends = [at(1.0, 0.0), at(0.0, 1.0), at(-1.0, 0.0), at(0.0, -1.0)];
    let apexes = [at(1.0, 1.0), at(-1.0, 1.0), at(-1.0, -1.0), at(1.0, -1.0)];
    let mut points = Vec::with_capacity(9);
    let mut segments = Vec::with_capacity(4);
    for i in 0..4 {
        let (a, apex, b) = (ends[i], apexes[i], ends[(i + 1) % 4]);
        points.extend([[a[0], a[1], 1.0], [apex[0], apex[1], w]]);
        segments.push(Seg2::Conic {
            a: a.into(),
            apex: apex.into(),
            b: b.into(),
            w,
        });
    }
    let [x, y] = ends[0];
    points.push([x, y, 1.0]);
    Curve2D {
        segments,
        nurbs: Some(Nurbs2 {
            degree: 2,
            knots: vec![0., 0., 0., 1., 1., 2., 2., 3., 3., 4., 4., 4.],
            points,
            kind: "ellipse",
        }),
        start: (x, y),
        end: (x, y),
    }
}

/// One Bézier piece as a profile segment.
fn bezier_segment(points: &[[f64; 2]]) -> Option<Seg2> {
    Some(match *points {
        [a, b] => Seg2::Line {
            a: a.into(),
            b: b.into(),
        },
        [a, apex, b] => Seg2::Conic {
            a: a.into(),
            apex: apex.into(),
            b: b.into(),
            w: 1.0,
        },
        [p0, p1, p2, p3] => Seg2::Cubic {
            p0: p0.into(),
            p1: p1.into(),
            p2: p2.into(),
            p3: p3.into(),
        },
        _ => {
            let mut p = [Vec2::new(0.0, 0.0); MAX_BEZIER_CTRL];
            if points.len() > p.len() {
                return None;
            }
            for (to, &from) in p.iter_mut().zip(points) {
                *to = from.into();
            }
            Seg2::Bezier {
                n: u8::try_from(points.len() - 1).ok()?,
                p,
            }
        }
    })
}

#[pyfunction]
fn _bspline(degree: usize, knots: Vec<f64>, poles: Vec<[f64; 2]>) -> PyResult<Curve2D> {
    let pieces = spline::spline(degree, &knots, &poles)
        .and_then(|whole| spline::bezier_pieces(&whole))
        .and_then(|pieces| match pieces.as_slice() {
            // The kernel refuses a segment that ends where it starts.
            [loop_] if poles.first() == poles.last() => {
                spline::split(loop_, 0.5).map(|(a, b)| vec![a, b])
            }
            _ => Ok(pieces),
        })
        .map_err(|error| kernel_error("spline", error))?;
    let segments = pieces
        .iter()
        .map(|piece| bezier_segment(&spline::control(piece)))
        .collect::<Option<Vec<_>>>();
    let (Some(segments), Some(&[x0, y0]), Some(&[x1, y1])) =
        (segments, poles.first(), poles.last())
    else {
        return Err(PyValueError::new_err("the spline's degree is too high"));
    };
    Ok(Curve2D {
        segments,
        nurbs: Some(Nurbs2 {
            degree,
            knots,
            points: poles.iter().map(|&[x, y]| [x, y, 1.0]).collect(),
            kind: "spline",
        }),
        start: (x0, y0),
        end: (x1, y1),
    })
}

#[pyfunction]
fn _path(curves: Vec<PyRef<'_, Curve2D>>) -> PyResult<Path2D> {
    let (Some(first), Some(last)) = (curves.first(), curves.last()) else {
        return Err(PyValueError::new_err("path needs at least one curve"));
    };
    if curves
        .windows(2)
        .any(|pair| !same_point(pair[0].end, pair[1].start))
    {
        return Err(PyValueError::new_err(
            "path curves must connect end to start in order",
        ));
    }
    Ok(Path2D {
        is_closed: same_point(last.end, first.start),
        curves: curves.iter().map(|curve| (**curve).clone()).collect(),
    })
}

fn check_area(operation: &str, region: &Region2) -> PyResult<()> {
    let area = region_area(region).map_err(|error| kernel_error(operation, error))?;
    if area.sign().is_none() {
        return Err(PyValueError::new_err(format!(
            "{operation} requires a nonzero signed area"
        )));
    }
    Ok(())
}

/// A segment's start, its direction there, its end, and its direction there.
pub(super) fn ends(segment: &Seg2) -> (Vec2, Vec2, Vec2, Vec2) {
    let along = |points: &[Vec2]| {
        let first = points[0];
        let out = points[1..]
            .iter()
            .map(|&p| p - first)
            .find(|d| d.x != 0.0 || d.y != 0.0)
            .unwrap_or(Vec2::new(0.0, 0.0));
        let last = points[points.len() - 1];
        let back = points[..points.len() - 1]
            .iter()
            .rev()
            .map(|&p| last - p)
            .find(|d| d.x != 0.0 || d.y != 0.0)
            .unwrap_or(Vec2::new(0.0, 0.0));
        (first, out, last, back)
    };
    match *segment {
        Seg2::Line { a, b } => (a, b - a, b, b - a),
        Seg2::Arc {
            center,
            radius,
            start,
            sweep,
        } => {
            let at = |u: f64| Vec2::new(center.x + radius * u.cos(), center.y + radius * u.sin());
            let turning = |u: f64| Vec2::new(-u.sin(), u.cos()) * sweep.signum();
            (
                at(start),
                turning(start),
                at(start + sweep),
                turning(start + sweep),
            )
        }
        Seg2::Cubic { p0, p1, p2, p3 } => along(&[p0, p1, p2, p3]),
        Seg2::Conic { a, apex, b, .. } => along(&[a, apex, b]),
        Seg2::Bezier { n, p } => along(&p[..=usize::from(n)]),
    }
}

/// The point at `t` in [0, 1] of a Bézier with control points (x, y, weight).
fn bezier_point(mut p: Vec<[f64; 3]>, t: f64) -> [f64; 2] {
    for [x, y, w] in &mut p {
        *x *= *w;
        *y *= *w;
    }
    while p.len() > 1 {
        p = p
            .windows(2)
            .map(|q| std::array::from_fn(|k| q[0][k] * (1.0 - t) + q[1][k] * t))
            .collect();
    }
    let [x, y, w] = p[0];
    [x / w, y / w]
}

/// Points along a segment from its start, its end left out.
pub(super) fn samples(segment: &Seg2) -> Vec<[f64; 2]> {
    let one = |p: Vec2| [p.x, p.y, 1.0];
    let control = match *segment {
        Seg2::Line { a, .. } => return vec![[a.x, a.y]],
        Seg2::Arc {
            center,
            radius,
            start,
            sweep,
        } => {
            return (0..64)
                .map(|k| start + sweep * f64::from(k) / 64.0)
                .map(|u| [center.x + radius * u.cos(), center.y + radius * u.sin()])
                .collect()
        }
        Seg2::Cubic { p0, p1, p2, p3 } => [p0, p1, p2, p3].map(one).to_vec(),
        Seg2::Conic { a, apex, b, w } => vec![one(a), [apex.x, apex.y, w], one(b)],
        Seg2::Bezier { n, p } => p[..=usize::from(n)].iter().copied().map(one).collect(),
    };
    (0..32)
        .map(|k| bezier_point(control.clone(), f64::from(k) / 32.0))
        .collect()
}

/// Where `lp` lies against `other`. The kernel decides it for lines and arcs only, so loops with
/// splines or conics are compared as dense polygons; loops that meet give `None`.
fn placement(lp: &Loop2, other: &Loop2) -> Option<LoopPlacement> {
    let analytic = |lp: &Loop2| {
        lp.segs
            .iter()
            .all(|s| matches!(s, Seg2::Line { .. } | Seg2::Arc { .. }))
    };
    if analytic(lp) && analytic(other) {
        return loop_placement(lp, other, EXTRUDE_TOLERANCE);
    }
    let polygon = |lp: &Loop2| lp.segs.iter().flat_map(samples).collect::<Vec<_>>();
    let (a, b) = (polygon(lp), polygon(other));
    let sides = |p: &[[f64; 2]]| {
        (0..p.len())
            .map(|i| (p[i], p[(i + 1) % p.len()]))
            .collect::<Vec<_>>()
    };
    let cross = |o: [f64; 2], p: [f64; 2], q: [f64; 2]| {
        (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])
    };
    // Sides on one line can still lie apart.
    let apart = |p: [f64; 2], p2: [f64; 2], q: [f64; 2], q2: [f64; 2]| {
        (0..2).any(|k| p[k].max(p2[k]) < q[k].min(q2[k]) || q[k].max(q2[k]) < p[k].min(p2[k]))
    };
    let theirs = sides(&b);
    for (p, p2) in sides(&a) {
        for &(q, q2) in &theirs {
            if !apart(p, p2, q, q2)
                && cross(p, p2, q) * cross(p, p2, q2) <= 0.0
                && cross(q, q2, p) * cross(q, q2, p2) <= 0.0
            {
                return None;
            }
        }
    }
    // Nothing crosses, so one point decides: count the sides a ray along +x meets.
    let p = a[0];
    let hits = theirs
        .iter()
        .filter(|(q, q2)| (q[1] > p[1]) != (q2[1] > p[1]))
        .filter(|(q, q2)| p[0] < q[0] + (p[1] - q[1]) / (q2[1] - q[1]) * (q2[0] - q[0]))
        .count();
    Some(if hits % 2 == 1 {
        LoopPlacement::Inside
    } else {
        LoopPlacement::Outside
    })
}

#[pyfunction]
fn _profile(outer: &Path2D, holes: Vec<PyRef<'_, Path2D>>) -> PyResult<Profile> {
    let mut drawn = vec![outer.curves.clone()];
    let outer = outer.as_loop()?;
    let mut loops = Vec::with_capacity(holes.len());
    for hole in holes {
        drawn.push(hole.curves.clone());
        let hole = hole.as_loop()?;
        if placement(&hole, &outer) != Some(LoopPlacement::Inside) {
            return Err(PyValueError::new_err(
                "profile holes must lie strictly inside the outer boundary",
            ));
        }
        if loops.iter().any(|other| {
            placement(&hole, other) != Some(LoopPlacement::Outside)
                || placement(other, &hole) != Some(LoopPlacement::Outside)
        }) {
            return Err(PyValueError::new_err("profile holes must be disjoint"));
        }
        loops.push(hole);
    }

    // The kernel normalizes winding for extrusion. Check the area of each boundary
    // separately so the caller can supply any winding.
    let alone = |outer: &Loop2| Region2 {
        outer: outer.clone(),
        holes: Vec::new(),
    };
    for hole in &loops {
        check_area("profile hole", &alone(hole))?;
    }
    check_area("profile", &alone(&outer))?;
    Ok(Profile {
        region: Region2 {
            outer,
            holes: loops,
        },
        loops: drawn,
    })
}

/// A prism on whole curves, so that a spline or an ellipse sweeps one wall: the kernel's region
/// prism makes one for each of its pieces. Holes are cut out.
fn extrude_whole(profile: &Profile, plane: &Plane, distance: f64) -> Result<Body> {
    let (x, y) = (plane.x, plane.y);
    let normal = [
        x.y * y.z - x.z * y.y,
        x.z * y.x - x.x * y.z,
        x.x * y.y - x.y * y.x,
    ]
    .map(|c| c * distance.signum());
    let mut bodies = profile.placed(plane)?.into_iter().map(|curves| {
        let corner = sweep::DraftCorner::Curvature;
        sweep::extrude(&curves, normal, distance.abs(), 0.0, corner, true)
    });
    let mut body = bodies.next().ok_or(Error::Empty)??;
    for hole in bodies {
        body = boolean(body, hole?, BooleanOp::Subtract)?.ok_or(Error::Empty)?;
    }
    Ok(body)
}

#[pyfunction]
fn _extrude(
    py: Python<'_>,
    profile: &Profile,
    distance: f64,
    plane: crate::modeling::Frame,
) -> PyResult<Shape> {
    if !distance.is_finite() || distance == 0.0 {
        return Err(PyValueError::new_err("distance must be finite and nonzero"));
    }
    let plane = crate::modeling::plane(plane);
    py.detach(|| {
        if profile.has_freeform() {
            return extrude_whole(profile, &plane, distance);
        }
        extrude_planar_regions(
            &plane,
            std::slice::from_ref(&profile.region),
            distance.min(0.0),
            distance.max(0.0),
        )
    })
    .map(|body| Shape { body })
    .map_err(|error| kernel_error("extrude", error))
}

pub(super) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<Curve2D>()?;
    module.add_class::<Path2D>()?;
    module.add_class::<Profile>()?;
    module.add_function(wrap_pyfunction!(_line, module)?)?;
    module.add_function(wrap_pyfunction!(_arc, module)?)?;
    module.add_function(wrap_pyfunction!(_ellipse, module)?)?;
    module.add_function(wrap_pyfunction!(_bspline, module)?)?;
    module.add_function(wrap_pyfunction!(_path, module)?)?;
    module.add_function(wrap_pyfunction!(_profile, module)?)?;
    module.add_function(wrap_pyfunction!(_extrude, module)?)?;
    Ok(())
}
