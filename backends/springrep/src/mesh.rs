//! Display tessellation of springrep bodies.

use pyo3::prelude::*;
use springrep::measure;
use springrep::mesh::display;

use crate::{KernelError, Shape};

type Point = (f64, f64, f64);
type MeshData = (
    Vec<Point>,
    Vec<Point>,
    Vec<(u32, u32, u32)>,
    Vec<Vec<Point>>,
);

/// One mesh of every face, each face keeping its own vertices and exact normals, and the
/// edges between faces as polylines.
#[pyfunction]
fn _tessellate(py: Python<'_>, shape: &Shape, chord_tolerance: Option<f64>) -> PyResult<MeshData> {
    py.detach(|| {
        let drawn = match chord_tolerance {
            Some(linear) => display::display_within(&shape.brep, linear, linear),
            None => {
                let size = measure::bbox(&shape.brep).diagonal();
                let linear = (size * 1e-3).max(1e-3);
                display::display_within(&shape.brep, linear, linear)
            }
        }
        .map_err(|error| KernelError::new_err(format!("tessellate: {error}")))?;
        let (mut positions, mut normals, mut triangles) = (Vec::new(), Vec::new(), Vec::new());
        let f = |p: [f32; 3]| (f64::from(p[0]), f64::from(p[1]), f64::from(p[2]));
        for face in &drawn.faces {
            let base = u32::try_from(positions.len())
                .map_err(|_| KernelError::new_err("tessellate: too many vertices"))?;
            positions.extend(face.positions.iter().copied().map(f));
            normals.extend(face.normals.iter().copied().map(f));
            triangles.extend(
                face.triangles
                    .iter()
                    .map(|[a, b, c]| (a + base, b + base, c + base)),
            );
        }
        let edges = drawn
            .edges
            .iter()
            .filter(|points| points.len() >= 2)
            .map(|points| points.iter().map(|p| (p.x, p.y, p.z)).collect())
            .collect();
        Ok((positions, normals, triangles, edges))
    })
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(_tessellate, module)?)
}
