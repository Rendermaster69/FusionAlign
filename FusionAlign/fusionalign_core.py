# FusionAlign - uitlijnen en verdelen van objecten in Fusion, vergelijkbaar met Align in Illustrator.
#
# Een "object" is een groep van een of meer bodies / meshes / surfaces / componenten die samen
# als een geheel bewegen. Selecteer de onderdelen van het eerste object, klik op "+ Volgend object",
# selecteer het volgende object, enzovoort. Kies daarna hoe er uitgelijnd of verdeeld moet worden;
# de preview laat direct zien wat er gebeurt, OK voert het uit.

import itertools
import os
import traceback

import adsk.core
import adsk.fusion

app = adsk.core.Application.get()
ui = app.userInterface

CMD_ID = 'FusionAlign_AlignCmd'
CMD_NAME = 'Uitlijnen'
CMD_TOOLTIP = 'Lijn bodies, meshes, surfaces en componenten uit of zet ze op een rij.'
PANEL_IDS = ['SolidModifyPanel', 'SurfaceModifyPanel', 'ParaMeshModifyPanel', 'AssemblePanel']

AXES = ('X', 'Y', 'Z')
NONE = '-'
ALIGN_ITEMS = {
    'X': [NONE, 'Min (links)', 'Midden', 'Max (rechts)'],
    'Y': [NONE, 'Min (voor)', 'Midden', 'Max (achter)'],
    'Z': [NONE, 'Min (onder)', 'Midden', 'Max (boven)'],
}
TARGET_SELECTION = 'Selectie (totale bounding box)'
TARGET_FIRST = 'Eerste object (blijft staan)'
TARGET_ORIGIN = 'Oorsprong (0,0,0)'
REF_BBOX = 'Bounding box'
REF_COM = 'Zwaartepunt'
DIST_GAP = 'Vaste tussenruimte'
DIST_EQUAL = 'Gelijk verdelen tussen buitenste'
ORDER_POS = 'Huidige positie'
ORDER_SEL = 'Selectievolgorde'
PRESET_CUSTOM = 'Eigen instelling'
PRESETS = {'Op een lijn langs X': 0, 'Op een lijn langs Y': 1, 'Op een lijn langs Z': 2}
SETTING_IDS = ('alignX', 'alignY', 'alignZ', 'distAxis', 'distMode')

handlers = []
_state = {}


# --------------------------------------------------------------------------------------------
# Geometrie: bounding boxes en zwaartepunten (alles in wereldcoordinaten, cm)
# --------------------------------------------------------------------------------------------

def _design():
    return adsk.fusion.Design.cast(app.activeProduct)


def _resolve(token):
    design = _design()
    if not design:
        return None
    try:
        found = design.findEntityByToken(token)
    except Exception:
        return None
    return found[0] if found and len(found) > 0 else None


def _leaf_bodies(entity):
    """Alle zichtbare (proxy-)bodies die bij een geselecteerd item horen."""
    if isinstance(entity, (adsk.fusion.BRepBody, adsk.fusion.MeshBody)):
        return [entity]
    occ = adsk.fusion.Occurrence.cast(entity)
    if not occ:
        return []
    result = []
    for b in occ.bRepBodies:
        if b.isVisible:
            result.append(b)
    comp = occ.component
    for i in range(comp.meshBodies.count):
        m = comp.meshBodies.item(i)
        try:
            mp = m.createForAssemblyContext(occ)
        except Exception:
            mp = None
        if mp and mp.isVisible:
            result.append(mp)
    for child in occ.childOccurrences:
        if child.isLightBulbOn:
            result.extend(_leaf_bodies(child))
    return result


def _body_box(body):
    """Strakke bounding box (min, max) van een body in wereldcoordinaten."""
    if isinstance(body, adsk.fusion.BRepBody):
        try:
            V = adsk.core.Vector3D.create
            obb = app.measureManager.getOrientedBoundingBox(body, V(1, 0, 0), V(0, 1, 0))
            c = obb.centerPoint
            h = (obb.length / 2.0, obb.width / 2.0, obb.height / 2.0)
            return ([c.x - h[0], c.y - h[1], c.z - h[2]], [c.x + h[0], c.y + h[1], c.z + h[2]])
        except Exception:
            pass
    bb = body.boundingBox
    return (list(bb.minPoint.asArray()), list(bb.maxPoint.asArray()))


