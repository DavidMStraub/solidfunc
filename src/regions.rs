//! Booleans, round offsets and corners of flat regions. SolidCore has no 2D corner fillet.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use solidcore_ops::prism::{offset_planar_regions, planar_regions_boolean, EXTRUDE_TOLERANCE};
use solidcore_ops::BooleanOp;
use solidcore_record::Vec2;

use crate::planar::{ends, Profile};
use crate::{kernel_error, KernelError};

/// Segments that meet at a smaller angle than this, in radians, meet smoothly.
const SMOOTH: f64 = 1e-7;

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

#[pyfunction]
fn _profile_fillet(
    _profile: PyRef<'_, Profile>,
    _corners: Vec<(f64, f64)>,
    _radius: f64,
) -> PyResult<Profile> {
    Err(KernelError::new_err(
        "fillet: SolidCore has no 2D corner fillet; use another kernel",
    ))
}

pub(super) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(_profile_boolean, module)?)?;
    module.add_function(wrap_pyfunction!(_profile_corners, module)?)?;
    module.add_function(wrap_pyfunction!(_profile_offset, module)?)?;
    module.add_function(wrap_pyfunction!(_profile_fillet, module)?)?;
    Ok(())
}
