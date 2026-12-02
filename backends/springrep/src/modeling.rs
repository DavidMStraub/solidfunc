//! Solid construction from placed sections and spatial paths.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use springrep::geom::{BSpline, Curve};
use springrep::loft::{self, Section};
use springrep::math::{Frame, Point3, Vec2, Vec3};
use springrep::profile::{NamedSegment, Profile as Sketch, ProfileLoop, Segment};
use springrep::sweep::{self, Leg};

use crate::planar::{JOIN_TOLERANCE, Profile, frame};
use crate::{KernelError, Shape, feature, kernel_error, point, repr_count};

type PlaneTuple = ([f64; 3], [f64; 3], [f64; 3]);

/// One curve of a spatial path.
#[derive(Clone)]
enum Piece {
    Line(Point3, Point3),
    Spline(BSpline),
}

impl Piece {
    fn domain(&self) -> (f64, f64) {
        match self {
            Piece::Line(..) => (0.0, 1.0),
            Piece::Spline(s) => s.domain(),
        }
    }

    fn point(&self, t: f64) -> Point3 {
        match self {
            Piece::Line(a, b) => *a + (*b - *a) * t,
            Piece::Spline(s) => {
                let p = s.eval(t);
                Point3::new(p.x, p.y, p.z)
            }
        }
    }

    fn derivative(&self, t: f64) -> Vec3 {
        match self {
            Piece::Line(a, b) => *b - *a,
            Piece::Spline(s) => s.eval_ders(t, 1)[1],
        }
    }

    fn ends(&self) -> [Point3; 2] {
        let (a, b) = self.domain();
        [self.point(a), self.point(b)]
    }

    /// This piece with its start (`at_end == false`) or end moved onto `p`.
    fn snapped(&self, p: Point3, at_end: bool) -> PyResult<Piece> {
        Ok(match self {
            Piece::Line(a, b) => {
                if at_end {
                    Piece::Line(*a, p)
                } else {
                    Piece::Line(p, *b)
                }
            }
            Piece::Spline(s) => {
                let mut ctrl = s.control_points().to_vec();
                let index = if at_end { ctrl.len() - 1 } else { 0 };
                ctrl[index] = Vec3::new(p.x, p.y, p.z);
                Piece::Spline(
                    BSpline::new(s.degree(), s.knots().to_vec(), ctrl)
                        .map_err(|error| kernel_error("path3d", error))?,
                )
            }
        })
    }

    fn curve(&self) -> PyResult<Curve> {
        match self {
            Piece::Line(a, b) => {
                let line = springrep::geom::Line::through(*a, *b)
                    .ok_or_else(|| PyValueError::new_err("a path segment has no length"))?;
                Ok(Curve::Line(line.0))
            }
            Piece::Spline(s) => Ok(Curve::BSpline(s.clone())),
        }
    }
}

/// A connected spatial path. Construct it with polyline3d, spline3d, or path3d.
#[pyclass(frozen, module = "solidfunc")]
struct Path3D {
    pieces: Vec<Piece>,
    #[pyo3(get)]
    is_closed: bool,
}

impl Path3D {
    fn new(pieces: Vec<Piece>) -> PyResult<Self> {
        let (Some(first), Some(last)) = (pieces.first(), pieces.last()) else {
            return Err(PyValueError::new_err("path needs at least one curve"));
        };
        let is_closed = first.ends()[0].dist(last.ends()[1]) <= JOIN_TOLERANCE;
        Ok(Self { pieces, is_closed })
    }

    fn locate(&self, fraction: f64) -> PyResult<(&Piece, f64)> {
        if !(0.0..=1.0).contains(&fraction) {
            return Err(PyValueError::new_err(
                "path parameter must be between 0 and 1",
            ));
        }
        let scaled = fraction * self.pieces.len() as f64;
        let index = (scaled.floor() as usize).min(self.pieces.len() - 1);
        let piece = &self.pieces[index];
        let (a, b) = piece.domain();
        Ok((piece, a + (scaled - index as f64) * (b - a)))
    }