def _body_mass(body):
    """(massa, zwaartepunt) of None als dat niet te bepalen is (meshes, surfaces)."""
    if not isinstance(body, adsk.fusion.BRepBody) or not body.isSolid:
        return None
    try:
        try:
            pp = body.getPhysicalProperties(adsk.fusion.CalculationAccuracy.LowCalculationAccuracy)
        except Exception:
            pp = body.physicalProperties
        mass = pp.mass
        if mass <= 0:
            mass = pp.volume
        if mass <= 0:
            return None
        return (mass, list(pp.centerOfMass.asArray()))
    except Exception:
        return None


def _body_info(body, tag=''):
    cache = _state.setdefault('cache', {})
    key = body.entityToken + tag
    if key not in cache:
        cache[key] = (_body_box(body), _body_mass(body))
    return cache[key]


def _occ_path(occ):
    try:
        return occ.fullPathName
    except Exception:
        return occ.name


def _is_inside(entity, occ_paths):
    """True als entity binnen een van de opgegeven (geselecteerde) occurrences valt."""
    ctx = None
    if isinstance(entity, adsk.fusion.Occurrence):
        p = _occ_path(entity)
        return any(p != op and p.startswith(op + '+') for op in occ_paths)
    try:
        ctx = entity.assemblyContext
    except Exception:
        ctx = None
    if not ctx:
        return False
    p = _occ_path(ctx)
    return any(p == op or p.startswith(op + '+') for op in occ_paths)


class Group:
    def __init__(self, entities, tag=''):
        self.entities = entities
        self.bmin = None
        self.bmax = None
        self.com = None
        boxes = []
        mass_sum = 0.0
        com_sum = [0.0, 0.0, 0.0]
        for e in entities:
            for b in _leaf_bodies(e):
                box, mass = _body_info(b, tag)
                boxes.append(box)
                if mass:
                    mass_sum += mass[0]
                    for a in range(3):
                        com_sum[a] += mass[0] * mass[1][a]
            if isinstance(e, adsk.fusion.Occurrence) and not _leaf_bodies(e):
                bb = e.boundingBox
                boxes.append((list(bb.minPoint.asArray()), list(bb.maxPoint.asArray())))
        if boxes:
            self.bmin = [min(b[0][a] for b in boxes) for a in range(3)]
            self.bmax = [max(b[1][a] for b in boxes) for a in range(3)]
            if mass_sum > 0:
                self.com = [c / mass_sum for c in com_sum]
        self.delta = [0.0, 0.0, 0.0]

    @property
    def valid(self):
        return self.bmin is not None

    def center(self, a):
        return (self.bmin[a] + self.bmax[a]) / 2.0

    def ref(self, a, mode, use_com):
        if mode == 1:
            return self.bmin[a]
        if mode == 3:
            return self.bmax[a]
        if use_com and self.com:
            return self.com[a]
        return self.center(a)

    def size(self, a):
        return self.bmax[a] - self.bmin[a]


def _label(entity):
    try:
        if isinstance(entity, adsk.fusion.Occurrence):
            return entity.name
        name = entity.name
        ctx = entity.assemblyContext
        return '{} ({})'.format(name, ctx.name) if ctx else name
    except Exception:
        return '?'


# --------------------------------------------------------------------------------------------
# Uitlijn-logica
# --------------------------------------------------------------------------------------------

def compute(groups, settings, messages):
    """Vult group.delta in. settings: dict met align (3 modes), target, use_com, dist_axis,
    dist_mode, gap, order."""
    groups = [g for g in groups if g.valid]
    if not groups:
        return []
    dist_axis = settings['dist_axis']  # -1 of 0..2

    # Uitlijnen per as
    for a in range(3):
        mode = settings['align'][a]
        if mode == 0 or a == dist_axis:
            continue
        use_com = settings['use_com'] and mode == 2
        target = settings['target']
        if target == TARGET_ORIGIN:
            t = 0.0
        elif target == TARGET_FIRST:
            t = groups[0].ref(a, mode, use_com)
        else:
            if mode == 1:
                t = min(g.bmin[a] for g in groups)
            elif mode == 3:
                t = max(g.bmax[a] for g in groups)
            else:
                t = (min(g.bmin[a] for g in groups) + max(g.bmax[a] for g in groups)) / 2.0
        for g in groups:
            g.delta[a] = t - g.ref(a, mode, use_com)

    # Op een rij zetten / verdelen
    if dist_axis >= 0 and len(groups) >= 2:
        a = dist_axis
        if settings['order'] == ORDER_POS:
            ordered = sorted(groups, key=lambda g: g.center(a))
        else:
            ordered = list(groups)
        if settings['dist_mode'] == DIST_EQUAL:
            if len(ordered) < 3:
                messages.append('Gelijk verdelen heeft minstens 3 objecten nodig.')
                return groups
            first, last = ordered[0], ordered[-1]
            span = last.bmax[a] - first.bmin[a]
            gap = (span - sum(g.size(a) for g in ordered)) / (len(ordered) - 1)
            start = first.bmin[a]
            messages.append('Berekende tussenruimte: ' + _fmt(gap))
        else:
            gap = settings['gap']
            start = 0.0 if settings['target'] == TARGET_ORIGIN else ordered[0].bmin[a]
        pos = start
        for g in ordered:
            g.delta[a] = pos - g.bmin[a]
            pos += g.size(a) + gap
        if settings['dist_mode'] == DIST_GAP and settings['target'] == TARGET_FIRST:
            # De hele rij verschuiven zodat het eerst geselecteerde object op zijn plek blijft.
            shift = groups[0].delta[a]
            for g in ordered:
                g.delta[a] -= shift
    return groups


