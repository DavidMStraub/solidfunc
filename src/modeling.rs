//! Solid construction from placed sections and spatial paths.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use solidcore::eval::{Curve as EvalGeometry, CurveEval, Frame as EvalFrame};
use solidcore::kernel::Kernel;
use solidcore::prism::profile::curve_on_frame;
use solidcore::sweep::cornered::cornered_sweep;
use solidcore::sweep::stations::{Laws, Path, Piece};
use solidcore::Vec3;
use solidcore_ops::sweep::{self, Curve, LoftSection, SweepFrame};
use solidcore_ops::{boolean::boolean, Body, BooleanOp, Error, Result};
use solidcore_record::{Plane, Seg2};

use crate::planar::{Path2D, Profile};
use crate::{kernel_error, repr_count, KernelError, Shape};

pub(super) type Frame = ([f64; 3], [f64; 3], [f64; 3]);

pub(super) fn plane((origin, x, y): Frame) -> Plane {
    Plane {
        origin: origin.into(),
        x: x.into(),
        y: y.into(),
    }
}

fn placed(segments: &[Seg2], plane: &Plane) -> Result<Vec<Curve>> {
    segments
        .iter()
        .map(|segment| {
            // `arc()` already refuses the zero-sweep arcs the kernel cannot place.
            Curve::from_seg2(segment, plane).ok_or(Error::Refused {
                operation: "profile placement",
                reason: "a profile segment cannot be placed; this is a solidfunc bug",
            })
        })
        .collect()
}

fn outer(profile: &Profile) -> PyResult<&[Seg2]> {
    if !profile.region.holes.is_empty() {
        return Err(PyValueError::new_err(
            "loft requires a profile without holes",
        ));
    }
    Ok(&profile.region.outer.segs)
}

/// How far a wall may be from its exact screw surface, in millimetres.
const SCREW_TOLERANCE: f64 = 1e-5;

const JOIN_TOLERANCE: f64 = solidcore_ops::prism::EXTRUDE_TOLERANCE;

fn distance(a: [f64; 3], b: [f64; 3]) -> f64 {
    (a[0] - b[0]).hypot(a[1] - b[1]).hypot(a[2] - b[2])
}

/// One curve of a spatial path with its evaluator and its natural parameter range.
struct Segment {
    evaluator: CurveEval,
    domain: [f64; 2],
}

impl Segment {
    fn new(curve: &Curve) -> PyResult<Self> {
        let (geometry, domain) = match curve {
            &Curve::Line { start, end } => (EvalGeometry::Line { start, end }, [0.0, 1.0]),
            Curve::Nurbs {
                degree,
                points,
                knots,
            } => {
                let domain = [knots[*degree], knots[knots.len() - degree - 1]];
                let geometry = if points.iter().all(|point| point[3] == 1.0) {
                    EvalGeometry::Spline {
                        knots: knots.clone(),
                        points: points.iter().map(|&[x, y, z, _]| [x, y, z]).collect(),
                    }
                } else {
                    EvalGeometry::RationalSpline {
                        knots: knots.clone(),
                        homogeneous: points
                            .iter()
                            .map(|&[x, y, z, w]| [x * w, y * w, z * w, w])
                            .collect(),
                    }
                };
                (geometry, domain)
            }
            &Curve::Arc {
                center,
                axis: [ax, ay, az],
                reference,
                radius,
                start,
                end,
            } => {
                let [x, y, z] = reference;
                let frame = EvalFrame {
                    origin: center,
                    x_axis: reference,
                    y_axis: [ay * z - az * y, az * x - ax * z, ax * y - ay * x],
                };
                (EvalGeometry::Circle { frame, radius }, [start, end])
            }
        };
        let evaluator = CurveEval::new(&geometry)
            .map_err(|error| KernelError::new_err(format!("path evaluation: {error}")))?;
        Ok(Self { evaluator, domain })
    }

    fn point(&self, t: f64) -> Option<[f64; 3]> {
        self.evaluator
            .point(t)
            .map(|point| [point.x, point.y, point.z])
    }

    fn ends(&self) -> PyResult<[[f64; 3]; 2]> {
        match (self.point(self.domain[0]), self.point(self.domain[1])) {
            (Some(start), Some(end)) => Ok([start, end]),
            _ => Err(KernelError::new_err("could not evaluate path endpoints")),
        }
    }
}

