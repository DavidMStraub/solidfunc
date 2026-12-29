//! XY curves, connected paths and filled profiles on springrep's sketch segments.

use std::f64::consts::TAU;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyTuple;
use springrep::geom::{BSpline, NurbsCurve};
use springrep::math::{Frame, Point3, Vec2, Vec3};
use springrep::profile::{NamedSegment, Profile as Sketch, ProfileLoop, Segment};
use springrep::sweep;

use crate::{Shape, feature, kernel_error, repr_count, repr_number, repr_point, value_error};

/// The distance within which path ends join, the same as the SolidCore backend's.
pub(crate) const JOIN_TOLERANCE: f64 = 1e-7;

/// A directed XY curve. Its start and end are (x, y) coordinates in mm.
#[pyclass(frozen, module = "solidfunc.planar")]
#[derive(Clone)]
pub(crate) struct Curve2D {
    pub(crate) segment: Segment,
    #[pyo3(get)]
    start: (f64, f64),
    #[pyo3(get)]
    end: (f64, f64),
}

#[pymethods]
impl Curve2D {
    fn __repr__(&self) -> String {
        let kind = match &self.segment {
            Segment::Line { .. } => "line".to_string(),
            Segment::Arc { radius, .. } | Segment::Circle { radius, .. } => {
                format!("arc r={}", repr_number(*radius))
            }
            Segment::Ellipse { .. } => "ellipse".to_string(),
            _ => "spline".to_string(),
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
pub(crate) struct Path2D {
    pub(crate) curves: Vec<Curve2D>,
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

    #[getter]
    fn curves<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyTuple>> {
        PyTuple::new(py, self.curves.iter().cloned())
    }
}

impl Path2D {
    fn as_loop(&self) -> PyResult<ProfileLoop> {
        if !self.is_closed {
            return Err(PyValueError::new_err(
                "profile boundaries must be closed paths",
            ));
        }
        Ok(ProfileLoop {
            segments: self
                .curves
                .iter()
                .flat_map(|curve| closable(curve.segment.clone()))
                .enumerate()
                .map(|(i, segment)| NamedSegment::new(segment, format!("s{i}")))
                .collect(),
        })
    }
}

/// A segment as a loop can hold it: an arc of a whole turn, which springrep does not close by
/// itself, as two halves.
pub(crate) fn closable(segment: Segment) -> Vec<Segment> {
    match segment {
        Segment::Arc {
            center,
            radius,
            start,
            sweep,
        } if sweep.abs() == TAU => [start, start + 0.5 * sweep]
            .map(|start| Segment::Arc {
                center,
                radius,
                start,
                sweep: 0.5 * sweep,
            })
            .to_vec(),
        segment => vec![segment],
    }
}

/// An opaque filled region in the XY plane, optionally with holes.
#[pyclass(frozen, module = "solidfunc")]
pub(crate) struct Profile {
    pub(crate) sketch: Sketch,
}

#[pymethods]
impl Profile {
    #[getter]
    fn hole_count(&self) -> usize {
        self.sketch.loops.len().saturating_sub(1)
    }

    fn __repr__(&self) -> String {
        match self.sketch.loops.len() - 1 {
            0 => "<Profile>".into(),
            holes => format!("<Profile with {}>", repr_count(holes, "hole")),
        }
    }
}

fn same_point(a: (f64, f64), b: (f64, f64)) -> bool {
    (a.0 - b.0).hypot(a.1 - b.1) <= JOIN_TOLERANCE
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
        segment: Segment::Line {
            a: Vec2::new(start.0, start.1),
            b: Vec2::new(end.0, end.1),
        },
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
        return Err(PyValueError::new_err(
            "arc needs a finite center and angles, a positive finite radius, and a nonzero sweep of at most one turn",
        ));
    }
    let start = start.rem_euclid(TAU);
    let [x, y] = center;
    let point = |angle: f64| (x + radius * angle.cos(), y + radius * angle.sin());
    let first = point(start);
    let full = sweep.abs() == TAU;
    let last = if full { first } else { point(start + sweep) };
    let centre = Vec2::new(x, y);
    // springrep's whole circle starts at +X; other starts stay one full-turn arc.
    let segment = if full && start == 0.0 {
        Segment::Circle {
            center: centre,
            radius,
            ccw: sweep > 0.0,
        }
    } else {
        Segment::Arc {
            center: centre,
            radius,
            start,
            sweep,
        }
    };
    Ok(Curve2D {
        segment,
        start: first,
        end: last,
    })
}

/// An ellipse from its own +X point. springrep's major axis is the longer one.
#[pyfunction]
fn _ellipse(center: [f64; 2], radius_x: f64, radius_y: f64, rotation: f64) -> Curve2D {
    let [x, y] = center;
    let start = (x + radius_x * rotation.cos(), y + radius_x * rotation.sin());
    let quarter = if radius_y > radius_x { TAU / 4.0 } else { 0.0 };
    Curve2D {
        segment: Segment::Ellipse {
            center: Vec2::new(x, y),
            rotation: rotation + quarter,
            major: radius_x.max(radius_y),
            minor: radius_x.min(radius_y),
            start: -quarter,
            sweep: TAU,
        },
        start,
        end: start,
    }
}

/// A clamped B-spline. springrep's `BSpline` stops at degree 3 and closes a loop by itself only
/// when periodic, so a higher degree or a closed curve is its `NurbsCurve`.
#[pyfunction]
fn _bspline(degree: usize, knots: Vec<f64>, poles: Vec<[f64; 2]>) -> PyResult<Curve2D> {
    let (Some(&[x0, y0]), Some(&[x1, y1])) = (poles.first(), poles.last()) else {
        return Err(PyValueError::new_err("a spline needs control points"));
    };
    let (start, end) = ((x0, y0), (x1, y1));
    let error = |error| kernel_error("spline", error);
    let segment = if degree > 3 || same_point(start, end) {
        let ctrl = poles.iter().map(|&[x, y]| Point3::new(x, y, 0.0)).collect();
        Segment::Nurbs {
            curve: NurbsCurve::new(degree, knots, ctrl, None).map_err(error)?,
            reversed: false,
        }
    } else {
        let ctrl = poles.iter().map(|&[x, y]| Vec3::new(x, y, 0.0)).collect();
        Segment::Spline {
            curve: BSpline::new(degree, knots, ctrl).map_err(error)?,
            reversed: false,
        }
    };
    Ok(Curve2D {
        segment,
        start,
        end,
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

/// Winding number of `polygon` about `p`: nonzero inside.
pub(crate) fn winding(polygon: &[Vec2], p: Vec2) -> i32 {
    let mut w = 0;
    for i in 0..polygon.len() {
        let (a, b) = (polygon[i], polygon[(i + 1) % polygon.len()]);
        let side = (b - a).cross(p - a);
        if a.y <= p.y {
            if b.y > p.y && side > 0.0 {
                w += 1;
            }
        } else if b.y <= p.y && side < 0.0 {
            w -= 1;
        }
    }
    w
}

fn crosses(a: &[Vec2], b: &[Vec2]) -> bool {
    let edges = |p: &[Vec2]| {
        (0..p.len())
            .map(|i| (p[i], p[(i + 1) % p.len()]))
            .collect::<Vec<_>>()
    };
    let (ea, eb) = (edges(a), edges(b));
    ea.iter().any(|&(p, p2)| {
        eb.iter().any(|&(q, q2)| {
            let (r, s) = (p2 - p, q2 - q);
            let d = r.cross(s);
            if d == 0.0 {
                return false;
            }
            let t = (q - p).cross(s) / d;
            let u = (q - p).cross(r) / d;
            (0.0..=1.0).contains(&t) && (0.0..=1.0).contains(&u)
        })
    })
}

/// Whether `inner` lies strictly inside `outer`.
fn inside(inner: &[Vec2], outer: &[Vec2]) -> bool {
    inner.iter().all(|&p| winding(outer, p) != 0) && !crosses(inner, outer)
}

#[pyfunction]
fn _profile(outer: &Path2D, holes: Vec<PyRef<'_, Path2D>>) -> PyResult<Profile> {
    let outer = outer.as_loop()?;
    let outer_polygon = outer.polygon();
    let mut loops: Vec<ProfileLoop> = Vec::with_capacity(holes.len());
    let mut polygons: Vec<Vec<Vec2>> = Vec::new();
    for hole in holes {
        let hole = hole.as_loop()?;
        let polygon = hole.polygon();
        if !inside(&polygon, &outer_polygon) {
            return Err(PyValueError::new_err(
                "profile holes must lie strictly inside the outer boundary",
            ));
        }
        if polygons.iter().any(|other| {
            crosses(&polygon, other)
                || polygon.iter().any(|&p| winding(other, p) != 0)
                || other.iter().any(|&p| winding(&polygon, p) != 0)
        }) {
            return Err(PyValueError::new_err("profile holes must be disjoint"));
        }
        polygons.push(polygon);
        loops.push(hole);
    }
    for (name, lp) in
        std::iter::once(("profile", &outer)).chain(loops.iter().map(|l| ("profile hole", l)))
    {
        if lp.signed_area2() == 0.0 {
            return Err(PyValueError::new_err(format!(
                "{name} requires a nonzero signed area"
            )));
        }
    }
    let sketch = Sketch { loops: vec![outer] }
        .with_holes(loops)
        .normalized()
        .map_err(|error| value_error("profile", error))?;
    Ok(Profile { sketch })
}

/// The springrep frame of solidfunc's `(origin, x, y)` plane tuple.
pub(crate) fn frame((origin, x, y): ([f64; 3], [f64; 3], [f64; 3])) -> PyResult<Frame> {
    let (x, y) = (crate::vector(x), crate::vector(y));
    Frame::new(crate::point(origin), x.cross(y), x).map_err(|error| value_error("plane", error))
}

#[pyfunction]
fn _extrude(
    py: Python<'_>,
    profile: &Profile,
    distance: f64,
    plane: ([f64; 3], [f64; 3], [f64; 3]),
) -> PyResult<Shape> {
    if !distance.is_finite() || distance == 0.0 {
        return Err(PyValueError::new_err("distance must be finite and nonzero"));
    }
    let frame = frame(plane)?;
    py.detach(|| sweep::extrude(&profile.sketch, &frame, distance, &feature("extrude")))
        .map(|brep| Shape { brep })
        .map_err(|error| kernel_error("extrude", error))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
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
