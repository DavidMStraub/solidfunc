//! Pcurves for STEP edge uses that have no closed form, made by the kernel.
//!
//! `solidcore_step::topology::read_solids` refuses a solid when an edge use has no exact
//! pcurve, such as a spline edge on a spline surface or an intersection curve on a fillet. Its
//! `read_solids_with` takes a [`Trims`] that makes those pcurves instead, and checks each one it
//! gets back against its edge. SolidCore ships no such maker; SolidCraft's is
//! `solidcraft_smlib::pcurves::SmlibImportTrims`. This is a port of it onto `solidcore-convert`,
//! which holds the same record-to-kernel hop: the face goes to the kernel alone, as a one-face
//! sheet with the pcurves it has and without the others, and the kernel makes the missing ones as
//! it makes every trim it needs (`GetOrCreateUVTrimCurve`). Nothing here fits a curve.

use std::collections::HashSet;

use solidcore::eval::CurveEval;
use solidcore::geom::tol::{context_xsect_tol_3d, SmallTopoType};
use solidcore::heal::gap::GapFunction;
use solidcore::kernel::CancelToken;
use solidcore::Kernel;
use solidcore_convert::brep::{to_kernel_with_bare_uses, to_record, Order};
use solidcore_ops::pcurve::{TrimEdge, TrimFace, Trims, SURFACE_GAP_MARGIN};
use solidcore_record::brep::{
    self as b, Curve2, EdgeUseRef, Loop, OrientedEdge, OrientedFace, Region, Shell, Vertex,
};

/// The loosest edge tolerance (mm) a gap is covered with before the face is refused.
const MAX_TOLERANCE: f64 = 1.0;

/// [`Trims`] by the kernel, for reading a file: a trim raises its edge's tolerance by the
/// kernel's sampled distance rather than a proved one, as SolidCraft's import does, because a
/// file builds a trim for every bare use it reads.
pub(crate) struct KernelTrims;

impl Trims for KernelTrims {
    fn trims(&self, face: &TrimFace<'_>) -> Result<Vec<Vec<Curve2>>, String> {
        trims(face).map_err(|error| format!("kernel pcurves: {error}"))
    }
}

/// A use's place: (face, loop, position) in the one-face sheet.
type UseKey = (u32, u32, u32);

fn trims(face: &TrimFace<'_>) -> Result<Vec<Vec<Curve2>>, String> {
    let (mut record, bare) = sheet(face)?;
    let mut sorted: Vec<UseKey> = bare.iter().copied().collect();
    sorted.sort_unstable();
    let mut kernel = Kernel::default();
    let build = |kernel: &mut Kernel, record: &b::Brep| {
        to_kernel_with_bare_uses(kernel, record, true, &sorted).map_err(|e| e.to_string())
    };
    let (mut body, mut order) = build(&mut kernel, &record)?;
    if cover_gaps(&kernel, &body, &order, face, &bare, &mut record)? {
        (body, order) = build(&mut kernel, &record)?;
    }
    // A trim is made by dropping its edge onto the surface, and an edge that lies farther off it
    // than its tolerance never drops well enough: each span fails its test again at every
    // halving. The work is limited by the kernel's own poll count.
    let token = CancelToken::after_polls(work_limit(face));
    kernel.set_cancel_token(token.clone());
    let made = kernel.with_sampled_trim_raise(|kernel| to_record(kernel, &mut body));
    let (out, back) = made.map_err(|error| {
        if token.is_cancelled() {
            "the face's edges lie too far off its surface for the kernel to make their trims \
             within the work allowed"
                .to_owned()
        } else {
            error.to_string()
        }
    })?;
    let [made] = out.faces.as_slice() else {
        return Err(format!("the kernel made {} faces of one", out.faces.len()));
    };
    let made_uses: Vec<&OrientedEdge> = made
        .loops
        .iter()
        .flat_map(|l| match l {
            Loop::Edges { edges } => edges.as_slice(),
            Loop::Vertex { .. } => &[],
        })
        .collect();
    // Our edge index -> the kernel edge -> the output record's edge index.
    let edge_of = |ours: u32| -> Result<usize, String> {
        let kernel_edge = order
            .edges
            .get(ours as usize)
            .ok_or("an edge the kernel lost")?;
        back.edges
            .iter()
            .position(|e| e == kernel_edge)
            .ok_or_else(|| "an edge the kernel did not write back".to_owned())
    };
    // A sheet's loops may come back run the other way round: a use is the same pcurve either way
    // (on its edge's interval in its curve's direction), and the loop's way round is read from an
    // edge the face uses once.
    let ours = face.loops.iter().flatten();
    let once = ours
        .clone()
        .find(|u| ours.clone().filter(|v| v.edge == u.edge).count() == 1)
        .ok_or("a face of seam edges only")?;
    let at = edge_of(once.edge)?;
    let reversed = made_uses
        .iter()
        .find(|m| m.edge as usize == at)
        .ok_or("a use the kernel did not keep")?
        .forward
        != once.forward;
    let mut result = Vec::with_capacity(face.loops.len());
    for l in &face.loops {
        let mut pcs = Vec::with_capacity(l.len());
        for u in l {
            let e = edge_of(u.edge)?;
            let edge = out.edges.get(e).ok_or("an edge the kernel lost")?;
            let ours = face.edges.get(u.edge as usize).ok_or("edge reference")?;
            let found = made_uses
                .iter()
                .find(|m| m.edge as usize == e && m.forward == (u.forward != reversed));
            let pc = found.ok_or("a use the kernel did not keep")?.pcurve.clone();
            // The edge's tolerance as the kernel held it (raised where it lies off the surface).
            let held = record
                .edges
                .get(u.edge as usize)
                .map_or(ours.tolerance, |e| e.tolerance);
            let tolerance = held.max(edge.tolerance).max(ours.tolerance);
            // How far each end may move: within its vertex's tolerance where the caller covers
            // the gap ([`TrimFace::vertex_tolerances`]), else within the edge's.
            let reach = ours.vertices.map(|v| {
                face.vertex_tolerances
                    .get(v as usize)
                    .copied()
                    .unwrap_or(0.0)
            });
            pcs.push(on_our_interval(pc, ours, edge.interval, tolerance, reach)?);
        }
        result.push(pcs);
    }
    Ok(result)
}

