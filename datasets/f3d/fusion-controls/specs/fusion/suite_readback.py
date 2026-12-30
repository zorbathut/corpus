# SPDX-License-Identifier: CC0-1.0
# CC0 control-suite builder: readback of a design that was exported and opened again.
import adsk.core, adsk.fusion
from suite_core import seq, mm3, face_normal
from suite_serialize import ERR, Serializer, component_of, g, is_err, num, xyz, tname, matrix_mm

SCHEMA_VERSION = 2
UNITS = {'suffix _mm, _mm2, _mm3': 'mm, mm2, mm3', 'suffix _rad': 'radians',
         'parameter value and every number without a suffix': "Fusion's internal units: cm, cm2, cm3 and radians",
         'expression': 'text with its unit'}


class Read:
    """One open design. Only `walk` moves the marker of its timeline."""

    def __init__(self, design):
        self.design = design
        self.root = design.rootComponent
        self.s = Serializer()

    def components(self):
        return seq(self.design.allComponents)


# ---------- bodies ----------
def bodies_with_comp(rd):
    out = [(b, rd.root.name, None) for b in seq(rd.root.bRepBodies)]
    for o in seq(rd.root.allOccurrences):
        out += [(b, o.component.name, o.fullPathName) for b in seq(o.bRepBodies)]
    return out


def body_rec(b, comp_name, path):
    bb = b.boundingBox
    return {'name': b.name, 'component': comp_name, 'occurrence': path, 'kind': 'solid' if b.isSolid else 'surface',
            'volume_mm3': round(b.volume * 1000, 4) if b.isSolid else 0.0, 'area_mm2': round(b.area * 100, 4),
            'faces': b.faces.count, 'edges': b.edges.count, 'vertices': b.vertices.count, 'shells': b.shells.count,
            'bbox_min_mm': mm3(bb.minPoint), 'bbox_max_mm': mm3(bb.maxPoint), 'visible': g(lambda: b.isVisible),
            'light_bulb': g(lambda: b.isLightBulbOn), 'is_sheet_metal': g(lambda: b.isSheetMetal)}


def face_rec(rd, f):
    d = rd.s.face(f)
    c = g(lambda: f.centroid)
    d['normal'] = g(lambda: xyz(face_normal(f, c)))
    return d


def all_mesh(rd):
    out = [(m, None) for m in seq(rd.root.meshBodies)]
    for o in seq(rd.root.allOccurrences):
        out += [(m, o.fullPathName) for m in seq(o.component.meshBodies)]
    return out


def mesh_rec(m, path):
    """Each value on its own; one failure never drops the others."""
    pm, dm = g(lambda: m.mesh), g(lambda: m.displayMesh)
    return {'name': g(lambda: m.name), 'component': g(lambda: m.parentComponent.name), 'occurrence': path,
            'nodes': g(lambda: pm.nodeCount), 'triangles': g(lambda: pm.triangleCount), 'quads': g(lambda: pm.quadCount),
            'polygons': g(lambda: pm.polygonCount), 'display_nodes': g(lambda: dm.nodeCount), 'display_triangles': g(lambda: dm.triangleCount),
            'face_groups': g(lambda: m.faceGroups.count), 'area_mm2': num(lambda: m.area, 100), 'volume_mm3': num(lambda: m.volume, 1000),
            'closed': g(lambda: m.isClosed), 'oriented': g(lambda: m.isOriented),
            'bbox_min_mm': g(lambda: mm3(m.boundingBox.minPoint)), 'bbox_max_mm': g(lambda: mm3(m.boundingBox.maxPoint))}


# ---------- timeline ----------
def expand_groups(tl):
    """Open every timeline group, so that its members stand in the timeline."""
    groups = []
    for gr in seq(tl.timelineGroups):
        groups.append({'name': g(lambda: gr.name), 'collapsed': g(lambda: gr.isCollapsed), 'suppressed': g(lambda: gr.isSuppressed)})
    for gr in seq(tl.timelineGroups):
        if gr.isCollapsed:
            gr.isCollapsed = False
    for rec, gr in zip(groups, seq(tl.timelineGroups)):
        rec['members'] = g(lambda: [{'index': m.index, 'name': m.name} for m in seq(gr)])
    return groups


