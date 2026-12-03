import math
import bpy
import bmesh
import mathutils

from .bridge import (
    _STEP_PRESETS,
    _TYPE_NAMES_RU,
    _bridge,
    _check_contacts,
    _fmt_num,
    _format_step_human,
    _get_grabbed_obj,
    _get_zone,
    _is_popup_open,
    _is_view3d_context,
    _obj_display_name,
    _parse_angle_step,
    _parse_si_step,
    _speak_3d,
    _state,
    _sync_viewport,
    _view_forward_right,
    _world_bbox,
)
from .camera_light import _ray_dir_ru
from .sculpt_tools import (
    _adjust_sculpt_brush_param,
    _apply_sculpt_stroke_world,
    _ensure_valid_sculpt_brush,
    _format_brush_summary,
    _get_sculpt_brush_info,
)


def _get_edit_mode_spec(context, bm, mw):
    sel_mode = context.tool_settings.mesh_select_mode[:]
    if sel_mode[2] and len(bm.faces) > 0:
        return (
            "FACE",
            "Грань",
            "грани",
            "граней",
            list(bm.faces),
            lambda f: mw @ f.calc_center_median(),
        )
    if sel_mode[1] and len(bm.edges) > 0:
        return (
            "EDGE",
            "Ребро",
            "ребра",
            "рёбер",
            list(bm.edges),
            lambda e: mw @ ((e.verts[0].co + e.verts[1].co) * 0.5),
        )
    if len(bm.verts) > 0:
        return (
            "VERT",
            "Вершина",
            "вершины",
            "вершин",
            list(bm.verts),
            lambda v: mw @ v.co,
        )
    return (None, "", "", "", [], None)


def _clear_bmesh_selection(bm):
    for f in bm.faces:
        f.select_set(False)
    for e in bm.edges:
        e.select_set(False)
    for v in bm.verts:
        v.select_set(False)
    bm.select_history.clear()
    bm.select_flush_mode()


def _select_only_bmesh_elem(bm, el):
    _clear_bmesh_selection(bm)
    el.select_set(True)
    bm.select_history.add(el)
    bm.select_flush_mode()


def _sync_edit_mesh_to_object(context, active):
    if active is None or active.type != 'MESH':
        return
    try:
        bmesh.update_edit_mesh(active.data)
    except Exception:
        pass
    try:
        active.update_from_editmode()
    except Exception:
        pass
    try:
        context.view_layer.update()
    except Exception:
        pass


def _describe_edit_elem_extra(active, bm, mw, kind_code, el):
    extra_parts = []
    if kind_code == "EDGE":
        elen = ((mw @ el.verts[0].co) - (mw @ el.verts[1].co)).length
        extra_parts.append(f"длина {_format_step_human(elen)}")
    elif kind_code == "FACE":
        n_w = (mw.to_3x3() @ el.normal).normalized()
        extra_parts.append(_ray_dir_ru(n_w))
        extra_parts.append(f"углов {len(el.verts)}")
        if len(active.material_slots) > 0 and 0 <= el.material_index < len(active.material_slots):
            mslot = active.material_slots[el.material_index]
            if mslot and mslot.material:
                extra_parts.append(f"материал {mslot.material.name}")
    elif kind_code == "VERT" and len(active.vertex_groups) > 0:
        dlay = bm.verts.layers.deform.active
        if dlay is not None:
            vgs = [active.vertex_groups[gi].name for gi in el[dlay].keys() if gi < len(active.vertex_groups)]
            if vgs:
                extra_parts.append(f"часть: {', '.join(vgs)}")
    return (", " + ", ".join(extra_parts)) if extra_parts else ""


def _format_shift_subject_ru(kind_code, kind_gen_sg, kind_gen_pl, sel_elems, sel_verts_count):
    if len(sel_elems) == 1:
        return f"{kind_gen_sg} {sel_elems[0].index + 1}"
    if len(sel_elems) > 1:
        return f"{len(sel_elems)} {kind_gen_pl}"
    return f"{sel_verts_count} вершин"


def _azimuth_sector_ru(rel_deg):
    # rel_deg in [-180, 180], 0 = straight ahead, +90 = right, -90 = left
    a = ((rel_deg + 180.0) % 360.0) - 180.0
    aa = abs(a)
    if aa <= 15.0:
        return "прямо спереди"
    if aa >= 165.0:
        return "прямо сзади"
    if 15.0 < a < 75.0:
        return "спереди-справа"
    if 75.0 <= a <= 105.0:
        return "справа"
    if 105.0 < a < 165.0:
        return "сзади-справа"
    if -75.0 < a < -15.0:
        return "спереди-слева"
    if -105.0 <= a <= -75.0:
        return "слева"
    return "сзади-слева"


def _gaze_fan_report(context, cur, fwd, right):
    depsgraph = context.evaluated_depsgraph_get()
    up_vec = right.cross(fwd)
    if up_vec.length < 1e-6:
        up_vec = mathutils.Vector((0.0, 0.0, 1.0))
    else:
        up_vec.normalize()

    horiz_fwd = mathutils.Vector((fwd.x, fwd.y, 0.0))
    if horiz_fwd.length < 1e-6:
        horiz_fwd = mathutils.Vector((0.0, 1.0, 0.0))
    else:
        horiz_fwd.normalize()

    fan_angles = (-45, -30, -15, 0, 15, 30, 45)
    hits_by_ang = {}
    for ang in fan_angles:
        rot_z = mathutils.Matrix.Rotation(math.radians(-ang), 3, 'Z')
        r_dir = (rot_z @ fwd).normalized()
        r_orig = cur + r_dir * 0.02
        hit, hloc, hnorm, _, hobj, _ = context.scene.ray_cast(depsgraph, r_orig, r_dir)
        if hit and hobj is not None:
            hits_by_ang[ang] = ((hloc - cur).length, hobj, hloc, hnorm, r_dir)
        else:
            hits_by_ang[ang] = None

    notes = []
    h0 = hits_by_ang[0]
    hl15 = hits_by_ang[-15]
    hr15 = hits_by_ang[15]

    inside_obj = False
    if h0 is not None:
        d0, obj0, _, hnorm0, r_dir0 = h0
        hb, _, hnorm_b, _, hobj_b, _ = context.scene.ray_cast(depsgraph, cur - r_dir0 * 0.02, -r_dir0)
        if hnorm0.dot(r_dir0) > 0.08 or (hb and hobj_b == obj0 and hnorm_b.dot(-r_dir0) > 0.08):
            inside_obj = True
            notes.append(f"Курсор внутри объекта {_obj_display_name(obj0)}, до стенки по курсу {_fmt_num(d0)} м")
        else:
            shape_hint = ""
            if hl15 is not None and hr15 is not None and hl15[1] == obj0 and hr15[1] == obj0:
                dl, dr = hl15[0], hr15[0]
                if dl > 0.05 and dr > 0.05:
                    # Exact polar collinearity check: 1/r(-a) + 1/r(+a) == 2*cos(a)/r(0) for any flat plane
                    denom = (1.0 / dl) + (1.0 / dr)
                    if denom > 1e-6:
                        d_flat = (2.0 * math.cos(math.radians(15.0))) / denom
                        tol = max(0.03, 0.045 * d0)
                        if d0 < d_flat - tol:
                            shape_hint = " (выпуклый выступ)"
                        elif d0 > d_flat + tol:
                            shape_hint = " (вогнутая ниша / внутренний угол)"
                        else:
                            shape_hint = " (ровная стенка)"
            notes.append(f"Прямо по курсу {_obj_display_name(obj0)} через {_fmt_num(d0)} м{shape_hint}")

    left_hits = [hits_by_ang[a] for a in (-15, -30, -45) if hits_by_ang[a] is not None and hits_by_ang[a][0] >= 0.08]
    right_hits = [hits_by_ang[a] for a in (15, 30, 45) if hits_by_ang[a] is not None and hits_by_ang[a][0] >= 0.08]

    if not inside_obj and left_hits and right_hits:
        best_l = min(left_hits, key=lambda x: x[0])
        best_r = min(right_hits, key=lambda x: x[0])
        if (best_l[1] != best_r[1] or h0 is None) and (h0 is None or h0[0] > 2.0 * max(best_l[0], best_r[0])):
            notes.append(
                f"По курсу свободный проход между {_obj_display_name(best_l[1])} (слева в {_fmt_num(best_l[0])} м) "
                f"и {_obj_display_name(best_r[1])} (справа в {_fmt_num(best_r[0])} м)"
            )
    elif h0 is None:
        if left_hits:
            best_l = min(left_hits, key=lambda x: x[0])
            notes.append(f"Прямо свободно, в веере слева {_obj_display_name(best_l[1])} в {_fmt_num(best_l[0])} м")
        elif right_hits:
            best_r = min(right_hits, key=lambda x: x[0])
            notes.append(f"Прямо свободно, в веере справа {_obj_display_name(best_r[1])} в {_fmt_num(best_r[0])} м")

    # Vertical +/-20 deg check for low ceiling / floor step right ahead
    if not inside_obj:
        for pitch_off, lbl_v in ((20.0, "вверху по курсу"), (-20.0, "внизу по курсу")):
            r_v = (fwd * math.cos(math.radians(pitch_off)) + up_vec * math.sin(math.radians(pitch_off))).normalized()
            hv, hloc_v, _, _, hobj_v, _ = context.scene.ray_cast(depsgraph, cur + r_v * 0.02, r_v)
            if hv and hobj_v is not None and (h0 is None or hobj_v != h0[1]):
                dv = (hloc_v - cur).length
                if 0.08 <= dv <= 5.0:
                    notes.append(f"Луч {lbl_v}: {_obj_display_name(hobj_v)} в {_fmt_num(dv)} м")

    return notes


