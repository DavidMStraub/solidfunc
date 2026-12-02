"""Primitives, measurements, rigid placement, bounds, and STEP exchange."""

from __future__ import annotations

import io
import math
from collections.abc import Iterator
from contextlib import contextmanager

from nanocct.Bnd import Bnd_Box
from nanocct.BRepBndLib import BRepBndLib
from nanocct.BRepBuilderAPI import BRepBuilderAPI_Transform
from nanocct.BRepGProp import BRepGProp
from nanocct.BRepPrimAPI import (
    BRepPrimAPI_MakeBox,
    BRepPrimAPI_MakeCone,
    BRepPrimAPI_MakeCylinder,
    BRepPrimAPI_MakeSphere,
    BRepPrimAPI_MakeTorus,
)
from nanocct.gp import gp_Ax1, gp_Ax2, gp_Trsf
from nanocct.GProp import GProp_GProps
from nanocct.IFSelect import IFSelect_ReturnStatus
from nanocct.Interface import Interface_Static
from nanocct.Message import Message
from nanocct.STEPControl import (
    STEPControl_Reader,
    STEPControl_StepModelType,
    STEPControl_Writer,
)
from nanocct.TopAbs import TopAbs_ShapeEnum
from nanocct.TopExp import TopExp_Explorer
from nanocct.TopoDS import TopoDS_Shape

from ._base import (
    KernelError,
    Shape,
    _union_all,
    direction,
    finite,
    kernel_call,
    pnt,
    solid_count,
    vec,
)

_UP = (0.0, 0.0, 1.0)


def _frame_at(origin: tuple[float, float, float]) -> gp_Ax2:
    return gp_Ax2(pnt(origin), direction(_UP))


def _box(origin: tuple[float, float, float], size: tuple[float, float, float]) -> Shape:
    return Shape(
        kernel_call("box", lambda: BRepPrimAPI_MakeBox(pnt(origin), *size).Shape())
    )


def _cylinder(
    origin: tuple[float, float, float], radius: float, height: float
) -> Shape:
    return Shape(
        kernel_call(
            "cylinder",
            lambda: BRepPrimAPI_MakeCylinder(_frame_at(origin), radius, height).Shape(),
        )
    )


def _sphere(center: tuple[float, float, float], radius: float) -> Shape:
    return Shape(
        kernel_call(
            "sphere", lambda: BRepPrimAPI_MakeSphere(_frame_at(center), radius).Shape()
        )
    )


def _cone(
    origin: tuple[float, float, float],
    base_radius: float,
    top_radius: float,
    height: float,
) -> Shape:
    return Shape(
        kernel_call(
            "cone",
            lambda: BRepPrimAPI_MakeCone(
                _frame_at(origin), base_radius, top_radius, height
            ).Shape(),
        )
    )


def _torus(
    center: tuple[float, float, float], major_radius: float, minor_radius: float
) -> Shape:
    return Shape(
        kernel_call(
            "torus",
            lambda: BRepPrimAPI_MakeTorus(
                _frame_at(center), major_radius, minor_radius
            ).Shape(),
        )
    )


def _volume_props(shape: Shape, relative_accuracy: float) -> GProp_GProps:
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape.occt, props, relative_accuracy)
    return props


def _volume(shape: Shape, relative_accuracy: float) -> float:
    return float(_volume_props(shape, relative_accuracy).Mass())


def _area(shape: Shape, relative_accuracy: float) -> float:
    props = GProp_GProps()
    BRepGProp.SurfaceProperties_s(shape.occt, props, relative_accuracy)
    return float(props.Mass())


def _centroid(shape: Shape, relative_accuracy: float) -> list[float]:
    centre = _volume_props(shape, relative_accuracy).CentreOfMass()
    return [centre.X(), centre.Y(), centre.Z()]


def transformed(shape: Shape, trsf: gp_Trsf, operation: str) -> Shape:
    return Shape(
        kernel_call(
            operation,
            lambda: BRepBuilderAPI_Transform(shape.occt, trsf, True).Shape(),
        )
    )


def _translate(shape: Shape, offset: tuple[float, float, float]) -> Shape:
    finite("translate", "offset", offset)
    trsf = gp_Trsf()
    trsf.SetTranslation(vec(offset))
    return transformed(shape, trsf, "translate")


