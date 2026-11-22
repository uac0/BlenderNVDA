import os
import sys
import bpy
import bmesh

_startup_dir = os.path.dirname(os.path.abspath(__file__))
if _startup_dir not in sys.path:
    sys.path.insert(0, _startup_dir)

from nvda_modules.bridge import (
    _dir,
    _nvda,
    _dll_path,
    _bridge,
    _speak_3d,
    _get_zone,
    _set_zone,
    _is_popup_open,
    _STEP_PRESETS,
    _state,
    _TYPE_NAMES_RU,
    _fmt_num,
    _format_step_human,
    _world_bbox,
    _obj_display_name,
    _is_view3d_context,
    _sync_viewport,
    _get_grabbed_obj,
    _check_contacts,
    _view_forward_right,
)
from nvda_modules.camera_light import (
    _dir_vec_ru,
    _ray_dir_ru,
    _frame_pos_ru,
    _face_side_ru,
    _select_camera,
    _camera_cone_report,
    _is_obj_visible_in_camera_cone,
    _span_interval_ru,
    _raycast_light_forward,
    _lights_shadow_report,
    _collect_light_rays,
    _object_light_camera_report,
    _object_under_cursor_or_active,
    ACCESS_OT_camera_light_summary,
    ACCESS_OT_render_frame,
)
from nvda_modules.nav_3d import (
    ACCESS_OT_step_3d,
    ACCESS_OT_change_step,
    ACCESS_OT_coords_info,
    ACCESS_OT_toggle_grab,
    ACCESS_OT_rotate_or_look,
    ACCESS_OT_radar_scan,
    ACCESS_OT_jump_to_object,
    ACCESS_OT_bounds_from_to,
    ACCESS_OT_delete_active,
    ACCESS_OT_frame_step,
    ACCESS_OT_toggle_edit_mode,
    ACCESS_OT_escape_scene,
    ACCESS_OT_edit_toggle_select,
    ACCESS_OT_set_label,
)
from nvda_modules.shape_scanner import (
    _euler_genus_components,
    _count_boundary_loops,
    _analyze_special_object,
    _analyze_wire_bmesh,
    _analyze_mesh_object,
    ACCESS_OT_scan_shape,
)
from nvda_modules.workspaces_ui import (
    _PROP_TAB_NAMES_RU,
    _find_properties_space,
    ACCESS_OT_switch_workspace,
    ACCESS_OT_switch_prop_tab,
    ACCESS_OT_workspace_menu,
)
import nvda_modules

_CLASSES = (
    ACCESS_OT_step_3d,
    ACCESS_OT_change_step,
    ACCESS_OT_coords_info,
    ACCESS_OT_toggle_grab,
    ACCESS_OT_rotate_or_look,
    ACCESS_OT_radar_scan,
    ACCESS_OT_jump_to_object,
    ACCESS_OT_bounds_from_to,
    ACCESS_OT_delete_active,
    ACCESS_OT_frame_step,
    ACCESS_OT_toggle_edit_mode,
    ACCESS_OT_escape_scene,
    ACCESS_OT_edit_toggle_select,
    ACCESS_OT_set_label,
    ACCESS_OT_camera_light_summary,
    ACCESS_OT_render_frame,
    ACCESS_OT_scan_shape,
    ACCESS_OT_switch_workspace,
    ACCESS_OT_switch_prop_tab,
    ACCESS_OT_workspace_menu,
)

_addon_keymaps = []

def _bind_step_keys_to_keymap(km):
    for key_dec in ('LEFT_BRACKET', 'MINUS'):
        kmi = km.keymap_items.new(ACCESS_OT_change_step.bl_idname, key_dec, 'PRESS', shift=False)
        kmi.properties.increase = False
        kmi.properties.custom_dialog = False
        _addon_keymaps.append((km, kmi))
    for key_inc in ('RIGHT_BRACKET', 'EQUAL'):
        kmi = km.keymap_items.new(ACCESS_OT_change_step.bl_idname, key_inc, 'PRESS', shift=False)
        kmi.properties.increase = True
        kmi.properties.custom_dialog = False
        _addon_keymaps.append((km, kmi))
    for key_custom in ('N', 'LEFT_BRACKET', 'RIGHT_BRACKET', 'MINUS', 'EQUAL'):
        kmi_cd = km.keymap_items.new(ACCESS_OT_change_step.bl_idname, key_custom, 'PRESS', shift=True)
        kmi_cd.properties.custom_dialog = True
        _addon_keymaps.append((km, kmi_cd))