/// Move the start (`at_end == false`) or end of a line or clamped spline onto `point`. An arc
/// keeps its shape.
fn snap(curve: &mut Curve, point: [f64; 3], at_end: bool) {
    match curve {
        Curve::Line { start, end } => *if at_end { end } else { start } = point,
        Curve::Nurbs { points, .. } => {
            let index = if at_end { points.len() - 1 } else { 0 };
            let [x, y, z] = point;
            points[index] = [x, y, z, points[index][3]];
        }
        Curve::Arc { .. } => {}
    }
}

/// A connected spatial path, built from solidfunc's curves.
#[pyclass(frozen, module = "solidfunc")]
struct Path3D {
    curves: Vec<Curve>,
    pieces: Vec<Segment>,
    #[pyo3(get)]
    is_closed: bool,
}

impl Path3D {
    fn new(curves: Vec<Curve>) -> PyResult<Self> {
        let pieces = curves
            .iter()
            .map(Segment::new)
            .collect::<PyResult<Vec<_>>>()?;
        let (Some(first), Some(last)) = (pieces.first(), pieces.last()) else {
            return Err(PyValueError::new_err("path needs at least one curve"));
        };
        let is_closed = distance(first.ends()?[0], last.ends()?[1]) <= JOIN_TOLERANCE;
        Ok(Self {
            curves,
            pieces,
            is_closed,
        })
    }

    /// The piece and its own parameter at a fraction of the whole path. Each curve takes
    /// an equal share; at a joint the outgoing curve is used, at the very end the last.
    fn locate(&self, fraction: f64) -> PyResult<(&Segment, f64)> {
        if !(0.0..=1.0).contains(&fraction) {
            return Err(PyValueError::new_err(
                "path parameter must be between 0 and 1",
            ));
        }
        let scaled = fraction * self.pieces.len() as f64;
        let index = (scaled.floor() as usize).min(self.pieces.len() - 1);
        let piece = &self.pieces[index];
        let [a, b] = piece.domain;
        Ok((piece, a + (scaled - index as f64) * (b - a)))
    }

    /// Points along the path, with its ends: one per line, `per_span` per spline knot span or arc.
    fn samples(&self, per_span: usize) -> Vec<[f64; 3]> {
        let mut points = Vec::new();
        for (curve, piece) in self.curves.iter().zip(&self.pieces) {
            let count = match curve {
                Curve::Nurbs { knots, .. } => {
                    per_span * knots.windows(2).filter(|pair| pair[1] > pair[0]).count()
                }
                Curve::Arc { .. } => per_span,
                Curve::Line { .. } => 1,
            };
            let [a, b] = piece.domain;
            points.extend(
                (0..count).filter_map(|k| piece.point(a + (b - a) * k as f64 / count as f64)),
            );
        }
        if let Some(end) = self
            .pieces
            .last()
            .and_then(|piece| piece.point(piece.domain[1]))
        {
            points.push(end);
        }
        points
    }
}

/// Where a closed section crosses itself, from a dense polygon of it projected onto its
/// best-fit plane. Segments that share an end are not compared.
fn self_crossing(path: &Path3D) -> Option<[f64; 3]> {
    let mut points = path.samples(32);
    points.pop(); // the closing point repeats the first
    let n = points.len();
    if n < 4 {
        return None;
    }
    // Newell's normal of the polygon and a basis of its plane.
    let mut normal = [0.0; 3];
    for i in 0..n {
        let (p, q) = (points[i], points[(i + 1) % n]);
        normal[0] += (p[1] - q[1]) * (p[2] + q[2]);
        normal[1] += (p[2] - q[2]) * (p[0] + q[0]);
        normal[2] += (p[0] - q[0]) * (p[1] + q[1]);
    }
    let axis = (0..3).max_by(|&a, &b| normal[a].abs().total_cmp(&normal[b].abs()))?;
    let (u, v) = ((axis + 1) % 3, (axis + 2) % 3);
    let flat: Vec<[f64; 2]> = points.iter().map(|p| [p[u], p[v]]).collect();
    let cross = |a: [f64; 2], b: [f64; 2]| a[0] * b[1] - a[1] * b[0];
    let sub = |a: [f64; 2], b: [f64; 2]| [a[0] - b[0], a[1] - b[1]];
    for i in 0..n {
        let (p, r) = (flat[i], sub(flat[(i + 1) % n], flat[i]));
        for j in i + 2..n {
            if i == 0 && j == n - 1 {
                continue;
            }
            let (q, s) = (flat[j], sub(flat[(j + 1) % n], flat[j]));
            let denominator = cross(r, s);
            if denominator == 0.0 {
                continue;
            }
            let t = cross(sub(q, p), s) / denominator;
            let w = cross(sub(q, p), r) / denominator;
            if (0.0..1.0).contains(&t) && (0.0..1.0).contains(&w) && t > 0.0 && w > 0.0 {
                let (a, b) = (points[i], points[(i + 1) % n]);
                return Some(std::array::from_fn(|k| a[k] + t * (b[k] - a[k])));
            }
        }
    }
    None
}