def _fmt(cm):
    try:
        um = _design().unitsManager
        return um.formatInternalValue(cm, um.defaultLengthUnits, True)
    except Exception:
        return '{:.3f} cm'.format(cm)


def _sig(m):
    return tuple(round(v, 9) for v in m.asArray())


def apply_transforms(items, messages):
    """items: lijst van (entities, Matrix3D in wereldcoordinaten). Voert alles uit als Move-features
    (bodies) en positie-wijzigingen (componenten)."""
    design = _design()
    seen = set()
    body_moves = {}  # (component token, matrix) -> (component, matrix, [bodies])
    occ_moves = []
    for entities, m in items:
        occ_paths = [_occ_path(e) for e in entities if isinstance(e, adsk.fusion.Occurrence)]
        for e in entities:
            key = e.entityToken
            if key in seen or _is_inside(e, occ_paths):
                continue
            seen.add(key)
            if isinstance(e, adsk.fusion.Occurrence):
                occ_moves.append((e, m))
            else:
                comp = e.parentComponent
                k = (comp.entityToken, _sig(m))
                body_moves.setdefault(k, (comp, m, []))[2].append(e)

    warned = set()
    for comp, m, bodies in body_moves.values():
        coll = adsk.core.ObjectCollection.create()
        for b in bodies:
            coll.add(b)
        mi = comp.features.moveFeatures.createInput2(coll)
        mi.defineAsFreeMove(m.copy())
        comp.features.moveFeatures.add(mi)
        try:
            if comp.name not in warned and design.rootComponent.allOccurrencesByComponent(comp).count > 1:
                warned.add(comp.name)
                messages.append('Let op: "{}" komt meerdere keren voor; de body verandert in elke kopie.'.format(comp.name))
        except Exception:
            pass

    for occ, m in occ_moves:
        if occ.isGroundToParent:
            occ.isGroundToParent = False
            msg = '"{}" was gegrond (ground) en is losgemaakt om te kunnen verplaatsen.'.format(occ.name)
            if msg not in messages:
                messages.append(msg)
        t = occ.transform2
        t.transformBy(m)
        occ.transform2 = t
    if occ_moves and design.designType == adsk.fusion.DesignTypes.ParametricDesignType:
        if design.snapshots.hasPendingSnapshot:
            design.snapshots.add()


def apply_moves(groups, messages):
    """Verplaatst alle groepen met hun delta. Geeft het aantal verplaatste objecten terug."""
    items = []
    for g in groups:
        d = g.delta
        if max(abs(v) for v in d) < 1e-7:
            continue
        m = adsk.core.Matrix3D.create()
        m.translation = adsk.core.Vector3D.create(d[0], d[1], d[2])
        items.append((g.entities, m))
    if items:
        apply_transforms(items, messages)
    return len(items)


# --------------------------------------------------------------------------------------------
# Draaien
# --------------------------------------------------------------------------------------------

_E = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def _vec(t):
    return adsk.core.Vector3D.create(t[0], t[1], t[2])


def _perm_parity(perm):
    inv = sum(1 for i in range(3) for j in range(i + 1, 3) if perm[i] > perm[j])
    return -1 if inv % 2 else 1