def _bind_access_keys_to_keymap(km):
    def add_step(key, direction, shift=False):
        kmi = km.keymap_items.new(ACCESS_OT_step_3d.bl_idname, key, 'PRESS', shift=shift)
        kmi.properties.direction = direction
        kmi.properties.fine = shift
        _addon_keymaps.append((km, kmi))

    for sh in (False, True):
        add_step('UP_ARROW', 'FORWARD', sh)
        add_step('DOWN_ARROW', 'BACK', sh)
        add_step('LEFT_ARROW', 'LEFT', sh)
        add_step('RIGHT_ARROW', 'RIGHT', sh)
        add_step('PAGE_UP', 'UP', sh)
        add_step('PAGE_DOWN', 'DOWN', sh)

    _bind_step_keys_to_keymap(km)

    kmi_space = km.keymap_items.new(ACCESS_OT_edit_toggle_select.bl_idname, 'SPACE', 'PRESS')
    _addon_keymaps.append((km, kmi_space))

    kmi_c = km.keymap_items.new(ACCESS_OT_coords_info.bl_idname, 'C', 'PRESS')
    _addon_keymaps.append((km, kmi_c))

    for sh in (False, True):
        kmi_e = km.keymap_items.new(ACCESS_OT_toggle_grab.bl_idname, 'E', 'PRESS', shift=sh)
        kmi_e.properties.extrude_new = sh
        _addon_keymaps.append((km, kmi_e))

    kmi_f1 = km.keymap_items.new(ACCESS_OT_radar_scan.bl_idname, 'F', 'PRESS', shift=False)
    kmi_f1.properties.open_list = False
    kmi_f2 = km.keymap_items.new(ACCESS_OT_radar_scan.bl_idname, 'F', 'PRESS', shift=True)
    kmi_f2.properties.open_list = True
    _addon_keymaps.extend([(km, kmi_f1), (km, kmi_f2)])

    for sh in (False, True):
        for k, act in (('LEFT_ARROW', 'YAW_LEFT'), ('RIGHT_ARROW', 'YAW_RIGHT'), ('UP_ARROW', 'PITCH_UP'), ('DOWN_ARROW', 'PITCH_DOWN')):
            kmi = km.keymap_items.new(ACCESS_OT_rotate_or_look.bl_idname, k, 'PRESS', alt=True, shift=sh)
            kmi.properties.action = act
            kmi.properties.scale_mode = sh
            _addon_keymaps.append((km, kmi))

    kmi_l = km.keymap_items.new(ACCESS_OT_set_label.bl_idname, 'L', 'PRESS', shift=False, alt=False)
    kmi_l.properties.read_only = False
    _addon_keymaps.append((km, kmi_l))
    kmi_l_alt = km.keymap_items.new(ACCESS_OT_set_label.bl_idname, 'L', 'PRESS', shift=False, alt=True)
    kmi_l_alt.properties.read_only = True
    _addon_keymaps.append((km, kmi_l_alt))

    for sh in (False, True):
        kmi_j = km.keymap_items.new(ACCESS_OT_camera_light_summary.bl_idname, 'J', 'PRESS', shift=sh)
        kmi_j.properties.detailed = sh
        _addon_keymaps.append((km, kmi_j))

        kmi_f10 = km.keymap_items.new(ACCESS_OT_render_frame.bl_idname, 'F10', 'PRESS', shift=sh)
        kmi_f10.properties.align_to_view = sh
        _addon_keymaps.append((km, kmi_f10))

        kmi_p = km.keymap_items.new(ACCESS_OT_workspace_menu.bl_idname, 'P', 'PRESS', shift=sh)
        kmi_p.properties.from_shift = sh
        _addon_keymaps.append((km, kmi_p))

        kmi_v = km.keymap_items.new(ACCESS_OT_scan_shape.bl_idname, 'V', 'PRESS', shift=sh)
        kmi_v.properties.globe_mode = sh
        _addon_keymaps.append((km, kmi_v))

    kmi_n = km.keymap_items.new(ACCESS_OT_bounds_from_to.bl_idname, 'N', 'PRESS')
    _addon_keymaps.append((km, kmi_n))

    kmi_del = km.keymap_items.new(ACCESS_OT_delete_active.bl_idname, 'DEL', 'PRESS')
    _addon_keymaps.append((km, kmi_del))

    for sh, step_f in ((False, 1), (True, 10)):
        kmi_prev = km.keymap_items.new(ACCESS_OT_frame_step.bl_idname, 'COMMA', 'PRESS', shift=sh)
        kmi_prev.properties.delta = -step_f
        kmi_next = km.keymap_items.new(ACCESS_OT_frame_step.bl_idname, 'PERIOD', 'PRESS', shift=sh)
        kmi_next.properties.delta = step_f
        _addon_keymaps.extend([(km, kmi_prev), (km, kmi_next)])

    kmi_tab = km.keymap_items.new(ACCESS_OT_toggle_edit_mode.bl_idname, 'TAB', 'PRESS')
    _addon_keymaps.append((km, kmi_tab))

    kmi_esc = km.keymap_items.new(ACCESS_OT_escape_scene.bl_idname, 'ESC', 'PRESS')
    _addon_keymaps.append((km, kmi_esc))

