import os
import bpy
import mathutils
from bpy_extras import view3d_utils

from .bridge import (
    _fmt_num,
    _format_step_human,
    _get_zone,
    _is_popup_open,
    _is_view3d_context,
    _speak_3d,
    _state,
)

_cached_essential_brushes = None


def _get_essential_sculpt_brushes():
    global _cached_essential_brushes
    if _cached_essential_brushes is not None:
        return _cached_essential_brushes
    names = []
    try:
        ess_path = os.path.join(
            os.path.dirname(bpy.app.binary_path),
            f"{bpy.app.version[0]}.{bpy.app.version[1]}",
            "datafiles",
            "assets",
            "brushes",
            "essentials_brushes-mesh_sculpt.blend",
        )
        if os.path.isfile(ess_path):
            with bpy.data.libraries.load(ess_path, assets_only=True) as (data_from, _):
                names = sorted(str(b) for b in data_from.brushes)
    except Exception:
        names = []
    _cached_essential_brushes = names
    return names


def _get_sculpt_brush_info(context):
    ts = getattr(context, "tool_settings", None)
    sc = getattr(ts, "sculpt", None) if ts else None
    if sc is None:
        return ("Draw", 0.5, 0.5, True)
    br = getattr(sc, "brush", None)
    ups = getattr(sc, "unified_paint_settings", None)
    bname = br.name if br is not None else "Draw"

    use_scene_unit = False
    rad_val = 0.5
    if ups is not None and getattr(ups, "use_unified_size", True):
        use_scene_unit = (getattr(ups, "use_locked_size", "VIEW") == "SCENE")
        rad_val = float(ups.unprojected_size) if use_scene_unit else float(ups.size)
    elif br is not None:
        use_scene_unit = (getattr(br, "use_locked_size", "VIEW") == "SCENE")
        rad_val = float(getattr(br, "unprojected_size", 0.5)) if use_scene_unit else float(getattr(br, "size", 50.0))

    if ups is not None and getattr(ups, "use_unified_strength", False):
        strength = float(ups.strength)
    elif br is not None:
        strength = float(getattr(br, "strength", 0.5))
    elif ups is not None:
        strength = float(ups.strength)
    else:
        strength = 0.5

    return (bname, rad_val, strength, use_scene_unit)


def _format_brush_summary(context):
    bname, rad_val, strength, use_scene = _get_sculpt_brush_info(context)
    rad_str = _format_step_human(rad_val) if use_scene else f"{int(round(rad_val))} пикс"
    str_pct = int(round(strength * 100.0))
    mode_ru = "вдавливание" if _state.get("sculpt_invert", False) else "наращивание"
    return f"кисть {bname} ({mode_ru}, радиус {rad_str}, сила {str_pct}%)"


def _adjust_sculpt_brush_param(context, adjust_strength, increase):
    ts = getattr(context, "tool_settings", None)
    sc = getattr(ts, "sculpt", None) if ts else None
    if sc is None:
        return "Настройки скульптинга недоступны"
    br = getattr(sc, "brush", None)
    ups = getattr(sc, "unified_paint_settings", None)

    if adjust_strength:
        delta = 0.1 if increase else -0.1
        if ups is not None and getattr(ups, "use_unified_strength", False):
            ups.strength = max(0.02, min(2.0, float(ups.strength) + delta))
            val = ups.strength
        elif br is not None:
            br.strength = max(0.02, min(2.0, float(br.strength) + delta))
            val = br.strength
        elif ups is not None:
            ups.use_unified_strength = True
            ups.strength = max(0.02, min(2.0, float(ups.strength) + delta))
            val = ups.strength
        else:
            val = 0.5
        return f"Сила кисти: {int(round(val * 100.0))}%"

    # Adjust native 3D scene radius in exact SI meters so brush size never depends on zoom level
    factor = 1.25 if increase else 0.8
    if ups is not None:
        if getattr(ups, "use_locked_size", "VIEW") != "SCENE":
            ups.use_locked_size = "SCENE"
            if float(ups.unprojected_size) <= 1e-6:
                ups.unprojected_size = max(0.05, _state["step_size"])
        ups.use_unified_size = True
        ups.unprojected_size = max(1e-5, min(100.0, float(ups.unprojected_size) * factor))
        new_r = float(ups.unprojected_size)
    elif br is not None:
        br.use_locked_size = "SCENE"
        br.unprojected_size = max(1e-5, min(100.0, float(br.unprojected_size) * factor))
        new_r = float(br.unprojected_size)
    else:
        new_r = 0.5
    return f"Радиус кисти: {_format_step_human(new_r)}"


