//! The flat region where a plane cuts a solid. springrep gives its outline as spatial curves;
//! this turns them into sketch segments and sorts the loops into areas and holes.

use std::f64::consts::TAU;

use pyo3::prelude::*;
use springrep::Error;
use springrep::geom::{Curve, NurbsCurve};
use springrep::math::{Frame, Point3, Vec2, Vec3};
use springrep::measure::{SectionEdge, section_curves};
use springrep::profile::{NamedSegment, Profile as Sketch, ProfileLoop, Segment};

use crate::planar::{Profile, closable, frame, winding};
use crate::{Shape, kernel_error};

type Result<T> = std::result::Result<T, Error>;

/// A control point times its weight, and the weight.
type Weighted = [f64; 3];

fn turned(plane: &Frame, v: Vec3) -> Vec2 {
    Vec2::new(v.dot(plane.x), v.dot(plane.y))
}

fn local(plane: &Frame, p: Point3) -> Vec2 {
    turned(plane, p - plane.origin)
}

/// The control points and knots with `t` a knot `degree` times, by Boehm's knot insertion.
fn split_at(degree: usize, knots: &mut Vec<f64>, points: &mut Vec<Weighted>, t: f64) {
    loop {
        let times = knots.iter().filter(|&&k| k == t).count();
        if times >= degree {
            return;
        }
        let span = knots.partition_point(|&k| k <= t) - 1;
        let made = (0..=points.len())
            .map(|i| {
                if i + degree <= span {
                    points[i]
                } else if i > span - times {
                    points[i - 1]
                } else {
                    let a = (t - knots[i]) / (knots[i + degree] - knots[i]);
                    std::array::from_fn(|c| a * points[i][c] + (1.0 - a) * points[i - 1][c])
                }
            })
            .collect();
        *points = made;
        knots.insert(span + 1, t);
    }
}

/// The stretch of a spline between two parameters of its domain, as a clamped spline.
fn stretch(
    degree: usize,
    mut knots: Vec<f64>,
    mut points: Vec<Weighted>,
    (from, to): (f64, f64),
) -> Result<NurbsCurve> {
    split_at(degree, &mut knots, &mut points, from);
    split_at(degree, &mut knots, &mut points, to);
    let first = knots.partition_point(|&k| k <= from) - 1;
    let last = knots.partition_point(|&k| k < to);
    let points = &points[first - degree..last];
    let mut clamped = vec![from; degree + 1];
    clamped.extend(&knots[first + 1..last]);
    clamped.extend(vec![to; degree + 1]);
    NurbsCurve::new(
        degree,
        clamped,
        points
            .iter()
            .map(|&[x, y, w]| Point3::new(x / w, y / w, 0.0))
            .collect(),
        Some(points.iter().map(|p| p[2]).collect()),
    )
}

/// A spline edge as segments: two where it runs across the seam of a closed spline.
fn spline(
    degree: usize,
    knots: &[f64],
    points: Vec<Weighted>,
    period: Option<f64>,
    (from, to): (f64, f64),
) -> Result<Vec<Segment>> {
    let (start, end) = (knots[degree], knots[points.len()]);
    let slack = 1e-12 * (end - start);
    let mut ranges = vec![(from, to)];
    if let Some(period) = period {
        let turns = ((from - start + slack) / period).floor() * period;
        let (from, to) = (from - turns, to - turns);
        ranges = vec![(from, to.min(end))];
        if to > end + slack {
            ranges.push((start, to - period));
        }
    }
    ranges
        .into_iter()
        .map(|(from, to)| (from.max(start), to.min(end)))
        .map(|range| {
            Ok(Segment::Nurbs {
                curve: stretch(degree, knots.to_vec(), points.clone(), range)?,
                reversed: false,
            })
        })
        .collect()
}

/// One edge of the outline as segments, in the direction the outline runs.
fn segments(edge: &SectionEdge, plane: &Frame) -> Result<Vec<Segment>> {
    let (from, to) = edge.range;
    // The angle an edge starts at and the angle it turns by, seen along the plane's normal.
    let angles = |curve: &Frame| {
        let side = curve.z.dot(plane.z).signum();
        if edge.reversed {
            (side * to, side * (from - to))
        } else {
            (side * from, side * (to - from))
        }
    };
    let rotation = |curve: &Frame| {
        let x = turned(plane, curve.x);
        x.y.atan2(x.x)
    };
    let mut made = match &edge.curve {
        Curve::Line(_) => {
            let [a, b] = [from, to].map(|t| local(plane, edge.curve.eval(t)));
            let (a, b) = if edge.reversed { (b, a) } else { (a, b) };
            return Ok(vec![Segment::Line { a, b }]);
        }
        Curve::Circle(circle) => {
            let (start, sweep) = angles(&circle.frame);
            let whole = (sweep.abs() - TAU).abs() < 1e-12;
            return Ok(closable(Segment::Arc {
                center: local(plane, circle.frame.origin),
                radius: circle.radius,
                start: rotation(&circle.frame) + start,
                sweep: if whole { TAU.copysign(sweep) } else { sweep },
            }));
        }
        Curve::Ellipse(ellipse) => {
            let (start, sweep) = angles(&ellipse.frame);
            return Ok(vec![Segment::Ellipse {
                center: local(plane, ellipse.frame.origin),
                rotation: rotation(&ellipse.frame),
                major: ellipse.major,
                minor: ellipse.minor,
                start,
                sweep,
            }]);
        }
        Curve::BSpline(_) | Curve::Intersection(_) => {
            let curve = match &edge.curve {
                Curve::BSpline(curve) => curve,
                Curve::Intersection(curve) => &curve.approx,
                _ => return Err(Error::Unsupported("this section curve".into())),
            };
            let points = curve
                .control_points()
                .iter()
                .map(|&p| local(plane, Point3::new(p.x, p.y, p.z)))
                .map(|p| [p.x, p.y, 1.0])
                .collect();
            spline(
                curve.degree(),
                curve.knots(),
                points,
                curve.period(),
                edge.range,
            )?
        }
        Curve::Nurbs(curve) => {
            let weight = |i: usize| curve.weights().map_or(1.0, |w| w[i]);
            let points = curve
                .control_points()
                .iter()
                .enumerate()
                .map(|(i, &p)| {
                    let (p, w) = (local(plane, p), weight(i));
                    [p.x * w, p.y * w, w]
                })
                .collect();
            spline(
                curve.degree(),
                curve.knots(),
                points,
                curve.period(),
                edge.range,
            )?
        }
    };
    if edge.reversed {
        made.reverse();
        for segment in &mut made {
            if let Segment::Nurbs { reversed, .. } = segment {
                *reversed = true;
            }
        }
    }
    Ok(made)
}

