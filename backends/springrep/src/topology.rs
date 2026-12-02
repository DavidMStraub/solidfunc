//! Shape-scoped topology references and edge blending.
//!
//! A springrep `Brep` never changes inside a `Shape`, so its face, edge and vertex ids stay
//! valid for as long as the shape lives.

use std::collections::BTreeSet;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyTuple;
use springrep::geom::{Curve, Surface};
use springrep::topo::{Brep, EdgeId, FaceId, VertexId};
use springrep::{blend, edit, measure};

use crate::{Shape, feature, kernel_error, repr_number, repr_point, triple};

type Point = (f64, f64, f64);

fn owner_key(owner: &Py<Shape>) -> usize {
    owner.as_ptr() as usize
}

fn hash_key(key: (usize, usize)) -> u64 {
    use std::hash::{Hash, Hasher};
    let mut hasher = std::collections::hash_map::DefaultHasher::new();
    key.hash(&mut hasher);
    hasher.finish()
}

/// An edge of the shape from which it was queried.
#[pyclass(frozen, module = "solidfunc")]
struct Edge {
    owner: Py<Shape>,
    id: EdgeId,
    #[pyo3(get)]
    kind: &'static str,
    #[pyo3(get)]
    circle_center: Option<Point>,
    #[pyo3(get)]
    circle_radius: Option<f64>,
    #[pyo3(get)]
    line_direction: Option<Point>,
    #[pyo3(get)]
    start: Point,
    #[pyo3(get)]
    end: Point,
}

/// The unit vector from `a` to `b`, axis-aligned results exact.
fn unit_between(a: Point, b: Point) -> Option<Point> {
    let d = [b.0 - a.0, b.1 - a.1, b.2 - a.2];
    let length = d[0].hypot(d[1]).hypot(d[2]);
    (length > 0.0).then(|| (d[0] / length, d[1] / length, d[2] / length))
}

impl Edge {
    fn new(owner: Py<Shape>, id: EdgeId, brep: &Brep) -> Self {
        let edge = brep.edge(id);
        let start = triple(brep.vertex(edge.start).point);
        let end = triple(brep.vertex(edge.end).point);
        let (kind, circle_center, circle_radius) = match &edge.curve {
            Some(Curve::Line(_)) => ("line", None, None),
            Some(Curve::Circle(c)) => ("circle", Some(triple(c.frame.origin)), Some(c.radius)),
            Some(Curve::Ellipse(_)) => ("ellipse", None, None),
            Some(Curve::Intersection(_)) => ("intersection", None, None),
            _ => ("spline", None, None),
        };
        let line_direction = (kind == "line").then(|| unit_between(start, end)).flatten();
        Self {
            owner,
            id,
            kind,
            circle_center,
            circle_radius,
            line_direction,
            start,
            end,
        }
    }

    fn key(&self) -> (usize, usize) {
        (owner_key(&self.owner), self.id.index())
    }
}

#[pymethods]
impl Edge {
    fn __eq__(&self, other: PyRef<'_, Self>) -> bool {
        self.key() == other.key()
    }

    fn __hash__(&self) -> u64 {
        hash_key(self.key())
    }

    fn __repr__(&self) -> String {
        let radius = self
            .circle_radius
            .map_or_else(String::new, |r| format!(" r={}", repr_number(r)));
        let (s, e) = (self.start, self.end);
        format!(
            "<Edge {}{radius}, {} to {}>",
            self.kind,
            repr_point(&[s.0, s.1, s.2]),
            repr_point(&[e.0, e.1, e.2])
        )
    }

    #[getter]
    fn length(&self, py: Python<'_>) -> f64 {
        let shape = self.owner.get();
        py.detach(|| measure::edge_length(&shape.brep, self.id))
    }
}

