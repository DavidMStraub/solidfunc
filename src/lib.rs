//! Small, private bindings to SolidCore's application operations.
//!
//! Public functions and argument conventions live in the Python package. Bodies never expose
//! a mutating method to Python; a transformation copies its input before editing the copy.

use std::iter;

use pyo3::exceptions::PyValueError;
use pyo3::import_exception;
use pyo3::prelude::*;
use solidcore_ops::measure::{AreaPart, PointClass};
use solidcore_ops::{affine, Body, BooleanOp, Error, Result};
use solidcore_step::write::product::{solidcore_bodies, Header};

mod mesh;
mod modeling;
mod planar;
mod regions;
mod step_import;
mod topology;

// solidfunc defines its errors once, for every kernel.
import_exception!(solidfunc._errors, KernelError);

/// An opaque shape created by solidfunc's construction functions.
#[pyclass(frozen, module = "solidfunc")]
struct Shape {
    body: Body,
}

#[pymethods]
impl Shape {
    /// Face and edge counts. Bounds and volume would cost a kernel computation.
    fn __repr__(&self, py: Python<'_>) -> PyResult<String> {
        let (record, _) = py
            .detach(|| self.body.to_record())
            .map_err(|error| kernel_error("repr", error))?;
        Ok(format!(
            "<Shape: {}, {}>",
            repr_count(record.faces.len(), "face"),
            repr_count(record.edges.len(), "edge")
        ))
    }
}

/// A coordinate for a `__repr__`: at most four decimals, without trailing zeros or `-0`.
fn repr_number(value: f64) -> String {
    let text = format!("{value:.4}");
    let text = text.trim_end_matches('0').trim_end_matches('.');
    if text == "-0" {
        "0".into()
    } else {
        text.into()
    }
}

/// A point for a `__repr__`, such as `(10, 0, 2.5)`.
fn repr_point(coordinates: &[f64]) -> String {
    let parts: Vec<_> = coordinates.iter().copied().map(repr_number).collect();
    format!("({})", parts.join(", "))
}

/// `"1 face"` or `"3 faces"`.
fn repr_count(count: usize, noun: &str) -> String {
    if count == 1 {
        format!("1 {noun}")
    } else {
        format!("{count} {noun}s")
    }
}

fn kernel_error(operation: &str, error: Error) -> PyErr {
    let message = format!("{operation}: {error}");
    match error {
        Error::Argument => PyValueError::new_err(message),
        _ => KernelError::new_err(message),
    }
}

#[pyfunction]
fn _box(py: Python<'_>, origin: [f64; 3], size: [f64; 3]) -> PyResult<Shape> {
    py.detach(|| solidcore_ops::make_box(origin, size))
        .map(|body| Shape { body })
        .map_err(|error| kernel_error("box", error))
}

#[pyfunction]
fn _cylinder(py: Python<'_>, origin: [f64; 3], radius: f64, height: f64) -> PyResult<Shape> {
    py.detach(|| solidcore_ops::make_cylinder(origin, radius, height))
        .map(|body| Shape { body })
        .map_err(|error| kernel_error("cylinder", error))
}

#[pyfunction]
fn _sphere(py: Python<'_>, center: [f64; 3], radius: f64) -> PyResult<Shape> {
    py.detach(|| solidcore_ops::make_sphere(center, radius))
        .map(|body| Shape { body })
        .map_err(|error| kernel_error("sphere", error))
}

#[pyfunction]
fn _cone(
    py: Python<'_>,
    origin: [f64; 3],
    base_radius: f64,
    top_radius: f64,
    height: f64,
) -> PyResult<Shape> {
    py.detach(|| solidcore_ops::make_cone(origin, base_radius, top_radius, height))
        .map(|body| Shape { body })
        .map_err(|error| kernel_error("cone", error))
}

#[pyfunction]
fn _torus(
    py: Python<'_>,
    center: [f64; 3],
    major_radius: f64,
    minor_radius: f64,
) -> PyResult<Shape> {
    py.detach(|| solidcore_ops::make_torus(center, major_radius, minor_radius))
        .map(|body| Shape { body })
        .map_err(|error| kernel_error("torus", error))
}

