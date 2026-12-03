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
from nvda_modules.editors_2d import (
    ACCESS_OT_vse_nav,
    ACCESS_OT_vse_grab,
    ACCESS_OT_vse_split,
    ACCESS_OT_vse_delete,
    ACCESS_OT_vse_info,
    ACCESS_OT_node_nav,
    ACCESS_OT_node_link,
    ACCESS_OT_node_edit_socket,
    ACCESS_OT_node_delete,
    ACCESS_OT_node_info,
    ACCESS_OT_anim_nav,
    ACCESS_OT_anim_grab,
    ACCESS_OT_anim_delete,
    ACCESS_OT_anim_info,
)
from nvda_modules.nav_3d import (
    ACCESS_OT_step_3d,
    ACCESS_OT_edit_select_mode,
    ACCESS_OT_edit_select_all,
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
from nvda_modules.sculpt_tools import (
    _ensure_valid_sculpt_brush,
    _format_brush_summary,
    ACCESS_OT_sculpt_activate_brush,
    ACCESS_OT_sculpt_action,
    ACCESS_OT_sculpt_brush_menu,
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
    ACCESS_OT_switch_editor_space,
    ACCESS_OT_switch_workspace,
    ACCESS_OT_switch_prop_tab,
    ACCESS_OT_workspace_menu,
)
import nvda_modules

_CLASSES = (
    ACCESS_OT_step_3d,
    ACCESS_OT_edit_select_mode,
    ACCESS_OT_edit_select_all,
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
    ACCESS_OT_sculpt_activate_brush,
    ACCESS_OT_sculpt_action,
    ACCESS_OT_sculpt_brush_menu,
    ACCESS_OT_camera_light_summary,
    ACCESS_OT_render_frame,
    ACCESS_OT_scan_shape,
    ACCESS_OT_switch_editor_space,
    ACCESS_OT_switch_workspace,
    ACCESS_OT_switch_prop_tab,
    ACCESS_OT_workspace_menu,
    ACCESS_OT_vse_nav,
    ACCESS_OT_vse_grab,
    ACCESS_OT_vse_split,
    ACCESS_OT_vse_delete,
    ACCESS_OT_vse_info,
    ACCESS_OT_node_nav,
    ACCESS_OT_node_link,
    ACCESS_OT_node_edit_socket,
    ACCESS_OT_node_delete,
    ACCESS_OT_node_info,
    ACCESS_OT_anim_nav,
    ACCESS_OT_anim_grab,
    ACCESS_OT_anim_delete,
    ACCESS_OT_anim_info,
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

    for key_m, m_idx in (
        ('ONE', 0), ('TWO', 1), ('THREE', 2),
        ('NUMPAD_1', 0), ('NUMPAD_2', 1), ('NUMPAD_3', 2),
    ):
        kmi_sm = km.keymap_items.new(ACCESS_OT_edit_select_mode.bl_idname, key_m, 'PRESS')
        kmi_sm.properties.mode_idx = m_idx
        _addon_keymaps.append((km, kmi_sm))

    kmi_sa = km.keymap_items.new(ACCESS_OT_edit_select_all.bl_idname, 'A', 'PRESS', alt=False)
    kmi_sa.properties.deselect = False
    kmi_dsa = km.keymap_items.new(ACCESS_OT_edit_select_all.bl_idname, 'A', 'PRESS', alt=True)
    kmi_dsa.properties.deselect = True
    _addon_keymaps.extend([(km, kmi_sa), (km, kmi_dsa)])

    kmi_space = km.keymap_items.new(ACCESS_OT_edit_toggle_select.bl_idname, 'SPACE', 'PRESS', shift=False)
    _addon_keymaps.append((km, kmi_space))
    kmi_sh_space = km.keymap_items.new(ACCESS_OT_sculpt_brush_menu.bl_idname, 'SPACE', 'PRESS', shift=True)
    _addon_keymaps.append((km, kmi_sh_space))

    kmi_c = km.keymap_items.new(ACCESS_OT_coords_info.bl_idname, 'C', 'PRESS')
    _addon_keymaps.append((km, kmi_c))

    for sh in (False, True):
        kmi_e = km.keymap_items.new(ACCESS_OT_toggle_grab.bl_idname, 'E', 'PRESS', shift=sh)
        kmi_e.properties.extrude_new = sh
        _addon_keymaps.append((km, kmi_e))

    kmi_f1 = km.keymap_items.new(ACCESS_OT_radar_scan.bl_idname, 'F', 'PRESS', shift=False, alt=False)
    kmi_f1.properties.open_list = False
    kmi_f1.properties.lidar_360 = False
    kmi_f2 = km.keymap_items.new(ACCESS_OT_radar_scan.bl_idname, 'F', 'PRESS', shift=True, alt=False)
    kmi_f2.properties.open_list = True
    kmi_f2.properties.lidar_360 = False
    kmi_f360 = km.keymap_items.new(ACCESS_OT_radar_scan.bl_idname, 'F', 'PRESS', shift=False, alt=True)
    kmi_f360.properties.open_list = False
    kmi_f360.properties.lidar_360 = True
    _addon_keymaps.extend([(km, kmi_f1), (km, kmi_f2), (km, kmi_f360)])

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


def _bind_vse_keys(km):
    for sh in (False, True):
        for key, dir_s in (
            ('UP_ARROW', 'UP'), ('DOWN_ARROW', 'DOWN'),
            ('LEFT_ARROW', 'LEFT'), ('RIGHT_ARROW', 'RIGHT'),
            ('PAGE_UP', 'PAGE_UP'), ('PAGE_DOWN', 'PAGE_DOWN'),
        ):
            kmi = km.keymap_items.new(ACCESS_OT_vse_nav.bl_idname, key, 'PRESS', shift=sh)
            kmi.properties.direction = dir_s
            kmi.properties.coarse = sh
            _addon_keymaps.append((km, kmi))

    kmi_e = km.keymap_items.new(ACCESS_OT_vse_grab.bl_idname, 'E', 'PRESS')
    _addon_keymaps.append((km, kmi_e))

    for sh in (False, True):
        kmi_k = km.keymap_items.new(ACCESS_OT_vse_split.bl_idname, 'K', 'PRESS', shift=sh)
        kmi_k.properties.hard_cut = sh
        _addon_keymaps.append((km, kmi_k))

    kmi_del = km.keymap_items.new(ACCESS_OT_vse_delete.bl_idname, 'DEL', 'PRESS')
    _addon_keymaps.append((km, kmi_del))

    kmi_c = km.keymap_items.new(ACCESS_OT_vse_info.bl_idname, 'C', 'PRESS')
    _addon_keymaps.append((km, kmi_c))

    for sh in (False, True):
        kmi_j = km.keymap_items.new(ACCESS_OT_camera_light_summary.bl_idname, 'J', 'PRESS', shift=sh)
        kmi_j.properties.detailed = sh
        _addon_keymaps.append((km, kmi_j))

    kmi_p = km.keymap_items.new(ACCESS_OT_workspace_menu.bl_idname, 'P', 'PRESS', shift=True)
    kmi_p.properties.from_shift = True
    _addon_keymaps.append((km, kmi_p))


def _bind_node_keys(km):
    for key, dir_s in (
        ('UP_ARROW', 'UP'), ('DOWN_ARROW', 'DOWN'),
        ('LEFT_ARROW', 'LEFT'), ('RIGHT_ARROW', 'RIGHT'),
    ):
        kmi = km.keymap_items.new(ACCESS_OT_node_nav.bl_idname, key, 'PRESS')
        kmi.properties.direction = dir_s
        _addon_keymaps.append((km, kmi))

    for sh in (False, True):
        kmi_e = km.keymap_items.new(ACCESS_OT_node_link.bl_idname, 'E', 'PRESS', shift=sh)
        kmi_e.properties.disconnect = sh
        _addon_keymaps.append((km, kmi_e))

    kmi_ret = km.keymap_items.new(ACCESS_OT_node_edit_socket.bl_idname, 'RET', 'PRESS')
    _addon_keymaps.append((km, kmi_ret))

    kmi_del = km.keymap_items.new(ACCESS_OT_node_delete.bl_idname, 'DEL', 'PRESS')
    _addon_keymaps.append((km, kmi_del))

    kmi_c = km.keymap_items.new(ACCESS_OT_node_info.bl_idname, 'C', 'PRESS')
    _addon_keymaps.append((km, kmi_c))

    kmi_p = km.keymap_items.new(ACCESS_OT_workspace_menu.bl_idname, 'P', 'PRESS', shift=True)
    kmi_p.properties.from_shift = True
    _addon_keymaps.append((km, kmi_p))


def _bind_anim_keys(km):
    for sh in (False, True):
        for key, dir_s in (
            ('UP_ARROW', 'UP'), ('DOWN_ARROW', 'DOWN'),
            ('LEFT_ARROW', 'LEFT'), ('RIGHT_ARROW', 'RIGHT'),
        ):
            kmi = km.keymap_items.new(ACCESS_OT_anim_nav.bl_idname, key, 'PRESS', shift=sh)
            kmi.properties.direction = dir_s
            kmi.properties.fine = sh
            _addon_keymaps.append((km, kmi))

    kmi_e = km.keymap_items.new(ACCESS_OT_anim_grab.bl_idname, 'E', 'PRESS')
    _addon_keymaps.append((km, kmi_e))

    kmi_del = km.keymap_items.new(ACCESS_OT_anim_delete.bl_idname, 'DEL', 'PRESS')
    _addon_keymaps.append((km, kmi_del))

    kmi_c = km.keymap_items.new(ACCESS_OT_anim_info.bl_idname, 'C', 'PRESS')
    _addon_keymaps.append((km, kmi_c))

    for sh in (False, True):
        kmi_j = km.keymap_items.new(ACCESS_OT_camera_light_summary.bl_idname, 'J', 'PRESS', shift=sh)
        kmi_j.properties.detailed = sh
        _addon_keymaps.append((km, kmi_j))

    kmi_p = km.keymap_items.new(ACCESS_OT_workspace_menu.bl_idname, 'P', 'PRESS', shift=True)
    kmi_p.properties.from_shift = True
    _addon_keymaps.append((km, kmi_p))
    _bind_step_keys_to_keymap(km)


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
_last_watched_file_browser = [None, None]


def _format_file_size_ru(num_bytes):
    if num_bytes < 1024:
        return f"{num_bytes} Б"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024.0:.1f} КБ"
    if num_bytes < 1024 * 1024 * 1024:
        return f"{num_bytes / (1024.0 * 1024.0):.1f} МБ"
    return f"{num_bytes / (1024.0 * 1024.0 * 1024.0):.2f} ГБ"


def _watch_file_browser(ctx):
    wm = getattr(ctx, "window_manager", None)
    if not wm:
        return
    fb_space = None
    for win in wm.windows:
        scr = getattr(win, "screen", None)
        if not scr:
            continue
        for ar in scr.areas:
            if ar.type == 'FILE_BROWSER' and ar.spaces.active is not None:
                fb_space = ar.spaces.active
                break
        if fb_space is not None:
            break

    if fb_space is None or getattr(fb_space, "params", None) is None:
        _last_watched_file_browser[0] = None
        _last_watched_file_browser[1] = None
        return

    params = fb_space.params
    raw_dir = getattr(params, "directory", "")
    dir_str = raw_dir.decode('utf-8', 'replace') if isinstance(raw_dir, bytes) else str(raw_dir)
    dir_str = os.path.normpath(dir_str) if dir_str else ""
    raw_fn = getattr(params, "filename", "")
    fname = raw_fn.decode('utf-8', 'replace') if isinstance(raw_fn, bytes) else str(raw_fn)
    fname = fname.strip()
    title = str(getattr(params, "title", "")).strip()

    prev_dir, prev_fn = _last_watched_file_browser
    if dir_str != prev_dir:
        _last_watched_file_browser[0] = dir_str
        _last_watched_file_browser[1] = fname
        folder_lbl = os.path.basename(dir_str.rstrip("\\/")) or dir_str
        hdr = f"{title}. " if (title and prev_dir is None) else ""
        fn_tail = f". Выбрано: {fname}" if fname else ""
        _speak_3d(f"{hdr}Папка: {folder_lbl} ({dir_str}){fn_tail}", 1)
        return

    if fname != prev_fn:
        _last_watched_file_browser[1] = fname
        if not fname:
            return
        full_p = os.path.join(dir_str, fname) if dir_str else fname
        if os.path.isdir(full_p):
            _speak_3d(f"Папка: {fname}", 1)
        elif os.path.isfile(full_p):
            try:
                sz_txt = f" ({_format_file_size_ru(os.path.getsize(full_p))})"
            except Exception:
                sz_txt = ""
            _speak_3d(f"Файл: {fname}{sz_txt}", 1)
        else:
            _speak_3d(f"Имя файла: {fname}", 1)


def _watch_native_modes():
    try:
        ctx = bpy.context
        if not ctx or not getattr(ctx, "scene", None):
            return 0.12

        _watch_file_browser(ctx)

        cur_mode = getattr(ctx, "mode", None)
        if cur_mode and _last_watched_mode[0] is not None and cur_mode != _last_watched_mode[0]:
            _state["edit_grab_active"] = False
            _state["edit_auto_grabbed"] = False
            _state["edit_explicit_sel"] = False
            _state["sculpt_brush_down"] = False
            _state["sculpt_last_pt"] = None

            if _state.get("suppress_mode_watch_once", False):
                _state["suppress_mode_watch_once"] = False
                if cur_mode == 'EDIT_MESH':
                    ts = getattr(ctx, "tool_settings", None)
                    _last_watched_sel_mode[0] = tuple(ts.mesh_select_mode[:]) if ts else (True, False, False)
            else:
                mode_ru = _MODE_NAMES_RU.get(cur_mode, cur_mode)
                active = ctx.view_layer.objects.active if getattr(ctx, "view_layer", None) else None
                obj_str = f": {_obj_display_name(active)}" if active else ""
                if cur_mode == 'EDIT_MESH':
                    ts = getattr(ctx, "tool_settings", None)
                    sm = tuple(ts.mesh_select_mode[:]) if ts else (True, False, False)
                    _last_watched_sel_mode[0] = sm
                    sm_ru = "Режим граней (3)" if sm[2] else ("Режим рёбер (2)" if sm[1] else "Режим вершин (1)")
                    _speak_3d(f"{mode_ru}{obj_str}. {sm_ru}. Шаг: {_format_step_human(_state['step_size'])}", 1)
                elif cur_mode == 'SCULPT':
                    _ensure_valid_sculpt_brush(ctx, active, auto_fallback=True)
                    _speak_3d(
                        f"{mode_ru}{obj_str}. {_format_brush_summary(ctx)}. "
                        f"E — прижать кисть, Пробел — точечный мазок, Shift+Пробел — меню всех кистей Blender",
                        1,
                    )
                else:
                    _speak_3d(f"{mode_ru}{obj_str}. Шаг: {_format_step_human(_state['step_size'])}", 1)
        _last_watched_mode[0] = cur_mode

        if cur_mode == 'EDIT_MESH':
            ts = getattr(ctx, "tool_settings", None)
            if ts:
                _last_watched_sel_mode[0] = tuple(ts.mesh_select_mode[:])
    except Exception:
        pass
    return 0.12


def _ensure_addon_keymaps(wm):
    kc_addon = wm.keyconfigs.addon if wm else None
    if not kc_addon:
        return
    for km_name, sp_type in (('3D View', 'VIEW_3D'), ('Object Mode', 'EMPTY'), ('Mesh', 'EMPTY'), ('Sculpt', 'EMPTY')):
        km_target = kc_addon.keymaps.get(km_name) or kc_addon.keymaps.new(name=km_name, space_type=sp_type)
        _bind_access_keys_to_keymap(km_target)

    km_vse = kc_addon.keymaps.get('Sequencer') or kc_addon.keymaps.new(name='Sequencer', space_type='SEQUENCE_EDITOR')
    _bind_vse_keys(km_vse)

    km_node = kc_addon.keymaps.get('Node Editor') or kc_addon.keymaps.new(name='Node Editor', space_type='NODE_EDITOR')
    _bind_node_keys(km_node)

    for km_anim_name, sp_anim in (
        ('Dopesheet', 'DOPESHEET_EDITOR'),
        ('Graph Editor', 'GRAPH_EDITOR'),
        ('NLA Editor', 'NLA_EDITOR'),
    ):
        km_anim = kc_addon.keymaps.get(km_anim_name) or kc_addon.keymaps.new(name=km_anim_name, space_type=sp_anim)
        _bind_anim_keys(km_anim)

    for km_name, sp_type in (
        ('Curve', 'EMPTY'), ('Armature', 'EMPTY'), ('Pose', 'EMPTY'),
        ('Weight Paint', 'EMPTY'), ('Vertex Paint', 'EMPTY'), ('Image Paint', 'EMPTY'),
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