/// The work the kernel may do making a face's trims, in its polls. A drop that succeeds takes
/// a few polls a span of its edge's curve; the limit is far above that and grows with the knots
/// the edges' curves have. SolidCraft's numbers, measured on its spring-wire files.
fn work_limit(face: &TrimFace<'_>) -> u64 {
    const BASE: u64 = 80_000;
    const PER_KNOT: u64 = 1_000;
    let knots = face.edges.iter().fold(0u64, |sum, e| {
        let count = match e.nurbs.unwrap_or(e.curve) {
            b::Curve::Spline { knots, .. } | b::Curve::RationalSpline { knots, .. } => knots.len(),
            b::Curve::Polyline { points } => points.len(),
            _ => 8,
        };
        sum.saturating_add(u64::try_from(count).unwrap_or(u64::MAX))
    });
    BASE.saturating_add(PER_KNOT.saturating_mul(knots))
}

/// Each bare use's edge measured against the face's surface as the kernel measures it
/// (`SmEdgeuse::CalcMaxEdgeFaceGap`), and its tolerance in `record` raised to cover that gap with
/// [`SURFACE_GAP_MARGIN`]: the kernel keeps an edge whole when making its trim only when its zone
/// tolerance (half that) covers the gap. Whether any was raised; an edge farther off than
/// [`MAX_TOLERANCE`] reaches is refused with how far.
fn cover_gaps(
    kernel: &Kernel,
    body: &solidcore::Brep,
    order: &Order,
    face: &TrimFace<'_>,
    bare: &HashSet<UseKey>,
    record: &mut b::Brep,
) -> Result<bool, String> {
    let mut edges: Vec<usize> = Vec::new();
    for (li, l) in face.loops.iter().enumerate() {
        for (p, u) in l.iter().enumerate() {
            let key = (
                0,
                u32::try_from(li).map_err(|_| "too many loops")?,
                u32::try_from(p).map_err(|_| "too many uses")?,
            );
            if bare.contains(&key) && !edges.contains(&(u.edge as usize)) {
                edges.push(u.edge as usize);
            }
        }
    }
    let kernel_face = *order.faces.first().ok_or("a face the kernel lost")?;
    let surface = body
        .face(kernel_face)
        .map_err(|e| e.to_string())?
        .surface
        .as_ref()
        .ok_or("a face without a surface")?;
    let xsect = context_xsect_tol_3d(kernel, None, SmallTopoType::NormalSize);
    let mut raised = false;
    for e in edges {
        let kernel_edge = *order.edges.get(e).ok_or("edge reference")?;
        let native = body.edge(kernel_edge).map_err(|e| e.to_string())?;
        let curve = native.curve.as_ref().ok_or("an edge without a curve")?;
        let mut gaps = GapFunction::crv_srf(xsect, curve, &native.interval, surface, 20);
        let gap = gaps
            .max_gap_sample(kernel, false)
            .map_err(|e| e.to_string())?
            .length();
        let need = SURFACE_GAP_MARGIN * gap;
        let given = &mut record.edges.get_mut(e).ok_or("edge reference")?.tolerance;
        if need <= *given {
            continue;
        }
        if need.is_nan() || need > MAX_TOLERANCE {
            return Err(format!("an edge lies {gap} mm off the face's surface"));
        }
        *given = need;
        raised = true;
    }
    Ok(raised)
}

