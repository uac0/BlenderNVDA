import bpy

from .bridge import (
    _bridge,
    _is_popup_open,
    _set_zone,
    _speak_3d,
)
from .editors_2d import focus_area_window_region
from .sculpt_tools import _ensure_valid_sculpt_brush, _format_brush_summary

_PROP_TAB_NAMES_RU = {
    'TOOL': 'Инструмент и рабочие настройки',
    'RENDER': 'Рендер',
    'OUTPUT': 'Вывод (разрешение и файл)',
    'VIEW_LAYER': 'Слои вида',
    'SCENE': 'Сцена',
    'WORLD': 'Мир и фон',
    'COLLECTION': 'Коллекция',
    'OBJECT': 'Объект (координаты и трансформации)',
    'MODIFIER': 'Модификаторы',
    'PARTICLES': 'Частицы',
    'PHYSICS': 'Физика',
    'CONSTRAINT': 'Ограничители',
    'DATA': 'Данные объекта (Меш / Камера / Свет)',
    'MATERIAL': 'Материалы',
    'TEXTURE': 'Текстуры',
    'SHADERFX': 'Эффекты',
    'BONE': 'Кость',
    'BONE_CONSTRAINT': 'Ограничители кости',
}

_EDITOR_TARGETS = (
    ('VIEW_3D', 'VIEW_3D', '3D-сцена (режим объектов и редактирования)'),
    ('VIEW_3D', 'SCULPT_MODE', 'Режим лепки (Sculpt Mode — скульптинг выбранного меша)'),
    ('SEQUENCE_EDITOR', 'SEQUENCER', 'Видеоредактор VSE (монтаж видео, звука и титров)'),
    ('NODE_EDITOR', 'ShaderNodeTree', 'Редактор узлов материала (Shading Nodes)'),
    ('NODE_EDITOR', 'GeometryNodeTree', 'Геометрические узлы (Geometry Nodes)'),
    ('NODE_EDITOR', 'CompositorNodeTree', 'Узлы композитинга (обработка фото и эффектов)'),
    ('IMAGE_EDITOR', 'VIEW', 'Редактор изображений и фото (Image Editor)'),
    ('DOPESHEET_EDITOR', 'DOPESHEET', 'Ключевые кадры анимации (Dope Sheet)'),
    ('GRAPH_EDITOR', 'FCURVES', 'Кривые анимации (Graph Editor)'),
    ('NLA_EDITOR', 'NLA_EDITOR', 'Нелинейная анимация клипов (NLA)'),
)


def _find_properties_space(context):
    scr = getattr(context, "screen", None)
    if scr is None:
        return None
    for ar in scr.areas:
        if ar.type == 'PROPERTIES' and ar.spaces.active is not None:
            return ar.spaces.active
    return None


def _find_main_canvas_area(context):
    scr = getattr(context, "screen", None)
    if scr is None:
        return None
    canvas_types = {
        'VIEW_3D', 'SEQUENCE_EDITOR', 'NODE_EDITOR',
        'DOPESHEET_EDITOR', 'GRAPH_EDITOR', 'NLA_EDITOR',
        'IMAGE_EDITOR', 'CLIP_EDITOR', 'TEXT_EDITOR',
    }
    candidates = [ar for ar in scr.areas if ar.type in canvas_types]
    if not candidates:
        candidates = [ar for ar in scr.areas if ar.type not in ('TOPBAR', 'STATUSBAR', 'PROPERTIES', 'OUTLINER')]
    if not candidates:
        return None
    return max(candidates, key=lambda a: a.width * a.height)