    /// Points along the path with its ends: one per line, `per_span` per spline knot span.
    fn samples(&self, per_span: usize) -> Vec<Point3> {
        let mut points = Vec::new();
        for piece in &self.pieces {
            let count = match piece {
                Piece::Spline(s) => per_span * s.knots().windows(2).filter(|w| w[1] > w[0]).count(),
                Piece::Line(..) => 1,
            };
            let (a, b) = piece.domain();
            points.extend((0..count).map(|k| piece.point(a + (b - a) * k as f64 / count as f64)));
        }
        if let Some(last) = self.pieces.last() {
            points.push(last.ends()[1]);
        }
        points
    }
}

#[pymethods]
impl Path3D {
    fn __repr__(&self) -> String {
        let state = if self.is_closed { "closed" } else { "open" };
        format!(
            "<Path3D {state}, {}>",
            repr_count(self.pieces.len(), "curve")
        )
    }

    fn point_at(&self, parameter: f64) -> PyResult<(f64, f64, f64)> {
        let (piece, t) = self.locate(parameter)?;
        Ok(crate::triple(piece.point(t)))
    }

    fn tangent_at(&self, parameter: f64) -> PyResult<(f64, f64, f64)> {
        let (piece, t) = self.locate(parameter)?;
        let tangent = piece
            .derivative(t)
            .unit()
            .ok_or_else(|| KernelError::new_err("path tangent is undefined"))?;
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
    Path3D::new(
        points
            .windows(2)
            .map(|pair| Piece::Line(point(pair[0]), point(pair[1])))
            .collect(),
    )
}

#[pyfunction]
fn _path3d(paths: Vec<PyRef<'_, Path3D>>) -> PyResult<Path3D> {
    let mut pieces: Vec<Piece> = Vec::new();
    let mut end: Option<Point3> = None;
    for (index, path) in paths.iter().enumerate() {
        let start = path.pieces[0].ends()[0];
        let first = pieces.len();
        pieces.extend(path.pieces.iter().cloned());
        if let Some(end) = end {
            let gap = start.dist(end);
            if gap > JOIN_TOLERANCE {
                return Err(PyValueError::new_err(format!(
                    "path3d: piece {index} starts {gap:.3e} mm from the end of piece {}",
                    index - 1
                )));
            }
            pieces[first] = pieces[first].snapped(end, false)?;
        }
        end = pieces.last().map(|piece| piece.ends()[1]);
    }
    if pieces.is_empty() {
        return Err(PyValueError::new_err("path3d needs at least one path"));
    }
    if Path3D::new(pieces.clone())?.is_closed {
        let start = pieces[0].ends()[0];
        let last = pieces.len() - 1;
        pieces[last] = pieces[last].snapped(start, true)?;
    }
    Path3D::new(pieces)
}

/// springrep interpolates at chord-length parameters with the degree the point count allows:
/// a cubic from four points on, a quadratic through three, a line through two.
#[pyfunction]
fn _spline(points: Vec<[f64; 3]>, degree: usize) -> PyResult<Path3D> {
    if points.len() <= degree || !(1..=3).contains(&degree) {
        return Err(PyValueError::new_err(
            "spline3d needs a degree from 1 to 3 and more points than its degree",
        ));
    }
    if degree != 3.min(points.len() - 1) {
        return Err(KernelError::new_err(format!(
            "spline3d: springrep interpolates {} points with degree {}, not {degree}",
            points.len(),
            3.min(points.len() - 1)
        )));
    }
    let data: Vec<Vec3> = points.iter().map(|&[x, y, z]| Vec3::new(x, y, z)).collect();
    let spline = BSpline::interpolate(&data).map_err(|error| kernel_error("spline", error))?;
    Path3D::new(vec![Piece::Spline(spline)])
}

#[pyfunction]
fn _revolve(
    py: Python<'_>,
    profile: &Profile,
    plane: PlaneTuple,
    origin: [f64; 3],
    axis: [f64; 3],
    angle: f64,
) -> PyResult<Shape> {
    let frame = frame(plane)?;
    py.detach(|| {
        sweep::revolve(
            &profile.sketch,
            &frame,
            point(origin),
            crate::vector(axis),
            angle,
            &feature("revolve"),
        )
    })
    .map(|brep| Shape { brep })
    .map_err(|error| kernel_error("revolve", error))
}

fn check_degree(count: usize, degree: u32) -> PyResult<()> {
    if count < 2 || !(1..=3).contains(&degree) || degree as usize >= count {
        return Err(PyValueError::new_err(
            "loft needs more sections than its degree (1 to 3)",
        ));
    }
    Ok(())
}

/// springrep lofts ruled or smooth; it chooses a smooth loft's degree itself.
fn lofted(py: Python<'_>, sections: Vec<Section>, degree: u32) -> PyResult<Shape> {
    py.detach(|| loft::loft(&sections, degree == 1, &feature("loft")))
        .map(|brep| Shape { brep })
        .map_err(|error| kernel_error("loft", error))
}

#[pyfunction]
fn _loft(
    py: Python<'_>,
    sections: Vec<(PyRef<'_, Profile>, PlaneTuple)>,
    degree: u32,
) -> PyResult<Shape> {
    check_degree(sections.len(), degree)?;
    let sections = sections
        .iter()
        .map(|(profile, plane)| Ok(Section::new(profile.sketch.clone(), frame(*plane)?)))
        .collect::<PyResult<Vec<_>>>()?;
    lofted(py, sections, degree)
}

/// Where a closed section crosses itself, from a dense polygon of it projected onto its
/// best-fit plane. Segments that share an end are not compared.
fn self_crossing(points: &[Point3], normal: Vec3) -> Option<Point3> {
    let n = points.len();
    let axis = [normal.x.abs(), normal.y.abs(), normal.z.abs()]
        .iter()
        .enumerate()
        .max_by(|a, b| a.1.total_cmp(b.1))
        .map_or(2, |(i, _)| i);
    let flat: Vec<Vec2> = points
        .iter()
        .map(|p| match axis {
            0 => Vec2::new(p.y, p.z),
            1 => Vec2::new(p.z, p.x),
            _ => Vec2::new(p.x, p.y),
        })
        .collect();
    for i in 0..n {
        let (p, r) = (flat[i], flat[(i + 1) % n] - flat[i]);
        for j in i + 2..n {
            if i == 0 && j == n - 1 {
                continue;
            }
            let (q, s) = (flat[j], flat[(j + 1) % n] - flat[j]);
            let d = r.cross(s);
            if d == 0.0 {
                continue;
            }
            let t = (q - p).cross(s) / d;
            let w = (q - p).cross(r) / d;
            if t > 0.0 && t < 1.0 && w > 0.0 && w < 1.0 {
                let (a, b) = (points[i], points[(i + 1) % n]);
                return Some(a + (b - a) * t);
            }
        }
    }
    None
}

/// `s` with the knot `u` inserted once (Boehm's algorithm): the same curve, one more control
/// point.
fn insert_knot(knots: &mut Vec<f64>, ctrl: &mut Vec<Vec3>, degree: usize, u: f64) {
    let k = knots
        .iter()
        .rposition(|&knot| knot <= u)
        .unwrap_or(degree)
        .min(ctrl.len() - 1);
    let mut next = Vec::with_capacity(ctrl.len() + 1);
    for i in 0..=ctrl.len() {
        next.push(if i + degree <= k {
            ctrl[i]
        } else if i > k {
            ctrl[i - 1]
        } else {
            let a = (u - knots[i]) / (knots[i + degree] - knots[i]);
            ctrl[i - 1] * (1.0 - a) + ctrl[i] * a
        });
    }
    knots.insert(k + 1, u);
    *ctrl = next;
}

/// A clamped spline cut in two at the middle of its domain, exactly: springrep closes a loop of
/// one segment only with a periodic curve, so a closed clamped spline goes in as two halves.
fn halves(s: &BSpline) -> PyResult<[BSpline; 2]> {
    let degree = s.degree();
    let (t0, t1) = s.domain();
    let u = 0.5 * (t0 + t1);
    let (mut knots, mut ctrl) = (s.knots().to_vec(), s.control_points().to_vec());
    let present = knots.iter().filter(|&&k| k == u).count();
    for _ in present..degree {
        insert_knot(&mut knots, &mut ctrl, degree, u);
    }
    let first = knots.iter().position(|&k| k == u).unwrap_or(0);
    let last = first + degree - 1;
    let mut left_knots = knots[..=last].to_vec();
    left_knots.push(u);
    let left_ctrl = ctrl[..=last - degree].to_vec();
    let mut right_knots = vec![u];
    right_knots.extend_from_slice(&knots[first..]);
    let right_ctrl = ctrl[first - 1..].to_vec();
    let make = |knots, ctrl| {
        BSpline::new(degree, knots, ctrl).map_err(|error| kernel_error("loft", error))
    };
    Ok([make(left_knots, left_ctrl)?, make(right_knots, right_ctrl)?])
}

/// A closed planar spatial path as a profile on its own plane. springrep lofts only through
/// planar sections, so a section off its plane is refused.
fn planar_section(index: usize, path: &Path3D) -> PyResult<Section> {
    let mut points = path.samples(32);
    points.pop();
    let n = points.len();
    let mut normal = Vec3::new(0.0, 0.0, 0.0);
    for i in 0..n {
        let (p, q) = (points[i], points[(i + 1) % n]);
        normal += Vec3::new(
            (p.y - q.y) * (p.z + q.z),
            (p.z - q.z) * (p.x + q.x),
            (p.x - q.x) * (p.y + q.y),
        );
    }
    let normal = normal
        .unit()
        .ok_or_else(|| PyValueError::new_err(format!("loft: section {index} encloses no area")))?;
    if let Some(p) = self_crossing(&points, normal) {
        return Err(PyValueError::new_err(format!(
            "loft: section {index} crosses itself near ({:.3}, {:.3}, {:.3}); \
             interpolating splines overshoot at sharp corners, so join straight \
             segments and splines with path3d instead",
            p.x, p.y, p.z
        )));
    }
    let origin = points[0];
    let off = points
        .iter()
        .map(|&p| (p - origin).dot(normal).abs())
        .fold(0.0, f64::max);
    if off > 1e-6 {
        return Err(KernelError::new_err(format!(
            "loft: section {index} is not planar ({off:.2e} mm off its plane); springrep lofts \
             only through planar sections"
        )));
    }
    let tangent = path.pieces[0].derivative(path.pieces[0].domain().0);
    let frame = Frame::new(origin, normal, tangent).map_err(|error| kernel_error("loft", error))?;
    let local = |p: Point3| {
        let d = p - origin;
        Vec2::new(d.dot(frame.x), d.dot(frame.y))
    };
    let pieces = match path.pieces.as_slice() {
        [Piece::Spline(s)] => halves(s)?.map(Piece::Spline).to_vec(),
        pieces => pieces.to_vec(),
    };
    let segments = pieces
        .iter()
        .enumerate()
        .map(|(i, piece)| {
            let segment = match piece {
                Piece::Line(a, b) => Segment::Line {
                    a: local(*a),
                    b: local(*b),
                },
                Piece::Spline(s) => {
                    let ctrl = s
                        .control_points()
                        .iter()
                        .map(|c| {
                            let q = local(Point3::new(c.x, c.y, c.z));
                            Vec3::new(q.x, q.y, 0.0)
                        })
                        .collect();
                    Segment::Spline {
                        curve: BSpline::new(s.degree(), s.knots().to_vec(), ctrl)
                            .map_err(|error| kernel_error("loft", error))?,
                        reversed: false,
                    }
                }
            };
            Ok(NamedSegment::new(segment, format!("s{i}")))
        })
        .collect::<PyResult<Vec<_>>>()?;
    let sketch = Sketch {
        loops: vec![ProfileLoop { segments }],
    };
    Ok(Section::new(sketch, frame))
}

#[pyfunction]
fn _loft_paths(py: Python<'_>, paths: Vec<PyRef<'_, Path3D>>, degree: u32) -> PyResult<Shape> {
    check_degree(paths.len(), degree)?;
    let count = paths[0].pieces.len();
    if paths
        .iter()
        .any(|path| !path.is_closed || path.pieces.len() != count)
    {
        return Err(PyValueError::new_err(
            "spatial loft sections must be closed paths with corresponding curves",
        ));
    }
    let sections = paths
        .iter()
        .enumerate()
        .map(|(index, path)| planar_section(index, path))
        .collect::<PyResult<Vec<_>>>()?;
    lofted(py, sections, degree)
}

/// A polyline as springrep's legs: straight runs, mitred where the heading turns. Collinear
/// runs merge.
fn legs(pieces: &[Piece]) -> Option<(Vec3, Vec<Leg>)> {
    let mut runs: Vec<(Vec3, f64)> = Vec::new();
    for piece in pieces {
        let Piece::Line(a, b) = piece else {
            return None;
        };
        let d = *b - *a;
        let (length, heading) = (d.norm(), d.unit()?);
        match runs.last_mut() {
            Some((h, l)) if h.cross(heading).norm() < 1e-12 && h.dot(heading) > 0.0 => {
                *l += length;
            }
            _ => runs.push((heading, length)),
        }
    }
    let mut out = Vec::new();
    for (i, &(heading, length)) in runs.iter().enumerate() {
        if i > 0 {
            let previous = runs[i - 1].0;
            let turn = previous.cross(heading);
            let angle = turn.norm().atan2(previous.dot(heading));
            out.push(Leg::Miter {
                angle,
                axis: turn.unit()?,
            });
        }
        out.push(Leg::Line { length });
    }
    Some((runs.first()?.0, out))
}

#[pyfunction]
fn _sweep(py: Python<'_>, profile: &Profile, plane: PlaneTuple, path: &Path3D) -> PyResult<Shape> {
    let sketch_frame = frame(plane)?;
    let name = feature("sweep");
    if let Some((heading, legs)) = legs(&path.pieces) {
        // `along` starts the profile along its frame's z: the first leg's heading.
        let start = Frame::new(sketch_frame.origin, heading, sketch_frame.x)
            .map_err(|error| kernel_error("sweep", error))?;
        return py
            .detach(|| sweep::along(&profile.sketch, &start, &legs, &name))
            .map(|brep| Shape { brep })
            .map_err(|error| kernel_error("sweep", error));
    }
    let [piece] = path.pieces.as_slice() else {
        return Err(KernelError::new_err(
            "sweep: the springrep backend sweeps along a polyline or a single spline, \
             not a path of both",
        ));
    };
    let curve = piece.curve()?;
    py.detach(|| {
        sweep::along_curve(
            &profile.sketch,
            &sketch_frame,
            &curve,
            piece.domain(),
            0.0,
            &name,
        )
    })
    .map(|brep| Shape { brep })
    .map_err(|error| kernel_error("sweep", error))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<Path3D>()?;
    module.add_function(wrap_pyfunction!(_polyline3d, module)?)?;
    module.add_function(wrap_pyfunction!(_spline, module)?)?;
    module.add_function(wrap_pyfunction!(_path3d, module)?)?;
    module.add_function(wrap_pyfunction!(_revolve, module)?)?;
    module.add_function(wrap_pyfunction!(_loft, module)?)?;
    module.add_function(wrap_pyfunction!(_loft_paths, module)?)?;
    module.add_function(wrap_pyfunction!(_sweep, module)?)?;
    Ok(())
}
