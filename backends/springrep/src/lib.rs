//! An experimental springrep backend for solidfunc's private `_core` interface.
//!
//! It implements the same private functions and classes as the SolidCore extension, so the
//! Python package runs unchanged on either kernel (`SOLIDFUNC_KERNEL=springrep`). Where
//! springrep cannot honour a contract, the function raises `KernelError` naming the gap.

use std::sync::atomic::{AtomicU64, Ordering};

use pyo3::create_exception;
use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use springrep::math::{Point3, Transform, Vec3};
use springrep::topo::Brep;
use springrep::{Error, boolean, edit, measure, primitive, step};

mod mesh;
mod modeling;
mod planar;
mod topology;

create_exception!(_core_springrep, KernelError, PyRuntimeError);
create_exception!(_core_springrep, EmptyResultError, PyValueError);

/// An opaque shape created by solidfunc's construction functions.
#[pyclass(frozen, module = "solidfunc")]
pub(crate) struct Shape {
    pub(crate) brep: Brep,
}

#[pymethods]
impl Shape {
    fn __add__(&self, py: Python<'_>, other: &Shape) -> PyResult<Shape> {
        _union(py, self, other)
    }

    /// Intersect like `intersection`, but raise `EmptyResultError` when the operands share no
    /// material.
    fn __and__(&self, py: Python<'_>, other: &Shape) -> PyResult<Shape> {
        _intersection(py, self, other)?.ok_or_else(|| {
            EmptyResultError::new_err(
                "intersection found no shared material; use intersection() to receive None instead",
            )
        })
    }

    /// Subtract like `difference`, but raise `EmptyResultError` when no material remains.
    fn __sub__(&self, py: Python<'_>, other: &Shape) -> PyResult<Shape> {
        _difference(py, self, other)?.ok_or_else(|| {
            EmptyResultError::new_err(
                "subtraction removed all material; use difference() to receive None instead",
            )
        })
    }

    fn __repr__(&self) -> String {
        let edges = self
            .brep
            .edge_ids()
            .filter(|&e| !self.brep.edge(e).is_degenerate())
            .count();
        format!(
            "<Shape: {}, {}>",
            repr_count(self.brep.face_count(), "face"),
            repr_count(edges, "edge")
        )
    }

    #[pyo3(signature = (*, accept=None))]
    fn __cad_interface__<'py>(
        slf: &Bound<'py, Self>,
        accept: Option<Bound<'py, PyAny>>,
    ) -> PyResult<Bound<'py, PyAny>> {
        slf.py()
            .import("solidfunc._interface")?
            .call_method1("_cad_interface", (slf, accept))
    }

    #[pyo3(signature = (include=None, exclude=None))]
    fn _repr_mimebundle_<'py>(
        slf: &Bound<'py, Self>,
        include: Option<Bound<'py, PyAny>>,
        exclude: Option<Bound<'py, PyAny>>,
    ) -> PyResult<Bound<'py, PyAny>> {
        slf.py()
            .import("solidfunc._display")?
            .call_method1("mimebundle", (slf, include, exclude))
    }
}

/// A coordinate for a `__repr__`: at most four decimals, without trailing zeros or `-0`.
pub(crate) fn repr_number(value: f64) -> String {
    let text = format!("{value:.4}");
    let text = text.trim_end_matches('0').trim_end_matches('.');
    if text == "-0" {
        "0".into()
    } else {
        text.into()
    }
}

pub(crate) fn repr_point(coordinates: &[f64]) -> String {
    let parts: Vec<_> = coordinates.iter().copied().map(repr_number).collect();
    format!("({})", parts.join(", "))
}

pub(crate) fn repr_count(count: usize, noun: &str) -> String {
    if count == 1 {
        format!("1 {noun}")
    } else {
        format!("{count} {noun}s")
    }
}

/// springrep names every face after the operation that made it. solidfunc selects by
/// reference, not by name, so each operation gets a fresh feature name.
pub(crate) fn feature(kind: &str) -> String {
    static NEXT: AtomicU64 = AtomicU64::new(1);
    format!("{kind}{}", NEXT.fetch_add(1, Ordering::Relaxed))
}

/// A failed kernel operation. solidfunc checks argument values before it calls the kernel, so
/// springrep's `InvalidInput` here means an operation the kernel could not build, as SolidCore
/// reports it, not a bad argument.
pub(crate) fn kernel_error(operation: &str, error: Error) -> PyErr {
    KernelError::new_err(format!("{operation}: {error}"))
}

/// A refused argument value, for the checks this binding makes itself.
pub(crate) fn value_error(operation: &str, error: Error) -> PyErr {
    PyValueError::new_err(format!("{operation}: {error}"))
}