def _min_axes(entities):
    """Hoofdrichtingen (lengte, breedte) van het object: uit de kleinste passende doos van Fusion,
    of (voor meshes waar dat niet lukt) uit een PCA van de mesh-punten."""
    def box_axes(o):
        return (list(o.lengthDirection.asArray()), list(o.widthDirection.asArray()))

    if len(entities) == 1 and isinstance(entities[0], adsk.fusion.Occurrence):
        try:
            o = entities[0].orientedMinimumBoundingBox
            if o is not None:
                return box_axes(o)
        except Exception:
            pass
    best, best_vol = None, -1.0
    for e in entities:
        for b in _leaf_bodies(e):
            o = None
            try:
                o = b.orientedMinimumBoundingBox
            except Exception:
                o = None
            if o is not None:
                axes, vol = box_axes(o), o.length * o.width * o.height
            elif isinstance(b, adsk.fusion.MeshBody):
                res = _mesh_pca(b)
                if not res:
                    continue
                axes, vol = res
            else:
                continue
            if vol > best_vol:
                best, best_vol = axes, vol
    return best


def _mesh_pca(body):
    """(assen, volume-schatting) uit de hoofdcomponenten van de mesh-punten (wereldcoordinaten)."""
    try:
        c = list(body.mesh.nodeCoordinatesAsDouble)
    except Exception:
        try:
            c = list(body.displayMesh.nodeCoordinatesAsDouble)
        except Exception:
            return None
    n = len(c) // 3
    if n < 4:
        return None
    step = max(1, n // 20000)  # grote meshes: steekproef
    pts = [(c[3 * i], c[3 * i + 1], c[3 * i + 2]) for i in range(0, n, step)]
    m = [sum(p[k] for p in pts) / len(pts) for k in range(3)]
    cov = [[sum((p[i] - m[i]) * (p[j] - m[j]) for p in pts) / len(pts) for j in range(3)] for i in range(3)]
    vals, vecs = _eig_sym3(cov)
    order = sorted(range(3), key=lambda k: -vals[k])
    u = [vecs[r][order[0]] for r in range(3)]
    v = [vecs[r][order[1]] for r in range(3)]
    ctx = None
    try:
        ctx = body.assemblyContext
    except Exception:
        pass
    if ctx:
        # punten van een proxy-mesh staan in componentcoordinaten: richtingen meedraaien
        t = ctx.transform2
        uu, vv = _vec(u), _vec(v)
        uu.transformBy(t)
        vv.transformBy(t)
        u, v = list(uu.asArray()), list(vv.asArray())
    bb = body.boundingBox
    vol = 1.0
    for k in range(3):
        vol *= max(bb.maxPoint.asArray()[k] - bb.minPoint.asArray()[k], 1e-9)
    return (u, v), vol


def _eig_sym3(a):
    """Eigenwaarden/-vectoren van een symmetrische 3x3 matrix (Jacobi). Vectoren als kolommen."""
    a = [row[:] for row in a]
    v = [[1.0 if i == j else 0.0 for j in range(3)] for i in range(3)]
    for _ in range(50):
        p, q = max(((0, 1), (0, 2), (1, 2)), key=lambda ij: abs(a[ij[0]][ij[1]]))
        if abs(a[p][q]) < 1e-15:
            break
        theta = (a[q][q] - a[p][p]) / (2.0 * a[p][q])
        t = (1.0 if theta >= 0 else -1.0) / (abs(theta) + (theta * theta + 1.0) ** 0.5)
        cs = 1.0 / (t * t + 1.0) ** 0.5
        sn = t * cs
        for k in range(3):
            akp, akq = a[k][p], a[k][q]
            a[k][p] = cs * akp - sn * akq
            a[k][q] = sn * akp + cs * akq
        for k in range(3):
            apk, aqk = a[p][k], a[q][k]
            a[p][k] = cs * apk - sn * aqk
            a[q][k] = sn * apk + cs * aqk
        for k in range(3):
            vkp, vkq = v[k][p], v[k][q]
            v[k][p] = cs * vkp - sn * vkq
            v[k][q] = sn * vkp + cs * vkq
    return [a[i][i] for i in range(3)], v


def _straighten_matrix(entities):
    """Rotatie (om de oorsprong) die het object recht zet met zo min mogelijk draaien."""
    axes = _min_axes(entities)
    if axes is None:
        return None
    # Exact orthonormaal maken (Gram-Schmidt), anders weigert Fusion de matrix.
    u, v = axes
    u = _norm(u)
    d = sum(u[i] * v[i] for i in range(3))
    v = _norm([v[i] - d * u[i] for i in range(3)])
    w = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]
    src = [u, v, w]
    best, best_score = None, -1e9
    for perm in itertools.permutations(range(3)):
        par = _perm_parity(perm)
        for signs in itertools.product((1, -1), repeat=3):
            if par * signs[0] * signs[1] * signs[2] != 1:
                continue
            score = sum(signs[i] * src[i][perm[i]] for i in range(3))
            if score > best_score:
                best, best_score = (perm, signs), score
    perm, signs = best
    tgt = [[signs[i] * c for c in _E[perm[i]]] for i in range(3)]
    # R = T * S^T  (S: kolommen u,v,w; T: kolommen doelassen) zodat R*u = t0, R*v = t1, R*w = t2
    rows = [[sum(tgt[k][r] * src[k][c] for k in range(3)) for c in range(3)] for r in range(3)]
    m = adsk.core.Matrix3D.create()
    m.setWithArray(rows[0] + [0.0] + rows[1] + [0.0] + rows[2] + [0.0] + [0.0, 0.0, 0.0, 1.0])
    return m