def _lidar_360_report(context, cur):
    depsgraph = context.evaluated_depsgraph_get()
    yaw0 = _state["yaw_deg"]
    origin = cur.copy()

    # Cast 360 horizontal rays at 1-degree increments relative to current yaw_deg (0 = straight ahead, +90 = right)
    ray_hits = [None] * 360
    obj_stats = {}
    hit_count = 0

    for rel_deg in range(360):
        world_ang = math.radians(yaw0 + rel_deg)
        r_dir = mathutils.Vector((math.sin(world_ang), math.cos(world_ang), 0.0))
        hit, hloc, _, _, hobj, _ = context.scene.ray_cast(depsgraph, origin, r_dir)
        if hit and hobj is not None:
            dist = (hloc - origin).length
            if dist < 1e-4:
                # Slightly lift ray origin if grazing a coplanar floor plane
                hit2, hloc2, _, _, hobj2, _ = context.scene.ray_cast(
                    depsgraph, origin + mathutils.Vector((0.0, 0.0, 0.02)), r_dir
                )
                if hit2 and hobj2 is not None:
                    hobj = hobj2
                    dist = (hloc2 - origin).length
                else:
                    continue
            ray_hits[rel_deg] = (dist, hobj)
            hit_count += 1
            signed_deg = ((rel_deg + 180) % 360) - 180
            st = obj_stats.get(hobj.name)
            if st is None:
                st = {
                    "obj": hobj,
                    "min_d": dist,
                    "max_d": dist,
                    "best_deg": signed_deg,
                    "rays": 0,
                }
                obj_stats[hobj.name] = st
            st["rays"] += 1
            if dist < st["min_d"]:
                st["min_d"] = dist
                st["best_deg"] = signed_deg
            if dist > st["max_d"]:
                st["max_d"] = dist

    if hit_count == 0:
        return (
            f"Круговой лидар 360° на высоте Z {_fmt_num(origin.z)} м: "
            "вокруг на уровне курсора препятствий нет (свободно 360°)"
        )

    closed_pct = int(round(hit_count * 100.0 / 360.0))
    parts = [
        f"Круговой лидар 360° (высота Z {_fmt_num(origin.z)} м): закрыто {closed_pct}%, свободно {100 - closed_pct}%"
    ]

    ordered_objs = sorted(obj_stats.values(), key=lambda s: s["min_d"])
    obs_items = []
    for st in ordered_objs[:6]:
        sec_ru = _azimuth_sector_ru(st["best_deg"])
        deg_lbl = f"{int(round(st['best_deg'])):+d}°" if abs(st["best_deg"]) > 5 else "0°"
        obs_items.append(
            f"{sec_ru} ({deg_lbl}, сектор {st['rays']}°): {_obj_display_name(st['obj'])}, мин. {_fmt_num(st['min_d'])} м"
        )
    parts.append("Препятствия: " + "; ".join(obs_items))

    # Extract contiguous free angular sectors (wrap-around aware across 359 -> 0)
    free_flags = [h is None for h in ray_hits]
    if all(free_flags):
        parts.append("Свободно во все стороны")
    elif any(free_flags):
        start_scan = next((i for i in range(360) if not free_flags[i]), 0)
        gaps = []
        run_start = None
        run_len = 0
        for step_i in range(360):
            idx = (start_scan + step_i) % 360
            if free_flags[idx]:
                if run_start is None:
                    run_start = idx
                    run_len = 1
                else:
                    run_len += 1
            else:
                if run_start is not None and run_len >= 12:
                    mid_deg = ((run_start + run_len * 0.5 + 180.0) % 360.0) - 180.0
                    gaps.append((run_len, mid_deg))
                run_start = None
                run_len = 0
        if run_start is not None and run_len >= 12:
            mid_deg = ((run_start + run_len * 0.5 + 180.0) % 360.0) - 180.0
            gaps.append((run_len, mid_deg))
        gaps.sort(key=lambda g: -g[0])
        if gaps:
            gap_strs = [
                f"{_azimuth_sector_ru(mid)} ({int(round(mid)):+d}°, ширина {w}°)"
                for w, mid in gaps[:3]
            ]
            parts.append("Свободные проходы: " + "; ".join(gap_strs))
    else:
        parts.append("Замкнутое пространство (свободных проходов на этой высоте нет)")

    return ". ".join(parts)


