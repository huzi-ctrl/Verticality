"""Render assembly / part views to PNG using VTK offscreen rendering (bundled with CadQuery).

usage: python3 render.py set | parts | flight | deployed
"""
import os, sys, json, math as m
import numpy as np
import cadquery as cq
import vtk
from params import *
from cqh import *

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'out')
RDIR = os.path.join(OUT, 'render'); os.makedirs(RDIR, exist_ok=True)


def mesh_items(items, tag, tol=0.03):
    """items: list of (name, solid, rgb, op) -> [(stl path, rgb, opacity, name)]"""
    d = os.path.join(RDIR, 'mesh_' + tag); os.makedirs(d, exist_ok=True)
    out = []
    for i, (name, s, rgb, op) in enumerate(items):
        p = os.path.join(d, '%03d.stl' % i)
        cq.exporters.export(s, p, tolerance=tol, angularTolerance=0.15)
        out.append(dict(file=p, color=rgb, opacity=op, name=name))
    return out


def render(meshes, views, name, w=1400, h=1000, clip=None):
    rw = vtk.vtkRenderWindow()
    rw.SetOffScreenRendering(1)
    rw.SetMultiSamples(4)
    rw.SetSize(w, h)
    ren = vtk.vtkRenderer()
    ren.SetBackground(1.0, 1.0, 1.0)
    ren.SetUseDepthPeeling(1)
    ren.SetMaximumNumberOfPeels(8)
    rw.AddRenderer(ren)

    # Lighting matching clean studio CAD style
    ren.RemoveAllLights()
    l_key = vtk.vtkLight()
    l_key.SetLightTypeToSceneLight()
    l_key.SetPosition(220, -300, 480)
    l_key.SetFocalPoint(0, 0, 55)
    l_key.SetIntensity(0.85)
    ren.AddLight(l_key)

    l_fill = vtk.vtkLight()
    l_fill.SetLightTypeToSceneLight()
    l_fill.SetPosition(-300, 220, 160)
    l_fill.SetFocalPoint(0, 0, 55)
    l_fill.SetIntensity(0.45)
    ren.AddLight(l_fill)

    l_head = vtk.vtkLight()
    l_head.SetLightTypeToHeadlight()
    l_head.SetIntensity(0.28)
    ren.AddLight(l_head)

    plane = None
    if clip:
        # Three.js plane normal n with d=0 clips points with dot(n, x) + d < 0; VTK clips < 0 along SetNormal
        plane = vtk.vtkPlane()
        plane.SetOrigin(0.0, 0.0, 0.0)
        plane.SetNormal(*clip['n'])

    bmin = np.array([1e9, 1e9, 1e9], dtype=float)
    bmax = np.array([-1e9, -1e9, -1e9], dtype=float)

    for it in meshes:
        rdr = vtk.vtkSTLReader()
        rdr.SetFileName(it['file'])
        rdr.Update()
        poly = rdr.GetOutput()
        b = poly.GetBounds()
        bmin = np.minimum(bmin, [b[0], b[2], b[4]])
        bmax = np.maximum(bmax, [b[1], b[3], b[5]])

        nrm = vtk.vtkPolyDataNormals()
        nrm.SetInputData(poly)
        nrm.SetFeatureAngle(32.0)
        nrm.SplittingOn()
        nrm.Update()

        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputConnection(nrm.GetOutputPort())
        if plane:
            mapper.AddClippingPlane(plane)

        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        prop = actor.GetProperty()
        prop.SetColor(*it['color'])
        prop.SetOpacity(it['opacity'])
        prop.SetAmbient(0.28)
        prop.SetDiffuse(0.72)
        prop.SetSpecular(0.12)
        prop.SetSpecularPower(18.0)
        ren.AddActor(actor)

        if it['opacity'] >= 1.0:
            fe = vtk.vtkFeatureEdges()
            fe.SetInputData(poly)
            fe.BoundaryEdgesOn()
            fe.FeatureEdgesOn()
            fe.ManifoldEdgesOff()
            fe.NonManifoldEdgesOff()
            fe.SetFeatureAngle(28.0)
            fe.ColoringOff()
            em = vtk.vtkPolyDataMapper()
            em.SetInputConnection(fe.GetOutputPort())
            if plane:
                em.AddClippingPlane(plane)
            ea = vtk.vtkActor()
            ea.SetMapper(em)
            ea.GetProperty().SetColor(0.13, 0.13, 0.13)
            ea.GetProperty().SetOpacity(0.35)
            ea.GetProperty().SetLineWidth(1.0)
            ren.AddActor(ea)

    center = 0.5 * (bmin + bmax)
    diag = float(np.linalg.norm(bmax - bmin))

    outs = []
    for i, v in enumerate(views):
        cam = ren.GetActiveCamera()
        cam.ParallelProjectionOn()
        tgt = np.array(v.get('target', center), dtype=float)
        d = np.array(v['dir'], dtype=float)
        d = d / np.linalg.norm(d)
        pos = tgt + d * 400.0
        cam.SetFocalPoint(*tgt)
        cam.SetPosition(*pos)
        cam.SetViewUp(0.0, 0.0, 1.0)
        half = float(v.get('size', diag * 0.55))
        cam.SetParallelScale(half)
        ren.ResetCameraClippingRange()
        rw.Render()

        w2i = vtk.vtkWindowToImageFilter()
        w2i.SetInput(rw)
        w2i.SetInputBufferTypeToRGB()
        w2i.ReadFrontBufferOff()
        w2i.Update()

        out_p = os.path.join(RDIR, '%s_%d.png' % (name, i))
        wr = vtk.vtkPNGWriter()
        wr.SetFileName(out_p)
        wr.SetInputConnection(w2i.GetOutputPort())
        wr.Write()
        outs.append(out_p)
    return outs


