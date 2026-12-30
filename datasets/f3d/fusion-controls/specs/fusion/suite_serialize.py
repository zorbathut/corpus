# SPDX-License-Identifier: CC0-1.0
# CC0 control-suite builder: turns Fusion API objects into JSON values.
# A type that this file does not know is listed in Serializer.unknown, and the case then fails.
import adsk.core, adsk.fusion
from suite_core import seq, mm3

MAX_ITEMS = 500
MAX_DEPTH = 4
ERR = 'API_ERR'

# Properties that hold results of a feature, links back to parents, or no design data.
SKIP = {'cast', 'classType', 'this', 'thisown', 'objectType', 'deleteMe', 'attributes', 'nativeObject', 'assemblyContext',
        'timelineObject', 'linkedFeatures', 'faces', 'bodies', 'entityToken', 'meshManager', 'isValid', 'evaluator', 'geometricProperties',
        'physicalProperties', 'boundingBox', 'orientedMinimumBoundingBox', 'preciseBoundingBox', 'dataComponent', 'parent', 'parentDesign', 'parentComponent',
        'parentSketch', 'parentSketchText', 'parentFeature', 'parentLoftSection', 'parentEnvelope', 'parentBody', 'parentPatternElements', 'body', 'appearance', 'material', 'tempId', 'revisionId',
        'documentReference', 'isDefault'}

NAMED = {'Component', 'Occurrence', 'ConstructionPlane', 'ConstructionAxis', 'ConstructionPoint', 'Sketch', 'Joint', 'AsBuiltJoint', 'JointOrigin',
         'AssemblyConstraint', 'TangentRelationship', 'RigidGroup', 'MotionLink', 'ContactSet', 'MeshBody', 'TSplineBody', 'Appearance', 'Material',
         'Canvas', 'Decal', 'SheetMetalRule', 'UserCoordinateSystem', 'Snapshot', 'NamedView', 'FlatPattern', 'Analysis'}

EXPAND_ENDS = ('Definition', 'Input', 'Override', 'Limits', 'Motion', 'EdgeSet', 'FaceSet', 'Settings', 'Section', 'PathEntity', 'PatternElement',
               'JointGeometry', 'RuleValue', 'EndCondition', 'OccurrenceResult', 'ThreadInfo', 'Relationship', 'Envelope', 'Control', 'SystemGeometry', 'Path', 'Alignment', 'Side')

PARAMS = {'ModelParameter', 'UserParameter', 'Parameter'}


def g(fn):
    try:
        return fn()
    except Exception as ex:
        text = str(ex).strip()
        return ERR + (': ' + text.splitlines()[0][:160] if text else '')


def is_err(v):
    return isinstance(v, str) and v.startswith(ERR)


def r6(v):
    return round(v, 6)


def num(fn, scale=1.0):
    v = g(fn)
    return r6(v * scale) if isinstance(v, (int, float)) else v


def xyz(v):
    return [r6(x) for x in v.asArray()]


def xy_mm(p):
    return [r6(p.x * 10), r6(p.y * 10)]


def tname(v):
    ot = getattr(v, 'objectType', None)
    return ot.split('::')[-1] if isinstance(ot, str) else type(v).__name__


def component_of(v):
    """The name of the component that holds `v`; None where the type states none. The `component` of an occurrence is the one that it places."""
    if tname(v) == 'Occurrence':
        return None
    for a in ('parentComponent', 'component'):
        if hasattr(v, a):
            return g(lambda: getattr(v, a).name)
    return None


def matrix_mm(m, n):
    """Rows of an n x n matrix; the last column holds the translation, in mm."""
    a = [r6(x) for x in m.asArray()]
    rows = [a[i * n:(i + 1) * n] for i in range(n)]
    for row in rows[:-1]:
        row[-1] = r6(row[-1] * 10)
    return rows