class ACCESS_OT_step_3d(bpy.types.Operator):
    bl_idname = "view3d.access_step_3d"
    bl_label = "Шаг в 3D-сцене"
    bl_options = {'REGISTER', 'UNDO'}

    direction: bpy.props.StringProperty(default="FORWARD")
    fine: bpy.props.BoolProperty(default=False)

    def execute(self, context):
        if _is_popup_open() or not _is_view3d_context(context):
            return {'PASS_THROUGH'}
        zone = _get_zone()
        if zone == 1:
            objs = list(context.scene.objects)
            if not objs:
                _speak_3d("Сцена пуста", 1)
                return {'FINISHED'}
            active = context.view_layer.objects.active
            idx = objs.index(active) if active in objs else 0
            step_idx = 1 if self.direction in ("BACK", "DOWN") else -1
            idx = (idx + step_idx) % len(objs)
            target = objs[idx]
            for o in objs:
                o.select_set(False)
            target.select_set(True)
            context.view_layer.objects.active = target
            context.scene.cursor.location = target.location.copy()
            _sync_viewport(context)
            t_ru = _TYPE_NAMES_RU.get(target.type, target.type)
            dim = target.dimensions
            _speak_3d(
                f"{idx+1} из {len(objs)}: {_obj_display_name(target)} ({t_ru}). "
                f"Центр X {_fmt_num(target.location.x)}, Y {_fmt_num(target.location.y)}, Z {_fmt_num(target.location.z)}. "
                f"Размер {_fmt_num(dim.x)} на {_fmt_num(dim.y)} на {_fmt_num(dim.z)} м",
                1,
            )
            return {'FINISHED'}
        if zone != 0:
            return {'PASS_THROUGH'}

        step = _state["step_size"] * (0.1 if self.fine else 1.0)
        fwd, right = _view_forward_right()
        yaw_rad = math.radians(_state["yaw_deg"])
        horiz_fwd = mathutils.Vector((math.sin(yaw_rad), math.cos(yaw_rad), 0.0))

        delta = mathutils.Vector((0.0, 0.0, 0.0))
        dir_label = ""
        if self.direction == "FORWARD":
            delta = horiz_fwd * step
            dir_label = "Вперёд"
        elif self.direction == "BACK":
            delta = -horiz_fwd * step
            dir_label = "Назад"
        elif self.direction == "RIGHT":
            delta = right * step
            dir_label = "Вправо"
        elif self.direction == "LEFT":
            delta = -right * step
            dir_label = "Влево"
        elif self.direction == "UP":
            delta = mathutils.Vector((0.0, 0.0, step))
            dir_label = "Вверх"
        elif self.direction == "DOWN":
            delta = mathutils.Vector((0.0, 0.0, -step))
            dir_label = "Вниз"

        cur = context.scene.cursor.location
        active = context.view_layer.objects.active if context.view_layer else None

        # Level 2: Native Edit Mode (EDIT_MESH) — vertices (1), edges (2), faces (3)
        if context.mode == 'EDIT_MESH' and active is not None and active.type == 'MESH':
            bm = bmesh.from_edit_mesh(active.data)
            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            bm.faces.ensure_lookup_table()
            mw = active.matrix_world
            mw_inv = mw.inverted_safe()
            kind_code, kind_nom, kind_gen_sg, kind_gen_pl, elems, elem_pos = _get_edit_mode_spec(context, bm, mw)
            if kind_code is None:
                _speak_3d("В меше нет элементов", 1)
                return {'FINISHED'}

            sel_verts = [v for v in bm.verts if v.select]
            if _state.get("edit_grab_active", False) and sel_verts:
                sel_elems = [el for el in elems if el.select]
                local_delta = mw_inv.to_3x3() @ delta
                for v in sel_verts:
                    v.co += local_delta
                _sync_edit_mesh_to_object(context, active)
                if sel_elems:
                    center_w = sum((elem_pos(el) for el in sel_elems), mathutils.Vector((0.0, 0.0, 0.0))) / len(sel_elems)
                else:
                    center_w = sum((mw @ v.co for v in sel_verts), mathutils.Vector((0.0, 0.0, 0.0))) / len(sel_verts)
                cur.x = round(center_w.x, 10)
                cur.y = round(center_w.y, 10)
                cur.z = round(center_w.z, 10)
                _sync_viewport(context)
                subj_ru = _format_shift_subject_ru(kind_code, kind_gen_sg, kind_gen_pl, sel_elems, len(sel_verts))
                _speak_3d(
                    f"Сдвиг {subj_ru} {dir_label} на {_format_step_human(step)}: "
                    f"X {_fmt_num(cur.x, step)}, Y {_fmt_num(cur.y, step)}, Z {_fmt_num(cur.z, step)}",
                    1,
                )
                return {'FINISHED'}

            # Topological / directional navigation across vertices (1), edges (2), or faces (3)
            dir_norm = delta.normalized() if delta.length > 0 else mathutils.Vector((0.0, 1.0, 0.0))
            cur_vec = cur.copy()
            cur_el = min(elems, key=lambda el: (elem_pos(el) - cur_vec).length)
            cur_p = elem_pos(cur_el)

            best_el = None
            # If the 3D cursor is not standing on an element yet (e.g. at (0,0,0) center of Cube),
            # step directly onto the element in the requested direction instead of reporting an edge stop!
            if (cur_p - cur_vec).length > max(1e-4, step * 0.01):
                best_score = -2.0
                for cand in elems:
                    vec = elem_pos(cand) - cur_vec
                    if vec.length < 1e-10:
                        best_el = cand
                        break
                    sc = vec.normalized().dot(dir_norm)
                    if sc > 0.15 and sc > best_score:
                        best_score = sc
                        best_el = cand
                if best_el is None:
                    best_el = cur_el
            else:
                neighbors = []
                if kind_code == "VERT":
                    neighbors = [e.other_vert(cur_el) for e in cur_el.link_edges]
                elif kind_code == "EDGE":
                    s_set = set()
                    for v in cur_el.verts:
                        for e in v.link_edges:
                            if e != cur_el:
                                s_set.add(e)
                    neighbors = list(s_set)
                elif kind_code == "FACE":
                    s_set = set()
                    for e in cur_el.edges:
                        for f in e.link_faces:
                            if f != cur_el:
                                s_set.add(f)
                    neighbors = list(s_set)

                best_score = 0.25
                for nb in neighbors:
                    vec = elem_pos(nb) - cur_p
                    if vec.length > 1e-10:
                        sc = vec.normalized().dot(dir_norm)
                        if sc > best_score:
                            best_score = sc
                            best_el = nb

                if best_el is None:
                    best_dist = float('inf')
                    for cand in elems:
                        if cand == cur_el:
                            continue
                        vec = elem_pos(cand) - cur_p
                        if vec.length > 1e-10 and vec.normalized().dot(dir_norm) > 0.45:
                            if vec.length < best_dist:
                                best_dist = vec.length
                                best_el = cand

                if best_el is None:
                    _speak_3d(f"Край детали ({dir_label}). {kind_nom} {cur_el.index + 1} из {len(elems)}", 1)
                    return {'FINISHED'}

            new_p = elem_pos(best_el)
            cur.x = round(new_p.x, 10)
            cur.y = round(new_p.y, 10)
            cur.z = round(new_p.z, 10)
            _state["edit_elem_idx"] = best_el.index
            _sync_viewport(context)

            if kind_code in ("VERT", "FACE"):
                sel_str = "выделена" if best_el.select else "не выделена"
            else:
                sel_str = "выделено" if best_el.select else "не выделено"
            extra_info = _describe_edit_elem_extra(active, bm, mw, kind_code, best_el)

            _speak_3d(
                f"{kind_nom} {best_el.index + 1} из {len(elems)} ({sel_str}{extra_info}): "
                f"X {_fmt_num(cur.x, step)}, Y {_fmt_num(cur.y, step)}, Z {_fmt_num(cur.z, step)}",
                1,
            )
            return {'FINISHED'}

        # Level 3: Native Sculpt Mode (SCULPT) — glide stylus or drag continuous native brush stroke
        if context.mode == 'SCULPT' and active is not None and active.type == 'MESH':
            prev_w = (_state.get("sculpt_last_pt") or cur).copy()
            target_w = cur + delta
            mw = active.matrix_world
            mw_inv = mw.inverted_safe()
            ok, loc_l, norm_l, _ = active.closest_point_on_mesh(mw_inv @ target_w)
            if ok:
                surf_w = mw @ loc_l
                norm_w = (mw.to_3x3() @ norm_l).normalized()
                if _state.get("sculpt_brush_down", False):
                    # Interpolate along surface for smooth native stroke (Grab, Snake Hook, Crease, Smooth, Draw, etc.)
                    stroke_pts = []
                    for i_s in range(5):
                        t_s = i_s / 4.0
                        lerp_w = prev_w.lerp(surf_w, t_s)
                        ok_i, loc_i, _, _ = active.closest_point_on_mesh(mw_inv @ lerp_w)
                        stroke_pts.append((mw @ loc_i) if ok_i else lerp_w)
                    ok_st, disp, err_msg = _apply_sculpt_stroke_world(context, active, stroke_pts, norm_w)
                    if err_msg:
                        _state["sculpt_brush_down"] = False
                        _speak_3d(err_msg, 1)
                        return {'FINISHED'}
                    ok_post, loc_post, norm_post, _ = active.closest_point_on_mesh(mw_inv @ surf_w)
                    if ok_post:
                        surf_w = mw @ loc_post
                        norm_w = (mw.to_3x3() @ norm_post).normalized()
                    cur.x = round(surf_w.x, 10)
                    cur.y = round(surf_w.y, 10)
                    cur.z = round(surf_w.z, 10)
                    _state["sculpt_last_pt"] = cur.copy()
                    _sync_viewport(context)
                    bname, _, _, _ = _get_sculpt_brush_info(context)
                    disp_txt = f", рельеф {_format_step_human(disp)}" if (ok_st and disp > 1e-6) else ""
                    _speak_3d(
                        f"Мазок {bname} {dir_label}{disp_txt}: "
                        f"X {_fmt_num(cur.x, step)}, Y {_fmt_num(cur.y, step)}, Z {_fmt_num(cur.z, step)}",
                        1,
                    )
                    return {'FINISHED'}

                cur.x = round(surf_w.x, 10)
                cur.y = round(surf_w.y, 10)
                cur.z = round(surf_w.z, 10)
                _state["sculpt_last_pt"] = cur.copy()
                _sync_viewport(context)
                _speak_3d(
                    f"Стилус {dir_label} (поверхность {_ray_dir_ru(norm_w)}): "
                    f"X {_fmt_num(cur.x, step)}, Y {_fmt_num(cur.y, step)}, Z {_fmt_num(cur.z, step)}",
                    1,
                )
                return {'FINISHED'}

        # Level 1: Object Mode
        cur.x = round(cur.x + delta.x, 10)
        cur.y = round(cur.y + delta.y, 10)
        cur.z = round(cur.z + delta.z, 10)

        grabbed = _get_grabbed_obj(context)
        if grabbed is not None:
            grabbed.location.x = round(grabbed.location.x + delta.x, 10)
            grabbed.location.y = round(grabbed.location.y + delta.y, 10)
            grabbed.location.z = round(grabbed.location.z + delta.z, 10)
            context.view_layer.update()

        _sync_viewport(context)
        contact_msg = _check_contacts(context, grabbed, cur)
        prefix = f"{_obj_display_name(grabbed)} {dir_label}" if grabbed else dir_label
        coords_short = f"X {_fmt_num(cur.x, step)}, Y {_fmt_num(cur.y, step)}, Z {_fmt_num(cur.z, step)}"
        msg = f"{prefix}: {coords_short}"
        if contact_msg:
            msg = f"{contact_msg}! {msg}"
        _speak_3d(msg, 1)
        return {'FINISHED'}


class ACCESS_OT_edit_select_mode(bpy.types.Operator):
    bl_idname = "view3d.access_edit_select_mode"
    bl_label = "Выбрать режим вершин, рёбер или граней"

    mode_idx: bpy.props.IntProperty(default=0)

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0 or not _is_view3d_context(context):
            return {'PASS_THROUGH'}
        if context.mode != 'EDIT_MESH':
            return {'PASS_THROUGH'}
        active = context.view_layer.objects.active if context.view_layer else None
        if active is None or active.type != 'MESH' or not active.data:
            return {'PASS_THROUGH'}

        bm = bmesh.from_edit_mesh(active.data)
        if _state.get("edit_grab_active", False):
            _state["edit_grab_active"] = False
            if _state.get("edit_auto_grabbed", False):
                _clear_bmesh_selection(bm)
                _state["edit_auto_grabbed"] = False

        new_sm = (self.mode_idx == 0, self.mode_idx == 1, self.mode_idx == 2)
        context.tool_settings.mesh_select_mode = new_sm
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        bm.select_flush_mode()
        bmesh.update_edit_mesh(active.data)

        mw = active.matrix_world
        kind_code, kind_nom, _, kind_gen_pl, elems, elem_pos = _get_edit_mode_spec(context, bm, mw)
        mode_titles = {0: "Режим вершин (1)", 1: "Режим рёбер (2)", 2: "Режим граней (3)"}
        hdr = mode_titles.get(self.mode_idx, "Режим редактирования")

        if not elems:
            _speak_3d(f"{hdr}: элементов нет", 1)
            return {'FINISHED'}

        cur = context.scene.cursor.location
        nearest_el = min(elems, key=lambda el: (elem_pos(el) - cur).length)
        p_el = elem_pos(nearest_el)
        cur.x = round(p_el.x, 10)
        cur.y = round(p_el.y, 10)
        cur.z = round(p_el.z, 10)
        _state["edit_elem_idx"] = nearest_el.index
        _sync_viewport(context)

        sel_cnt = sum(1 for el in elems if el.select) if _state.get("edit_explicit_sel", False) else 0
        sel_note = f", выделено: {sel_cnt}" if sel_cnt > 0 else ""
        extra = _describe_edit_elem_extra(active, bm, mw, kind_code, nearest_el)
        _speak_3d(
            f"{hdr}: всего {kind_gen_pl} {len(elems)}{sel_note}. "
            f"Под курсором {kind_nom.lower()} {nearest_el.index + 1}{extra}",
            1,
        )
        return {'FINISHED'}


class ACCESS_OT_edit_select_all(bpy.types.Operator):
    bl_idname = "view3d.access_edit_select_all"
    bl_label = "Выделить всё или снять выделение в меше"
    bl_options = {'REGISTER', 'UNDO'}

    deselect: bpy.props.BoolProperty(default=False)

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0 or not _is_view3d_context(context):
            return {'PASS_THROUGH'}
        if context.mode != 'EDIT_MESH':
            return {'PASS_THROUGH'}
        active = context.view_layer.objects.active if context.view_layer else None
        if active is None or active.type != 'MESH' or not active.data:
            return {'PASS_THROUGH'}

        bm = bmesh.from_edit_mesh(active.data)
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        if self.deselect:
            _clear_bmesh_selection(bm)
            _state["edit_explicit_sel"] = False
            _state["edit_auto_grabbed"] = False
            _state["edit_grab_active"] = False
            bmesh.update_edit_mesh(active.data)
            _speak_3d("Выделение снято", 1)
            return {'FINISHED'}

        for v in bm.verts:
            v.select_set(True)
        for e in bm.edges:
            e.select_set(True)
        for f in bm.faces:
            f.select_set(True)
        bm.select_flush_mode()
        bmesh.update_edit_mesh(active.data)
        _state["edit_explicit_sel"] = True
        _state["edit_auto_grabbed"] = False
        _, _, _, kind_gen_pl, elems, _ = _get_edit_mode_spec(context, bm, active.matrix_world)
        _speak_3d(f"Выделено всё: {len(elems)} {kind_gen_pl}", 1)
        return {'FINISHED'}