/// How a face's surface is stored, in solidfunc's vocabulary. springrep's extrusion and ruled
/// surfaces have no kind of their own there; they are reported with the B-splines.
fn face_kind(surface: &Surface) -> &'static str {
    match surface {
        Surface::Plane(_) => "plane",
        Surface::Cylinder(_) => "cylinder",
        Surface::Cone(_) => "cone",
        Surface::Sphere(_) => "sphere",
        Surface::Torus(_) => "torus",
        Surface::Revolution(_) => "revolution",
        _ => "spline",
    }
}

/// A face of the shape from which it was queried.
#[pyclass(frozen, module = "solidfunc")]
struct Face {
    owner: Py<Shape>,
    id: FaceId,
    #[pyo3(get)]
    kind: &'static str,
}

impl Face {
    fn new(owner: Py<Shape>, id: FaceId, brep: &Brep) -> Self {
        Self {
            owner,
            id,
            kind: face_kind(&brep.face(id).surface),
        }
    }

    fn key(&self) -> (usize, usize) {
        (owner_key(&self.owner), self.id.index())
    }
}

#[pymethods]
impl Face {
    fn __eq__(&self, other: PyRef<'_, Self>) -> bool {
        self.key() == other.key()
    }

    fn __hash__(&self) -> u64 {
        hash_key(self.key())
    }

    fn __repr__(&self) -> String {
        match self.planar_normal() {
            Some((x, y, z)) => format!("<Face {}, normal {}>", self.kind, repr_point(&[x, y, z])),
            None => format!("<Face {}>", self.kind),
        }
    }

    #[getter]
    fn centroid(&self, py: Python<'_>) -> Point {
        let shape = self.owner.get();
        triple(py.detach(|| measure::face_centroid(&shape.brep, self.id)))
    }

    #[getter]
    fn area(&self, py: Python<'_>) -> f64 {
        let shape = self.owner.get();
        py.detach(|| measure::face_area(&shape.brep, self.id))
    }

    /// Outward unit normal for a planar face, or None for a curved face.
    #[getter]
    fn planar_normal(&self) -> Option<Point> {
        let face = self.owner.get().brep.face(self.id);
        let Surface::Plane(plane) = &face.surface else {
            return None;
        };
        let n = if face.reversed {
            plane.frame.z * -1.0
        } else {
            plane.frame.z
        };
        Some((n.x, n.y, n.z))
    }
}

/// A read-only vertex position in world millimetres.
#[pyclass(frozen, module = "solidfunc")]
struct Vertex {
    owner: Py<Shape>,
    id: VertexId,
    #[pyo3(get)]
    point: Point,
}

impl Vertex {
    fn key(&self) -> (usize, usize) {
        (owner_key(&self.owner), self.id.index())
    }
}

#[pymethods]
impl Vertex {
    fn __eq__(&self, other: PyRef<'_, Self>) -> bool {
        self.key() == other.key()
    }

    fn __hash__(&self) -> u64 {
        hash_key(self.key())
    }

    fn __repr__(&self) -> String {
        let (x, y, z) = self.point;
        format!("<Vertex {}>", repr_point(&[x, y, z]))
    }
}

fn real_edge(brep: &Brep, e: EdgeId) -> bool {
    !brep.edge(e).is_degenerate()
}

/// The edges bounding a face, holes included, poles left out.
fn face_edge_ids(brep: &Brep, f: FaceId) -> BTreeSet<EdgeId> {
    brep.face(f)
        .loops
        .iter()
        .flat_map(|&l| brep.lp(l).coedges.iter())
        .map(|&c| brep.coedge(c).edge)
        .filter(|&e| real_edge(brep, e))
        .collect()
}

fn edge_tuple<'py>(
    py: Python<'py>,
    owner: &Py<Shape>,
    ids: impl IntoIterator<Item = EdgeId>,
) -> PyResult<Bound<'py, PyTuple>> {
    let brep = &owner.get().brep;
    PyTuple::new(
        py,
        ids.into_iter()
            .map(|e| Edge::new(owner.clone_ref(py), e, brep))
            .collect::<Vec<_>>(),
    )
}