class ACCESS_OT_switch_editor_space(bpy.types.Operator):
    bl_idname = "view3d.access_switch_editor_space"
    bl_label = "Открыть редактор Blender"

    space_type: bpy.props.StringProperty()
    ui_type: bpy.props.StringProperty()
    editor_label: bpy.props.StringProperty()

    def execute(self, context):
        area = _find_main_canvas_area(context)
        if area is None:
            _speak_3d("Не найдена рабочая область для переключения редактора", 1)
            return {'CANCELLED'}
        try:
            area.type = self.space_type
            if self.ui_type and self.ui_type != 'SCULPT_MODE':
                try:
                    area.ui_type = self.ui_type
                except Exception:
                    pass

            sp = area.spaces.active
            active = context.view_layer.objects.active if getattr(context, "view_layer", None) else None

            if self.ui_type == 'SCULPT_MODE':
                if active is None or active.type != 'MESH':
                    mesh_obj = next((o for o in context.scene.objects if o.type == 'MESH'), None) if context.scene else None
                    if mesh_obj is None:
                        _speak_3d("В сцене нет меша для лепки. Сначала создайте куб или сферу через Shift+A", 1)
                        return {'CANCELLED'}
                    for o in context.scene.objects:
                        o.select_set(False)
                    mesh_obj.select_set(True)
                    context.view_layer.objects.active = mesh_obj
                    active = mesh_obj
                win = context.window or (context.window_manager.windows[0] if context.window_manager.windows else None)
                reg_w = next((r for r in area.regions if r.type == 'WINDOW'), None)
                try:
                    if win and reg_w:
                        with context.temp_override(window=win, screen=win.screen, area=area, region=reg_w, space_data=sp):
                            bpy.ops.object.mode_set(mode='SCULPT')
                    else:
                        bpy.ops.object.mode_set(mode='SCULPT')
                except Exception:
                    pass
                _ensure_valid_sculpt_brush(context, active, auto_fallback=True)
                focus_area_window_region(area)
                _speak_3d(
                    f"Режим лепки: {active.name}. {_format_brush_summary(context)}. "
                    "Стрелки — вести стилус по поверхности, E — прижать или поднять кисть для мазка, "
                    "Пробел — точечный мазок, Shift+Пробел — все 64 кисти Blender и Voxel Remesh",
                    1,
                )
                return {'FINISHED'}

            if self.space_type == 'VIEW_3D' and getattr(context, "mode", "OBJECT") != 'OBJECT':
                try:
                    bpy.ops.object.mode_set(mode='OBJECT')
                except Exception:
                    pass

            if self.space_type == 'SEQUENCE_EDITOR' and context.scene:
                ws = getattr(context, "workspace", None) or (context.window.workspace if context.window else None)
                if ws is not None and hasattr(ws, "sequencer_scene") and ws.sequencer_scene is None:
                    try:
                        ws.sequencer_scene = context.scene
                    except Exception:
                        pass
                seq_scn = (ws.sequencer_scene if (ws and getattr(ws, "sequencer_scene", None)) else context.scene)
                seq_scn.sequence_editor_create()
                try:
                    seq_scn.use_audio_scrub = True
                except Exception:
                    pass
                if sp is not None and hasattr(sp, "view_type"):
                    sp.view_type = 'SEQUENCER'
                hint = (
                    "Shift+A — добавить Видео, Звук, Картинку или Титры; Вверх/Вниз — выбор дорожки; "
                    "Влево/Вправо — шаг по кадрам со звуком (+Shift по 1 сек); K — разрезать; E — двигать; Пробел — пуск/пауза; C — сводка"
                )
            elif self.space_type == 'NODE_EDITOR':
                if self.ui_type == 'ShaderNodeTree' and active is not None and hasattr(active.data, "materials"):
                    if active.active_material is None:
                        mat = bpy.data.materials.new(name="Material")
                        active.data.materials.append(mat)
                    if sp is not None and hasattr(sp, "shader_type"):
                        sp.shader_type = 'OBJECT'
                elif self.ui_type == 'GeometryNodeTree' and active is not None:
                    gn_mod = next((m for m in active.modifiers if m.type == 'NODES'), None)
                    if gn_mod is None:
                        gn_mod = active.modifiers.new(name="GeometryNodes", type='NODES')
                    if gn_mod.node_group is None:
                        ng = bpy.data.node_groups.new(name="Geometry Nodes", type='GeometryNodeTree')
                        ng.nodes.new('NodeGroupInput')
                        ng.nodes.new('NodeGroupOutput')
                        gn_mod.node_group = ng
                elif self.ui_type == 'CompositorNodeTree' and context.scene:
                    try:
                        context.scene.use_nodes = True
                    except Exception:
                        pass
                hint = (
                    "Влево/Вправо — обход узлов, Вверх/Вниз — входы и выходы узла, "
                    "E — соединить проводом (Shift+E — отключить), Enter — ввести число/цвет сокета, Shift+A — добавить узел, C — сводка"
                )
            elif self.space_type == 'IMAGE_EDITOR':
                hint = (
                    "Редактор изображений и фото. Нажмите F6 для перехода к меню Изображение (Открыть фото, Сохранить как), "
                    "или откройте Узлы композитинга через Shift+P для цветокоррекции, обрезки, размытия и фильтров"
                )
            elif self.space_type in ('DOPESHEET_EDITOR', 'GRAPH_EDITOR', 'NLA_EDITOR'):
                hint = (
                    "Вверх/Вниз — каналы анимации или клипы, Влево/Вправо — переход по ключевым кадрам (+Shift по 1 кадру), "
                    "E — двигать и менять значение ключа, Delete — удалить ключ, C — сводка"
                )
            else:
                hint = "Вы в 3D-сцене. Shift+P — вернуться в любой другой редактор"

            focus_area_window_region(area)
            _speak_3d(f"Открыт редактор: {self.editor_label}. {hint}", 1)
            return {'FINISHED'}
        except Exception as exc:
            _speak_3d(f"Не удалось переключить редактор: {exc}", 1)
            return {'CANCELLED'}