def _norm(a):
    n = (a[0] ** 2 + a[1] ** 2 + a[2] ** 2) ** 0.5
    return [x / n for x in a]


def rotation_matrix(spec, entities, center):
    """Wereldmatrix: draaiing volgens spec (recht zetten + stappen) om het midden van het object."""
    r = None
    if spec.get('auto'):
        r = _straighten_matrix(entities)
    if r is None:
        r = adsk.core.Matrix3D.create()
    origin = adsk.core.Point3D.create(0, 0, 0)
    for axis, ang in spec.get('steps', []):
        s = adsk.core.Matrix3D.create()
        s.setToRotation(ang, _vec(_E[axis]), origin)
        r.transformBy(s)
    c = adsk.core.Point3D.create(center[0], center[1], center[2])
    rc = c.copy()
    rc.transformBy(r)
    r.translation = adsk.core.Vector3D.create(c.x - rc.x, c.y - rc.y, c.z - rc.z)
    return r


def _is_identity(m):
    ident = adsk.core.Matrix3D.create().asArray()
    return all(abs(a - b) < 1e-6 for a, b in zip(m.asArray(), ident))


# --------------------------------------------------------------------------------------------
# Command / UI
# --------------------------------------------------------------------------------------------

def _current_entities(inputs):
    sel = adsk.core.SelectionCommandInput.cast(inputs.itemById('sel'))
    return [sel.selection(i).entity for i in range(sel.selectionCount)]


def _group_tokens(inputs):
    """Vastgelegde groepen + de huidige selectie, als lijsten met entity-tokens."""
    each = adsk.core.BoolValueCommandInput.cast(inputs.itemById('each')).value
    groups = [list(t) for t in _state.get('groups', [])]
    current = [e.entityToken for e in _current_entities(inputs)]
    if current:
        if each:
            groups.extend([[t] for t in current])
        else:
            groups.append(current)
    return groups


def _resolve_all(tokens):
    return [e for e in (_resolve(t) for t in tokens) if e]


def _commit_selection(inputs):
    each = adsk.core.BoolValueCommandInput.cast(inputs.itemById('each')).value
    current = _current_entities(inputs)
    if not current:
        return
    if each:
        for e in current:
            _state['groups'].append([e.entityToken])
    else:
        _state['groups'].append([e.entityToken for e in current])
    sel = adsk.core.SelectionCommandInput.cast(inputs.itemById('sel'))
    sel.clearSelection()
    sel.hasFocus = True


def _update_list(inputs):
    lines = []
    names = []
    committed = len(_state.get('groups', []))
    rots = _state.get('rot', {})
    for i, tokens in enumerate(_group_tokens(inputs)):
        ents = _resolve_all(tokens)
        label = ', '.join(_label(e) for e in ents[:3])
        if len(ents) > 3:
            label += ' +{}'.format(len(ents) - 3)
        if i >= committed:
            label += ' (selectie)'
        names.append('{}: {}'.format(i + 1, label))
        mark = ' &#8635;' if i in rots else ''
        lines.append(names[-1] + mark)
    if not lines:
        lines.append('Nog geen objecten. Selecteer onderdelen en klik op "+ Volgend object".')
    box = adsk.core.TextBoxCommandInput.cast(inputs.itemById('list'))
    box.formattedText = '<br>'.join(lines)

    # Keuzelijst "Object" bij Draaien bijwerken (alleen als er iets veranderd is)
    dd = adsk.core.DropDownCommandInput.cast(inputs.itemById('rotObj'))
    old = [dd.listItems.item(i).name for i in range(dd.listItems.count)]
    if old != names:
        prev = _rot_index(inputs)
        grew = len(names) > len(old)
        dd.listItems.clear()
        sel = len(names) - 1 if (grew or prev is None or prev >= len(names)) else prev
        for i, n in enumerate(names):
            dd.listItems.add(n, i == sel)