class ACCESS_OT_change_step(bpy.types.Operator):
    bl_idname = "view3d.access_change_step"
    bl_label = "Изменить шаг перемещения (СИ)"
    bl_options = {'REGISTER'}

    increase: bpy.props.BoolProperty(default=False)
    custom_dialog: bpy.props.BoolProperty(default=False)
    step_input: bpy.props.StringProperty(name="Шаг", default="")

    def draw(self, context):
        layout = self.layout
        layout.activate_init = True
        layout.prop(self, "step_input", text="Шаг")

    def invoke(self, context, event):
        if _is_popup_open() or _get_zone() != 0 or not _is_view3d_context(context):
            return {'PASS_THROUGH'}
        if not self.custom_dialog:
            return self.execute(context)
        if not self.properties.is_property_set("step_input"):
            self.step_input = _format_step_human(_state["step_size"])

        def _auto_focus_step_box():
            if _bridge is not None:
                try:
                    _bridge.ActivateZoneButtonBySubstring(5, "Шаг".encode('utf-8'))
                except Exception:
                    pass
            return None

        _speak_3d(
            f"Введите шаг перемещения в единицах СИ (например: 100 нм, 5 мм, 20 см, 1 м) или шаг поворота (например: 5 град) и нажмите Enter. "
            f"Сейчас: {_format_step_human(_state['step_size'])}",
            1,
        )
        bpy.app.timers.register(_auto_focus_step_box, first_interval=0.06)
        return context.window_manager.invoke_props_dialog(self, width=360)

    def execute(self, context):
        if self.custom_dialog:
            deg = _parse_angle_step(self.step_input)
            if deg is not None:
                _state["rot_step_deg"] = max(0.01, min(180.0, deg))
                _speak_3d(f"Установлен шаг поворота: {_fmt_num(_state['rot_step_deg'])} градусов", 1)
                return {'FINISHED'}
            parsed = _parse_si_step(self.step_input)
            if parsed is None:
                _speak_3d("Не удалось распознать шаг. Пример: 100 нм, 5 мм, 20 см, 1 м, или 5 град", 1)
                return {'CANCELLED'}
            _state["step_size"] = parsed
            _speak_3d(f"Установлен шаг перемещения: {_format_step_human(parsed)}", 1)
            return {'FINISHED'}
        if _is_popup_open() or _get_zone() != 0 or not _is_view3d_context(context):
            return {'PASS_THROUGH'}
        cur = _state["step_size"]
        best_idx = min(range(len(_STEP_PRESETS)), key=lambda i: abs(_STEP_PRESETS[i] - cur))
        if self.increase:
            new_idx = min(len(_STEP_PRESETS) - 1, best_idx + 1)
        else:
            new_idx = max(0, best_idx - 1)
        _state["step_size"] = _STEP_PRESETS[new_idx]
        _speak_3d(f"Шаг перемещения: {_format_step_human(_state['step_size'])}", 1)
        return {'FINISHED'}


class ACCESS_OT_coords_info(bpy.types.Operator):
    bl_idname = "view3d.access_coords_info"
    bl_label = "Озвучить текущие координаты"

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0 or not _is_view3d_context(context):
            return {'PASS_THROUGH'}
        cur = context.scene.cursor.location
        msg = (
            f"Координаты: X {_fmt_num(cur.x)}, Y {_fmt_num(cur.y)}, Z {_fmt_num(cur.z)} м. "
            f"Взгляд: {int(round(_state['yaw_deg']))} градусов, наклон {int(round(_state['pitch_deg']))}. "
            f"Шаг: {_format_step_human(_state['step_size'])}."
        )
        grabbed = _get_grabbed_obj(context)
        active = grabbed or (context.view_layer.objects.active if context.view_layer else None)
        if active is not None:
            if context.mode == 'EDIT_MESH' and active.type == 'MESH' and active.data:
                _sync_edit_mesh_to_object(context, active)
                bm = bmesh.from_edit_mesh(active.data)
                bm.verts.ensure_lookup_table()
                bm.edges.ensure_lookup_table()
                bm.faces.ensure_lookup_table()
                kind_code, kind_nom, _, _, elems, elem_pos = _get_edit_mode_spec(context, bm, active.matrix_world)
                if elems:
                    near_el = min(elems, key=lambda el: (elem_pos(el) - cur).length)
                    grab_st = ", захват E включён" if _state.get("edit_grab_active", False) else ""
                    msg += f" Редактирование ({kind_nom.lower()} {near_el.index + 1} из {len(elems)}{grab_st})."
            elif context.mode == 'SCULPT':
                down_st = "прижата" if _state.get("sculpt_brush_down", False) else "поднята"
                msg += f" Скульптинг: {_format_brush_summary(context)}, кисть {down_st}."

            bmin, bmax = _world_bbox(active)
            dim = active.dimensions
            state_lbl = "В руках" if grabbed else "Выбран"
            mat_names = [ms.material.name for ms in getattr(active, "material_slots", []) if ms and ms.material]
            mat_txt = f" Материалы: {', '.join(mat_names[:4])}." if mat_names else ""
            msg += (
                f" {state_lbl}: {_obj_display_name(active)}. "
                f"От X {_fmt_num(bmin.x)} до {_fmt_num(bmax.x)}, "
                f"От Y {_fmt_num(bmin.y)} до {_fmt_num(bmax.y)}, "
                f"От Z {_fmt_num(bmin.z)} до {_fmt_num(bmax.z)}. "
                f"Размер {_fmt_num(dim.x)} на {_fmt_num(dim.y)} на {_fmt_num(dim.z)} м.{mat_txt}"
            )
        _speak_3d(msg, 1)
        return {'FINISHED'}