def _ensure_valid_sculpt_brush(context, active, auto_fallback=False):
    ts = getattr(context, "tool_settings", None)
    sc = getattr(ts, "sculpt", None) if ts else None
    if sc is None:
        return (False, "Настройки скульптинга недоступны")

    if sc.brush is None:
        for rel_id in (
            "brushes/essentials_brushes-mesh_sculpt.blend/Brush/Draw",
            "brushes\\essentials_brushes-mesh_sculpt.blend\\Brush\\Draw",
        ):
            try:
                res = bpy.ops.brush.asset_activate(
                    asset_library_type='ESSENTIALS',
                    asset_library_identifier='',
                    relative_asset_identifier=rel_id,
                )
                if 'FINISHED' in res:
                    break
            except Exception:
                pass

    br = sc.brush
    if br is None:
        return (False, "Кисть скульптинга не выбрана. Нажмите Shift+Пробел для выбора кисти")

    btype = getattr(br, "sculpt_brush_type", "")
    has_multires = bool(active and any(m.type == 'MULTIRES' for m in getattr(active, "modifiers", [])))
    if btype in ('DISPLACEMENT_ERASER', 'DISPLACEMENT_SMEAR') and not has_multires:
        if auto_fallback:
            for rel_id in (
                "brushes/essentials_brushes-mesh_sculpt.blend/Brush/Draw",
                "brushes\\essentials_brushes-mesh_sculpt.blend\\Brush\\Draw",
            ):
                try:
                    if 'FINISHED' in bpy.ops.brush.asset_activate(
                        asset_library_type='ESSENTIALS',
                        asset_library_identifier='',
                        relative_asset_identifier=rel_id,
                    ):
                        return (True, "")
                except Exception:
                    pass
        return (
            False,
            f"Кисть {br.name} предназначена только для модификатора Multires. "
            "Нажмите Shift+Пробел и выберите обычную кисть лепки, например Draw, Grab или Smooth",
        )

    has_color_attr = bool(active and active.type == 'MESH' and active.data and len(getattr(active.data, "color_attributes", [])) > 0)
    if btype in ('PAINT', 'SMEAR', 'BLUR') and not has_color_attr:
        if auto_fallback:
            for rel_id in (
                "brushes/essentials_brushes-mesh_sculpt.blend/Brush/Draw",
                "brushes\\essentials_brushes-mesh_sculpt.blend\\Brush\\Draw",
            ):
                try:
                    if 'FINISHED' in bpy.ops.brush.asset_activate(
                        asset_library_type='ESSENTIALS',
                        asset_library_identifier='',
                        relative_asset_identifier=rel_id,
                    ):
                        return (True, "")
                except Exception:
                    pass
        return (
            False,
            f"Кисть {br.name} рисует цветом и требует цветовой атрибут меша. "
            "Выберите кисть лепки рельефа через Shift+Пробел",
        )

    if btype == 'SCENE_PROJECT':
        return (False, "Инструмент Scene Project работает только проекцией, выберите кисть лепки через Shift+Пробел")

    return (True, "")