fn finite(operation: &str, what: &str, values: &[f64]) -> PyResult<()> {
    if values.iter().all(|x| x.is_finite()) {
        Ok(())
    } else {
        Err(PyValueError::new_err(format!(
            "{operation}: {what} must be finite"
        )))
    }
}

pub(crate) fn point([x, y, z]: [f64; 3]) -> Point3 {
    Point3::new(x, y, z)
}

pub(crate) fn vector([x, y, z]: [f64; 3]) -> Vec3 {
    Vec3::new(x, y, z)
}

pub(crate) fn triple(p: Point3) -> (f64, f64, f64) {
    (p.x, p.y, p.z)
}

/// The world frame moved to `origin`, the frame primitives are built on.
fn at(origin: [f64; 3]) -> PyResult<springrep::math::Frame> {
    springrep::math::Frame::new(point(origin), Vec3::Z, Vec3::X)
        .map_err(|error| kernel_error("frame", error))
}

fn built(result: springrep::Result<Brep>, operation: &str) -> PyResult<Shape> {
    result
        .map(|brep| Shape { brep })
        .map_err(|error| kernel_error(operation, error))
}

#[pyfunction]
fn _box(py: Python<'_>, origin: [f64; 3], size: [f64; 3]) -> PyResult<Shape> {
    let frame = at(origin)?;
    built(
        py.detach(|| primitive::block(&frame, vector(size), &feature("box"))),
        "box",
    )
}

#[pyfunction]
fn _cylinder(py: Python<'_>, origin: [f64; 3], radius: f64, height: f64) -> PyResult<Shape> {
    let frame = at(origin)?;
    built(
        py.detach(|| primitive::cylinder(&frame, radius, height, &feature("cylinder"))),
        "cylinder",
    )
}

#[pyfunction]
fn _sphere(py: Python<'_>, center: [f64; 3], radius: f64) -> PyResult<Shape> {
    let frame = at(center)?;
    built(
        py.detach(|| primitive::sphere(&frame, radius, &feature("sphere"))),
        "sphere",
    )
}

#[pyfunction]
fn _cone(
    py: Python<'_>,
    origin: [f64; 3],
    base_radius: f64,
    top_radius: f64,
    height: f64,
) -> PyResult<Shape> {
    let frame = at(origin)?;
    built(
        py.detach(|| primitive::cone(&frame, base_radius, top_radius, height, &feature("cone"))),
        "cone",
    )
}

#[pyfunction]
fn _torus(
    py: Python<'_>,
    center: [f64; 3],
    major_radius: f64,
    minor_radius: f64,
) -> PyResult<Shape> {
    let frame = at(center)?;
    built(
        py.detach(|| primitive::torus(&frame, major_radius, minor_radius, &feature("torus"))),
        "torus",
    )
}

/// springrep returns an empty solid set where SolidCore reports no result.
fn nonempty(brep: Brep) -> Option<Shape> {
    (brep.face_count() > 0).then_some(Shape { brep })
}

#[pyfunction]
fn _union(py: Python<'_>, left: &Shape, right: &Shape) -> PyResult<Shape> {
    built(
        py.detach(|| boolean::union(&left.brep, &right.brep)),
        "union",
    )
}

#[pyfunction]
fn _union_all(py: Python<'_>, shapes: Vec<PyRef<'_, Shape>>) -> PyResult<Shape> {
    let parts: Vec<&Brep> = shapes.iter().map(|shape| &shape.brep).collect();
    built(py.detach(|| boolean::union_all(&parts)), "union")
}

#[pyfunction]
fn _intersection(py: Python<'_>, left: &Shape, right: &Shape) -> PyResult<Option<Shape>> {
    py.detach(|| boolean::intersection(&left.brep, &right.brep))
        .map(nonempty)
        .map_err(|error| kernel_error("intersection", error))
}

#[pyfunction]
fn _difference(py: Python<'_>, left: &Shape, right: &Shape) -> PyResult<Option<Shape>> {
    py.detach(|| boolean::difference(&left.brep, &right.brep))
        .map(nonempty)
        .map_err(|error| kernel_error("difference", error))
}

/// springrep integrates to its own accuracy; `relative_accuracy` only reaches volume.
#[pyfunction]
fn _volume(py: Python<'_>, shape: &Shape, relative_accuracy: f64) -> f64 {
    py.detach(|| measure::volume_to(&shape.brep, relative_accuracy))
}

#[pyfunction]
fn _area(py: Python<'_>, shape: &Shape, relative_accuracy: f64) -> f64 {
    let _ = relative_accuracy;
    py.detach(|| measure::area(&shape.brep))
}

#[pyfunction]
fn _centroid(py: Python<'_>, shape: &Shape, relative_accuracy: f64) -> [f64; 3] {
    let _ = relative_accuracy;
    let centre = py.detach(|| measure::mass_properties(&shape.brep).centre);
    [centre.x, centre.y, centre.z]
}