def weights(c, surface):
    """The weights from getData, or None where the geometry is not rational. The place of each value in the result
    is checked against the properties that give the same value."""
    d = c.getData()
    if surface:
        ok, deg_u, deg_v, n_u, n_v, points, knots_u, knots_v, w = d[:9]
        same = [deg_u, deg_v, n_u, n_v, len(knots_u), len(knots_v)] == [c.degreeU, c.degreeV, c.controlPointCountU, c.controlPointCountV,
                                                                        len(c.knotsU), len(c.knotsV)]
    else:
        ok, points, degree, knots, rational, w = d[:6]
        same = [degree, len(knots), rational] == [c.degree, len(c.knots), c.isRational]
        if same and not rational:
            return None
    w = [r6(float(x)) for x in w or []]
    if not ok or not same or len(w) not in ((0, len(points)) if surface else (len(points),)):
        raise ValueError('getData does not agree with the properties')
    return w or None


def nurbs(c, surface=False):
    d = {'control_points_mm': [mm3(p) for p in c.controlPoints]}
    if surface:
        d.update(degree=[c.degreeU, c.degreeV], knots_u=[r6(k) for k in c.knotsU], knots_v=[r6(k) for k in c.knotsV],
                 count=[c.controlPointCountU, c.controlPointCountV])
    else:
        d.update(degree=c.degree, knots=[r6(k) for k in c.knots], periodic=g(lambda: c.isPeriodic), closed=g(lambda: c.isClosed))
    d['weights'] = g(lambda: weights(c, surface))
    return d


def geometry(v, t):
    """A value of a geometry type, or None where `t` is no geometry type."""
    if t == 'Point3D':
        return {'point_mm': mm3(v)}
    if t == 'Point2D':
        return {'point_mm': xy_mm(v)}
    if t == 'Vector3D':
        return {'vector': xyz(v)}
    if t == 'Vector2D':
        return {'vector': [r6(v.x), r6(v.y)]}
    if t == 'Matrix3D':
        return {'type': t, 'rows_mm': matrix_mm(v, 4)}
    if t == 'Matrix2D':
        return {'type': t, 'rows_mm': matrix_mm(v, 3)}
    if t == 'Plane':
        return {'type': t, 'origin_mm': mm3(v.origin), 'normal': xyz(v.normal), 'u': xyz(v.uDirection)}
    if t == 'Cylinder':
        return {'type': t, 'origin_mm': mm3(v.origin), 'axis': xyz(v.axis), 'radius_mm': r6(v.radius * 10)}
    if t == 'Cone':
        return {'type': t, 'origin_mm': mm3(v.origin), 'axis': xyz(v.axis), 'radius_mm': r6(v.radius * 10), 'half_angle_rad': r6(v.halfAngle)}
    if t == 'Sphere':
        return {'type': t, 'origin_mm': mm3(v.origin), 'radius_mm': r6(v.radius * 10)}
    if t == 'Torus':
        return {'type': t, 'origin_mm': mm3(v.origin), 'axis': xyz(v.axis), 'major_radius_mm': r6(v.majorRadius * 10),
                'minor_radius_mm': r6(v.minorRadius * 10)}
    if t == 'EllipticalCylinder':
        return {'type': t, 'origin_mm': mm3(v.origin), 'axis': xyz(v.axis), 'major_axis': xyz(v.majorAxis),
                'major_radius_mm': r6(v.majorRadius * 10), 'minor_radius_mm': r6(v.minorRadius * 10)}
    if t == 'EllipticalCone':
        ok, origin, axis, major, r_major, r_minor, half = v.getData()
        return {'type': t, 'origin_mm': mm3(origin), 'axis': xyz(axis), 'major_axis': xyz(major), 'major_radius_mm': r6(r_major * 10),
                'minor_radius_mm': r6(r_minor * 10), 'half_angle_rad': r6(half)}
    if t == 'NurbsSurface':
        return dict(nurbs(v, True), type=t)
    if t == 'Line3D':
        return {'type': t, 'start_mm': mm3(v.startPoint), 'end_mm': mm3(v.endPoint)}
    if t == 'InfiniteLine3D':
        return {'type': t, 'origin_mm': mm3(v.origin), 'direction': xyz(v.direction)}
    if t == 'Circle3D':
        return {'type': t, 'center_mm': mm3(v.center), 'normal': xyz(v.normal), 'radius_mm': r6(v.radius * 10)}
    if t == 'Arc3D':
        return {'type': t, 'center_mm': mm3(v.center), 'normal': xyz(v.normal), 'reference': xyz(v.referenceVector), 'radius_mm': r6(v.radius * 10),
                'start_rad': r6(v.startAngle), 'end_rad': r6(v.endAngle)}
    if t == 'Ellipse3D':
        return {'type': t, 'center_mm': mm3(v.center), 'normal': xyz(v.normal), 'major_axis': xyz(v.majorAxis),
                'major_radius_mm': r6(v.majorRadius * 10), 'minor_radius_mm': r6(v.minorRadius * 10)}
    if t == 'EllipticalArc3D':
        return {'type': t, 'center_mm': mm3(v.center), 'normal': xyz(v.normal), 'major_axis': xyz(v.majorAxis),
                'major_radius_mm': r6(v.majorRadius * 10), 'minor_radius_mm': r6(v.minorRadius * 10),
                'start_rad': r6(v.startAngle), 'end_rad': r6(v.endAngle)}
    if t == 'NurbsCurve3D':
        return dict(nurbs(v), type=t)
    if t in ('BoundingBox3D', 'BoundingBox2D'):
        f = mm3 if t == 'BoundingBox3D' else xy_mm
        return {'type': t, 'min_mm': f(v.minPoint), 'max_mm': f(v.maxPoint)}
    if t == 'OrientedBoundingBox3D':
        return {'type': t, 'center_mm': mm3(v.centerPoint), 'length_direction': xyz(v.lengthDirection), 'width_direction': xyz(v.widthDirection),
                'size_mm': [r6(v.length * 10), r6(v.width * 10), r6(v.height * 10)]}
    if t == 'Color':
        return {'type': t, 'rgba': [v.red, v.green, v.blue, v.opacity]}
    return None