def timeline_items(tl):
    items = []
    for i in range(tl.count):
        t = tl.item(i)
        items.append({'index': i, 'name': g(lambda: t.name), 'type': g(lambda: tname(t.entity)), 'is_group': g(lambda: t.isGroup),
                      'isSuppressed': g(lambda: t.isSuppressed), 'isRolledBack': g(lambda: t.isRolledBack),
                      'healthState': g(lambda: t.healthState), 'message': g(lambda: t.errorOrWarningMessage),
                      'group': g(lambda: t.parentGroup.name if t.parentGroup else None)})
    return items


def filled(end, before):
    """`end` with the value of `before` in each place that the API refuses at the end of the timeline."""
    if is_err(end) and before is not None:
        return before
    if isinstance(end, dict) and isinstance(before, dict):
        return {k: filled(v, before.get(k)) for k, v in end.items()}
    if isinstance(end, list) and isinstance(before, list) and len(end) == len(before):
        return [filled(v, w) for v, w in zip(end, before)]
    return end


def walk(rd, tl):
    """The properties of each item: `props` with the marker before the feature, where its inputs read, and `at_end` with the marker at the
    end of the timeline, for each property that gives another value there. A result can read as empty before the feature, so both values stay.
    No object is kept from one position of the marker to the next. The marker then goes back to where the design has it.
    Also returns the reference plane of each sketch by the index of its item."""
    home = tl.markerPosition
    tl.moveToEnd()
    n = tl.count
    kinds = [g(lambda: tname(tl.item(i).entity)) for i in range(n)]
    read = [i for i in range(n) if not is_err(kinds[i]) and g(lambda: tl.item(i).isGroup) is not True]
    end = {i: g(lambda: rd.s.props(tl.item(i).entity)) for i in read if kinds[i] != 'Sketch'}
    out, planes = [], {}
    try:
        for i in read:
            rolled = g(lambda: tl.item(i).rollTo(True))
            if kinds[i] == 'Sketch':
                planes[i] = rd.s.geo(lambda: tl.item(i).entity.referencePlane)
                continue
            before = g(lambda: rd.s.props(tl.item(i).entity)) if rolled is True else rolled
            rec = {'index': i, 'object': kinds[i], 'rolled': rolled if is_err(rolled) else bool(rolled)}
            if isinstance(before, dict) and isinstance(end[i], dict):
                late = {k: v for k, v in filled(end[i], before).items() if not is_err(v) and before.get(k, ERR) != v}
                rec['props'] = {k: v for k, v in before.items() if not (is_err(v) and k in late)}
                rec['at_end'] = late
            else:
                rec['props'] = before
                rec['at_end'] = end[i]
            out.append(rec)
        tl.moveToEnd()
        for rec in out:
            t = tl.item(rec['index'])
            rec.update(name=g(lambda: t.name), component=g(lambda: component_of(t.entity)))
    finally:
        tl.markerPosition = home
    return out, planes


# ---------- sketches ----------
CURVE_POINTS = {'startSketchPoint': 'start', 'endSketchPoint': 'end', 'centerSketchPoint': 'center', 'apexSketchPoint': 'apex',
                'majorAxisLine': 'major_axis_line', 'minorAxisLine': 'minor_axis_line'}
CURVE_VALUES = {'radius': 'radius_mm', 'majorAxisRadius': 'major_radius_mm', 'minorAxisRadius': 'minor_radius_mm', 'length': 'length_mm'}
KNOWN_CURVES = {'SketchLine', 'SketchCircle', 'SketchArc', 'SketchEllipse', 'SketchEllipticalArc', 'SketchFittedSpline', 'SketchFixedSpline',
                'SketchControlPointSpline', 'SketchConicCurve'}
OPERAND_SKIP = {'isDeletable', 'isValid', 'geometry'}