fn moved(shape: &Shape, transform: &Transform) -> Shape {
    let mut brep = shape.brep.clone();
    brep.transform(transform);
    Shape { brep }
}

#[pyfunction]
fn _translate(py: Python<'_>, shape: &Shape, offset: [f64; 3]) -> PyResult<Shape> {
    finite("translate", "offset", &offset)?;
    Ok(py.detach(|| moved(shape, &Transform::translation(vector(offset)))))
}

#[pyfunction]
fn _rotate(
    py: Python<'_>,
    shape: &Shape,
    origin: [f64; 3],
    axis: [f64; 3],
    angle: f64,
) -> PyResult<Shape> {
    finite("rotate", "axis origin", &origin)?;
    finite("rotate", "axis direction", &axis)?;
    finite("rotate", "angle", &[angle])?;
    if vector(axis).norm() == 0.0 {
        return Err(PyValueError::new_err(
            "rotate: axis direction must be nonzero",
        ));
    }
    Ok(py.detach(|| {
        moved(
            shape,
            &Transform::rotation(point(origin), vector(axis), angle),
        )
    }))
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
    for value in [origin, x, y, z] {
        finite("place", "frame", &value)?;
    }
    let rows = std::array::from_fn(|i| [x[i], y[i], z[i]]);
    let transform =
        Transform::rigid(rows, vector(origin)).map_err(|error| value_error("place", error))?;
    Ok(py.detach(|| moved(shape, &transform)))
}

#[pyfunction]
fn _mirror(py: Python<'_>, shape: &Shape, origin: [f64; 3], normal: [f64; 3]) -> PyResult<Shape> {
    finite("mirror", "origin", &origin)?;
    finite("mirror", "normal", &normal)?;
    let n = vector(normal)
        .unit()
        .ok_or_else(|| PyValueError::new_err("mirror: normal must be nonzero"))?;
    let offset = 2.0 * n.dot(vector(origin));
    let nn = [n.x, n.y, n.z];
    let m = std::array::from_fn(|i| {
        std::array::from_fn(|j| f64::from(u8::from(i == j)) - 2.0 * nn[i] * nn[j])
    });
    let affine = edit::Affine { m, t: n * offset };
    built(py.detach(|| edit::affine(&shape.brep, &affine)), "mirror")
}

#[pyfunction]
fn _bounds(py: Python<'_>, shape: &Shape) -> ([f64; 3], [f64; 3]) {
    let b = py.detach(|| measure::bbox(&shape.brep));
    ([b.min.x, b.min.y, b.min.z], [b.max.x, b.max.y, b.max.z])
}

#[pyfunction]
fn _step_text(py: Python<'_>, shape: &Shape, file_name: &str, name: &str) -> PyResult<String> {
    let _ = file_name;
    py.detach(|| step::write(&shape.brep, name))
        .map_err(|error| KernelError::new_err(format!("export_step: {error}")))
}

/// Read every solid of a STEP file into one shape. solidfunc hands the text over decoded as
/// ISO 8859-1, so encoding it the same way gives back the file's bytes.
#[pyfunction]
fn _import_step(py: Python<'_>, text: &str) -> PyResult<Shape> {
    let bytes: Vec<u8> = text
        .chars()
        .map(|c| u8::try_from(u32::from(c)).unwrap_or(b'?'))
        .collect();
    let import = py
        .detach(|| step::read(&bytes, &feature("step")))
        .map_err(|error| KernelError::new_err(format!("import_step: {error}")))?;
    if let Some(reason) = import.rejected.first() {
        return Err(KernelError::new_err(format!("import_step: {reason}")));
    }
    if import.brep.face_count() == 0 {
        return Err(KernelError::new_err(
            "import_step: expected closed STEP solids",
        ));
    }
    Ok(Shape { brep: import.brep })
}

#[pymodule]
fn _core_springrep(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("KERNEL", "springrep")?;
    module.add_class::<Shape>()?;
    module.add("KernelError", module.py().get_type::<KernelError>())?;
    module.add(
        "EmptyResultError",
        module.py().get_type::<EmptyResultError>(),
    )?;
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
    module.add_function(wrap_pyfunction!(_volume, module)?)?;
    module.add_function(wrap_pyfunction!(_translate, module)?)?;
    module.add_function(wrap_pyfunction!(_rotate, module)?)?;
    module.add_function(wrap_pyfunction!(_bounds, module)?)?;
    module.add_function(wrap_pyfunction!(_step_text, module)?)?;
    module.add_function(wrap_pyfunction!(_mirror, module)?)?;
    module.add_function(wrap_pyfunction!(_import_step, module)?)?;
    topology::register(module)?;
    modeling::register(module)?;
    mesh::register(module)?;
    planar::register(module)
}