class Serializer:
    def __init__(self):
        self.unknown = {}

    # ---------- sketch entities by position in their sketch ----------
    def sketch_id(self, e):
        """`curve:3`, `point:0`, `text:1`: the place of the entity in its sketch."""
        sk = e.parentSketch
        for kind, items in (('point', sk.sketchPoints), ('curve', sk.sketchCurves), ('text', sk.sketchTexts),
                            ('dimension', sk.sketchDimensions), ('constraint', sk.geometricConstraints)):
            for i, x in enumerate(seq(items)):
                if x == e:
                    return '%s:%d' % (kind, i)
        return None

    # ---------- references ----------
    def face(self, f):
        return {'type': 'BRepFace', 'body': g(lambda: f.body.name), 'component': g(lambda: f.body.parentComponent.name),
                'area_mm2': num(lambda: f.area, 100), 'centroid_mm': g(lambda: mm3(f.centroid)), 'geometry': self.geo(lambda: f.geometry)}

    def edge(self, e):
        return {'type': 'BRepEdge', 'body': g(lambda: e.body.name), 'component': g(lambda: e.body.parentComponent.name),
                'length_mm': num(lambda: e.length, 10), 'start_mm': g(lambda: mm3(e.startVertex.geometry) if e.startVertex else None),
                'end_mm': g(lambda: mm3(e.endVertex.geometry) if e.endVertex else None), 'geometry': self.geo(lambda: e.geometry)}

    def geo(self, fn):
        v = g(fn)
        return v if v is None or is_err(v) else self.value(v, 1)

    def profile(self, p):
        return {'type': 'Profile', 'sketch': g(lambda: p.parentSketch.name), 'area_mm2': num(lambda: p.areaProperties().area, 100),
                'centroid_mm': g(lambda: mm3(p.areaProperties().centroid)),
                'loops': g(lambda: [{'outer': lp.isOuter, 'curves': [g(lambda: self.sketch_id(c.sketchEntity)) for c in seq(lp.profileCurves)]}
                                    for lp in seq(p.profileLoops)])}

    def parameter(self, p):
        d = {'type': tname(p), 'name': g(lambda: p.name), 'expression': g(lambda: p.expression), 'value': num(lambda: p.value),
             'unit': g(lambda: p.unit)}
        if is_err(d['value']) and hasattr(p, 'textValue'):
            d['value'] = g(lambda: p.textValue)
        return d

    def many(self, v, depth):
        items = seq(v)
        d = {'type': tname(v), 'count': len(items), 'items': [self.value(x, depth + 1) for x in items[:MAX_ITEMS]]}
        if len(items) > MAX_ITEMS:
            d['omitted_items'] = len(items) - MAX_ITEMS
        return d

    def value(self, v, depth=0):
        if v is None or isinstance(v, (bool, int, str)):
            return v
        if isinstance(v, float):
            return r6(v)
        if isinstance(v, dict):
            return {str(k): self.value(x, depth + 1) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [self.value(x, depth + 1) for x in v]
        t = tname(v)
        d = g(lambda: geometry(v, t))
        if is_err(d):
            return {'type': t, 'error': d}
        if d is not None:
            return d
        if t in PARAMS:
            return self.parameter(v)
        if t == 'BRepFace':
            return self.face(v)
        if t == 'BRepEdge':
            return self.edge(v)
        if t == 'BRepVertex':
            return {'type': t, 'point_mm': g(lambda: mm3(v.geometry))}
        if t == 'BRepCoEdge':
            return {'type': t, 'edge': self.edge(v.edge), 'opposed': g(lambda: v.isOpposedToEdge)}
        if t == 'BRepBody':
            return {'type': t, 'name': g(lambda: v.name), 'component': g(lambda: v.parentComponent.name),
                    'occurrence': g(lambda: v.assemblyContext.fullPathName if v.assemblyContext else None)}
        if t in ('BRepLump', 'BRepShell', 'BRepLoop'):
            owner = g(lambda: v.face if t == 'BRepLoop' else v.body)
            return {'type': t, 'owner': owner if is_err(owner) else self.value(owner, depth + 1)}
        if t == 'BRepCell':
            return {'type': t, 'selected': g(lambda: v.isSelected), 'volume_mm3': num(lambda: v.cellBody.volume, 1000)}
        if t == 'Profile':
            return self.profile(v)
        if t.startswith('Sketch') and t != 'Sketch' and hasattr(v, 'parentSketch') or t.endswith('Constraint') and hasattr(v, 'parentSketch'):
            return {'type': t, 'sketch': g(lambda: v.parentSketch.name), 'id': g(lambda: self.sketch_id(v))}
        if t in ('TimelineObject', 'TimelineGroup'):
            return {'type': t, 'name': g(lambda: v.name), 'index': g(lambda: v.index)}
        if t == 'MeshBody':
            return {'type': t, 'name': g(lambda: v.name), 'component': g(lambda: v.parentComponent.name)}
        if t == 'Occurrence':
            return {'type': t, 'name': g(lambda: v.name), 'path': g(lambda: v.fullPathName)}
        if t in NAMED or t.endswith('Feature') or t.endswith('Analysis'):
            return {'type': t, 'name': g(lambda: v.name), 'component': component_of(v)}
        if t.endswith(EXPAND_ENDS):
            if depth >= MAX_DEPTH:
                self.unknown.setdefault(t, 'nested deeper than %d' % MAX_DEPTH)
                return {'type': t, 'error': 'nested too deep'}
            return {'type': t, 'props': self.props(v, depth + 1)}
        if hasattr(v, 'item') and hasattr(v, 'count') or hasattr(v, '__iter__'):
            items = g(lambda: self.many(v, depth))
            return {'type': t, 'error': items} if is_err(items) else items
        self.unknown.setdefault(t, 'no rule')
        return {'type': t, 'error': 'unknown type'}

    def props(self, o, depth=0):
        d = {}
        for a in dir(o):
            if a.startswith('_') or a in SKIP:
                continue
            v = g(lambda: getattr(o, a))
            if callable(v):
                continue
            d[a] = v if is_err(v) else self.value(v, depth)
        return d