fn boolean_result(
    py: Python<'_>,
    left: &Shape,
    right: &Shape,
    operation: BooleanOp,
    name: &str,
) -> PyResult<Option<Shape>> {
    py.detach(|| {
        // The kernel consumes both operands, including on failure. Copy even when they alias.
        let left = left.body.copy()?;
        let right = right.body.copy()?;
        solidcore_ops::boolean::boolean(left, right, operation)
    })
    .map(|result| result.map(|body| Shape { body }))
    .map_err(|error| kernel_error(name, error))
}

#[pyfunction]
fn _union(py: Python<'_>, left: &Shape, right: &Shape) -> PyResult<Shape> {
    boolean_result(py, left, right, BooleanOp::Union, "union")?
        .ok_or_else(|| kernel_error("union", Error::Empty))
}

#[pyfunction]
fn _union_all(py: Python<'_>, shapes: Vec<PyRef<'_, Shape>>) -> PyResult<Shape> {
    let bodies: Vec<&Body> = shapes.iter().map(|shape| &shape.body).collect();
    py.detach(|| {
        // The kernel consumes its operands; copy so the inputs stay unchanged.
        let copies = bodies
            .iter()
            .map(|body| body.copy())
            .collect::<Result<Vec<_>>>()?;
        solidcore_ops::boolean::union_all(copies)
    })
    .map(|body| Shape { body })
    .map_err(|error| kernel_error("union", error))
}

#[pyfunction]
fn _intersection(py: Python<'_>, left: &Shape, right: &Shape) -> PyResult<Option<Shape>> {
    boolean_result(py, left, right, BooleanOp::Intersect, "intersection")
}

#[pyfunction]
fn _difference(py: Python<'_>, left: &Shape, right: &Shape) -> PyResult<Option<Shape>> {
    boolean_result(py, left, right, BooleanOp::Subtract, "difference")
}

#[pyfunction]
fn _volume(py: Python<'_>, shape: &Shape, relative_accuracy: f64) -> PyResult<f64> {
    py.detach(|| shape.body.volume(relative_accuracy))
        .map_err(|error| kernel_error("volume", error))
}

#[pyfunction]
fn _area(py: Python<'_>, shape: &Shape, relative_accuracy: f64) -> PyResult<f64> {
    py.detach(|| shape.body.area(relative_accuracy))
        .map_err(|error| kernel_error("area", error))
}

/// The centre of the shape's volume (its centre of mass at uniform density).
#[pyfunction]
fn _centroid(py: Python<'_>, shape: &Shape, relative_accuracy: f64) -> PyResult<[f64; 3]> {
    py.detach(|| shape.body.mass_properties(relative_accuracy))
        .map(|estimate| estimate.centroid)
        .map_err(|error| kernel_error("centroid", error))
}

/// The distance between two solids: zero where they touch or share material.
#[pyfunction]
fn _distance(py: Python<'_>, left: &Shape, right: &Shape) -> PyResult<f64> {
    py.detach(|| distance(&left.body, &right.body))
        .map_err(|error| kernel_error("distance", error))?
        .ok_or_else(|| KernelError::new_err("distance: SolidCore did not find the closest points"))
}