fn face_tuple<'py>(
    py: Python<'py>,
    owner: &Py<Shape>,
    ids: impl IntoIterator<Item = FaceId>,
) -> PyResult<Bound<'py, PyTuple>> {
    let brep = &owner.get().brep;
    PyTuple::new(
        py,
        ids.into_iter()
            .map(|f| Face::new(owner.clone_ref(py), f, brep))
            .collect::<Vec<_>>(),
    )
}

fn vertex_tuple<'py>(
    py: Python<'py>,
    owner: &Py<Shape>,
    ids: impl IntoIterator<Item = VertexId>,
) -> PyResult<Bound<'py, PyTuple>> {
    let brep = &owner.get().brep;
    PyTuple::new(
        py,
        ids.into_iter()
            .map(|v| Vertex {
                owner: owner.clone_ref(py),
                id: v,
                point: triple(brep.vertex(v).point),
            })
            .collect::<Vec<_>>(),
    )
}

#[pyfunction]
fn _edges<'py>(py: Python<'py>, shape: Py<Shape>) -> PyResult<Bound<'py, PyTuple>> {
    let brep = &shape.get().brep;
    let ids: Vec<_> = brep.edge_ids().filter(|&e| real_edge(brep, e)).collect();
    edge_tuple(py, &shape, ids)
}

#[pyfunction]
fn _face_edges<'py>(py: Python<'py>, face: &Face) -> PyResult<Bound<'py, PyTuple>> {
    let ids = face_edge_ids(&face.owner.get().brep, face.id);
    edge_tuple(py, &face.owner, ids)
}

#[pyfunction]
fn _faces<'py>(py: Python<'py>, shape: Py<Shape>) -> PyResult<Bound<'py, PyTuple>> {
    let ids: Vec<_> = shape.get().brep.face_ids().collect();
    face_tuple(py, &shape, ids)
}

#[pyfunction]
fn _edge_faces<'py>(py: Python<'py>, edge: &Edge) -> PyResult<Bound<'py, PyTuple>> {
    let brep = &edge.owner.get().brep;
    let ids: BTreeSet<FaceId> = brep
        .edge_uses(edge.id)
        .iter()
        .map(|&c| brep.coedge_face(c))
        .collect();
    face_tuple(py, &edge.owner, ids)
}

#[pyfunction]
fn _vertices<'py>(py: Python<'py>, shape: Py<Shape>) -> PyResult<Bound<'py, PyTuple>> {
    let brep = &shape.get().brep;
    // Only vertices that bound a real edge: springrep's poles are vertices too.
    let ids: BTreeSet<VertexId> = brep
        .edge_ids()
        .filter(|&e| real_edge(brep, e))
        .flat_map(|e| [brep.edge(e).start, brep.edge(e).end])
        .collect();
    vertex_tuple(py, &shape, ids)
}

#[pyfunction]
fn _face_vertices<'py>(py: Python<'py>, face: &Face) -> PyResult<Bound<'py, PyTuple>> {
    let brep = &face.owner.get().brep;
    let ids: BTreeSet<VertexId> = face_edge_ids(brep, face.id)
        .into_iter()
        .flat_map(|e| [brep.edge(e).start, brep.edge(e).end])
        .collect();
    vertex_tuple(py, &face.owner, ids)
}

#[pyfunction]
fn _edge_vertices<'py>(py: Python<'py>, edge: &Edge) -> PyResult<Bound<'py, PyTuple>> {
    let e = edge.owner.get().brep.edge(edge.id);
    let ids = BTreeSet::from([e.start, e.end]);
    vertex_tuple(py, &edge.owner, ids)
}