class ACCESS_OT_toggle_grab(bpy.types.Operator):
    bl_idname = "view3d.access_toggle_grab"
    bl_label = "Захватить или отпустить деталь / кисть"
    bl_options = {'REGISTER', 'UNDO'}

    extrude_new: bpy.props.BoolProperty(default=False)

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0 or not _is_view3d_context(context):
            return {'PASS_THROUGH'}
        active = context.view_layer.objects.active if context.view_layer else None

        # 1. Edit Mode (Vertices / Edges / Faces)
        if context.mode == 'EDIT_MESH' and active is not None and active.type == 'MESH':
            bm = bmesh.from_edit_mesh(active.data)
            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            bm.faces.ensure_lookup_table()
            mw = active.matrix_world
            cur = context.scene.cursor.location
            kind_code, kind_nom, kind_gen_sg, kind_gen_pl, elems, elem_pos = _get_edit_mode_spec(context, bm, mw)
            if kind_code is None or not elems:
                _speak_3d("В меше нет элементов для захвата", 1)
                return {'FINISHED'}

            if self.extrude_new:
                sel_elems = [el for el in elems if el.select]
                if not (_state.get("edit_explicit_sel", False) and sel_elems):
                    nearest_el = min(elems, key=lambda el: (elem_pos(el) - cur).length)
                    _select_only_bmesh_elem(bm, nearest_el)
                    bmesh.update_edit_mesh(active.data)
                    _state["edit_auto_grabbed"] = True
                else:
                    _state["edit_auto_grabbed"] = False

                bpy.ops.mesh.extrude_region()
                bm = bmesh.from_edit_mesh(active.data)
                bm.verts.ensure_lookup_table()
                bm.edges.ensure_lookup_table()
                bm.faces.ensure_lookup_table()
                _, _, _, new_gen_pl, new_elems, new_elem_pos = _get_edit_mode_spec(context, bm, mw)
                new_sel = [el for el in new_elems if el.select]
                if new_sel:
                    c_w = sum((new_elem_pos(el) for el in new_sel), mathutils.Vector((0.0, 0.0, 0.0))) / len(new_sel)
                    cur.x, cur.y, cur.z = round(c_w.x, 10), round(c_w.y, 10), round(c_w.z, 10)
                _sync_edit_mesh_to_object(context, active)
                _sync_viewport(context)
                _state["edit_grab_active"] = True
                if len(new_sel) == 1:
                    if kind_code == "FACE":
                        what_txt = f"Выдавлена и захвачена новая грань {new_sel[0].index + 1}"
                    elif kind_code == "EDGE":
                        what_txt = f"Выдавлено и захвачено новое ребро {new_sel[0].index + 1}"
                    else:
                        what_txt = f"Выдавлена и захвачена новая вершина {new_sel[0].index + 1}"
                else:
                    what_txt = f"Выдавлено и захвачено {len(new_sel)} {new_gen_pl}"
                _speak_3d(
                    f"{what_txt}. Двигайте стрелками с шагом {_format_step_human(_state['step_size'])}, нажмите E для фиксации",
                    1,
                )
                return {'FINISHED'}

            # Release active grab on second E press
            if _state.get("edit_grab_active", False):
                _state["edit_grab_active"] = False
                sel_elems = [el for el in elems if el.select]
                _sync_edit_mesh_to_object(context, active)
                dim = active.dimensions
                if len(sel_elems) == 1:
                    rel_subj = f"{kind_nom.lower()} {sel_elems[0].index + 1}"
                elif len(sel_elems) > 1:
                    rel_subj = f"{len(sel_elems)} {kind_gen_pl}"
                else:
                    rel_subj = f"{sum(1 for v in bm.verts if v.select)} вершин"
                if _state.get("edit_auto_grabbed", False):
                    _clear_bmesh_selection(bm)
                    bmesh.update_edit_mesh(active.data)
                    _state["edit_auto_grabbed"] = False
                _speak_3d(
                    f"Захват отпущен ({rel_subj} на X {_fmt_num(cur.x)}, Y {_fmt_num(cur.y)}, Z {_fmt_num(cur.z)}). "
                    f"Размер объекта: {_fmt_num(dim.x)} на {_fmt_num(dim.y)} на {_fmt_num(dim.z)} м",
                    1,
                )
                return {'FINISHED'}

            # Start grab: use explicit Space/A selection if present, otherwise grab the single element at cursor!
            sel_elems = [el for el in elems if el.select]
            if _state.get("edit_explicit_sel", False) and sel_elems:
                _state["edit_auto_grabbed"] = False
                c_w = sum((elem_pos(el) for el in sel_elems), mathutils.Vector((0.0, 0.0, 0.0))) / len(sel_elems)
            else:
                nearest_el = min(elems, key=lambda el: (elem_pos(el) - cur).length)
                _select_only_bmesh_elem(bm, nearest_el)
                bmesh.update_edit_mesh(active.data)
                sel_elems = [nearest_el]
                _state["edit_auto_grabbed"] = True
                c_w = elem_pos(nearest_el)

            cur.x, cur.y, cur.z = round(c_w.x, 10), round(c_w.y, 10), round(c_w.z, 10)
            _sync_viewport(context)
            _state["edit_grab_active"] = True

            if len(sel_elems) == 1:
                el0 = sel_elems[0]
                extra = _describe_edit_elem_extra(active, bm, mw, kind_code, el0)
                if kind_code in ("VERT", "FACE"):
                    verb = "Захвачена"
                else:
                    verb = "Захвачено"
                grab_hdr = f"{verb} {kind_nom.lower()} {el0.index + 1}{extra}"
            else:
                grab_hdr = f"Захвачено {len(sel_elems)} {kind_gen_pl}"

            _speak_3d(
                f"{grab_hdr}. Двигайте стрелками и PageUp/PageDown с шагом {_format_step_human(_state['step_size'])} "
                f"(+Shift в 10 раз точнее), нажмите E для фиксации",
                1,
            )
            return {'FINISHED'}

        # 2. Sculpt Mode: E presses/lifts active native brush on surface; Shift+E toggles Normal vs Invert
        if context.mode == 'SCULPT' and active is not None and active.type == 'MESH':
            if self.extrude_new:
                _state["sculpt_invert"] = not _state.get("sculpt_invert", False)
                mode_ru = "Вдавливание (обратный мазок)" if _state["sculpt_invert"] else "Наращивание (обычный мазок)"
                _speak_3d(f"Режим кисти: {mode_ru}. {_format_brush_summary(context)}", 1)
                return {'FINISHED'}

            if _state.get("sculpt_brush_down", False):
                _state["sculpt_brush_down"] = False
                _state["sculpt_last_pt"] = None
                _speak_3d("Кисть поднята с поверхности", 1)
                return {'FINISHED'}

            valid_br, err_msg = _ensure_valid_sculpt_brush(context, active, auto_fallback=False)
            if not valid_br:
                _speak_3d(err_msg, 1)
                return {'FINISHED'}

            cur = context.scene.cursor.location
            mw = active.matrix_world
            mw_inv = mw.inverted_safe()
            ok, loc_l, norm_l, _ = active.closest_point_on_mesh(mw_inv @ cur)
            if ok:
                surf_w = mw @ loc_l
                cur.x, cur.y, cur.z = round(surf_w.x, 10), round(surf_w.y, 10), round(surf_w.z, 10)
                norm_txt = f" ({_ray_dir_ru((mw.to_3x3() @ norm_l).normalized())})"
            else:
                norm_txt = ""
            _state["sculpt_brush_down"] = True
            _state["sculpt_last_pt"] = cur.copy()
            _sync_viewport(context)
            vcount = len(active.data.vertices) if active.data else 0
            poly_hint = " Подсказка: в сетке мало вершин, для плавной лепки нажмите Ctrl+R или откройте Shift+Пробел." if vcount <= 16 else ""
            _speak_3d(
                f"Прижата {_format_brush_summary(context)} в точке X {_fmt_num(cur.x)}, Y {_fmt_num(cur.y)}, Z {_fmt_num(cur.z)}{norm_txt}. "
                f"Шагайте стрелками для ведения мазка, E — поднять кисть.{poly_hint}",
                1,
            )
            return {'FINISHED'}

        # 3. Object Mode
        if context.mode != 'OBJECT':
            return {'PASS_THROUGH'}

        grabbed = _get_grabbed_obj(context)
        if grabbed is not None:
            _state["grabbed_name"] = ""
            bmin, bmax = _world_bbox(grabbed)
            contact = _check_contacts(context, grabbed, context.scene.cursor.location)
            msg = (
                f"Поставлен: {_obj_display_name(grabbed)}. "
                f"От X {_fmt_num(bmin.x)} до {_fmt_num(bmax.x)}, "
                f"От Y {_fmt_num(bmin.y)} до {_fmt_num(bmax.y)}, "
                f"От Z {_fmt_num(bmin.z)} до {_fmt_num(bmax.z)}."
            )
            if contact:
                msg += f" {contact}."
            _speak_3d(msg, 1)
            return {'FINISHED'}

        cur = context.scene.cursor.location
        target = context.view_layer.objects.active if context.view_layer else None
        objs = list(context.scene.objects)
        if not objs:
            _speak_3d("На сцене нет объектов для захвата", 1)
            return {'FINISHED'}

        nearest = min(objs, key=lambda o: (o.location - cur).length)
        if target is None or (nearest.location - cur).length < (target.location - cur).length:
            target = nearest

        for o in objs:
            o.select_set(False)
        target.select_set(True)
        context.view_layer.objects.active = target
        _state["grabbed_name"] = target.name
        dim = target.dimensions
        _speak_3d(
            f"Взят в руки: {_obj_display_name(target)}, размер {_fmt_num(dim.x)} на {_fmt_num(dim.y)} на {_fmt_num(dim.z)} м",
            1,
        )
        return {'FINISHED'}