/// `None` if the search for the closest points does not settle. SolidCore's `solid_gap` would
/// prove its answer, but gives up on many curved shapes, such as a pin in one of a plate's holes.
fn distance(a: &Body, b: &Body) -> Result<Option<f64>> {
    let (a_record, a_order) = a.to_record()?;
    let (b_record, b_order) = b.to_record()?;
    let a_faces: Vec<_> = (0..a_record.faces.len()).collect();
    let b_faces: Vec<_> = (0..b_record.faces.len()).collect();
    let start = a.closest_faces(&a_order, &a_faces, b, &b_order, &b_faces)?;
    if start.distance <= 0.0 {
        return Ok(Some(0.0));
    }
    // Faces apart can still belong to a solid buried in the other's material.
    if reaches_into(a, b)? || reaches_into(b, a)? {
        return Ok(Some(0.0));
    }
    // The solver can stop short of the closest points, even for a ball beside a box, or find
    // points that are only closest nearby. The closest point to a point is reliable, so go
    // back and forth until nothing is gained, also from the closest of points spread over
    // both solids.
    let spread = |body: &Body, order| -> Result<Vec<_>> {
        let samples = body.area_samples(order, SPACING, SAMPLES, AreaPart::ALL)?;
        Ok(samples.points.iter().map(|sample| sample.point).collect())
    };
    let b_points = spread(b, &b_order)?;
    let near = |p: &[f64; 3]| {
        let squared = |q: &[f64; 3]| (0..3).map(|i| (p[i] - q[i]).powi(2)).sum::<f64>();
        b_points.iter().map(squared).fold(f64::INFINITY, f64::min)
    };
    let a_points = spread(a, &a_order)?;
    let sampled = a_points
        .iter()
        .min_by(|p, q| near(p).total_cmp(&near(q)))
        .copied();

    let step = |on_a: [f64; 3]| -> Result<_> {
        let nearest = b.closest_to_point(&b_order, &b_faces, &[], on_a)?;
        let on_b = nearest.ok_or(Error::Exception)?.to;
        let nearest = a.closest_to_point(&a_order, &a_faces, &[], on_b)?;
        nearest.ok_or(Error::Exception)
    };
    let mut gap = start.distance;
    for start in iter::once(start.from).chain(sampled) {
        let mut on_a = start;
        let mut settled = false;
        for _ in 0..MAX_ROUNDS {
            let first = step(on_a)?;
            let second = step(first.to)?;
            gap = gap.min(first.distance).min(second.distance);
            settled = first.distance - second.distance < SETTLED;
            if settled {
                break;
            }
            on_a = ahead(on_a, first.to, second.to);
        }
        if !settled {
            return Ok(None);
        }
    }
    Ok(Some(gap))
}

/// Where three points in a row are heading if each step is shorter than the last by the same
/// factor. Between surfaces almost in contact the steps are many and small.
fn ahead(first: [f64; 3], second: [f64; 3], third: [f64; 3]) -> [f64; 3] {
    let length = |p: [f64; 3], q: [f64; 3]| {
        let squared = (0..3).map(|i| (q[i] - p[i]).powi(2)).sum::<f64>();
        squared.sqrt()
    };
    let (before, last) = (length(first, second), length(second, third));
    if last >= before {
        return third;
    }
    let factor = last / (before - last);
    std::array::from_fn(|i| third[i] + factor * (third[i] - second[i]))
}

/// Rounds of two steps between two solids before their closest points count as not found.
const MAX_ROUNDS: usize = 500;
/// The gain of a step, in mm, at which the closest points count as found.
const SETTLED: f64 = 1e-10;
/// How densely to spread points over a solid, in mm, and how many to use at most.
const SPACING: f64 = 0.1;
const SAMPLES: usize = 400;

/// Whether a point under some face of `body` lies in the material of `other`.
fn reaches_into(body: &Body, other: &Body) -> Result<bool> {
    let points = body.material_points(usize::MAX)?;
    for class in other.classify_points(&points)? {
        if matches!(class?, PointClass::Inside) {
            return Ok(true);
        }
    }
    Ok(false)
}

fn transformed(shape: &Shape, matrix: &affine::Matrix) -> Result<Shape> {
    let body = shape.body.copy()?;
    body.transform(matrix)?;
    Ok(Shape { body })
}

#[pyfunction]
fn _translate(py: Python<'_>, shape: &Shape, offset: [f64; 3]) -> PyResult<Shape> {
    py.detach(|| transformed(shape, &affine::translation(offset)?))
        .map_err(|error| kernel_error("translate", error))
}

#[pyfunction]
fn _rotate(
    py: Python<'_>,
    shape: &Shape,
    origin: [f64; 3],
    axis: [f64; 3],
    angle: f64,
) -> PyResult<Shape> {
    py.detach(|| transformed(shape, &affine::rotation(origin, axis, angle)?))
        .map_err(|error| kernel_error("rotate", error))
}