#[pymethods]
impl Path3D {
    fn __repr__(&self) -> String {
        let state = if self.is_closed { "closed" } else { "open" };
        format!(
            "<Path3D {state}, {}>",
            repr_count(self.curves.len(), "curve")
        )
    }

    /// Return the world XYZ point at a parameter from 0 to 1.
    ///
    /// Each curve (a polyline segment or a whole spline) takes an equal
    /// share of the range. Within a spline the share follows its normalized
    /// knot parameter. The parameter is dimensionless.
    fn point_at(&self, parameter: f64) -> PyResult<(f64, f64, f64)> {
        let (piece, t) = self.locate(parameter)?;
        piece
            .point(t)
            .map(|[x, y, z]| (x, y, z))
            .ok_or_else(|| KernelError::new_err("could not evaluate path point"))
    }

    /// Return the unit XYZ tangent at a parameter from 0 to 1.
    ///
    /// At a joint between curves, use the outgoing curve, and at the final
    /// endpoint use the incoming curve.
    fn tangent_at(&self, parameter: f64) -> PyResult<(f64, f64, f64)> {
        let (piece, t) = self.locate(parameter)?;
        let (_, derivative) = piece
            .evaluator
            .derivs(t)
            .ok_or_else(|| KernelError::new_err("could not evaluate path tangent"))?;
        let tangent = derivative
            .unitize()
            .map_err(|_| KernelError::new_err("path tangent is undefined"))?;
        Ok((tangent.x, tangent.y, tangent.z))
    }
}

#[pyfunction]
fn _polyline3d(points: Vec<[f64; 3]>) -> PyResult<Path3D> {
    if points.len() < 2 || points.iter().flatten().any(|x| !x.is_finite()) {
        return Err(PyValueError::new_err(
            "polyline3d needs at least two finite points",
        ));
    }
    if points.windows(2).any(|pair| pair[0] == pair[1]) {
        return Err(PyValueError::new_err(
            "polyline3d has consecutive duplicate points",
        ));
    }
    let curves = points
        .windows(2)
        .map(|pair| Curve::Line {
            start: pair[0],
            end: pair[1],
        })
        .collect();
    Path3D::new(curves)
}

#[pyfunction]
fn _place_path(path: &Path2D, frame: Frame) -> PyResult<Path3D> {
    let plane = plane(frame);
    let curves = path
        .curves
        .iter()
        .map(|curve| curve.placed(&plane))
        .collect::<Option<Vec<_>>>()
        .ok_or_else(|| KernelError::new_err("place: the kernel cannot place a curve"))?;
    Path3D::new(curves)
}

#[pyfunction]
fn _path3d(paths: Vec<PyRef<'_, Path3D>>) -> PyResult<Path3D> {
    let mut curves: Vec<Curve> = Vec::new();
    let mut end: Option<[f64; 3]> = None;
    for (index, path) in paths.iter().enumerate() {
        let start = path.pieces[0].ends()?[0];
        if let Some(end) = end {
            let gap = distance(start, end);
            if gap > JOIN_TOLERANCE {
                return Err(PyValueError::new_err(format!(
                    "path3d: piece {index} starts {gap:.3e} mm from the end of piece {}",
                    index - 1
                )));
            }
        }
        let first = curves.len();
        curves.extend(path.curves.iter().cloned());
        if let Some(end) = end {
            snap(&mut curves[first], end, false);
        }
        end = Some(path.pieces[path.pieces.len() - 1].ends()?[1]);
    }
    let (Some(first), Some(_)) = (curves.first(), end) else {
        return Err(PyValueError::new_err("path3d needs at least one path"));
    };
    let closed = Path3D::new(curves.clone())?.is_closed;
    if closed {
        let start = Segment::new(first)?.ends()?[0];
        let last = curves.len() - 1;
        snap(&mut curves[last], start, true);
    }
    Path3D::new(curves)
}