/// Take out the loops two areas share: the hole of one that the other fills.
fn cancel(loops: &mut Vec<ProfileLoop>) {
    let about = |lp: &ProfileLoop| {
        let points = lp.polygon();
        let sum = points.iter().fold(Vec2::ZERO, |a, &p| a + p);
        (lp.signed_area2(), sum * (1.0 / points.len() as f64))
    };
    let mut i = 0;
    while i < loops.len() {
        let (area, middle) = about(&loops[i]);
        let slack = 1e-6 * area.abs();
        let twin = (i + 1..loops.len()).find(|&j| {
            let (other, center) = about(&loops[j]);
            (area + other).abs() <= slack && (middle - center).norm() <= 1e-6 * area.abs().sqrt()
        });
        match twin {
            Some(j) => {
                loops.remove(j);
                loops.remove(i);
            }
            None => i += 1,
        }
    }
}

/// The areas closed loops bound: a loop inside an even number of others is an outer boundary, and
/// the loops directly inside it are its holes.
fn areas(loops: Vec<ProfileLoop>) -> Result<Vec<Sketch>> {
    let polygons: Vec<Vec<Vec2>> = loops.iter().map(ProfileLoop::polygon).collect();
    let within = |inner: usize, outer: usize| {
        let points = &polygons[inner];
        let inside = points
            .iter()
            .filter(|&&p| winding(&polygons[outer], p) != 0)
            .count();
        // Loops can touch at a point, so not every point need be strictly inside.
        inner != outer
            && 2 * inside > points.len()
            && loops[inner].signed_area2().abs() < loops[outer].signed_area2().abs()
    };
    let depth: Vec<usize> = (0..loops.len())
        .map(|i| (0..loops.len()).filter(|&j| within(i, j)).count())
        .collect();
    (0..loops.len())
        .filter(|&i| depth[i].is_multiple_of(2))
        .map(|i| {
            let holes: Vec<_> = (0..loops.len())
                .filter(|&j| depth[j] == depth[i] + 1 && within(j, i))
                .map(|j| loops[j].clone())
                .collect();
            Sketch {
                loops: vec![loops[i].clone()],
            }
            .with_holes(holes)
            .normalized()
        })
        .collect()
}

#[pyfunction]
pub(crate) fn _section(
    py: Python<'_>,
    shape: &Shape,
    plane: ([f64; 3], [f64; 3], [f64; 3]),
) -> PyResult<Vec<Profile>> {
    let plane = frame(plane)?;
    py.detach(|| {
        let mut loops = Vec::new();
        for outline in section_curves(&shape.brep, plane.origin, plane.z)? {
            let mut made = Vec::new();
            for edge in &outline {
                made.extend(segments(edge, &plane)?);
            }
            if let ([edge], [Segment::Nurbs { .. }]) = (outline.as_slice(), made.as_slice()) {
                // A loop of one spline is closed only to a tolerance; two halves always join.
                let (from, to) = edge.range;
                let middle = 0.5 * (from + to);
                made.clear();
                for range in [(from, middle), (middle, to)] {
                    let mut half = edge.clone();
                    half.range = range;
                    made.extend(segments(&half, &plane)?);
                }
                if edge.reversed {
                    made.reverse();
                }
            }
            if let [Segment::Ellipse { sweep, .. }] = made.as_mut_slice() {
                *sweep = TAU.copysign(*sweep);
            }
            let named = made
                .into_iter()
                .enumerate()
                .map(|(i, segment)| NamedSegment::new(segment, format!("s{i}")));
            loops.push(ProfileLoop {
                segments: named.collect(),
            });
        }
        cancel(&mut loops);
        areas(loops)
    })
    .map(|made| made.into_iter().map(|sketch| Profile { sketch }).collect())
    .map_err(|error| kernel_error("section", error))
}