def _rot_index(inputs):
    dd = adsk.core.DropDownCommandInput.cast(inputs.itemById('rotObj'))
    item = dd.selectedItem
    if not item:
        return None
    try:
        return int(item.name.split(':', 1)[0]) - 1
    except ValueError:
        return None


def _read_settings(inputs):
    def dd(id_):
        return adsk.core.DropDownCommandInput.cast(inputs.itemById(id_)).selectedItem.name
    align = []
    for ax in AXES:
        align.append(ALIGN_ITEMS[ax].index(dd('align' + ax)))
    dist = dd('distAxis')
    gap_in = adsk.core.ValueCommandInput.cast(inputs.itemById('gap'))
    return {
        'align': align,
        'target': dd('target'),
        'use_com': dd('ref') == REF_COM,
        'dist_axis': AXES.index(dist) if dist in AXES else -1,
        'dist_mode': dd('distMode'),
        'gap': gap_in.value,
        'order': dd('order'),
    }


def _select(inputs, id_, name):
    dd = adsk.core.DropDownCommandInput.cast(inputs.itemById(id_))
    for i in range(dd.listItems.count):
        item = dd.listItems.item(i)
        if item.name == name:
            item.isSelected = True
            return


def _apply_preset(inputs, name):
    """Op een lijn: met vaste tussenruimte naast elkaar langs de as, op de andere assen gecentreerd."""
    if name not in PRESETS:
        return
    a = PRESETS[name]
    _state['applying'] = True
    try:
        _select(inputs, 'distAxis', AXES[a])
        _select(inputs, 'distMode', DIST_GAP)
        for i, ax in enumerate(AXES):
            _select(inputs, 'align' + ax, ALIGN_ITEMS[ax][0] if i == a else ALIGN_ITEMS[ax][2])
    finally:
        _state['applying'] = False


def _matches_preset(inputs):
    name = adsk.core.DropDownCommandInput.cast(inputs.itemById('preset')).selectedItem.name
    if name not in PRESETS:
        return True
    a = PRESETS[name]
    s = _read_settings(inputs)
    want = [0 if i == a else 2 for i in range(3)]
    return s['dist_axis'] == a and s['dist_mode'] == DIST_GAP and s['align'] == want


def _update_visibility(inputs):
    s = _read_settings(inputs)
    inputs.itemById('gap').isVisible = s['dist_axis'] >= 0 and s['dist_mode'] == DIST_GAP
    inputs.itemById('distMode').isVisible = s['dist_axis'] >= 0
    inputs.itemById('order').isVisible = s['dist_axis'] >= 0
    for a, ax in enumerate(AXES):
        inputs.itemById('align' + ax).isEnabled = a != s['dist_axis']


def _set_messages(inputs, messages):
    box = adsk.core.TextBoxCommandInput.cast(inputs.itemById('msg'))
    box.formattedText = '<br>'.join(messages) if messages else ''
    box.isVisible = bool(messages)


def _run(inputs, messages):
    tgroups = _group_tokens(inputs)
    rots = _state.get('rot', {})
    tags = {}
    items = []
    for i, toks in enumerate(tgroups):
        spec = rots.get(i)
        if not spec:
            continue
        ents = _resolve_all(toks)
        g = Group(ents)
        if not ents or not g.valid:
            continue
        m = rotation_matrix(spec, ents, [g.center(a) for a in range(3)])
        if _is_identity(m):
            continue
        items.append((ents, m))
        tags[i] = '|r' + ','.join('{:.6f}'.format(v) for v in m.asArray())
    if items:
        apply_transforms(items, messages)

    groups = [Group(_resolve_all(t), tags.get(i, '')) for i, t in enumerate(tgroups)]
    bad = [g for g in groups if not g.valid]
    if bad:
        messages.append('{} object(en) zonder zichtbare geometrie overgeslagen.'.format(len(bad)))
    groups = compute(groups, _read_settings(inputs), messages)
    moved = apply_moves(groups, messages)
    return moved, len(items)


class CreatedHandler(adsk.core.CommandCreatedEventHandler):
    def notify(self, args):
        try:
            _state.clear()
            _state['groups'] = []
            _state['cache'] = {}
            _state['rot'] = {}
            cmd = args.command
            cmd.isExecutedWhenPreEmpted = False
            cmd.okButtonText = 'Done'
            try:
                cmd.setDialogInitialSize(400, 620)
                cmd.setDialogMinimumSize(340, 400)
            except Exception:
                pass
            inputs = cmd.commandInputs

            d = inputs.addDropDownCommandInput('preset', 'Snelkeuze', adsk.core.DropDownStyles.TextListDropDownStyle)
            for name in list(PRESETS) + [PRESET_CUSTOM]:
                d.listItems.add(name, name == 'Op een lijn langs X')
            d.tooltip = 'Op een lijn: objecten met gelijke tussenruimte naast elkaar, gecentreerd op de andere twee assen.'

            grp = inputs.addGroupCommandInput('gObjects', 'Objecten')
            gi = grp.children
            sel = gi.addSelectionInput('sel', 'Selectie',
                                       'Selecteer de onderdelen van een object (bodies, meshes, surfaces, componenten).')
            for f in ('SolidBodies', 'SurfaceBodies', 'MeshBodies', 'Occurrences'):
                try:
                    sel.addSelectionFilter(f)
                except Exception:
                    pass
            sel.setSelectionLimits(0, 0)
            gi.addBoolValueInput('add', ' ', False, '', False).text = '+ Volgend object'
            gi.addBoolValueInput('removeLast', ' ', False, '', False).text = 'Laatste verwijderen'
            gi.addBoolValueInput('each', 'Los', True, '', False).tooltip = 'Elk geselecteerd item is een eigen object'
            gi.addTextBoxCommandInput('list', 'Lijst', '', 5, True)

            grp = inputs.addGroupCommandInput('gAlign', 'Uitlijnen')
            gi = grp.children
            for ax in AXES:
                d = gi.addDropDownCommandInput('align' + ax, 'As ' + ax, adsk.core.DropDownStyles.TextListDropDownStyle)
                for i, name in enumerate(ALIGN_ITEMS[ax]):
                    d.listItems.add(name, i == 0)
            d = gi.addDropDownCommandInput('target', 'Op', adsk.core.DropDownStyles.TextListDropDownStyle)
            for i, name in enumerate((TARGET_SELECTION, TARGET_FIRST, TARGET_ORIGIN)):
                d.listItems.add(name, i == 0)
            d = gi.addDropDownCommandInput('ref', 'Midden', adsk.core.DropDownStyles.TextListDropDownStyle)
            d.listItems.add(REF_BBOX, True)
            d.listItems.add(REF_COM, False)
            d.tooltip = 'Bounding box: midden van de omhullende doos (bij symmetrische objecten is dat het symmetrievlak).\n' \
                        'Zwaartepunt: handig voor asymmetrische objecten, bijvoorbeeld een mok met oor.'

            grp = inputs.addGroupCommandInput('gDist', 'Op een rij / verdelen')
            gi = grp.children
            d = gi.addDropDownCommandInput('distAxis', 'As', adsk.core.DropDownStyles.TextListDropDownStyle)
            for i, name in enumerate((NONE,) + AXES):
                d.listItems.add(name, i == 0)
            d = gi.addDropDownCommandInput('distMode', 'Manier', adsk.core.DropDownStyles.TextListDropDownStyle)
            d.listItems.add(DIST_GAP, True)
            d.listItems.add(DIST_EQUAL, False)
            gi.addValueInput('gap', 'Ruimte', _design().unitsManager.defaultLengthUnits,
                             adsk.core.ValueInput.createByString('10 mm'))
            d = gi.addDropDownCommandInput('order', 'Volgorde', adsk.core.DropDownStyles.TextListDropDownStyle)
            d.listItems.add(ORDER_POS, True)
            d.listItems.add(ORDER_SEL, False)

            grp = inputs.addGroupCommandInput('gRotate', 'Draaien (per object)')
            gi = grp.children
            gi.addDropDownCommandInput('rotObj', 'Object', adsk.core.DropDownStyles.TextListDropDownStyle)
            gi.addValueInput('rotAngle', 'Hoek', 'deg', adsk.core.ValueInput.createByString('90 deg'))
            for ax in AXES:
                gi.addBoolValueInput('rot' + ax, ' ', False, '', False).text = 'Draai om ' + ax
            b = gi.addBoolValueInput('rotAuto', ' ', False, '', False)
            b.text = 'Recht zetten'
            b.tooltip = 'Draait het object zo dat de kleinste passende doos recht staat, met zo min mogelijk draaien.'
            gi.addBoolValueInput('rotReset', ' ', False, '', False).text = 'Draaiing resetten'

            inputs.addBoolValueInput('preview', 'Preview', True, '', True)
            msg = inputs.addTextBoxCommandInput('msg', '', '', 3, True)
            msg.isVisible = False

            _apply_preset(inputs, 'Op een lijn langs X')
            _update_visibility(inputs)
            _update_list(inputs)

            for evt, h in ((cmd.inputChanged, InputChangedHandler()),
                           (cmd.executePreview, PreviewHandler()),
                           (cmd.execute, ExecuteHandler()),
                           (cmd.destroy, DestroyHandler())):
                evt.add(h)
                handlers.append(h)
        except Exception:
            ui.messageBox('Uitlijnen: fout bij openen\n' + traceback.format_exc())


