//! Booleans, offsets and corner fillets of flat regions, on springrep's line-and-arc regions.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use springrep::Error;
use springrep::math::Vec2;
use springrep::profile::Names;
use springrep::profile::region::{Op, Region};

use crate::kernel_error;
use crate::planar::Profile;

/// Corners closer than this, in millimetres, are the same corner.
const CORNER_TOLERANCE: f64 = 1e-6;
/// Segments that meet at a smaller angle than this, in radians, meet smoothly.
const SMOOTH: f64 = 1e-7;

/// The region of disjoint profiles, each segment named by its place.
fn region(operation: &str, profiles: &[PyRef<'_, Profile>]) -> PyResult<Region> {
    let mut loops = Vec::new();
    for profile in profiles {
        let region = Region::of(&profile.sketch).map_err(|error| kernel_error(operation, error))?;
        loops.extend(region.loops);
    }
    let mut region = Region { loops };
    for (i, seg) in region
        .loops
        .iter_mut()
        .flat_map(|l| l.segs.iter_mut())
        .enumerate()
    {
        seg.names = Names::from([format!("e{i}")]);
    }
    Ok(region)
}

/// The region's profiles, none when it encloses nothing.
fn profiles(operation: &str, region: &Region) -> PyResult<Vec<Profile>> {
    if region.loops.is_empty() {
        return Ok(Vec::new());
    }
    region
        .merged()
        .profiles()
        .map(|sketches| {
            sketches
                .into_iter()
                .map(|sketch| Profile { sketch })
                .collect()
        })
        .or_else(|error| match error {
            Error::InvalidInput(_) => Ok(Vec::new()),
            error => Err(kernel_error(operation, error)),
        })
}

#[pyfunction]
fn _profile_boolean(
    py: Python<'_>,
    a: Vec<PyRef<'_, Profile>>,
    b: Vec<PyRef<'_, Profile>>,
    op: &str,
) -> PyResult<Vec<Profile>> {
    let kind = match op {
        "union" => Op::Add,
        "difference" => Op::Cut,
        "intersection" => Op::Intersect,
        _ => {
            return Err(PyValueError::new_err(format!(
                "unknown profile boolean {op}"
            )));
        }
    };
    let (a, b) = (region(op, &a)?, region(op, &b)?);
    let combined = py
        .detach(|| a.combine(&b, kind))
        .map_err(|error| kernel_error(op, error))?;
    profiles(op, &combined)
}

#[pyfunction]
fn _profile_offset(
    py: Python<'_>,
    profile: PyRef<'_, Profile>,
    distance: f64,
) -> PyResult<Vec<Profile>> {
    let region = region("offset", std::slice::from_ref(&profile))?;
    let grown = py
        .detach(|| region.offset(distance))
        .map_err(|error| kernel_error("offset", error))?;
    profiles("offset", &grown)
}

fn sharp(a: Vec2, b: Vec2) -> bool {
    a.cross(b).atan2(a.dot(b)).abs() > SMOOTH
}

/// Each sharp corner as the loop and the segment that starts there.
fn corners(region: &Region) -> Vec<(usize, usize, Vec2)> {
    let mut found = Vec::new();
    for (l, lp) in region.loops.iter().enumerate() {
        let n = lp.segs.len();
        for i in 0..n {
            let (before, after) = (&lp.segs[(i + n - 1) % n].geom, &lp.segs[i].geom);
            if sharp(before.tangent(1.0), after.tangent(0.0)) {
                found.push((l, i, after.start()));
            }
        }
    }
    found
}

#[pyfunction]
fn _profile_corners(profile: PyRef<'_, Profile>) -> PyResult<Vec<(f64, f64)>> {
    let region = region("corners", std::slice::from_ref(&profile))?;
    Ok(corners(&region)
        .into_iter()
        .map(|(_, _, p)| (p.x, p.y))
        .collect())
}

#[pyfunction]
fn _profile_fillet(
    profile: PyRef<'_, Profile>,
    at: Vec<(f64, f64)>,
    radius: f64,
) -> PyResult<Profile> {
    let mut region = region("fillet", std::slice::from_ref(&profile))?;
    let name = |region: &Region, l: usize, i: usize| {
        region.loops[l].segs[i]
            .names
            .iter()
            .next()
            .cloned()
            .unwrap_or_default()
    };
    let chosen: Vec<(String, String)> = corners(&region)
        .into_iter()
        .filter(|&(_, _, p)| {
            at.iter()
                .any(|&(x, y)| (p.x - x).hypot(p.y - y) <= CORNER_TOLERANCE)
        })
        .map(|(l, i, _)| {
            let n = region.loops[l].segs.len();
            (name(&region, l, (i + n - 1) % n), name(&region, l, i))
        })
        .collect();
    for (a, b) in chosen {
        region
            .fillet(&a, &b, radius)
            .map_err(|error| kernel_error("fillet", error))?;
    }
    region
        .check_simple()
        .map_err(|error| kernel_error("fillet", error))?;
    let mut made = profiles("fillet", &region)?;
    match made.len() {
        1 => Ok(made.remove(0)),
        _ => Err(kernel_error(
            "fillet",
            Error::Unsupported("a fillet that splits the region".into()),
        )),
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(_profile_boolean, module)?)?;
    module.add_function(wrap_pyfunction!(_profile_offset, module)?)?;
    module.add_function(wrap_pyfunction!(crate::section::_section, module)?)?;
    module.add_function(wrap_pyfunction!(_profile_corners, module)?)?;
    module.add_function(wrap_pyfunction!(_profile_fillet, module)?)?;
    Ok(())
}