def curve_rec(rd, i, c, pid):
    t = tname(c)
    if t not in KNOWN_CURVES:
        rd.s.unknown.setdefault(t, 'sketch curve without a rule')
    rec = {'id': 'curve:%d' % i, 'type': t, 'construction': g(lambda: c.isConstruction),
           'reference': g(lambda: c.isReference), 'fixed': g(lambda: c.isFixed), 'linked': g(lambda: c.isLinked),
           'fully_constrained': g(lambda: c.isFullyConstrained)}
    if hasattr(c, 'isCenterLine'):
        rec['centerline'] = g(lambda: c.isCenterLine)
    for a, k in CURVE_POINTS.items():
        if hasattr(c, a):
            p = g(lambda: getattr(c, a))
            rec[k] = p if p is None or is_err(p) else pid(p) or g(lambda: rd.s.sketch_id(p))
    for a, k in CURVE_VALUES.items():
        if hasattr(c, a):
            rec[k] = num(lambda: getattr(c, a), 10)
    if hasattr(c, 'majorAxis'):
        rec['major_axis'] = g(lambda: xyz(c.majorAxis))
    if hasattr(c, 'rhoValue'):
        rec['rho'] = num(lambda: c.rhoValue)
    if hasattr(c, 'isClosed'):
        rec['closed'] = g(lambda: c.isClosed)
    for a, k in (('fitPoints', 'fit_points'), ('controlPoints', 'control_points')):
        if hasattr(c, a):
            rec[k] = g(lambda: [pid(p) for p in seq(getattr(c, a))])
    if hasattr(c, 'degree'):
        rec['degree'] = g(lambda: c.degree)
    rec['geometry'] = rd.s.geo(lambda: c.geometry)
    return rec


def all_sketches(rd, planes, tl):
    """Every sketch. A sketch after the marker exists only while the marker stands at the end."""
    home = tl.markerPosition if tl else None
    try:
        if tl:
            tl.moveToEnd()
        return [sketch_rec(rd, s, planes) for c in rd.components() for s in seq(c.sketches)]
    finally:
        if tl:
            tl.markerPosition = home


def text_rec(rd, i, t):
    return {'id': 'text:%d' % i, 'text': rd.s.geo(lambda: t.textParameter), 'height': rd.s.geo(lambda: t.heightParameter),
            'font': g(lambda: t.fontName), 'style': g(lambda: t.textStyle), 'definition': rd.s.geo(lambda: t.definition)}


def sketch_rec(rd, s, planes):
    points = seq(s.sketchPoints)

    def pid(p):
        for i, q in enumerate(points):
            if q == p:
                return 'point:%d' % i
        return None

    def operands(c):
        d = {}
        for k, v in rd.s.props(c, 1).items():
            if k not in OPERAND_SKIP:
                d[k] = v
        return d

    index = g(lambda: s.timelineObject.index if s.timelineObject else None)
    plane = planes.get(index)
    return {'name': s.name, 'component': g(lambda: s.parentComponent.name), 'timeline_index': index,
            'transform_mm': g(lambda: matrix_mm(s.transform, 4)), 'origin_mm': g(lambda: mm3(s.origin)),
            'xDirection': g(lambda: xyz(s.xDirection)), 'yDirection': g(lambda: xyz(s.yDirection)),
            'reference_plane': plane if plane is not None else rd.s.geo(lambda: s.referencePlane), 'visible': g(lambda: s.isLightBulbOn),
            'fully_constrained': g(lambda: s.isFullyConstrained),
            'points': [{'id': 'point:%d' % i, 'at_mm': g(lambda: mm3(p.geometry)), 'reference': g(lambda: p.isReference), 'fixed': g(lambda: p.isFixed),
                        'linked': g(lambda: p.isLinked)} for i, p in enumerate(points)],
            'curves': [curve_rec(rd, i, c, pid) for i, c in enumerate(seq(s.sketchCurves))],
            'texts': [text_rec(rd, i, t) for i, t in enumerate(seq(s.sketchTexts))],
            'constraints': [{'id': 'constraint:%d' % i, 'type': tname(c), 'operands': operands(c)} for i, c in enumerate(seq(s.geometricConstraints))],
            'dimensions': [{'id': 'dimension:%d' % i, 'type': tname(d), 'driving': g(lambda: d.isDriving), 'parameter': rd.s.geo(lambda: d.parameter),
                            'operands': operands(d)} for i, d in enumerate(seq(s.sketchDimensions))],
            'profiles': [rd.s.profile(p) for p in seq(s.profiles)]}