/// Map world coordinates onto a frame: the origin to `origin` and the X, Y, and Z axes to
/// the given orthonormal directions.
#[pyfunction]
fn _place(
    py: Python<'_>,
    shape: &Shape,
    origin: [f64; 3],
    x: [f64; 3],
    y: [f64; 3],
    z: [f64; 3],
) -> PyResult<Shape> {
    let row = |[a, b, c]: [f64; 3], w: f64| [a, b, c, w];
    let matrix = [row(x, 0.0), row(y, 0.0), row(z, 0.0), row(origin, 1.0)];
    py.detach(|| transformed(shape, &matrix))
        .map_err(|error| kernel_error("place", error))
}

#[pyfunction]
fn _mirror(py: Python<'_>, shape: &Shape, origin: [f64; 3], normal: [f64; 3]) -> PyResult<Shape> {
    py.detach(|| transformed(shape, &affine::reflection(origin, normal)?))
        .map_err(|error| kernel_error("mirror", error))
}

#[pyfunction]
fn _bounds(py: Python<'_>, shape: &Shape) -> PyResult<([f64; 3], [f64; 3])> {
    py.detach(|| shape.body.bounds())
        .map_err(|error| kernel_error("bounds", error))
}

#[pyfunction]
fn _step_text(py: Python<'_>, shape: &Shape, file_name: &str, name: &str) -> PyResult<String> {
    py.detach(|| {
        let header = Header {
            file_name: file_name.to_owned(),
            originating_system: "solidfunc".to_owned(),
            preprocessor_version: format!("solidfunc {}", env!("CARGO_PKG_VERSION")),
            ..Header::default()
        };
        solidcore_bodies(&[(name, &shape.body)], &header)
    })
    .map_err(|error| KernelError::new_err(format!("export_step: {error}")))
}

#[pymodule]
fn _core(module: &Bound<'_, PyModule>) -> PyResult<()> {
    // SolidCore leaves its fixes of defects inherited from SMLib off unless the application
    // names them. Without them, an extruded arc is a spline, not a circle and a cylinder.
    solidcore_ops::session::set_fixes(solidcore::kernel::UpstreamFixes::NAMES.iter().copied())
        .map_err(|error| KernelError::new_err(error.to_string()))?;
    module.add("KERNEL", "solidcore")?;
    module.add_class::<Shape>()?;
    module.add_function(wrap_pyfunction!(_box, module)?)?;
    module.add_function(wrap_pyfunction!(_cylinder, module)?)?;
    module.add_function(wrap_pyfunction!(_sphere, module)?)?;
    module.add_function(wrap_pyfunction!(_cone, module)?)?;
    module.add_function(wrap_pyfunction!(_torus, module)?)?;
    module.add_function(wrap_pyfunction!(_area, module)?)?;
    module.add_function(wrap_pyfunction!(_centroid, module)?)?;
    module.add_function(wrap_pyfunction!(_union, module)?)?;
    module.add_function(wrap_pyfunction!(_union_all, module)?)?;
    module.add_function(wrap_pyfunction!(_place, module)?)?;
    module.add_function(wrap_pyfunction!(_intersection, module)?)?;
    module.add_function(wrap_pyfunction!(_difference, module)?)?;
    module.add_function(wrap_pyfunction!(_distance, module)?)?;
    module.add_function(wrap_pyfunction!(_volume, module)?)?;
    module.add_function(wrap_pyfunction!(_translate, module)?)?;
    module.add_function(wrap_pyfunction!(_rotate, module)?)?;
    module.add_function(wrap_pyfunction!(_bounds, module)?)?;
    module.add_function(wrap_pyfunction!(_step_text, module)?)?;
    module.add_function(wrap_pyfunction!(_mirror, module)?)?;
    step_import::register(module)?;
    topology::register(module)?;
    modeling::register(module)?;
    mesh::register(module)?;
    planar::register(module)?;
    regions::register(module)
}