#[pyfunction]
fn _bspline3d(degree: usize, knots: Vec<f64>, poles: Vec<[f64; 3]>) -> PyResult<Path3D> {
    if poles.len() <= degree || knots.len() != poles.len() + degree + 1 {
        return Err(PyValueError::new_err(
            "a spline needs more control points than its degree, and matching knots",
        ));
    }
    Path3D::new(vec![Curve::Nurbs {
        degree,
        points: poles.iter().map(|&[x, y, z]| [x, y, z, 1.0]).collect(),
        knots,
    }])
}

#[pyfunction]
fn _revolve(
    py: Python<'_>,
    profile: &Profile,
    frame: Frame,
    origin: [f64; 3],
    axis: [f64; 3],
    angle: f64,
) -> PyResult<Shape> {
    py.detach(|| {
        let boundaries = profile.placed(&plane(frame))?.concat();
        sweep::revolve(&boundaries, origin, axis, angle, true)
    })
    .map(|body| Shape { body })
    .map_err(|error| kernel_error("revolve", error))
}

#[pyfunction]
fn _loft(
    py: Python<'_>,
    sections: Vec<(PyRef<'_, Profile>, Frame)>,
    degree: u32,
) -> PyResult<Shape> {
    let sections: Vec<_> = sections
        .iter()
        .map(|(profile, frame)| {
            Ok(LoftSection {
                plane: plane(*frame),
                segs: outer(profile)?.to_vec(),
            })
        })
        .collect::<PyResult<_>>()?;
    if sections.len() < 2 || !(1..=3).contains(&degree) || degree as usize >= sections.len() {
        return Err(PyValueError::new_err(
            "loft needs more sections than its degree (1 to 3)",
        ));
    }
    py.detach(|| {
        let matching = sweep::match_loft_sections(&sections, 512)?.ok_or(Error::Unsupported(
            "loft sections exceed the matching limit",
        ))?;
        let curves: Vec<_> = matching
            .iter()
            .zip(&sections)
            .map(|(matched, section)| placed(&matched.segs, &section.plane))
            .collect::<Result<_>>()?;
        sweep::loft(&curves, degree, true)
    })
    .map(|body| Shape { body })
    .map_err(|error| kernel_error("loft", error))
}

#[pyfunction]
fn _loft_paths(py: Python<'_>, paths: Vec<PyRef<'_, Path3D>>, degree: u32) -> PyResult<Shape> {
    if paths.len() < 2 || !(1..=3).contains(&degree) || degree as usize >= paths.len() {
        return Err(PyValueError::new_err(
            "loft needs more sections than its degree (1 to 3)",
        ));
    }
    let count = paths[0].curves.len();
    if paths
        .iter()
        .any(|path| !path.is_closed || path.curves.len() != count)
    {
        return Err(PyValueError::new_err(
            "spatial loft sections must be closed paths with corresponding curves",
        ));
    }
    for (index, path) in paths.iter().enumerate() {
        let path: &Path3D = path;
        if let Some([x, y, z]) = py.detach(|| self_crossing(path)) {
            return Err(PyValueError::new_err(format!(
                "loft: section {index} crosses itself near ({x:.3}, {y:.3}, {z:.3}); \
                 interpolating splines overshoot at sharp corners, so join straight \
                 segments and splines with path3d instead"
            )));
        }
    }
    let sections: Vec<_> = paths.iter().map(|path| path.curves.clone()).collect();
    py.detach(|| sweep::loft(&sections, degree, true))
        .map(|body| Shape { body })
        .map_err(|error| kernel_error("loft", error))
}

fn mitred_sweep(segments: &[Seg2], plane: &Plane, curves: &[Curve]) -> Result<Option<Body>> {
    if curves.len() < 2 {
        return Ok(None);
    }
    let vec = |[x, y, z]: [f64; 3]| Vec3::new(x, y, z);
    let Some(pieces) = curves
        .iter()
        .map(|curve| match *curve {
            Curve::Line { start, end } => Some(Piece::Line {
                a: vec(start),
                b: vec(end),
            }),
            Curve::Arc {
                center,
                axis,
                reference,
                radius,
                start,
                end,
            } => {
                let (centre, axis, x) = (vec(center), vec(axis), vec(reference));
                let y = axis.cross(x);
                Some(Piece::Arc {
                    centre,
                    axis,
                    start: centre + x * (radius * start.cos()) + y * (radius * start.sin()),
                    angle: end - start,
                })
            }
            Curve::Nurbs { .. } => None,
        })
        .collect()
    else {
        return Ok(None);
    };
    let path = Path { pieces };
    let record_error = |error: solidcore::SolidError| Error::Record(error.to_string());
    if path.corner_fractions().map_err(record_error)?.is_empty() {
        return Ok(None);
    }

    let mut kernel = Kernel::default();
    let frame = solidcore_convert::plane(plane);
    let profile = segments
        .iter()
        .map(|segment| curve_on_frame(&kernel, &frame, 0.0, &solidcore_convert::seg2(segment)))
        .collect::<solidcore::Result<Vec<_>>>()
        .map_err(record_error)?;
    let normal = vec(frame.x_axis).cross(vec(frame.y_axis));
    let mut body = cornered_sweep(&mut kernel, &profile, normal, &path, &Laws::default())
        .map_err(record_error)?;
    let (record, _) = solidcore_convert::brep::to_record(&mut kernel, &mut body)
        .map_err(|error| Error::Record(error.to_string()))?;
    Body::from_record(&record, false).map(|(body, _)| Some(body))
}

fn sweep_boundary(
    segments: &[Seg2],
    curves: &[Curve],
    plane: &Plane,
    path: &[Curve],
) -> Result<Body> {
    if let Some(body) = mitred_sweep(segments, plane, path)? {
        return Ok(body);
    }
    sweep::sweep_placed(curves, path, SweepFrame::Follow, true).map(|(body, _, _)| body)
}

#[pyfunction]
fn _sweep(py: Python<'_>, profile: &Profile, frame: Frame, path: &Path3D) -> PyResult<Shape> {
    py.detach(|| {
        let plane = plane(frame);
        let whole = profile.placed(&plane)?;
        let mut body = sweep_boundary(&profile.region.outer.segs, &whole[0], &plane, &path.curves)?;
        // Sweep each opening along the same path and subtract it through both end caps.
        for (hole, curves) in profile.region.holes.iter().zip(&whole[1..]) {
            let tool = sweep_boundary(&hole.segs, curves, &plane, &path.curves)?;
            body = boolean(body, tool, BooleanOp::Subtract)?.ok_or(Error::Empty)?;
        }
        Ok(Shape { body })
    })
    .map_err(|error| kernel_error("sweep", error))
}

/// Turn a profile about an axis by `turns` while it rises `pitch` a turn.
#[pyfunction]
fn _sweep_helix(
    py: Python<'_>,
    profile: &Profile,
    frame: Frame,
    origin: [f64; 3],
    axis: [f64; 3],
    pitch: f64,
    turns: f64,
) -> PyResult<Shape> {
    let options = sweep::ScrewSweepOptions {
        law: None,
        tolerance: SCREW_TOLERANCE,
        walls: sweep::ScrewWalls::Joined,
    };
    py.detach(|| {
        let mut bodies = profile
            .placed(&plane(frame))?
            .into_iter()
            .map(|curves| sweep::screw_sweep_with(&curves, origin, axis, pitch, turns, &options));
        let mut body = bodies.next().ok_or(Error::Empty)??;
        for hole in bodies {
            body = boolean(body, hole?, BooleanOp::Subtract)?.ok_or(Error::Empty)?;
        }
        Ok(Shape { body })
    })
    .map_err(|error| kernel_error("sweep_helix", error))
}

pub(super) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<Path3D>()?;
    module.add_function(wrap_pyfunction!(_polyline3d, module)?)?;
    module.add_function(wrap_pyfunction!(_bspline3d, module)?)?;
    module.add_function(wrap_pyfunction!(_path3d, module)?)?;
    module.add_function(wrap_pyfunction!(_place_path, module)?)?;
    module.add_function(wrap_pyfunction!(_revolve, module)?)?;
    module.add_function(wrap_pyfunction!(_loft, module)?)?;
    module.add_function(wrap_pyfunction!(_loft_paths, module)?)?;
    module.add_function(wrap_pyfunction!(_sweep, module)?)?;
    module.add_function(wrap_pyfunction!(_sweep_helix, module)?)?;
    Ok(())
}