_MODE_NAMES_RU = {
    'OBJECT': 'Режим объекта',
    'EDIT_MESH': 'Режим редактирования меша',
    'EDIT_CURVE': 'Режим редактирования кривой',
    'EDIT_SURFACE': 'Режим редактирования поверхности',
    'EDIT_TEXT': 'Режим редактирования текста',
    'EDIT_ARMATURE': 'Режим редактирования скелета',
    'EDIT_METABALL': 'Режим редактирования метасферы',
    'EDIT_LATTICE': 'Режим редактирования решётки',
    'POSE': 'Режим позы скелета',
    'SCULPT': 'Режим скульптинга (лепка)',
    'PAINT_WEIGHT': 'Рисование весов',
    'PAINT_VERTEX': 'Рисование по вершинам',
    'PAINT_TEXTURE': 'Рисование текстур',
    'PARTICLE': 'Режим частиц',
}

_last_watched_mode = [None]
_last_watched_sel_mode = [None]

def _watch_native_modes():
    try:
        ctx = bpy.context
        if not ctx or not getattr(ctx, "scene", None):
            return 0.15
        cur_mode = getattr(ctx, "mode", None)
        if cur_mode and _last_watched_mode[0] is not None and cur_mode != _last_watched_mode[0]:
            _state["edit_grab_active"] = False
            mode_ru = _MODE_NAMES_RU.get(cur_mode, cur_mode)
            active = ctx.view_layer.objects.active if getattr(ctx, "view_layer", None) else None
            obj_str = f": {_obj_display_name(active)}" if active else ""
            if cur_mode == 'EDIT_MESH':
                ts = getattr(ctx, "tool_settings", None)
                sm = tuple(ts.mesh_select_mode[:]) if ts else (True, False, False)
                _last_watched_sel_mode[0] = sm
                sm_ru = "Режим граней (3)" if sm[2] else ("Режим рёбер (2)" if sm[1] else "Режим вершин (1)")
                _speak_3d(f"{mode_ru}{obj_str}. {sm_ru}. Шаг: {_format_step_human(_state['step_size'])}", 1)
            else:
                _speak_3d(f"{mode_ru}{obj_str}. Шаг: {_format_step_human(_state['step_size'])}", 1)
        _last_watched_mode[0] = cur_mode

        if cur_mode == 'EDIT_MESH':
            ts = getattr(ctx, "tool_settings", None)
            if ts:
                sm = tuple(ts.mesh_select_mode[:])
                if _last_watched_sel_mode[0] is not None and sm != _last_watched_sel_mode[0]:
                    active = ctx.view_layer.objects.active if getattr(ctx, "view_layer", None) else None
                    counts = ""
                    if active and active.type == 'MESH' and active.data:
                        bm = bmesh.from_edit_mesh(active.data)
                        if sm[2]:
                            sel_f = [f.index + 1 for f in bm.faces if f.select]
                            sel_txt = f", выбрана грань {sel_f[0]} (всего выделено: {len(sel_f)})" if sel_f else ", ничего не выделено"
                            counts = f" (всего граней: {len(bm.faces)}{sel_txt})"
                        elif sm[1]:
                            sel_e = [e.index + 1 for e in bm.edges if e.select]
                            sel_txt = f", выбрано ребро {sel_e[0]} (всего выделено: {len(sel_e)})" if sel_e else ", ничего не выделено"
                            counts = f" (всего рёбер: {len(bm.edges)}{sel_txt})"
                        else:
                            sel_v = [v.index + 1 for v in bm.verts if v.select]
                            sel_txt = f", выбрана вершина {sel_v[0]} (всего выделено: {len(sel_v)})" if sel_v else ", ничего не выделено"
                            counts = f" (всего вершин: {len(bm.verts)}{sel_txt})"
                    sm_ru = "Режим граней" if sm[2] else ("Режим рёбер" if sm[1] else "Режим вершин")
                    _speak_3d(f"{sm_ru}{counts}", 1)
                _last_watched_sel_mode[0] = sm
    except Exception:
        pass
    return 0.15