class ACCESS_OT_rotate_or_look(bpy.types.Operator):
    bl_idname = "view3d.access_rotate_or_look"
    bl_label = "Поворот взгляда или детали"
    bl_options = {'REGISTER', 'UNDO'}

    action: bpy.props.StringProperty(default="YAW_LEFT")
    scale_mode: bpy.props.BoolProperty(default=False)

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0 or not _is_view3d_context(context):
            return {'PASS_THROUGH'}

        rot_step = _state["rot_step_deg"]
        step = _state["step_size"]
        active = context.view_layer.objects.active if context.view_layer else None

        # 1. Sculpt Mode: Alt+Shift+Left/Right = native brush radius, Alt+Shift+Up/Down = native brush strength
        if context.mode == 'SCULPT':
            if self.scale_mode:
                if self.action in ("YAW_LEFT", "YAW_RIGHT"):
                    msg = _adjust_sculpt_brush_param(context, adjust_strength=False, increase=(self.action == "YAW_RIGHT"))
                else:
                    msg = _adjust_sculpt_brush_param(context, adjust_strength=True, increase=(self.action == "PITCH_UP"))
                _speak_3d(msg, 1)
                return {'FINISHED'}
            # Without Shift: fall through to rotate 3D gaze!

        # 2. Edit Mode: if elements (>=2 verts) are grabbed via E, rotate or scale them around their world center;
        # otherwise fall through to rotate 3D gaze!
        elif context.mode == 'EDIT_MESH' and active is not None and active.type == 'MESH' and _state.get("edit_grab_active", False):
            bm = bmesh.from_edit_mesh(active.data)
            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            bm.faces.ensure_lookup_table()
            sel_verts = [v for v in bm.verts if v.select]
            if len(sel_verts) >= 2:
                mw = active.matrix_world
                mw_inv = mw.inverted_safe()
                kind_code, _, kind_gen_sg, kind_gen_pl, elems, _ = _get_edit_mode_spec(context, bm, mw)
                sel_elems = [el for el in elems if el.select]
                subj_ru = _format_shift_subject_ru(kind_code, kind_gen_sg, kind_gen_pl, sel_elems, len(sel_verts))
                center_w = sum((mw @ v.co for v in sel_verts), mathutils.Vector((0.0, 0.0, 0.0))) / len(sel_verts)

                if self.scale_mode:
                    factor = 1.15 if self.action in ("PITCH_UP", "YAW_RIGHT") else (1.0 / 1.15)
                    for v in sel_verts:
                        pw = mw @ v.co
                        pw_new = center_w + (pw - center_w) * factor
                        v.co = mw_inv @ pw_new
                    _sync_edit_mesh_to_object(context, active)
                    pts_w = [mw @ v.co for v in sel_verts]
                    sx = max(p.x for p in pts_w) - min(p.x for p in pts_w)
                    sy = max(p.y for p in pts_w) - min(p.y for p in pts_w)
                    sz = max(p.z for p in pts_w) - min(p.z for p in pts_w)
                    _speak_3d(
                        f"Масштаб {subj_ru}: размах {_fmt_num(sx)} на {_fmt_num(sy)} на {_fmt_num(sz)} м",
                        1,
                    )
                    return {'FINISHED'}

                _, right = _view_forward_right()
                if self.action == "YAW_LEFT":
                    rot_m = mathutils.Matrix.Rotation(math.radians(rot_step), 3, 'Z')
                    act_ru = f"Поворот {subj_ru} влево на {_fmt_num(rot_step)}°"
                elif self.action == "YAW_RIGHT":
                    rot_m = mathutils.Matrix.Rotation(math.radians(-rot_step), 3, 'Z')
                    act_ru = f"Поворот {subj_ru} вправо на {_fmt_num(rot_step)}°"
                elif self.action == "PITCH_UP":
                    rot_m = mathutils.Matrix.Rotation(math.radians(rot_step), 3, right)
                    act_ru = f"Наклон {subj_ru} вверх на {_fmt_num(rot_step)}°"
                else:
                    rot_m = mathutils.Matrix.Rotation(math.radians(-rot_step), 3, right)
                    act_ru = f"Наклон {subj_ru} вниз на {_fmt_num(rot_step)}°"
                for v in sel_verts:
                    pw = mw @ v.co
                    v.co = mw_inv @ (center_w + rot_m @ (pw - center_w))
                _sync_edit_mesh_to_object(context, active)
                _speak_3d(act_ru, 1)
                return {'FINISHED'}

        # 3. Object Mode grabbed object / Camera / Light transform
        elif context.mode == 'OBJECT':
            grabbed = _get_grabbed_obj(context)
            target_obj = grabbed or (active if (active is not None and active.type in ('CAMERA', 'LIGHT')) else None)
            if target_obj is not None:
                gname = _obj_display_name(target_obj)
                if self.scale_mode:
                    if target_obj.type == 'CAMERA':
                        delta_deg = 5.0 if self.action in ("PITCH_UP", "YAW_RIGHT") else -5.0
                        cur_deg = math.degrees(target_obj.data.angle)
                        new_deg = max(5.0, min(170.0, cur_deg + delta_deg))
                        target_obj.data.angle = math.radians(new_deg)
                        context.view_layer.update()
                        fov_x = round(math.degrees(target_obj.data.angle_x), 1)
                        fov_y = round(math.degrees(target_obj.data.angle_y), 1)
                        lens_mm = round(target_obj.data.lens, 1)
                        _speak_3d(f"Угол обзора камеры {gname}: {fov_x} на {fov_y} градусов (фокус {lens_mm} мм)", 1)
                        return {'FINISHED'}
                    if target_obj.type == 'LIGHT':
                        ld = target_obj.data
                        inc = self.action in ("PITCH_UP", "YAW_RIGHT")
                        delta_deg = 5.0 if inc else -5.0
                        if ld.type == 'SPOT':
                            cur_deg = math.degrees(ld.spot_size)
                            new_deg = max(5.0, min(180.0, cur_deg + delta_deg))
                            ld.spot_size = math.radians(new_deg)
                            context.view_layer.update()
                            _speak_3d(f"Угол раскрытия прожектора {gname}: {round(new_deg, 1)} градусов", 1)
                        elif ld.type == 'AREA':
                            cur_deg = math.degrees(getattr(ld, 'spread', math.pi))
                            new_deg = max(5.0, min(180.0, cur_deg + delta_deg))
                            ld.spread = math.radians(new_deg)
                            context.view_layer.update()
                            _speak_3d(f"Угол разброса света {gname}: {round(new_deg, 1)} градусов", 1)
                        elif ld.type == 'SUN':
                            cur_deg = math.degrees(ld.angle)
                            new_deg = max(0.5, min(90.0, cur_deg + (1.0 if inc else -1.0)))
                            ld.angle = math.radians(new_deg)
                            context.view_layer.update()
                            _speak_3d(f"Угол солнечного луча {gname}: {round(new_deg, 1)} градусов", 1)
                        else:
                            ld.energy = max(0.1, round(float(ld.energy) * (1.25 if inc else 0.8), 2))
                            context.view_layer.update()
                            _speak_3d(f"Мощность лампы {gname}: {_fmt_num(ld.energy)} Вт", 1)
                        return {'FINISHED'}
                    delta_s = step if self.action in ("PITCH_UP", "YAW_RIGHT") else -step
                    for i in range(3):
                        target_obj.dimensions[i] = max(0.0001, target_obj.dimensions[i] + delta_s)
                    context.view_layer.update()
                    d = target_obj.dimensions
                    _speak_3d(
                        f"Размер {gname}: {_fmt_num(d.x)} на {_fmt_num(d.y)} на {_fmt_num(d.z)} м",
                        1,
                    )
                    return {'FINISHED'}

                if self.action == "YAW_LEFT":
                    target_obj.rotation_euler.z += math.radians(rot_step)
                    deg = round(math.degrees(target_obj.rotation_euler.z)) % 360
                    rot_msg = f"Поворот {gname} по Z: {deg} градусов"
                elif self.action == "YAW_RIGHT":
                    target_obj.rotation_euler.z -= math.radians(rot_step)
                    deg = round(math.degrees(target_obj.rotation_euler.z)) % 360
                    rot_msg = f"Поворот {gname} по Z: {deg} градусов"
                elif self.action == "PITCH_UP":
                    target_obj.rotation_euler.x += math.radians(rot_step)
                    deg = round(math.degrees(target_obj.rotation_euler.x)) % 360
                    rot_msg = f"Наклон {gname} по X: {deg} градусов"
                elif self.action == "PITCH_DOWN":
                    target_obj.rotation_euler.x -= math.radians(rot_step)
                    deg = round(math.degrees(target_obj.rotation_euler.x)) % 360
                    rot_msg = f"Наклон {gname} по X: {deg} градусов"
                else:
                    rot_msg = gname
                context.view_layer.update()
                if target_obj.type in ('LIGHT', 'CAMERA'):
                    emit_dir = (target_obj.matrix_world.to_3x3() @ mathutils.Vector((0.0, 0.0, -1.0))).normalized()
                    ref_fwd, ref_right = _view_forward_right()
                    verb = "светит" if target_obj.type == 'LIGHT' else "смотрит"
                    rot_msg += f", {verb} {_ray_dir_ru(emit_dir, ref_right, ref_fwd)}"
                _speak_3d(rot_msg, 1)
                return {'FINISHED'}

        # Rotate 3D view gaze in any mode (Object, Edit, Sculpt, etc.)
        if self.action == "YAW_LEFT":
            _state["yaw_deg"] = (_state["yaw_deg"] - rot_step) % 360.0
            _sync_viewport(context)
            _speak_3d(f"Взгляд влево: {int(round(_state['yaw_deg']))} градусов", 1)
        elif self.action == "YAW_RIGHT":
            _state["yaw_deg"] = (_state["yaw_deg"] + rot_step) % 360.0
            _sync_viewport(context)
            _speak_3d(f"Взгляд вправо: {int(round(_state['yaw_deg']))} градусов", 1)
        elif self.action == "PITCH_UP":
            _state["pitch_deg"] = max(-85.0, min(85.0, _state["pitch_deg"] + rot_step))
            _sync_viewport(context)
            _speak_3d(f"Взгляд вверх: {int(round(_state['pitch_deg']))} градусов", 1)
        elif self.action == "PITCH_DOWN":
            _state["pitch_deg"] = max(-85.0, min(85.0, _state["pitch_deg"] - rot_step))
            _sync_viewport(context)
            _speak_3d(f"Взгляд вниз: {int(round(_state['pitch_deg']))} градусов", 1)
        return {'FINISHED'}


class ACCESS_OT_radar_scan(bpy.types.Operator):
    bl_idname = "view3d.access_radar_scan"
    bl_label = "Осмотреться (Веер лучей и 360°-лидар)"

    open_list: bpy.props.BoolProperty(default=False)
    lidar_360: bpy.props.BoolProperty(default=False)

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0 or not _is_view3d_context(context):
            return {'PASS_THROUGH'}

        if context.mode == 'EDIT_MESH':
            active = context.view_layer.objects.active if context.view_layer else None
            if active is not None and active.type == 'MESH':
                _sync_edit_mesh_to_object(context, active)

        cur = context.scene.cursor.location
        fwd, right = _view_forward_right()
        objs = list(context.scene.objects)
        if not objs:
            _speak_3d("Сцена пуста", 1)
            return {'FINISHED'}

        if self.open_list:
            objs_sorted = sorted(objs, key=lambda o: (o.location - cur).length)

            def draw_obj_menu(menu_self, _menu_ctx):
                layout = menu_self.layout
                for o in objs_sorted:
                    dist = (o.location - cur).length
                    t_ru = _TYPE_NAMES_RU.get(o.type, o.type)
                    op = layout.operator("view3d.access_jump_to_object", text=f"{_obj_display_name(o)} ({t_ru}, {_fmt_num(dist)} м)")
                    op.target_name = o.name

            context.window_manager.popup_menu(draw_obj_menu, title="Объекты сцены", icon='OBJECT_DATA')
            return {'FINISHED'}

        if self.lidar_360:
            try:
                _speak_3d(_lidar_360_report(context, cur), 1)
            except Exception as exc:
                _speak_3d(f"Ошибка кругового лидара: {exc}", 1)
            return {'FINISHED'}

        parts = []
        # 1. Multi-ray fan across gaze cone (-45..+45 deg horizontal + +/-20 deg vertical)
        try:
            parts.extend(_gaze_fan_report(context, cur, fwd, right))
        except Exception:
            pass

        # 2. Relative position and distance of scene objects
        items = []
        for o in objs:
            vec = o.location - cur
            dist = vec.length
            items.append((dist, o, vec))
        items.sort(key=lambda x: x[0])

        for dist, o, vec in items[:6]:
            t_ru = _TYPE_NAMES_RU.get(o.type, o.type)
            dim = o.dimensions
            oname = _obj_display_name(o)
            if dist < 1e-4:
                rel = "Прямо в твоей точке"
            else:
                f_proj = vec.dot(fwd)
                r_proj = vec.dot(right)
                z_proj = vec.z
                dirs = []
                if abs(f_proj) >= 0.05:
                    dirs.append("впереди" if f_proj > 0 else "сзади")
                if abs(r_proj) >= 0.05:
                    dirs.append("правее" if r_proj > 0 else "левее")
                if abs(z_proj) >= 0.05:
                    dirs.append("выше" if z_proj > 0 else "ниже")
                rel = ", ".join(dirs).capitalize() if dirs else "Рядом"
            if o.type == 'MESH':
                parts.append(f"{rel} в {_fmt_num(dist)} м: {oname} (размер {_fmt_num(dim.x)}×{_fmt_num(dim.y)}×{_fmt_num(dim.z)} м)")
            else:
                parts.append(f"{rel} в {_fmt_num(dist)} м: {oname} ({t_ru})")

        _speak_3d(". ".join(parts), 1)
        return {'FINISHED'}