/// A pcurve the kernel made on its edge's interval `theirs`, mapped onto ours. The kernel may
/// end an edge at a parameter of its own (a knot its vertex lies at, or where its drop onto a
/// patch ends). Where each end it chose is within `tolerance` of ours along the edge's curve, or
/// within `reach` (that end's vertex tolerance), the pcurve is mapped onto our interval by the
/// affine change of parameter, which is exact for a B-spline: its knots move. Farther is the
/// kernel trimming the edge, refused with how far.
fn on_our_interval(
    pc: Curve2,
    ours: &TrimEdge<'_>,
    theirs: [f64; 2],
    tolerance: f64,
    reach: [f64; 2],
) -> Result<Curve2, String> {
    let [a, b] = ours.interval;
    let [c, d] = theirs;
    if a == c && b == d {
        return Ok(pc);
    }
    let geometry =
        solidcore_convert::curve(ours.nurbs.unwrap_or(ours.curve)).map_err(|e| e.to_string())?;
    let curve = CurveEval::new(&geometry).map_err(|e| e.to_string())?;
    let at = |t: f64| {
        curve
            .point(t)
            .ok_or_else(|| format!("the edge's curve has no point at {t}"))
    };
    let moved = [(at(a)? - at(c)?).length(), (at(b)? - at(d)?).length()];
    let within = moved.iter().zip(reach).all(|(m, r)| *m <= tolerance.max(r));
    if !within || d.partial_cmp(&c) != Some(std::cmp::Ordering::Greater) {
        let shift = moved[0].max(moved[1]);
        return Err(format!(
            "the kernel moved an edge's interval from {:?} to {theirs:?}, its ends {shift} mm \
             along its curve (tolerance {tolerance} mm, its vertices' {reach:?} mm)",
            ours.interval
        ));
    }
    let map = |k: f64| {
        if k == c {
            a
        } else if k == d {
            b
        } else {
            a + (k - c) * ((b - a) / (d - c))
        }
    };
    Ok(match pc {
        Curve2::Spline { knots, points } => Curve2::Spline {
            knots: knots.into_iter().map(map).collect(),
            points,
        },
        Curve2::RationalSpline { knots, homogeneous } => Curve2::RationalSpline {
            knots: knots.into_iter().map(map).collect(),
            homogeneous,
        },
    })
}

/// The face as a one-face open sheet, and its uses that go without trims.
fn sheet(face: &TrimFace<'_>) -> Result<(b::Brep, HashSet<UseKey>), String> {
    let mut edges: Vec<b::Edge> = face
        .edges
        .iter()
        .map(|e| b::Edge {
            curve: e.curve.clone(),
            nurbs: e.nurbs.cloned(),
            interval: e.interval,
            vertices: e.vertices,
            tolerance: e.tolerance,
            uses: Vec::new(),
        })
        .collect();
    let mut bare = HashSet::new();
    let mut loops = Vec::with_capacity(face.loops.len());
    for (li, l) in face.loops.iter().enumerate() {
        let li = u32::try_from(li).map_err(|_| "too many loops")?;
        let mut uses = Vec::with_capacity(l.len());
        for (p, u) in l.iter().enumerate() {
            let p = u32::try_from(p).map_err(|_| "too many uses")?;
            let edge = edges.get_mut(u.edge as usize).ok_or("edge reference")?;
            edge.uses.push(EdgeUseRef {
                face: 0,
                r#loop: li,
                position: p,
                upper: !u.forward,
            });
            let pcurve = match &u.pcurve {
                Some(pc) => pc.clone(),
                None => {
                    bare.insert((0, li, p));
                    // Not read: the use goes to the kernel without a trim.
                    let [t0, t1] = edge.interval;
                    Curve2::Spline {
                        knots: vec![t0, t0, t1, t1],
                        points: vec![[0.0; 2]; 2],
                    }
                }
            };
            uses.push(OrientedEdge {
                edge: u.edge,
                forward: u.forward,
                pcurve,
            });
        }
        loops.push(Loop::Edges { edges: uses });
    }
    let vertices = face
        .vertices
        .iter()
        .map(|&point| Vertex {
            point,
            tolerance: face.tolerance,
        })
        .collect();
    let record = b::Brep {
        version: b::VERSION,
        tolerance: face.tolerance,
        regions: vec![Region {
            shells: vec![0],
            void: false,
        }],
        shells: vec![Shell::Faces {
            faces: vec![OrientedFace {
                face: 0,
                forward: true,
            }],
            wires: Vec::new(),
        }],
        faces: vec![b::Face {
            surface: face.surface.clone(),
            nurbs: face.nurbs.cloned(),
            domain: face.domain,
            loops,
        }],
        edges,
        vertices,
    };
    Ok((record, bare))
}