def _apply_sculpt_stroke_world(context, active, pts_world, norm_w):
    if not pts_world or active is None or active.type != 'MESH':
        return (False, 0.0, "")

    valid_br, err_msg = _ensure_valid_sculpt_brush(context, active, auto_fallback=False)
    if not valid_br:
        return (False, 0.0, err_msg)

    win = context.window or (context.window_manager.windows[0] if context.window_manager.windows else None)
    scr = win.screen if win else getattr(context, "screen", None)
    area = next((a for a in scr.areas if a.type == 'VIEW_3D'), None) if scr else None
    region = next((r for r in area.regions if r.type == 'WINDOW'), None) if area else None
    sp = area.spaces.active if area else None
    rv3d = sp.region_3d if sp else None
    if not (win and scr and area and region and sp and rv3d):
        return (False, 0.0, "")

    if bpy.app.background:
        # Headless background mode has no GPU context or undo stack initialized for viewport PBVH raycasts
        return (False, 0.0, "")

    _, rad_val, _, use_scene = _get_sculpt_brush_info(context)
    mw = active.matrix_world
    mw_inv = mw.inverted_safe()

    # Orient viewport camera straight toward the stroke start along -norm_w so PBVH raycast hits unoccluded
    n_dir = norm_w.normalized() if norm_w.length > 1e-6 else mathutils.Vector((0.0, 0.0, 1.0))
    view_z = n_dir
    ref_up = mathutils.Vector((0.0, 0.0, 1.0)) if abs(view_z.z) < 0.92 else mathutils.Vector((0.0, 1.0, 0.0))
    view_x = ref_up.cross(view_z).normalized()
    view_y = view_z.cross(view_x).normalized()
    rot_mat = mathutils.Matrix((view_x, view_y, view_z)).transposed()

    p0_w = pts_world[0]
    prev_persp = rv3d.view_perspective
    rv3d.view_perspective = 'ORTHO'
    rv3d.view_location = p0_w.copy()
    rv3d.view_rotation = rot_mat.to_quaternion()
    span_est = max(rad_val * 4.0 if use_scene else 2.0, (pts_world[-1] - p0_w).length * 3.0, 1.0)
    rv3d.view_distance = span_est
    try:
        with context.temp_override(window=win, screen=scr, area=area, region=region, space_data=sp):
            bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=1)
    except Exception:
        pass

    # Ensure active brush exists (entering sculpt mode for the first time may lazy-load Default Draw)
    sc = context.tool_settings.sculpt
    if sc.brush is None:
        try:
            bpy.ops.brush.asset_activate(
                asset_library_type='ESSENTIALS',
                asset_library_identifier='',
                relative_asset_identifier='brushes/essentials_brushes-mesh_sculpt.blend/Brush/Draw',
            )
        except Exception:
            pass

    stroke_elems = []
    n_pts = len(pts_world)
    if n_pts == 1:
        sample_pts = [p0_w, p0_w]
    else:
        sample_pts = pts_world

    for idx, pw in enumerate(sample_pts):
        pt2d = view3d_utils.location_3d_to_region_2d(region, rv3d, pw)
        mx = float(pt2d.x) if pt2d is not None else float(region.width * 0.5)
        my = float(pt2d.y) if pt2d is not None else float(region.height * 0.5)
        loc_l = mw_inv @ pw
        stroke_elems.append({
            "name": f"nvda_s{idx}",
            "location": (float(loc_l.x), float(loc_l.y), float(loc_l.z)),
            "mouse": (mx, my),
            "mouse_event": (mx, my),
            "pressure": 1.0,
            "size": float(rad_val),
            "x_tilt": 0.0,
            "y_tilt": 0.0,
            "is_start": (idx == 0),
            "time": float(idx) * 0.04,
        })

    # Measure surface change around target point via evaluated mesh / closest point before & after
    ok_b, loc_b, _, _ = active.closest_point_on_mesh(mw_inv @ sample_pts[-1])
    before_w = (mw @ loc_b) if ok_b else sample_pts[-1].copy()

    stroke_mode = 'INVERT' if _state.get("sculpt_invert", False) else 'NORMAL'
    ok_exec = False
    try:
        with context.temp_override(window=win, screen=scr, area=area, region=region, space_data=sp):
            res = bpy.ops.sculpt.brush_stroke(stroke=stroke_elems, mode=stroke_mode)
            ok_exec = ('FINISHED' in res)
    except Exception:
        ok_exec = False
    finally:
        rv3d.view_perspective = prev_persp
        area.tag_redraw()

    context.view_layer.update()
    ok_a, loc_a, _, _ = active.closest_point_on_mesh(mw_inv @ sample_pts[-1])
    after_w = (mw @ loc_a) if ok_a else sample_pts[-1].copy()
    disp = (after_w - before_w).length
    return (ok_exec, disp, "")


class ACCESS_OT_sculpt_activate_brush(bpy.types.Operator):
    bl_idname = "view3d.access_sculpt_activate_brush"
    bl_label = "Выбрать родную кисть скульптинга"

    brush_name: bpy.props.StringProperty()
    from_essentials: bpy.props.BoolProperty(default=True)

    def execute(self, context):
        if context.mode != 'SCULPT':
            return {'CANCELLED'}
        rel_slash = f"brushes/essentials_brushes-mesh_sculpt.blend/Brush/{self.brush_name}"
        rel_bslash = f"brushes\\essentials_brushes-mesh_sculpt.blend\\Brush\\{self.brush_name}"
        activated = False
        if self.from_essentials:
            for rel_id in (rel_slash, rel_bslash):
                try:
                    res = bpy.ops.brush.asset_activate(
                        asset_library_type='ESSENTIALS',
                        asset_library_identifier='',
                        relative_asset_identifier=rel_id,
                    )
                    if 'FINISHED' in res:
                        activated = True
                        break
                except Exception:
                    pass
        if not activated:
            br = bpy.data.brushes.get(self.brush_name)
            if br is not None and context.tool_settings.sculpt:
                try:
                    context.tool_settings.sculpt.brush = br
                    activated = True
                except Exception:
                    pass
        if activated:
            _speak_3d(f"Выбрана {_format_brush_summary(context)}", 1)
            return {'FINISHED'}
        _speak_3d(f"Не удалось активировать кисть {self.brush_name}", 1)
        return {'CANCELLED'}


class ACCESS_OT_sculpt_action(bpy.types.Operator):
    bl_idname = "view3d.access_sculpt_action"
    bl_label = "Действие режима скульптинга"
    bl_options = {'REGISTER', 'UNDO'}

    action: bpy.props.StringProperty()

    def execute(self, context):
        if context.mode != 'SCULPT':
            return {'PASS_THROUGH'}
        sc = context.tool_settings.sculpt
        active = context.view_layer.objects.active

        if self.action == "TOGGLE_INVERT":
            _state["sculpt_invert"] = not _state.get("sculpt_invert", False)
            mode_ru = "Вдавливание (обратный мазок)" if _state["sculpt_invert"] else "Наращивание (обычный мазок)"
            _speak_3d(f"Режим мазка: {mode_ru}", 1)
            return {'FINISHED'}

        if self.action in ("SYM_X", "SYM_Y", "SYM_Z"):
            axis = self.action[-1].lower()
            attr = f"use_symmetry_{axis}"
            cur_val = bool(getattr(sc, attr, False))
            setattr(sc, attr, not cur_val)
            st_ru = "включена" if not cur_val else "выключена"
            _speak_3d(f"Симметрия скульптинга по оси {axis.upper()}: {st_ru}", 1)
            return {'FINISHED'}

        if self.action == "TOGGLE_DYNTOPO":
            try:
                bpy.ops.sculpt.dynamic_topology_toggle()
                on_now = bool(active and active.type == 'MESH' and getattr(active.data, "use_mirror_topology", None) is not None and getattr(context.sculpt_object, "use_dynamic_topology_sculpting", False))
                _speak_3d(f"Динамическая топология (Dyntopo): {'включена' if on_now else 'переключена'}", 1)
                return {'FINISHED'}
            except Exception as exc:
                _speak_3d(f"Не удалось переключить Dyntopo: {exc}", 1)
                return {'CANCELLED'}

        if self.action == "VOXEL_REMESH":
            if active is None or active.type != 'MESH':
                return {'CANCELLED'}
            try:
                if active.data.remesh_voxel_size <= 1e-5:
                    active.data.remesh_voxel_size = 0.05
                vsize = active.data.remesh_voxel_size
                if bpy.app.background:
                    bpy.ops.sculpt.sculptmode_toggle()
                    bpy.ops.object.voxel_remesh()
                    bpy.ops.sculpt.sculptmode_toggle()
                else:
                    bpy.ops.object.voxel_remesh()
                vcount = len(active.data.vertices)
                _speak_3d(
                    f"Выполнено воксельное перестроение сетки (шаг сетки {_format_step_human(vsize)}): теперь вершин {vcount}",
                    1,
                )
                return {'FINISHED'}
            except Exception as exc:
                _speak_3d(f"Не удалось выполнить воксельный ремеш: {exc}", 1)
                return {'CANCELLED'}

        return {'PASS_THROUGH'}


class ACCESS_OT_sculpt_brush_menu(bpy.types.Operator):
    bl_idname = "view3d.access_sculpt_brush_menu"
    bl_label = "Родные кисти и параметры скульптинга Blender"

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0 or not _is_view3d_context(context):
            return {'PASS_THROUGH'}
        if context.mode != 'SCULPT':
            return {'PASS_THROUGH'}

        sc = context.tool_settings.sculpt
        cur_brush = sc.brush.name if (sc and sc.brush) else ""
        inv_now = _state.get("sculpt_invert", False)
        sym_x = bool(getattr(sc, "use_symmetry_x", False))
        sym_y = bool(getattr(sc, "use_symmetry_y", False))
        sym_z = bool(getattr(sc, "use_symmetry_z", False))
        dyntopo_on = bool(getattr(context.sculpt_object, "use_dynamic_topology_sculpting", False))
        active = context.view_layer.objects.active
        vcount = len(active.data.vertices) if (active and active.type == 'MESH' and active.data) else 0
        ess_brushes = _get_essential_sculpt_brushes()
        local_brushes = [
            b.name for b in bpy.data.brushes
            if getattr(b, "use_paint_sculpt", False) and b.name not in ess_brushes
        ]

        def draw_menu(menu_self, _menu_ctx):
            layout = menu_self.layout
            layout.label(text=f"Сетка: вершин {vcount}. {_format_brush_summary(context)}")
            op_inv = layout.operator(
                ACCESS_OT_sculpt_action.bl_idname,
                text=f"Направление мазка: {'Вдавливание (INVERT)' if inv_now else 'Наращивание (NORMAL)'} [переключить]",
            )
            op_inv.action = "TOGGLE_INVERT"

            op_rem = layout.operator(
                ACCESS_OT_sculpt_action.bl_idname,
                text="Воксельный ремеш сетки (добавить плотность вершин для лепки, Ctrl+R)",
            )
            op_rem.action = "VOXEL_REMESH"

            op_dyn = layout.operator(
                ACCESS_OT_sculpt_action.bl_idname,
                text=f"Динамическая топология Dyntopo: {'включена' if dyntopo_on else 'выключена'}",
            )
            op_dyn.action = "TOGGLE_DYNTOPO"

            for ax, st_on in (("X", sym_x), ("Y", sym_y), ("Z", sym_z)):
                op_s = layout.operator(
                    ACCESS_OT_sculpt_action.bl_idname,
                    text=f"Симметрия по {ax}: {'включена' if st_on else 'выключена'}",
                )
                op_s.action = f"SYM_{ax}"

            layout.separator()
            layout.label(text="Основные родные кисти лепки:")
            priority_names = (
                "Draw", "Draw Sharp", "Clay", "Clay Strips", "Inflate/Deflate",
                "Blob", "Crease Sharp", "Smooth", "Flatten/Contrast", "Fill/Deepen",
                "Scrape/Fill", "Pinch/Magnify", "Grab", "Elastic Grab", "Snake Hook", "Mask",
            )
            shown = set()
            for bname in priority_names:
                if bname in ess_brushes:
                    shown.add(bname)
                    mark = " [выбрана]" if bname == cur_brush else ""
                    op_b = layout.operator(ACCESS_OT_sculpt_activate_brush.bl_idname, text=f"Кисть: {bname}{mark}")
                    op_b.brush_name = bname
                    op_b.from_essentials = True
            layout.separator()
            layout.label(text="Остальные родные кисти Blender:")
            for bname in ess_brushes:
                if bname in shown:
                    continue
                mark = " [выбрана]" if bname == cur_brush else ""
                m_note = " (только Multires)" if "Multires" in bname else ""
                op_b = layout.operator(ACCESS_OT_sculpt_activate_brush.bl_idname, text=f"Кисть: {bname}{m_note}{mark}")
                op_b.brush_name = bname
                op_b.from_essentials = True
            for bname in local_brushes:
                mark = " [выбрана]" if bname == cur_brush else ""
                op_b = layout.operator(ACCESS_OT_sculpt_activate_brush.bl_idname, text=f"Пользовательская кисть: {bname}{mark}")
                op_b.brush_name = bname
                op_b.from_essentials = False

        _speak_3d(
            "Меню родных кистей и настроек скульптинга. Стрелки Вверх и Вниз: выбор кисти или опции, Enter: применить",
            1,
        )
        context.window_manager.popup_menu(draw_menu, title="Скульптинг Blender", icon='SCULPTMODE_HLT')
        return {'FINISHED'}