class InputChangedHandler(adsk.core.InputChangedEventHandler):
    def notify(self, args):
        try:
            # args.inputs is alleen de groep waarin iets veranderde; neem alle inputs van het command
            inputs = args.input.parentCommand.commandInputs
            cid = args.input.id
            if cid == 'add':
                _commit_selection(inputs)
            elif cid == 'preset':
                _apply_preset(inputs, adsk.core.DropDownCommandInput.cast(args.input).selectedItem.name)
            elif cid in SETTING_IDS and not _matches_preset(inputs):
                _select(inputs, 'preset', PRESET_CUSTOM)
            elif cid == 'removeLast':
                if _state.get('groups'):
                    removed = len(_state['groups']) - 1
                    _state['groups'].pop()
                    rots = _state.get('rot', {})
                    _state['rot'] = {(k - 1 if k > removed else k): v for k, v in rots.items() if k != removed}
            elif cid in ('rotX', 'rotY', 'rotZ', 'rotAuto', 'rotReset'):
                idx = _rot_index(inputs)
                if idx is not None:
                    rots = _state.setdefault('rot', {})
                    if cid == 'rotAuto':
                        rots[idx] = {'auto': True, 'steps': []}
                    elif cid == 'rotReset':
                        rots.pop(idx, None)
                    else:
                        ang = adsk.core.ValueCommandInput.cast(inputs.itemById('rotAngle')).value
                        spec = rots.setdefault(idx, {'auto': False, 'steps': []})
                        spec['steps'].append((AXES.index(cid[-1]), ang))
            _update_visibility(inputs)
            _update_list(inputs)
        except Exception:
            ui.messageBox('Uitlijnen: fout\n' + traceback.format_exc())


class PreviewHandler(adsk.core.CommandEventHandler):
    def notify(self, args):
        inputs = args.command.commandInputs
        messages = []
        try:
            if not adsk.core.BoolValueCommandInput.cast(inputs.itemById('preview')).value:
                _set_messages(inputs, messages)
                return
            _run(inputs, messages)
        except Exception as e:
            messages.append('Preview mislukt: {}'.format(e))
        _set_messages(inputs, messages)


class ExecuteHandler(adsk.core.CommandEventHandler):
    def notify(self, args):
        inputs = args.command.commandInputs
        messages = []
        try:
            moved, rotated = _run(inputs, messages)
            if messages:
                ui.messageBox('{} object(en) verplaatst, {} gedraaid.\n\n'.format(moved, rotated) + '\n'.join(messages), CMD_NAME)
        except Exception:
            args.executeFailed = True
            args.executeFailedMessage = 'Uitlijnen mislukt'
            ui.messageBox('Uitlijnen mislukt\n' + traceback.format_exc())


class DestroyHandler(adsk.core.CommandEventHandler):
    def notify(self, args):
        _state.clear()


# --------------------------------------------------------------------------------------------
# Add-in start / stop
# --------------------------------------------------------------------------------------------

def run(context):
    try:
        res = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'resources')
        stop(context)  # eventuele resten van een vorige run opruimen
        cmd_def = ui.commandDefinitions.addButtonDefinition(CMD_ID, CMD_NAME, CMD_TOOLTIP, res)
        h = CreatedHandler()
        cmd_def.commandCreated.add(h)
        handlers.append(h)
        for pid in PANEL_IDS:
            panel = ui.allToolbarPanels.itemById(pid)
            if panel and not panel.controls.itemById(CMD_ID):
                ctrl = panel.controls.addCommand(cmd_def)
                if pid == 'SolidModifyPanel':
                    ctrl.isPromoted = True
    except Exception:
        ui.messageBox('FusionAlign kon niet starten\n' + traceback.format_exc())


def stop(context):
    try:
        for pid in PANEL_IDS:
            panel = ui.allToolbarPanels.itemById(pid)
            if panel:
                ctrl = panel.controls.itemById(CMD_ID)
                if ctrl:
                    ctrl.deleteMe()
        cmd_def = ui.commandDefinitions.itemById(CMD_ID)
        if cmd_def:
            cmd_def.deleteMe()
    except Exception:
        ui.messageBox('FusionAlign stop-fout\n' + traceback.format_exc())