def render_set():
    """standard image set for the report"""
    import assembly as A
    from cqh import move
    imgs = {}
    for st in ('flight', 'deployed'):
        items = A.build_assembly(st)
        lst = [(n, s, A.color_for(n, k), 0.16 if n == 'shell' else (0.4 if n == 'cap' else 1.0)) for n, s, k in items]
        meshes = mesh_items(lst, st)
        imgs[st] = render(meshes, [dict(dir=[1.0, -1.25, 0.55]), dict(dir=[0.25, -0.3, -1.0])], 'asm_' + st)
    for st in ('flight', 'deployed'):
        items = A.build_assembly(st)
        lst = [(n, s, A.color_for(n, k), 1.0) for n, s, k in items if n not in ('wires',)]
        meshes = mesh_items(lst, st + '_sec')
        a = m.radians(LEGS[0])
        n = [-m.sin(a), m.cos(a), 0.0]
        imgs[st + '_section'] = render(meshes, [dict(dir=[-m.sin(a), m.cos(a), 0.02], size=(62 if st == 'flight' else 70))], 'sec_' + st,
                                       clip=dict(n=[-n[0], -n[1], 0.0], d=0.0))
    items = A.build_assembly('flight')
    lift = []
    for nm, s, k in items:
        dz = 0
        if nm in ('cap',) or nm.startswith(('cap screw', 'cap nut')): dz = 70
        elif nm.startswith(('pcb', 'spacer up', 'eyebolt', 'antenna')): dz = 55
        elif nm.startswith(('upper bulkhead', 'adxl', 'spacer lo')): dz = 40
        elif nm.startswith(('block', 'sleeve', 'vial', 'tsl', 'ntc', 'heater')): dz = 25
        elif nm.startswith(('lower bulkhead', 'servo', 'pinion')): dz = 12
        elif nm in ('shell',) or nm.startswith(('rod', 'nut')): continue
        lift.append((nm, move(s, z=dz), A.color_for(nm, k), 1.0))
    meshes = mesh_items(lift, 'explode')
    imgs['exploded'] = render(meshes, [dict(dir=[1.0, -1.2, 0.45])], 'explode', w=1100, h=1400)
    return imgs