class ACCESS_OT_switch_workspace(bpy.types.Operator):
    bl_idname = "view3d.access_switch_workspace"
    bl_label = "Переключить рабочий раздел"

    ws_name: bpy.props.StringProperty()

    def execute(self, context):
        ws = bpy.data.workspaces.get(self.ws_name)
        if ws is None or not context.window:
            _speak_3d(f"Раздел {self.ws_name} не найден", 1)
            return {'CANCELLED'}
        try:
            context.window.workspace = ws
            main_ar = _find_main_canvas_area(context)
            if main_ar is not None and main_ar.type in (
                'VIEW_3D', 'SEQUENCE_EDITOR', 'NODE_EDITOR',
                'DOPESHEET_EDITOR', 'GRAPH_EDITOR', 'NLA_EDITOR',
            ):
                focus_area_window_region(main_ar)
                _speak_3d(
                    f"Раздел: {ws.name} (редактор {main_ar.type}). Нажмите C для сводки, F6 для смены зоны или Shift+P для выбора редактора",
                    1,
                )
            else:
                _set_zone(2)
                _speak_3d(
                    f"Раздел: {ws.name}. Стрелки Вверх и Вниз: настройки, F6: смена области, Shift+P: выбор редактора",
                    1,
                )
            return {'FINISHED'}
        except Exception as exc:
            _speak_3d(f"Не удалось переключить раздел: {exc}", 1)
            return {'CANCELLED'}


class ACCESS_OT_switch_prop_tab(bpy.types.Operator):
    bl_idname = "view3d.access_switch_prop_tab"
    bl_label = "Переключить вкладку свойств"

    tab_id: bpy.props.StringProperty()
    tab_name: bpy.props.StringProperty()

    def execute(self, context):
        sp = _find_properties_space(context)
        if sp is None:
            _speak_3d("В текущем разделе нет панели Свойств. Откройте Layout через Shift+P", 1)
            return {'CANCELLED'}
        try:
            sp.context = self.tab_id
            _set_zone(2)
            _speak_3d(
                f"Открыта вкладка настроек: {self.tab_name}. Стрелки Вверх и Вниз: пункты вкладки, Enter: изменить, F6: смена зоны",
                1,
            )
            return {'FINISHED'}
        except Exception:
            _speak_3d(f"Вкладка {self.tab_name} недоступна для текущего выделенного объекта", 1)
            return {'CANCELLED'}


class ACCESS_OT_workspace_menu(bpy.types.Operator):
    bl_idname = "view3d.access_workspace_menu"
    bl_label = "Меню редакторов, разделов и вкладок Blender"

    from_shift: bpy.props.BoolProperty(default=True)

    def execute(self, context):
        if _is_popup_open():
            return {'PASS_THROUGH'}
        if (not self.from_shift) and getattr(context, "mode", "OBJECT") != 'OBJECT':
            return {'PASS_THROUGH'}

        cur_ws = context.window.workspace.name if (context.window and context.window.workspace) else ""
        ws_names = [ws.name for ws in bpy.data.workspaces]
        main_ar = _find_main_canvas_area(context)
        cur_ui = getattr(main_ar, "ui_type", "") if main_ar else ""

        prop_items = []
        sp = _find_properties_space(context)
        cur_tab = getattr(sp, "context", "") if sp is not None else ""
        if sp is not None:
            try:
                for it in sp.bl_rna.properties['context'].enum_items:
                    prop_items.append((it.identifier, _PROP_TAB_NAMES_RU.get(it.identifier, it.name)))
            except Exception:
                pass
        if not prop_items:
            for tid in ('RENDER', 'OUTPUT', 'VIEW_LAYER', 'SCENE', 'WORLD', 'COLLECTION', 'OBJECT', 'MODIFIER', 'PARTICLES', 'PHYSICS', 'CONSTRAINT', 'DATA', 'MATERIAL', 'TEXTURE'):
                prop_items.append((tid, _PROP_TAB_NAMES_RU.get(tid, tid)))

        def draw_menu(menu_self, _menu_ctx):
            layout = menu_self.layout
            layout.label(text="Редакторы Blender (быстрый вход):")
            for stype, utype, elabel in _EDITOR_TARGETS:
                mark = " [открыт]" if cur_ui == utype else ""
                op_e = layout.operator(ACCESS_OT_switch_editor_space.bl_idname, text=f"Редактор: {elabel}{mark}")
                op_e.space_type = stype
                op_e.ui_type = utype
                op_e.editor_label = elabel

            layout.separator()
            layout.label(text="Вкладки настроек (Properties):")
            for tid, tlabel in prop_items:
                mark = " [текущая]" if tid == cur_tab else ""
                op = layout.operator(ACCESS_OT_switch_prop_tab.bl_idname, text=f"Вкладка: {tlabel}{mark}")
                op.tab_id = tid
                op.tab_name = tlabel

            layout.separator()
            layout.label(text="Рабочие пространства (Workspaces):")
            for wname in ws_names:
                mark = " [текущий]" if wname == cur_ws else ""
                op = layout.operator(ACCESS_OT_switch_workspace.bl_idname, text=f"Раздел: {wname}{mark}")
                op.ws_name = wname

        _speak_3d("Меню редакторов, вкладок и разделов Blender. Стрелки Вверх и Вниз: выбор, Enter: открыть, Escape: закрыть", 1)
        context.window_manager.popup_menu(draw_menu, title="Редакторы и вкладки Blender", icon='PREFERENCES')
        return {'FINISHED'}