def _rotate(
    shape: Shape,
    origin: tuple[float, float, float],
    axis: tuple[float, float, float],
    angle: float,
) -> Shape:
    finite("rotate", "axis origin", origin)
    finite("rotate", "axis direction", axis)
    finite("rotate", "angle", (angle,))
    if math.hypot(*axis) == 0:
        raise ValueError("rotate: axis direction must be nonzero")
    trsf = gp_Trsf()
    trsf.SetRotation(gp_Ax1(pnt(origin), direction(axis)), angle)
    return transformed(shape, trsf, "rotate")


def _mirror(
    shape: Shape, origin: tuple[float, float, float], normal: tuple[float, float, float]
) -> Shape:
    finite("mirror", "origin", origin)
    finite("mirror", "normal", normal)
    if math.hypot(*normal) == 0:
        raise ValueError("mirror: normal must be nonzero")
    trsf = gp_Trsf()
    trsf.SetMirror(gp_Ax2(pnt(origin), direction(normal)))
    return transformed(shape, trsf, "mirror")


def _place(
    shape: Shape,
    origin: tuple[float, float, float],
    x: tuple[float, float, float],
    y: tuple[float, float, float],
    z: tuple[float, float, float],
) -> Shape:
    """Map the world axes onto the frame: X, Y, and Z to ``x``, ``y``, and ``z``."""
    for value in (origin, x, y, z):
        finite("place", "frame", value)
    trsf = gp_Trsf()
    try:
        trsf.SetValues(
            x[0], y[0], z[0], origin[0],
            x[1], y[1], z[1], origin[1],
            x[2], y[2], z[2], origin[2],
        )  # fmt: skip
    except RuntimeError as error:
        raise ValueError(f"place: {error}") from error
    return transformed(shape, trsf, "place")


def _bounds(shape: Shape) -> tuple[list[float], list[float]]:
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape.occt, box, False, False)
    b = box.Get()
    return [b.Xmin, b.Ymin, b.Zmin], [b.Xmax, b.Ymax, b.Zmax]


@contextmanager
def _quiet() -> Iterator[None]:
    """Keep OCCT's messenger off the console for the duration of a call: its STEP
    transfer statistics and parser complaints. solidfunc reports failures as
    exceptions instead."""
    messenger = Message.DefaultMessenger_s()
    printers = list(messenger.Printers())
    for printer in printers:
        messenger.RemovePrinter(printer)
    try:
        yield
    finally:
        for printer in printers:
            messenger.AddPrinter(printer)


def _step_text(shape: Shape, file_name: str, name: str) -> str:
    """STEP AP242 text, with ``name`` on the product: OCCT leaves the solid unnamed."""

    def write() -> str:
        writer = STEPControl_Writer()
        # Set once the writer has loaded OCCT's STEP settings; they stay set.
        Interface_Static.SetCVal_s("write.step.schema", "AP242DIS")
        Interface_Static.SetCVal_s("write.step.product.name", name)
        status = writer.Transfer(shape.occt, STEPControl_StepModelType.STEPControl_AsIs)
        if status != IFSelect_ReturnStatus.IFSelect_RetDone:
            raise KernelError(
                f"export_step: OCCT could not translate the shape ({status.name})"
            )
        status, text = writer.WriteStream()
        if status != IFSelect_ReturnStatus.IFSelect_RetDone:
            raise KernelError(
                f"export_step: OCCT could not write the file ({status.name})"
            )
        return text

    with _quiet():
        return kernel_call("export_step", write)


def _import_step(text: str) -> Shape:
    """Read every solid of a STEP file into one shape. solidfunc hands the text over
    decoded as ISO 8859-1, so encoding it the same way gives back the file's bytes."""

    def read() -> TopoDS_Shape:
        reader = STEPControl_Reader()
        status = reader.ReadStream("solidfunc.step", io.BytesIO(text.encode("latin-1")))
        if status != IFSelect_ReturnStatus.IFSelect_RetDone:
            raise KernelError(
                f"import_step: OCCT could not read the file ({status.name})"
            )
        reader.TransferRoots()
        return reader.OneShape()

    with _quiet():
        shape = kernel_call("import_step", read)
    if solid_count(shape) == 0:
        raise KernelError("import_step: expected closed STEP solids")
    return _merged(shape)


def _merged(shape: TopoDS_Shape) -> Shape:
    solids = [Shape(s) for s in TopExp_Explorer(shape, TopAbs_ShapeEnum.TopAbs_SOLID)]
    return solids[0] if len(solids) == 1 else _union_all(solids)