def render_joints():
    """Rev D close-ups: opaque outside view, and sections through the cap screw, eyebolt floor and base screw"""
    import assembly as A
    from PIL import Image, ImageDraw, ImageFont
    items = A.build_assembly('flight')
    lst = [(n, s, A.color_for(n, k), 1.0) for n, s, k in items if n not in ('wires',)]
    meshes = mesh_items(lst, 'joints')
    ext = render(meshes, [dict(dir=[1.0, -1.25, 0.45], size=62)], 'ext_flight', w=900, h=1100)[0]
    a = m.radians(LEGS[0])
    n = [-m.sin(a), m.cos(a), 0.0]
    view = [-m.sin(a), m.cos(a), 0.0]
    ca, sa = m.cos(a), m.sin(a)
    tgts = [('cap joint (M3 countersunk screw, nut trap)', [26.0 * ca, 26.0 * sa, CAP_PIN_Z - 1.0], 9.0),
            ('5 mm eyebolt floor, washer + nyloc', [0.0, 0.0, 103.0], 11.0),
            ('base joint (M3 countersunk screw, nut slot)', [-26.0 * ca, -26.0 * sa, BASE_PIN_Z + 1.0], 9.0)]
    outs = render(meshes, [dict(dir=view, target=t, size=sz) for _, t, sz in tgts], 'joint', w=700, h=700,
                  clip=dict(n=[-n[0], -n[1], 0.0], d=0.0))
    f1 = None
    for fp in ('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 'C:/Windows/Fonts/arialbd.ttf'):
        if os.path.exists(fp):
            f1 = ImageFont.truetype(fp, 26); break
    f1 = f1 or ImageFont.load_default()
    W = 700
    sheet = Image.new('RGB', (W * 3, W + 50), 'white')
    dr = ImageDraw.Draw(sheet)
    for i, ((lab, _, _), pth) in enumerate(zip(tgts, outs)):
        sheet.paste(Image.open(pth).convert('RGB'), (i * W, 50))
        dr.text((i * W + 16, 12), lab, fill=(20, 20, 20), font=f1)
    out = os.path.join(RDIR, 'joints_sheet.png'); sheet.save(out)
    return [ext, out]


def part_sheet():
    """every printed part in its print pose"""
    import assembly as A
    from PIL import Image, ImageDraw, ImageFont
    tiles = []
    for pid, d in A.PRINTED.items():
        s = A.print_pose(pid, A.part(pid))
        col = (0.98, 0.86, 0.10) if 'foot' in pid else ((0.91, 0.35, 0.05) if 'spring' in pid else (
            (1.0, 0.40, 0.05) if 'fluorescent' in d.get('colour', '') else ((0.10, 0.10, 0.11) if 'black' in d.get('colour', '') else (0.45, 0.47, 0.50))))
        meshes = mesh_items([(pid, s, col, 1.0)], 'part_' + pid.split()[0], tol=0.01)
        b = s.BoundingBox()
        size = max(b.xlen, b.ylen, b.zlen) * 0.62
        tiles.append((pid, d, render(meshes, [dict(dir=[1.0, -1.3, 0.9], size=size)], 'part_' + pid.split()[0], w=520, h=420)[0], b))
    cols = 4; W, H = 520, 470
    sheet = Image.new('RGB', (cols * W, ((len(tiles) + cols - 1) // cols) * H), 'white')
    dr = ImageDraw.Draw(sheet)
    f1 = f2 = None
    for fp1, fp2 in [('C:/Windows/Fonts/arialbd.ttf', 'C:/Windows/Fonts/arial.ttf'),
                     ('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')]:
        if os.path.exists(fp1) and os.path.exists(fp2):
            f1 = ImageFont.truetype(fp1, 20); f2 = ImageFont.truetype(fp2, 16); break
    if f1 is None:
        f1 = f2 = ImageFont.load_default()
    for i, (pid, d, img, b) in enumerate(tiles):
        x, y = (i % cols) * W, (i // cols) * H
        sheet.paste(Image.open(img).convert('RGB'), (x, y + 40))
        dr.text((x + 14, y + 8), '%s  x%d' % (pid, d['qty']), fill=(20, 20, 20), font=f1)
        dr.text((x + 14, y + H - 34), '%s %s  |  %.0f x %.0f x %.0f mm' % (d['mat'], ('' if d.get('colour', 'any') == 'any' else '(' + d['colour'].split(' (')[0] + ')'), b.xlen, b.ylen, b.zlen), fill=(90, 90, 90), font=f2)
    out = os.path.join(RDIR, 'parts_sheet.png'); sheet.save(out); return out


if __name__ == '__main__':
    what = sys.argv[1] if len(sys.argv) > 1 else 'set'
    if what == 'set':
        print(render_set())
    elif what == 'parts':
        print(part_sheet())
    elif what == 'joints':
        print(render_joints())
    elif what in ('flight', 'deployed'):
        import assembly as A
        items = A.build_assembly(what)
        lst = [(n, s, A.color_for(n, k), 0.18 if n == 'shell' else (0.35 if n.startswith('cap') else 1.0)) for n, s, k in items]
        meshes = mesh_items(lst, what)
        print(render(meshes, [dict(dir=[1.0, -1.25, 0.55]), dict(dir=[-1.0, -1.25, 0.35]), dict(dir=[0.3, -0.25, -1.0])], 'asm_' + what))
