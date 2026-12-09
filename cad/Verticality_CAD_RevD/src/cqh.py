"""CadQuery helpers."""
import math as m
import cadquery as cq
from shapely.geometry import Polygon, MultiPolygon


def _wire(coords, z_of=None):
    pts = [cq.Vector(*p) for p in coords]
    if (pts[0] - pts[-1]).Length < 1e-9:
        pts = pts[:-1]
    return cq.Wire.makePolygon(pts, close=True)


def poly_xz(poly, y0, y1, simplify=0.005):
    """shapely polygon in (x, z) -> solid spanning y0..y1"""
    polys = list(poly.geoms) if isinstance(poly, MultiPolygon) else [poly]
    solids = []
    for p in polys:
        if p.area < 1e-6:
            continue
        p = p.simplify(simplify, preserve_topology=True)
        outer = _wire([(x, y0, z) for x, z in p.exterior.coords])
        inners = [_wire([(x, y0, z) for x, z in r.coords]) for r in p.interiors]
        f = cq.Face.makeFromWires(outer, inners)
        solids.append(cq.Solid.extrudeLinear(f, cq.Vector(0, y1 - y0, 0)))
    return union(solids)


def poly_xy(poly, z0, z1, simplify=0.005):
    """shapely polygon in (x, y) -> prism z0..z1"""
    polys = list(poly.geoms) if isinstance(poly, MultiPolygon) else [poly]
    solids = []
    for p in polys:
        if p.area < 1e-6:
            continue
        p = p.simplify(simplify, preserve_topology=True)
        outer = _wire([(x, y, z0) for x, y in p.exterior.coords])
        inners = [_wire([(x, y, z0) for x, y in r.coords]) for r in p.interiors]
        f = cq.Face.makeFromWires(outer, inners)
        solids.append(cq.Solid.extrudeLinear(f, cq.Vector(0, 0, z1 - z0)))
    return union(solids)


def union(solids):
    solids = [s for s in solids if s is not None]
    if not solids:
        return None
    out = solids[0]
    for s in solids[1:]:
        out = out.fuse(s)
    return out.clean()


def cut(a, *bs):
    for b in bs:
        if b is not None:
            a = a.cut(b)
    return a.clean()


def cyl_z(r, z0, z1, x=0, y=0):
    return cq.Solid.makeCylinder(r, z1 - z0, cq.Vector(x, y, z0), cq.Vector(0, 0, 1))


def cyl_y(r, y0, y1, x=0, z=0):
    return cq.Solid.makeCylinder(r, y1 - y0, cq.Vector(x, y0, z), cq.Vector(0, 1, 0))


def cyl_x(r, x0, x1, y=0, z=0):
    return cq.Solid.makeCylinder(r, x1 - x0, cq.Vector(x0, y, z), cq.Vector(1, 0, 0))


def cyl_dir(r, p0, d, length):
    return cq.Solid.makeCylinder(r, length, cq.Vector(*p0), cq.Vector(*d))


def box(x0, x1, y0, y1, z0, z1):
    return cq.Solid.makeBox(x1 - x0, y1 - y0, z1 - z0, cq.Vector(x0, y0, z0))


def ring(r0, r1, z0, z1, a0=None, a1=None):
    """annulus (or exact cylindrical annular sector a0..a1 deg CCW) from z0 to z1"""
    s = cyl_z(r1, z0, z1)
    if r0 > 0:
        s = s.cut(cyl_z(r0, z0 - 1, z1 + 1))
    if a0 is None:
        return s
    a0r, a1r = m.radians(a0), m.radians(a1)
    n = max(12, int(abs(a1 - a0) / 2))
    R_big = r1 * 2.5 + 5.0
    pts = [(0.0, 0.0)] + [(R_big * m.cos(a0r + (a1r - a0r) * i / n), R_big * m.sin(a0r + (a1r - a0r) * i / n)) for i in range(n + 1)]
    wedge = poly_xy(Polygon(pts), z0 - 0.5, z1 + 0.5, simplify=0)
    return s.intersect(wedge).clean()


def sector_box(r0, r1, half_w, z0, z1, ang):
    """radial block: r0..r1 along the ray at ang, tangential width 2*half_w"""
    b = box(r0, r1, -half_w, half_w, z0, z1)
    return rotz(b, ang)


def rotz(s, ang, c=(0, 0, 0)):
    return s.rotate(cq.Vector(*c), cq.Vector(c[0], c[1], c[2] + 1), ang)


def roty(s, ang, c=(0, 0, 0)):
    return s.rotate(cq.Vector(*c), cq.Vector(c[0], c[1] + 1, c[2]), ang)


def rotx(s, ang, c=(0, 0, 0)):
    return s.rotate(cq.Vector(*c), cq.Vector(c[0] + 1, c[1], c[2]), ang)


def move(s, x=0, y=0, z=0):
    return s.translate(cq.Vector(x, y, z))


def hexagon_z(af, z0, z1, x=0, y=0, rot=0):
    r = af / 2 / m.cos(m.radians(30))
    pts = [(x + r * m.cos(m.radians(rot + 60 * i)), y + r * m.sin(m.radians(rot + 60 * i))) for i in range(6)]
    return poly_xy(Polygon(pts), z0, z1, simplify=0)


def hex_yz(af, x0, x1, y=0, z=0, corners_up=False):
    """hexagonal prism along x (a nut or nut trap on a radial screw): flats horizontal, or corners up/down"""
    r = af / 2 / m.cos(m.radians(30))
    off = 90 if corners_up else 0
    pts = [(y + r * m.cos(m.radians(off + 60 * i)), z + r * m.sin(m.radians(off + 60 * i))) for i in range(6)]
    return poly_yz(Polygon(pts), x0, x1, simplify=0)


def vol(s):
    return s.Volume()


def bbox(s):
    b = s.BoundingBox()
    return (b.xmin, b.xmax, b.ymin, b.ymax, b.zmin, b.zmax)


def poly_yz(poly, x0, x1, simplify=0.005):
    """shapely polygon in (y, z) -> prism along x from x0 to x1"""
    polys = list(poly.geoms) if isinstance(poly, MultiPolygon) else [poly]
    solids = []
    for p in polys:
        if p.area < 1e-6:
            continue
        p = p.simplify(simplify, preserve_topology=True)
        outer = _wire([(x0, y, z) for y, z in p.exterior.coords])
        inners = [_wire([(x0, y, z) for y, z in r.coords]) for r in p.interiors]
        f = cq.Face.makeFromWires(outer, inners)
        solids.append(cq.Solid.extrudeLinear(f, cq.Vector(x1 - x0, 0, 0)))
    return union(solids)