fn edge_ids(
    py: Python<'_>,
    shape: &Py<Shape>,
    edges: &[PyRef<'_, Edge>],
    operation: &str,
) -> PyResult<Vec<EdgeId>> {
    if edges
        .iter()
        .any(|edge| !edge.owner.bind(py).is(shape.bind(py)))
    {
        return Err(PyValueError::new_err(format!(
            "{operation} edges must belong to the supplied shape"
        )));
    }
    let mut seen = BTreeSet::new();
    Ok(edges
        .iter()
        .map(|edge| edge.id)
        .filter(|id| seen.insert(*id))
        .collect())
}

#[pyfunction]
fn _fillet(
    py: Python<'_>,
    shape: Py<Shape>,
    edges: Vec<PyRef<'_, Edge>>,
    radius: f64,
) -> PyResult<Shape> {
    let ids = edge_ids(py, &shape, &edges, "fillet")?;
    let brep = &shape.get().brep;
    py.detach(|| blend::fillet_edges(brep, &ids, radius, &feature("fillet")))
        .map(|brep| Shape { brep })
        .map_err(|error| kernel_error("fillet", error))
}

#[pyfunction]
fn _chamfer(
    py: Python<'_>,
    shape: Py<Shape>,
    edges: Vec<PyRef<'_, Edge>>,
    distance: f64,
) -> PyResult<Shape> {
    let ids = edge_ids(py, &shape, &edges, "chamfer")?;
    let brep = &shape.get().brep;
    py.detach(|| blend::chamfer_edges(brep, &ids, distance, &feature("chamfer")))
        .map(|brep| Shape { brep })
        .map_err(|error| kernel_error("chamfer", error))
}

/// Hollow a copy of `shape`: open the given faces and offset the rest into a wall of
/// `thickness` (negative: inward).
#[pyfunction]
fn _shell(
    py: Python<'_>,
    shape: Py<Shape>,
    open_faces: Vec<PyRef<'_, Face>>,
    thickness: f64,
) -> PyResult<Shape> {
    if open_faces
        .iter()
        .any(|face| !face.owner.bind(py).is(shape.bind(py)))
    {
        return Err(PyValueError::new_err(
            "shell faces must belong to the supplied shape",
        ));
    }
    let mut seen = BTreeSet::new();
    let ids: Vec<FaceId> = open_faces
        .iter()
        .map(|face| face.id)
        .filter(|id| seen.insert(*id))
        .collect();
    let wall = if thickness < 0.0 {
        edit::Wall::Inward
    } else {
        edit::Wall::Outward
    };
    let brep = &shape.get().brep;
    py.detach(|| edit::shell(brep, &ids, thickness.abs(), wall, &feature("shell")))
        .map(|brep| Shape { brep })
        .map_err(|error| match error {
            // solidfunc's own wording for a wall that leaves no cavity, as on SolidCore.
            springrep::Error::InvalidInput(ref m) if m.contains("nothing of the solid is left") => {
                crate::KernelError::new_err(format!(
                    "shell: a {} mm wall leaves no cavity inside the shape; use a thinner wall",
                    repr_number(thickness.abs())
                ))
            }
            error => kernel_error("shell", error),
        })
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(_shell, module)?)?;
    module.add_class::<Edge>()?;
    module.add_class::<Face>()?;
    module.add_class::<Vertex>()?;
    module.add_function(wrap_pyfunction!(_edges, module)?)?;
    module.add_function(wrap_pyfunction!(_face_edges, module)?)?;
    module.add_function(wrap_pyfunction!(_faces, module)?)?;
    module.add_function(wrap_pyfunction!(_edge_faces, module)?)?;
    module.add_function(wrap_pyfunction!(_vertices, module)?)?;
    module.add_function(wrap_pyfunction!(_face_vertices, module)?)?;
    module.add_function(wrap_pyfunction!(_edge_vertices, module)?)?;
    module.add_function(wrap_pyfunction!(_fillet, module)?)?;
    module.add_function(wrap_pyfunction!(_chamfer, module)?)?;
    Ok(())
}