# ---------- assembly ----------
def occurrences(rd):
    out = [{'path': o.fullPathName, 'component': o.component.name, 'transform_mm': g(lambda: matrix_mm(o.transform2, 4)),
            'isGrounded': g(lambda: o.isGrounded), 'isGroundToParent': g(lambda: o.isGroundToParent), 'visible': g(lambda: o.isLightBulbOn)}
           for o in seq(rd.root.allOccurrences)]
    return out


def joints(rd):
    out = []
    for coll_name in ('allJoints', 'allAsBuiltJoints'):
        for j in seq(getattr(rd.root, coll_name)):
            rec = {'collection': coll_name, 'name': j.name, 'motion': rd.s.geo(lambda: j.jointMotion),
                   'occurrences': [rd.s.geo(lambda: j.occurrenceOne), rd.s.geo(lambda: j.occurrenceTwo)]}
            if coll_name == 'allJoints':
                rec.update(offset=rd.s.geo(lambda: j.offset), angle=rd.s.geo(lambda: j.angle), flipped=g(lambda: j.isFlipped),
                           health=g(lambda: j.healthState))
            for a in ('geometryOrOriginOne', 'geometryOrOriginTwo', 'geometry'):
                gg = g(lambda: getattr(j, a))
                if gg is not None and not is_err(gg):
                    rec[a] = {'origin_mm': g(lambda: mm3(gg.origin)), 'z': g(lambda: xyz(gg.primaryAxisVector)),
                              'x': g(lambda: xyz(gg.secondaryAxisVector)), 'y': g(lambda: xyz(gg.thirdAxisVector))}
            out.append(rec)
    out += [{'collection': 'jointOrigins', 'name': o.name, 'props': rd.s.props(o, 1)} for o in seq(rd.root.allJointOrigins)]
    out += [{'collection': 'motionLinks', 'name': o.name, 'props': rd.s.props(o, 1)} for o in seq(rd.root.motionLinks)]
    out += [{'collection': 'rigidGroups', 'name': o.name, 'occurrences': [x.fullPathName for x in seq(o.occurrences)]} for o in seq(rd.root.allRigidGroups)]
    out += [{'collection': 'contactSets', 'name': o.name} for o in seq(rd.design.contactSets)]
    return out


# ---------- other groups ----------
def sheet_metal(rd):
    r = g(lambda: rd.root.activeSheetMetalRule)
    rec = {'isSheetMetal': [[b.name, g(lambda: b.isSheetMetal)] for b in seq(rd.root.bRepBodies)],
           'flatPattern': g(lambda: rd.root.flatPattern is not None)}
    rec['rule'] = r if r is None or is_err(r) else dict(rd.s.props(r, 1), name=g(lambda: r.name))
    return rec


def parameters(rd):
    return [dict(rd.s.parameter(p), role=g(lambda: p.role) if hasattr(p, 'role') else None, comment=g(lambda: p.comment),
                 feature=g(lambda: p.createdBy.name if p.createdBy else None) if hasattr(p, 'createdBy') else None)
            for p in seq(rd.design.allParameters)]


def tsplines(rd):
    return [{'form': ff.name, 'name': g(lambda: tb.name), 'tsm': g(lambda: tb.getTSMDescription())}
            for c in rd.components() for ff in seq(c.features.formFeatures) for tb in seq(ff.tSplineBodies)]


def appearance(rd, bodies):
    return {'components': [{'name': c.name, 'material': g(lambda: c.material.name)} for c in rd.components()],
            'bodies': [{'name': b.name, 'occurrence': op, 'material': g(lambda: b.material.name), 'appearance': g(lambda: b.appearance.name),
                        'opacity': g(lambda: b.opacity), 'faces': [g(lambda: f.appearance.name) for f in seq(b.faces)]} for b, _, op in bodies],
            'design_appearances': [a.name for a in seq(rd.design.appearances)]}