def _ensure_addon_keymaps(wm):
    kc_addon = wm.keyconfigs.addon if wm else None
    if not kc_addon:
        return
    for km_name, sp_type in (('3D View', 'VIEW_3D'), ('Object Mode', 'EMPTY'), ('Mesh', 'EMPTY'), ('Sculpt', 'EMPTY')):
        km_target = kc_addon.keymaps.get(km_name) or kc_addon.keymaps.new(name=km_name, space_type=sp_type)
        _bind_access_keys_to_keymap(km_target)
    for km_name, sp_type in (
        ('Curve', 'EMPTY'), ('Armature', 'EMPTY'), ('Pose', 'EMPTY'),
        ('Weight Paint', 'EMPTY'), ('Vertex Paint', 'EMPTY'), ('Image Paint', 'EMPTY')
    ):
        km_target = kc_addon.keymaps.get(km_name) or kc_addon.keymaps.new(name=km_name, space_type=sp_type)
        _bind_step_keys_to_keymap(km_target)

def _disable_conflicting_frame_arrows():
    try:
        wm = bpy.context.window_manager
        if not wm:
            return None
        if not _addon_keymaps:
            _ensure_addon_keymaps(wm)
        for kc in (wm.keyconfigs.default, wm.keyconfigs.user, wm.keyconfigs.active):
            if not kc:
                continue
            frames_km = kc.keymaps.get('Frames')
            if frames_km:
                for kmi in frames_km.keymap_items:
                    if kmi.type in ('LEFT_ARROW', 'RIGHT_ARROW', 'UP_ARROW', 'DOWN_ARROW'):
                        kmi.active = False
        if _bridge is not None:
            _bridge.CenterMouseInView3D()
    except Exception:
        pass
    return None

def register():
    try:
        for cls in _CLASSES:
            bpy.utils.register_class(cls)
        wm = bpy.context.window_manager
        _ensure_addon_keymaps(wm)
        bpy.app.timers.register(_disable_conflicting_frame_arrows, first_interval=0.3)
        bpy.app.timers.register(_watch_native_modes, first_interval=0.4)
    except Exception:
        pass

def unregister():
    for km, kmi in _addon_keymaps:
        try:
            km.keymap_items.remove(kmi)
        except Exception:
            pass
    _addon_keymaps.clear()
    for cls in reversed(_CLASSES):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass
