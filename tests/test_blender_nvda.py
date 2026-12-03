import os
import sys
import tempfile
import bpy
import bmesh
import mathutils

# Ensure repository root is at the front of sys.path so CI tests the checked-out code directly
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import nvda_modules.bridge as br_mod
import nvda_modules.camera_light as cl_mod
import nvda_modules.editors_2d as ed_mod
import nvda_modules.nav_3d as nav_mod
import nvda_modules.sculpt_tools as sc_mod
import nvda_modules.shape_scanner as ss_mod
import nvda_modules.workspaces_ui as ws_mod
import blender_nvda_autoload as auto_mod

spoken = []


def capture_speak(text, interrupt=1):
    spoken.append(str(text))


for mod in (br_mod, cl_mod, ed_mod, nav_mod, sc_mod, ss_mod, ws_mod, auto_mod):
    if hasattr(mod, "_speak_3d"):
        setattr(mod, "_speak_3d", capture_speak)


def last_msg():
    return spoken[-1] if spoken else ""


def run_all_tests():
    print("=== [1/8] Checking C++ Bridge & SI Unit Parsers ===")
    assert br_mod._bridge is not None, f"Failed to load C++ bridge DLL from {br_mod._dll_path}"
    assert abs(br_mod._parse_si_step("50 пм") - 5e-11) < 1e-18
    assert abs(br_mod._parse_si_step("100 нм") - 1e-7) < 1e-14
    assert abs(br_mod._parse_si_step("25 см") - 0.25) < 1e-9
    assert abs(br_mod._parse_si_step("20sm") - 0.20) < 1e-9
    assert abs(br_mod._parse_si_step("1.5 м") - 1.5) < 1e-9
    assert abs(br_mod._parse_si_step("2 км") - 2000.0) < 1e-6
    assert abs(br_mod._parse_angle_step("15 град") - 15.0) < 1e-6
    assert abs(br_mod._parse_angle_step("45°") - 45.0) < 1e-6

    bpy.ops.wm.read_factory_settings(use_empty=False)
    auto_mod.register()

    cube = bpy.data.objects.get("Cube")
    assert cube is not None, "Default Cube missing"
    bpy.context.view_layer.objects.active = cube
    cube.select_set(True)
    bpy.context.scene.cursor.location = mathutils.Vector((0.0, 0.0, 0.0))
    br_mod._state["step_size"] = 0.5
    br_mod._state["yaw_deg"] = 0.0
    br_mod._state["pitch_deg"] = 0.0

    print("=== [2/8] Checking Object Mode Navigation, Grab, Bounds & Camera/Light ===")
    bpy.ops.view3d.access_toggle_grab(extrude_new=False)
    assert br_mod._state["grabbed_name"] == "Cube"
    bpy.ops.view3d.access_step_3d(direction="FORWARD", fine=False)
    assert abs(cube.location.y - 0.5) < 1e-4
    bpy.ops.view3d.access_toggle_grab(extrude_new=False)
    assert br_mod._state["grabbed_name"] == ""

    bpy.ops.view3d.access_bounds_from_to(
        from_x=-1.0, to_x=1.0,
        from_y=-1.0, to_y=1.0,
        from_z=-1.0, to_z=1.0,
        step_val="50 см", rot_val=15.0,
    )
    assert cube.location.length < 1e-4
    assert abs(cube.dimensions.x - 2.0) < 1e-3

    bpy.ops.view3d.access_camera_light_summary(detailed=False)
    assert "Камера" in last_msg() or "Объект" in last_msg()

    print("=== [3/8] Checking Edit Mode (1/2/3, E Grab, Fine Step, Live Coords, Extrude) ===")
    bpy.context.scene.cursor.location = mathutils.Vector((0.0, 0.0, 0.0))
    bpy.ops.view3d.access_toggle_edit_mode()
    assert bpy.context.mode == 'EDIT_MESH'

    # Step out of (0,0,0) center without getting stuck
    bpy.ops.view3d.access_step_3d(direction="FORWARD", fine=False)
    assert "Край детали" not in last_msg() and "Вершина" in last_msg()
    assert bpy.context.scene.cursor.location.length > 0.5

    # Mode 2 (Edges)
    bpy.ops.view3d.access_edit_select_mode(mode_idx=1)
    assert tuple(bpy.context.tool_settings.mesh_select_mode[:]) == (False, True, False)
    assert "Режим рёбер" in last_msg()
    bpy.ops.view3d.access_step_3d(direction="UP", fine=False)
    assert "Ребро" in last_msg() and "Вершина" not in last_msg()

    # Mode 3 (Faces) + single-face auto-grab via E
    bpy.ops.view3d.access_edit_select_mode(mode_idx=2)
    assert tuple(bpy.context.tool_settings.mesh_select_mode[:]) == (False, False, True)
    assert "Режим граней" in last_msg()

    bpy.context.scene.cursor.location = mathutils.Vector((0.0, 0.0, 1.0))
    bpy.ops.view3d.access_toggle_grab(extrude_new=False)
    assert "грань" in last_msg().lower() and "вершин" not in last_msg().lower()
    bm = bmesh.from_edit_mesh(cube.data)
    assert sum(1 for v in bm.verts if v.select) == 4, "Single face grab must select 4 vertices, not all 8"

    bpy.ops.view3d.access_step_3d(direction="UP", fine=False)
    assert "грани" in last_msg().lower()
    bpy.ops.view3d.access_step_3d(direction="UP", fine=True)
    assert "5 см" in last_msg()

    # Live coords inside Edit Mode
    bpy.ops.view3d.access_coords_info()
    assert abs(cube.dimensions.z - 2.55) < 1e-3 and "2.55" in last_msg()

    # Release E -> walk to opposite face -> E must grab new face, not old one
    bpy.ops.view3d.access_toggle_grab(extrude_new=False)
    assert not br_mod._state["edit_grab_active"]
    bpy.context.scene.cursor.location = mathutils.Vector((0.0, 0.0, -1.0))
    bpy.ops.view3d.access_toggle_grab(extrude_new=False)
    assert abs(bpy.context.scene.cursor.location.z - (-1.0)) < 1e-3
    bpy.ops.view3d.access_toggle_grab(extrude_new=False)

    # Part label in Edit Mode immediately after E release
    bpy.ops.view3d.access_set_label(label_text="ДноДетали")
    assert "ДноДетали" in cube.vertex_groups

    # Extrude + scale in Edit Mode + gaze turn
    bpy.context.scene.cursor.location = mathutils.Vector((0.0, 0.0, 1.55))
    bpy.ops.view3d.access_toggle_grab(extrude_new=True)
    assert "Выдавлена и захвачена новая грань" in last_msg()
    bpy.ops.view3d.access_step_3d(direction="UP", fine=False)
    bpy.ops.view3d.access_rotate_or_look(action="PITCH_DOWN", scale_mode=True)
    bpy.ops.view3d.access_toggle_grab(extrude_new=False)

    bpy.ops.view3d.access_rotate_or_look(action="YAW_RIGHT", scale_mode=False)
    assert "Взгляд вправо" in last_msg()
    br_mod._state["yaw_deg"] = 0.0

    bpy.ops.view3d.access_toggle_edit_mode()
    assert bpy.context.mode == 'OBJECT'

    print("=== [4/8] Checking Object Labels, Materials, Shape Scanner & GLB Import ===")
    bpy.ops.view3d.access_set_label(label_text="ЧашаТест")
    assert cube.get("access_label") == "ЧашаТест"
    mat = bpy.data.materials.new("ТестСталь")
    cube.data.materials.append(mat)
    bpy.ops.view3d.access_scan_shape(globe_mode=False)
    scan_txt = last_msg()
    assert "ЧашаТест" in scan_txt and "ДноДетали" in scan_txt and "ТестСталь" in scan_txt

    tmp_glb = os.path.join(tempfile.gettempdir(), "ci_nvda_roundtrip.glb")
    bpy.ops.export_scene.gltf(filepath=tmp_glb, export_format='GLB')
    bpy.ops.import_scene.gltf(filepath=tmp_glb)
    imp_meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH' and o != cube]
    assert len(imp_meshes) >= 1
    bpy.context.view_layer.objects.active = imp_meshes[0]
    bpy.ops.view3d.access_scan_shape(globe_mode=False)
    assert "сплошной закрытый объём" in last_msg()

    print("=== [5/8] Checking Multi-Ray Gaze Fan & 360 LiDAR ===")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add(size=2.0, location=(-2.2, 4.0, 0.0))
    bpy.context.active_object.name = "ColLeft"
    bpy.ops.mesh.primitive_cube_add(size=2.0, location=(2.2, 4.0, 0.0))
    bpy.context.active_object.name = "ColRight"
    bpy.context.scene.cursor.location = mathutils.Vector((0.0, 0.0, 0.0))
    br_mod._state["yaw_deg"] = 0.0
    br_mod._state["pitch_deg"] = 0.0

    bpy.ops.view3d.access_radar_scan(open_list=False, lidar_360=False)
    assert "свободный проход между" in last_msg()

    bpy.ops.view3d.access_radar_scan(open_list=False, lidar_360=True)
    assert "Круговой лидар 360°" in last_msg() and "Свободные проходы:" in last_msg()

    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=1.2, location=(0.0, 2.5, 0.0))
    bpy.ops.view3d.access_radar_scan(open_list=False, lidar_360=False)
    assert "выпуклый выступ" in last_msg()

    # Inside-object check: zero false 0m corridors
    bpy.context.scene.cursor.location = mathutils.Vector((0.0, 2.5, 0.0))
    bpy.ops.view3d.access_radar_scan(open_list=False, lidar_360=False)
    assert "внутри объекта" in last_msg() and "свободный проход" not in last_msg()

    print("=== [6/8] Checking Native Sculpt Mode & Multires Crash Guard ===")
    bpy.ops.view3d.access_switch_editor_space(space_type='VIEW_3D', ui_type='SCULPT_MODE', editor_label='Режим лепки')
    assert bpy.context.mode == 'SCULPT'
    ess_brushes = sc_mod._get_essential_sculpt_brushes()
    assert len(ess_brushes) >= 50 and "Draw" in ess_brushes and "Grab" in ess_brushes

    bpy.ops.view3d.access_sculpt_activate_brush(brush_name="Erase Multires Displacement", from_essentials=True)
    bpy.ops.view3d.access_toggle_grab(extrude_new=False)
    assert "Multires" in last_msg() and br_mod._state["sculpt_brush_down"] is False

    bpy.ops.view3d.access_sculpt_activate_brush(brush_name="Draw", from_essentials=True)
    bpy.ops.view3d.access_sculpt_action(action="VOXEL_REMESH")
    assert "воксельное перестроение" in last_msg().lower()
    bpy.ops.sculpt.sculptmode_toggle()

    print("=== [7/8] Checking Video Sequencer (VSE) & Node Editor ===")
    bpy.ops.view3d.access_switch_editor_space(space_type='SEQUENCE_EDITOR', ui_type='SEQUENCER', editor_label='Видеоредактор')
    win = bpy.context.window_manager.windows[0]
    vse_ar = next(a for a in win.screen.areas if a.type == 'SEQUENCE_EDITOR')
    vse_reg = next(r for r in vse_ar.regions if r.type == 'WINDOW')
    with bpy.context.temp_override(window=win, workspace=win.workspace, screen=win.screen, area=vse_ar, region=vse_reg, space_data=vse_ar.spaces.active):
        assert bpy.ops.sequencer.movie_strip_add.poll() is True
    seq_scn = win.workspace.sequencer_scene
    assert seq_scn is not None and seq_scn.use_audio_scrub is True

    se = seq_scn.sequence_editor
    se.strips.new_effect(name="ClipA", type='COLOR', channel=1, frame_start=1, length=40)
    t_st = se.strips.new_effect(name="SubA", type='TEXT', channel=2, frame_start=5, length=50)
    t_st.text = "Тест титров"
    bpy.ops.sequencer.access_vse_nav(direction="DOWN", coarse=False)
    seq_scn.frame_set(20)
    bpy.ops.sequencer.access_vse_split(hard_cut=False)
    assert "Разрезано" in last_msg() and len(se.strips) >= 3
    bpy.ops.sequencer.access_vse_info()
    assert "Видеоредактор:" in last_msg()

    bpy.ops.view3d.access_switch_editor_space(space_type='NODE_EDITOR', ui_type='ShaderNodeTree', editor_label='Узлы')
    act_obj = bpy.context.view_layer.objects.active
    nt = act_obj.active_material.node_tree
    nz = nt.nodes.new('ShaderNodeTexNoise')
    bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    nt.nodes.active = nz
    br_mod._state["node_sock_idx"] = 0
    bpy.ops.node.access_node_link(disconnect=False)
    nt.nodes.active = bsdf
    socks = ed_mod._node_sockets(bsdf)
    r_idx = next(i for i, (k, s) in enumerate(socks) if k == "IN" and s.name == "Roughness")
    br_mod._state["node_sock_idx"] = r_idx
    bpy.ops.node.access_node_link(disconnect=False)
    assert "Соединено:" in last_msg()
    bpy.ops.node.access_node_link(disconnect=True)
    bpy.ops.node.access_node_edit_socket(val_input="0.42")
    assert abs(bsdf.inputs["Roughness"].default_value - 0.42) < 1e-4

    print("=== [8/8] Checking Animation Editors (Layered Action F-Curves) ===")
    bpy.ops.view3d.access_switch_editor_space(space_type='DOPESHEET_EDITOR', ui_type='DOPESHEET', editor_label='Анимация')
    act_obj.location = (0.0, 0.0, 0.0)
    act_obj.keyframe_insert(data_path="location", frame=1)
    act_obj.location = (3.0, 0.0, 1.0)
    act_obj.keyframe_insert(data_path="location", frame=24)
    bpy.ops.anim.access_anim_info()
    assert "Каналов кривых: 3" in last_msg()
    bpy.ops.anim.access_anim_nav(direction="RIGHT", fine=False)
    bpy.ops.anim.access_anim_grab()
    bpy.ops.anim.access_anim_nav(direction="UP", fine=False)
    assert "кадре 24" in last_msg()
    bpy.ops.anim.access_anim_grab()

    print("=== ALL 8 BLENDERNVDA CI TEST SUITES PASSED! ===")


if __name__ == "__main__":
    run_all_tests()