def bbox(bodies):
    lo, hi = [b.boundingBox.minPoint for b, _, _ in bodies], [b.boundingBox.maxPoint for b, _, _ in bodies]
    return {'min': [round(min(getattr(p, a) for p in lo) * 10, 6) for a in 'xyz'], 'max': [round(max(getattr(p, a) for p in hi) * 10, 6) for a in 'xyz']}


def totals(design):
    """What the design holds in a few numbers, for a comparison of two moments."""
    rd = Read(design)
    bc = bodies_with_comp(rd)
    return {'volume_mm3': round(sum(b.volume for b, _, _ in bc if b.isSolid) * 1000, 4), 'area_mm2': round(sum(b.area for b, _, _ in bc) * 100, 4),
            'body_count': len(bc), 'mesh_body_count': len(all_mesh(rd)), 'mesh_triangles': [g(lambda: m.mesh.triangleCount) for m, _ in all_mesh(rd)]}


def api_errors(x, path=''):
    """The path of each value that the API refused, with its message."""
    if is_err(x):
        return ['%s: %s' % (path, x)]
    if isinstance(x, dict):
        return [e for k, v in x.items() for e in api_errors(v, path + '/' + str(k))]
    if isinstance(x, list):
        return [e for i, v in enumerate(x) for e in api_errors(v, path + '/%d' % i)]
    return []


def readback(design, keys):
    rd = Read(design)
    out = {}
    parametric = design.designType == adsk.fusion.DesignTypes.ParametricDesignType
    out['design_type'] = 'parametric' if parametric else 'direct'
    if parametric:
        tl = design.timeline
        out['timeline'] = {'marker': g(lambda: tl.markerPosition)}
        out['timeline']['groups'] = expand_groups(tl)
        out['timeline'].update(count=tl.count, items=timeline_items(tl))
        out['feature_props'], planes = walk(rd, tl)
    else:
        out['timeline'] = None
        out['feature_props'], planes = [], {}
    bc = bodies_with_comp(rd)
    out['bodies'] = [body_rec(*b) for b in bc]
    out.update(totals(design))
    if bc:
        out['bbox_mm'] = bbox(bc)
    out['mesh'] = [mesh_rec(m, p) for m, p in all_mesh(rd)]
    out['params'] = parameters(rd) if parametric else []
    out['sketches'] = all_sketches(rd, planes, design.timeline if parametric else None)
    out['occurrences'] = occurrences(rd)
    if parametric:
        out['pending_snapshot'] = g(lambda: design.snapshots.hasPendingSnapshot)
    out['joints'] = joints(rd)
    out['tspline'] = tsplines(rd)
    out['document_units'] = g(lambda: design.fusionUnitsManager.distanceDisplayUnits)
    if 'faces' in keys:
        out['faces'] = [dict(face_rec(rd, f), occurrence=op) for b, _, op in bc for f in seq(b.faces)]
    if 'edges' in keys:
        out['edges'] = [dict(rd.s.edge(e), occurrence=op) for b, _, op in bc for e in seq(b.edges)]
    if 'sheet_metal' in keys:
        out['sheet_metal'] = sheet_metal(rd)
    if 'appearance' in keys:
        out['appearance'] = appearance(rd, bc)
    if 'views' in keys:
        out['views'] = [{'name': v.name, 'eye_mm': g(lambda: mm3(v.camera.eye)), 'target_mm': g(lambda: mm3(v.camera.target)),
                         'up': g(lambda: xyz(v.camera.upVector))} for v in seq(design.namedViews)]
    if 'attributes' in keys:
        out['attributes'] = [{'group': a.groupName, 'name': a.name, 'value': a.value, 'parent': g(lambda: tname(a.parent))}
                             for a in seq(design.findAttributes('', ''))]
    for k, items in (('canvases', lambda: rd.root.canvases), ('decals', lambda: rd.root.decals), ('analyses', lambda: design.analyses)):
        out[k] = g(lambda: [x.name for x in seq(items())])
    return out, rd.s.unknown