class ACCESS_OT_jump_to_object(bpy.types.Operator):
    bl_idname = "view3d.access_jump_to_object"
    bl_label = "Перейти к объекту"
    bl_options = {'REGISTER', 'UNDO'}

    target_name: bpy.props.StringProperty()

    def execute(self, context):
        if not context.scene:
            return {'CANCELLED'}
        obj = context.scene.objects.get(self.target_name)
        if obj is None:
            return {'CANCELLED'}
        for o in context.scene.objects:
            o.select_set(False)
        obj.select_set(True)
        context.view_layer.objects.active = obj
        context.scene.cursor.location = obj.location.copy()
        _sync_viewport(context)
        dim = obj.dimensions
        _speak_3d(
            f"Перешёл к {_obj_display_name(obj)}. Координаты X {_fmt_num(obj.location.x)}, Y {_fmt_num(obj.location.y)}, Z {_fmt_num(obj.location.z)}. "
            f"Размер {_fmt_num(dim.x)} на {_fmt_num(dim.y)} на {_fmt_num(dim.z)} м",
            1,
        )
        return {'FINISHED'}


class ACCESS_OT_bounds_from_to(bpy.types.Operator):
    bl_idname = "view3d.access_bounds_from_to"
    bl_label = "Задать координаты От и До и шаг"
    bl_options = {'REGISTER', 'UNDO'}

    from_x: bpy.props.FloatProperty(name="От X (м)", default=-1.0, precision=4)
    to_x:   bpy.props.FloatProperty(name="До X (м)", default=1.0, precision=4)
    from_y: bpy.props.FloatProperty(name="От Y (м)", default=-1.0, precision=4)
    to_y:   bpy.props.FloatProperty(name="До Y (м)", default=1.0, precision=4)
    from_z: bpy.props.FloatProperty(name="От Z (м)", default=-1.0, precision=4)
    to_z:   bpy.props.FloatProperty(name="До Z (м)", default=1.0, precision=4)
    step_val: bpy.props.StringProperty(name="Шаг (СИ)", default="")
    rot_val:  bpy.props.FloatProperty(name="Шаг поворота (градусы)", default=15.0, min=0.1, max=180.0, precision=1)

    def invoke(self, context, event):
        if _is_popup_open() or _get_zone() != 0 or not _is_view3d_context(context):
            return {'PASS_THROUGH'}
        self.step_val = _format_step_human(_state["step_size"])
        self.rot_val = _state["rot_step_deg"]
        active = context.view_layer.objects.active if context.view_layer else None
        if active is not None:
            bmin, bmax = _world_bbox(active)
            self.from_x, self.to_x = bmin.x, bmax.x
            self.from_y, self.to_y = bmin.y, bmax.y
            self.from_z, self.to_z = bmin.z, bmax.z
            _speak_3d(f"Окно координат От и До для {_obj_display_name(active)}. Стрелки Вверх и Вниз: поля, Enter: ввод и подтверждение", 1)
        else:
            cur = context.scene.cursor.location
            self.from_x = self.to_x = cur.x
            self.from_y = self.to_y = cur.y
            self.from_z = self.to_z = cur.z
            _speak_3d("Окно координат и настройки шага", 1)
        return context.window_manager.invoke_props_dialog(self, width=360)

    def execute(self, context):
        if not _is_view3d_context(context):
            return {'PASS_THROUGH'}
        parsed_step = _parse_si_step(self.step_val)
        if parsed_step is not None:
            _state["step_size"] = parsed_step
        _state["rot_step_deg"] = max(0.1, float(self.rot_val))
        active = context.view_layer.objects.active if context.view_layer else None
        x0, x1 = min(self.from_x, self.to_x), max(self.from_x, self.to_x)
        y0, y1 = min(self.from_y, self.to_y), max(self.from_y, self.to_y)
        z0, z1 = min(self.from_z, self.to_z), max(self.from_z, self.to_z)
        cx, cy, cz = (x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5
        sx, sy, sz = max(0.0001, x1 - x0), max(0.0001, y1 - y0), max(0.0001, z1 - z0)

        if active is not None and context.mode == 'OBJECT':
            if active.type in ('MESH', 'CURVE', 'SURFACE', 'META', 'FONT', 'LATTICE'):
                active.dimensions = (sx, sy, sz)
                context.view_layer.update()
            bmin, bmax = _world_bbox(active)
            cur_center = (bmin + bmax) * 0.5
            offset = mathutils.Vector((cx, cy, cz)) - cur_center
            active.location += offset
            context.view_layer.update()
            context.scene.cursor.location = mathutils.Vector((cx, cy, cz))
            _sync_viewport(context)
            _speak_3d(
                f"Установлено для {_obj_display_name(active)}: X от {_fmt_num(x0)} до {_fmt_num(x1)}, "
                f"Y от {_fmt_num(y0)} до {_fmt_num(y1)}, Z от {_fmt_num(z0)} до {_fmt_num(z1)}. "
                f"Размер {_fmt_num(sx)} на {_fmt_num(sy)} на {_fmt_num(sz)} м. Шаг: {_format_step_human(_state['step_size'])}",
                1,
            )
        else:
            context.scene.cursor.location = mathutils.Vector((cx, cy, cz))
            _sync_viewport(context)
            _speak_3d(
                f"Курсор перемещён на X {_fmt_num(cx)}, Y {_fmt_num(cy)}, Z {_fmt_num(cz)}. "
                f"Шаг: {_format_step_human(_state['step_size'])}",
                1,
            )
        return {'FINISHED'}


class ACCESS_OT_delete_active(bpy.types.Operator):
    bl_idname = "view3d.access_delete_active"
    bl_label = "Удалить выбранный объект"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0 or not _is_view3d_context(context):
            return {'PASS_THROUGH'}
        if context.mode != 'OBJECT':
            return {'PASS_THROUGH'}
        active = context.view_layer.objects.active if context.view_layer else None
        if active is None:
            _speak_3d("Нет выбранного объекта для удаления", 1)
            return {'FINISHED'}
        name = active.name
        disp = _obj_display_name(active)
        if _state["grabbed_name"] == name:
            _state["grabbed_name"] = ""
        active.select_set(True)
        bpy.ops.object.delete(use_global=False, confirm=False)
        _speak_3d(f"Удалён объект: {disp}", 1)
        return {'FINISHED'}


class ACCESS_OT_frame_step(bpy.types.Operator):
    bl_idname = "view3d.access_frame_step"
    bl_label = "Шаг по кадрам анимации"

    delta: bpy.props.IntProperty(default=1)

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0 or not _is_view3d_context(context):
            return {'PASS_THROUGH'}
        scn = context.scene
        new_f = max(scn.frame_start, min(scn.frame_end, scn.frame_current + self.delta))
        scn.frame_set(new_f)
        msg = f"Кадр {scn.frame_current} из {scn.frame_end}"
        active = context.view_layer.objects.active if context.view_layer else None
        if active is not None:
            loc = active.location
            msg += f". {_obj_display_name(active)}: X {_fmt_num(loc.x)}, Y {_fmt_num(loc.y)}, Z {_fmt_num(loc.z)}"
        _speak_3d(msg, 1)
        return {'FINISHED'}


class ACCESS_OT_toggle_edit_mode(bpy.types.Operator):
    bl_idname = "view3d.access_toggle_edit_mode"
    bl_label = "Переключить режим объекта и редактирования"

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0 or not _is_view3d_context(context):
            return {'PASS_THROUGH'}
        active = context.view_layer.objects.active if context.view_layer else None
        if active is None or active.type not in ('MESH', 'CURVE', 'SURFACE', 'META', 'FONT', 'ARMATURE', 'LATTICE'):
            return {'PASS_THROUGH'}
        try:
            _state["edit_grab_active"] = False
            _state["edit_auto_grabbed"] = False
            _state["edit_explicit_sel"] = False
            _state["sculpt_brush_down"] = False
            _state["sculpt_last_pt"] = None
            _state["suppress_mode_watch_once"] = True
            bpy.ops.object.editmode_toggle()
            disp = _obj_display_name(active)
            if context.mode == 'OBJECT':
                context.view_layer.update()
                dim = active.dimensions
                _speak_3d(
                    f"Объектный режим: {disp}, размер {_fmt_num(dim.x)} на {_fmt_num(dim.y)} на {_fmt_num(dim.z)} м",
                    1,
                )
            elif context.mode == 'EDIT_MESH' and active.type == 'MESH' and active.data:
                bm = bmesh.from_edit_mesh(active.data)
                bm.verts.ensure_lookup_table()
                bm.edges.ensure_lookup_table()
                bm.faces.ensure_lookup_table()
                sm = context.tool_settings.mesh_select_mode[:]
                sm_ru = "Режим граней (3)" if sm[2] else ("Режим рёбер (2)" if sm[1] else "Режим вершин (1)")
                _speak_3d(
                    f"Режим редактирования: {disp}. {sm_ru} (1 — вершины, 2 — рёбра, 3 — грани, E — захват элемента под курсором, Пробел — выделить несколько)",
                    1,
                )
            else:
                _speak_3d(f"Режим редактирования: {disp}. Нажмите Tab для возврата в Объектный режим", 1)
            return {'FINISHED'}
        except Exception:
            _state["suppress_mode_watch_once"] = False
            return {'PASS_THROUGH'}


class ACCESS_OT_escape_scene(bpy.types.Operator):
    bl_idname = "view3d.access_escape_scene"
    bl_label = "Выход в 3D-сцену"

    def execute(self, context):
        if not _is_view3d_context(context):
            return {'PASS_THROUGH'}
        if _state.get("edit_grab_active"):
            _state["edit_grab_active"] = False
            active = context.view_layer.objects.active if context.view_layer else None
            if context.mode == 'EDIT_MESH' and active is not None and active.type == 'MESH' and active.data:
                bm = bmesh.from_edit_mesh(active.data)
                if _state.get("edit_auto_grabbed", False):
                    _clear_bmesh_selection(bm)
                    bmesh.update_edit_mesh(active.data)
                    _state["edit_auto_grabbed"] = False
                _sync_edit_mesh_to_object(context, active)
            _speak_3d("Захват элемента отпущен", 1)
        if _state.get("sculpt_brush_down"):
            _state["sculpt_brush_down"] = False
            _state["sculpt_last_pt"] = None
            _speak_3d("Кисть поднята", 1)
        if _state.get("grabbed_name"):
            _state["grabbed_name"] = ""
            _speak_3d("Захват отменён. 3D-сцена", 1)
        return {'PASS_THROUGH'}


class ACCESS_OT_edit_toggle_select(bpy.types.Operator):
    bl_idname = "view3d.access_edit_toggle_select"
    bl_label = "Выделить элемент меша или сделать мазок кистью"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0 or not _is_view3d_context(context):
            return {'PASS_THROUGH'}
        active = context.view_layer.objects.active if context.view_layer else None
        if active is None or active.type != 'MESH':
            return {'PASS_THROUGH'}
        cur = context.scene.cursor.location.copy()
        mw = active.matrix_world

        if context.mode == 'EDIT_MESH':
            bm = bmesh.from_edit_mesh(active.data)
            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            bm.faces.ensure_lookup_table()
            kind_code, kind_nom, _, _, elems, elem_pos = _get_edit_mode_spec(context, bm, mw)
            if kind_code is None or not elems:
                return {'PASS_THROUGH'}

            # If this is the very first manual Space toggle while Blender's default select-all is still sitting untouched,
            # clear the unrequested select-all first so pressing Space on Face 2 selects JUST Face 2!
            if not _state.get("edit_explicit_sel", False) and all(el.select for el in elems) and len(elems) > 1:
                _clear_bmesh_selection(bm)

            target_el = min(elems, key=lambda el: (elem_pos(el) - cur).length)
            new_sel_state = not target_el.select
            target_el.select_set(new_sel_state)
            bm.select_flush_mode()
            bmesh.update_edit_mesh(active.data)

            total_sel = sum(1 for el in elems if el.select)
            _state["edit_explicit_sel"] = (total_sel > 0)
            _state["edit_auto_grabbed"] = False

            if kind_code in ("VERT", "FACE"):
                st_word = "выделена" if target_el.select else "снято выделение"
            else:
                st_word = "выделено" if target_el.select else "снято выделение"
            _speak_3d(f"{kind_nom} {target_el.index + 1}: {st_word}. Всего выделено: {total_sel}", 1)
            return {'FINISHED'}

        if context.mode == 'SCULPT':
            mw_inv = mw.inverted_safe()
            ok, loc_l, norm_l, _ = active.closest_point_on_mesh(mw_inv @ cur)
            if not ok:
                return {'PASS_THROUGH'}
            surf_w = mw @ loc_l
            norm_w = (mw.to_3x3() @ norm_l).normalized()
            ok_st, disp, err_msg = _apply_sculpt_stroke_world(context, active, [surf_w], norm_w)
            if err_msg:
                _speak_3d(err_msg, 1)
                return {'FINISHED'}
            ok_post, loc_post, _, _ = active.closest_point_on_mesh(mw_inv @ surf_w)
            if ok_post:
                surf_w = mw @ loc_post
            context.scene.cursor.location = mathutils.Vector((round(surf_w.x, 10), round(surf_w.y, 10), round(surf_w.z, 10)))
            _sync_viewport(context)
            bname, _, _, _ = _get_sculpt_brush_info(context)
            disp_txt = f", сдвиг рельефа {_format_step_human(disp)}" if (ok_st and disp > 1e-6) else ""
            _speak_3d(
                f"Точечный мазок {bname} в X {_fmt_num(surf_w.x)}, Y {_fmt_num(surf_w.y)}, Z {_fmt_num(surf_w.z)}{disp_txt}",
                1,
            )
            return {'FINISHED'}

        return {'PASS_THROUGH'}


class ACCESS_OT_set_label(bpy.types.Operator):
    bl_idname = "view3d.access_set_label"
    bl_label = "Задать метку объекта или выделенной части"
    bl_options = {'REGISTER', 'UNDO'}

    label_text: bpy.props.StringProperty(name="Метка", default="")
    read_only: bpy.props.BoolProperty(name="Только чтение", default=False)

    def draw(self, context):
        layout = self.layout
        layout.activate_init = True
        layout.prop(self, "label_text", text="Метка")

    def invoke(self, context, event):
        if _is_popup_open() or _get_zone() != 0 or not _is_view3d_context(context):
            return {'PASS_THROUGH'}
        active = context.view_layer.objects.active if context.view_layer else None
        if self.read_only:
            parts_info = []
            if active is not None:
                obj_lbl = str(active.get("access_label", "")).strip()
                if obj_lbl:
                    parts_info.append(f"Активный объект: {obj_lbl} ({active.name})")
                else:
                    parts_info.append(f"Активный объект: {active.name} (без метки)")
                if active.type == 'MESH' and len(active.vertex_groups) > 0:
                    vg_names = [vg.name for vg in active.vertex_groups]
                    parts_info.append("Метки частей: " + ", ".join(vg_names))
            scene_labeled = []
            if context.scene:
                for o in context.scene.objects:
                    lbl = str(o.get("access_label", "")).strip()
                    if lbl:
                        scene_labeled.append(f"{lbl} ({o.name})")
            if scene_labeled:
                parts_info.append("Помеченные объекты сцены: " + ", ".join(scene_labeled))
            elif not parts_info:
                parts_info.append("В сцене нет помеченных объектов. Нажмите L, чтобы задать метку")
            _speak_3d(". ".join(parts_info), 1)
            return {'FINISHED'}
        if active is None:
            _speak_3d("Нет выбранного объекта для метки", 1)
            return {'FINISHED'}

        def _auto_focus_label_box():
            if _bridge is not None:
                try:
                    _bridge.ActivateZoneButtonBySubstring(5, "Метка".encode('utf-8'))
                except Exception:
                    pass
            return None

        if context.mode == 'EDIT_MESH' and active.type == 'MESH':
            vg = active.vertex_groups.active
            if not self.properties.is_property_set("label_text"):
                self.label_text = vg.name if vg is not None else ""
            _speak_3d(
                f"Метка выделенной части для {active.name}. Введите название части (например, Ручка или Уступ) и нажмите Enter; пустое поле удаляет активную группу",
                1,
            )
            bpy.app.timers.register(_auto_focus_label_box, first_interval=0.06)
            return context.window_manager.invoke_props_dialog(self, width=360)
        if not self.properties.is_property_set("label_text"):
            self.label_text = str(active.get("access_label", ""))
        _speak_3d(
            f"Метка для {active.name}. Введите текст и нажмите Enter, пустое поле удаляет метку",
            1,
        )
        bpy.app.timers.register(_auto_focus_label_box, first_interval=0.06)
        return context.window_manager.invoke_props_dialog(self, width=360)

    def execute(self, context):
        active = context.view_layer.objects.active if context.view_layer else None
        if active is None:
            _speak_3d("Нет выбранного объекта", 1)
            return {'CANCELLED'}
        val = self.label_text.strip()
        if context.mode == 'EDIT_MESH' and active.type == 'MESH':
            bm = bmesh.from_edit_mesh(active.data)
            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            bm.faces.ensure_lookup_table()
            sel_verts = [v for v in bm.verts if v.select]
            if not val:
                vg = active.vertex_groups.active
                if vg is not None:
                    vname = vg.name
                    active.vertex_groups.remove(vg)
                    _sync_edit_mesh_to_object(context, active)
                    _speak_3d(f"Удалена метка части «{vname}» для {active.name}", 1)
                else:
                    _speak_3d("Нет активной метки части для удаления", 1)
                return {'FINISHED'}
            if not (_state.get("edit_explicit_sel", False) and sel_verts):
                _, _, _, _, elems, elem_pos = _get_edit_mode_spec(context, bm, active.matrix_world)
                if elems:
                    cur = context.scene.cursor.location
                    nearest_el = min(elems, key=lambda el: (elem_pos(el) - cur).length)
                    sel_verts = list(nearest_el.verts) if hasattr(nearest_el, "verts") else [nearest_el]
            if not sel_verts:
                _speak_3d("В меше нет вершин для назначения метки части", 1)
                return {'CANCELLED'}
            vert_indices = [v.index for v in sel_verts]
            vg = active.vertex_groups.get(val)
            if vg is None:
                vg = active.vertex_groups.new(name=val)
            active.vertex_groups.active_index = vg.index
            bm = bmesh.from_edit_mesh(active.data)
            dvert_lay = bm.verts.layers.deform.verify()
            bm.verts.ensure_lookup_table()
            for vi in vert_indices:
                if 0 <= vi < len(bm.verts):
                    bm.verts[vi][dvert_lay][vg.index] = 1.0
            _sync_edit_mesh_to_object(context, active)
            _speak_3d(f"Сохранена метка части «{val}» ({len(vert_indices)} вершин) для {active.name}. Проверить метки: Alt+L или V", 1)
            return {'FINISHED'}
        if val:
            sel_objs = [o for o in context.selected_objects] if hasattr(context, "selected_objects") and context.selected_objects else [active]
            if active not in sel_objs:
                sel_objs.append(active)
            for o in sel_objs:
                o["access_label"] = val
                o.show_name = True
            if len(sel_objs) > 1:
                _speak_3d(f"Сохранена метка «{val}» для {len(sel_objs)} выделенных объектов. Проверить метки: Alt+L", 1)
            else:
                _speak_3d(f"Сохранена метка «{val}» для объекта {active.name}. Проверить метки: Alt+L", 1)
        else:
            if "access_label" in active:
                del active["access_label"]
            _speak_3d(f"Метка удалена для {active.name}", 1)
        return {'FINISHED'}
