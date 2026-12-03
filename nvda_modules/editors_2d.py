import re
import bpy

from .bridge import (
    _bridge,
    _fmt_num,
    _get_zone,
    _is_popup_open,
    _obj_display_name,
    _set_zone,
    _speak_3d,
    _state,
)

_STRIP_TYPES_RU = {
    'MOVIE': 'Видео',
    'SOUND': 'Звук',
    'IMAGE': 'Изображение',
    'TEXT': 'Титры (текст)',
    'COLOR': 'Цветовой фон',
    'SCENE': '3D-сцена',
    'META': 'Мета-группа',
    'MOVIECLIP': 'Видеоклип',
    'MASK': 'Маска',
    'ADJUSTMENT': 'Корректирующий слой',
    'SPEED': 'Скорость',
    'MULTICAM': 'Мультикамера',
    'CROSS': 'Плавный переход',
    'GAMMA_CROSS': 'Гамма-переход',
    'WIPE': 'Шторка-переход',
    'ALPHA_OVER': 'Наложение сверху',
    'ALPHA_UNDER': 'Наложение снизу',
    'ADD': 'Сложение',
    'SUBTRACT': 'Вычитание',
    'MULTIPLY': 'Умножение',
    'GLOW': 'Свечение',
    'GAUSSIAN_BLUR': 'Размытие',
    'TRANSFORM': 'Трансформация',
    'COLORMIX': 'Смешивание цвета',
}

_ANIM_PATH_RU = {
    ('location', 0): 'Положение X',
    ('location', 1): 'Положение Y',
    ('location', 2): 'Положение Z',
    ('rotation_euler', 0): 'Поворот X',
    ('rotation_euler', 1): 'Поворот Y',
    ('rotation_euler', 2): 'Поворот Z',
    ('rotation_quaternion', 0): 'Кватернион W',
    ('rotation_quaternion', 1): 'Кватернион X',
    ('rotation_quaternion', 2): 'Кватернион Y',
    ('rotation_quaternion', 3): 'Кватернион Z',
    ('scale', 0): 'Масштаб X',
    ('scale', 1): 'Масштаб Y',
    ('scale', 2): 'Масштаб Z',
}


def focus_area_window_region(area):
    if area is None:
        return
    _set_zone(0)
    if _bridge is None:
        return

    def _apply_center():
        try:
            reg = next((r for r in area.regions if r.type == 'WINDOW' and r.width > 10 and r.height > 10), None)
            if reg is not None:
                cx = int(reg.x + reg.width // 2)
                cy = int(reg.y + reg.height // 2)
            elif area.width > 10 and area.height > 10:
                cx = int(area.x + area.width // 2)
                cy = int(area.y + area.height // 2)
            else:
                return None
            if hasattr(_bridge, "SetCanvasCenterPos"):
                _bridge.SetCanvasCenterPos(cx, cy)
            else:
                _bridge.CenterMouseInView3D()
        except Exception:
            pass
        return None

    _apply_center()
    try:
        bpy.app.timers.register(_apply_center, first_interval=0.08)
    except Exception:
        pass


def _find_space_of_types(context, space_types):
    sd = getattr(context, "space_data", None)
    if sd is not None and sd.type in space_types:
        return sd
    scr = getattr(context, "screen", None)
    if scr is not None:
        for ar in scr.areas:
            if ar.type in space_types and ar.spaces.active is not None:
                return ar.spaces.active
    return None


# =====================================================================
# 1. VIDEO SEQUENCE EDITOR (VSE — SEQUENCE_EDITOR)
# =====================================================================

def _get_sequencer_scene(context):
    ws = getattr(context, "workspace", None)
    if ws is None and getattr(context, "window", None) is not None:
        ws = context.window.workspace
    scn = getattr(context, "scene", None)
    if ws is not None and hasattr(ws, "sequencer_scene"):
        if ws.sequencer_scene is None and scn is not None:
            try:
                ws.sequencer_scene = scn
            except Exception:
                pass
        if ws.sequencer_scene is not None:
            scn = ws.sequencer_scene
    if scn is not None:
        scn.sequence_editor_create()
    return scn


def _vse_fps(scene):
    base = float(getattr(scene.render, "fps_base", 1.0) or 1.0)
    return max(1.0, float(scene.render.fps) / base)


def _fmt_tc(frame, fps):
    f_int = int(round(frame))
    fps_i = max(1, int(round(fps)))
    sign = "-" if f_int < 0 else ""
    af = abs(f_int)
    total_sec = af // fps_i
    rem_f = af % fps_i
    mins = total_sec // 60
    secs = total_sec % 60
    return f"{sign}{mins:02d}:{secs:02d}.{rem_f:02d}"


def _sorted_vse_strips(se):
    if se is None or not hasattr(se, "strips"):
        return []
    return sorted(list(se.strips), key=lambda s: (int(s.frame_final_start), int(s.channel), s.name))


def _describe_vse_strip(strip, idx, total, fps):
    t_ru = _STRIP_TYPES_RU.get(strip.type, strip.type)
    f0 = int(strip.frame_final_start)
    f1 = int(strip.frame_final_end)
    dur_f = max(0, f1 - f0)
    dur_s = dur_f / fps
    extra = []
    if strip.type == 'SOUND':
        vol = getattr(strip, "volume", 1.0)
        extra.append(f"громкость {int(round(vol * 100.0))}%")
    elif strip.type == 'TEXT':
        txt = str(getattr(strip, "text", "")).strip()
        if txt:
            extra.append(f"текст «{txt[:50]}»")
    if getattr(strip, "mute", False):
        extra.append("выключена (Mute)")
    ext_str = (", " + ", ".join(extra)) if extra else ""
    return (
        f"Дорожка {idx + 1} из {total}: {strip.name} ({t_ru}, канал {strip.channel}), "
        f"с {_fmt_tc(f0, fps)} по {_fmt_tc(f1, fps)} ({dur_s:.1f} сек{ext_str})"
    )


class ACCESS_OT_vse_nav(bpy.types.Operator):
    bl_idname = "sequencer.access_vse_nav"
    bl_label = "Навигация в видеоредакторе"
    bl_options = {'REGISTER', 'UNDO'}

    direction: bpy.props.StringProperty(default="RIGHT")
    coarse: bpy.props.BoolProperty(default=False)

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0:
            return {'PASS_THROUGH'}
        scn = _get_sequencer_scene(context)
        if scn is None:
            return {'PASS_THROUGH'}
        se = scn.sequence_editor or scn.sequence_editor_create()
        fps = _vse_fps(scn)
        strips = _sorted_vse_strips(se)

        # Grab mode: move active strip in time (Left/Right) or across channels (Up/Down)
        if _state.get("vse_grab_active", False) and se.active_strip is not None:
            st = se.active_strip
            if self.direction in ("LEFT", "RIGHT"):
                step_f = max(1, int(round(fps))) if self.coarse else 1
                if self.direction == "LEFT":
                    step_f = -step_f
                st.frame_start = float(st.frame_start) + step_f
                scn.frame_set(int(st.frame_final_start))
                _speak_3d(
                    f"Сдвиг {st.name}: с {_fmt_tc(st.frame_final_start, fps)} по {_fmt_tc(st.frame_final_end, fps)} "
                    f"(кадр {int(st.frame_final_start)})",
                    1,
                )
                return {'FINISHED'}
            if self.direction in ("UP", "DOWN"):
                new_ch = max(1, min(128, int(st.channel) + (1 if self.direction == "UP" else -1)))
                st.channel = new_ch
                _speak_3d(f"Дорожка {st.name}: канал {st.channel}", 1)
                return {'FINISHED'}

        # Up / Down: cycle strips
        if self.direction in ("UP", "DOWN"):
            if not strips:
                _speak_3d("Монтажный стол пуст. Нажмите Shift+A для добавления видео, звука или текста", 1)
                return {'FINISHED'}
            act = se.active_strip
            cur_i = strips.index(act) if act in strips else 0
            step_i = -1 if self.direction == "UP" else 1
            cur_i = (cur_i + step_i) % len(strips)
            target = strips[cur_i]
            for s in strips:
                s.select = False
            target.select = True
            se.active_strip = target
            scn.frame_set(int(target.frame_final_start))
            _speak_3d(_describe_vse_strip(target, cur_i, len(strips), fps), 1)
            return {'FINISHED'}

        # PageUp / PageDown: jump playhead to next / previous cut point
        if self.direction in ("PAGE_UP", "PAGE_DOWN"):
            cuts = sorted({int(scn.frame_start), int(scn.frame_end)} | {
                pt for s in strips for pt in (int(s.frame_final_start), int(s.frame_final_end))
            })
            cur_f = int(scn.frame_current)
            if self.direction == "PAGE_UP":
                nxt = next((c for c in cuts if c > cur_f), cuts[-1] if cuts else cur_f)
            else:
                prev_cuts = [c for c in cuts if c < cur_f]
                nxt = prev_cuts[-1] if prev_cuts else (cuts[0] if cuts else cur_f)
            scn.frame_set(nxt)
            here = [s.name for s in strips if s.frame_final_start <= nxt < s.frame_final_end and not getattr(s, "mute", False)]
            here_txt = f": {', '.join(here[:4])}" if here else ": пусто"
            _speak_3d(f"Склейка {_fmt_tc(nxt, fps)} (кадр {nxt}){here_txt}", 1)
            return {'FINISHED'}

        # Left / Right: step playhead by 1 frame (or 1 second with Shift)
        step_f = max(1, int(round(fps))) if self.coarse else 1
        if self.direction == "LEFT":
            step_f = -step_f
        new_f = max(0, int(scn.frame_current) + step_f)
        scn.frame_set(new_f)
        here = [
            f"{s.name} ({_STRIP_TYPES_RU.get(s.type, s.type)})"
            for s in strips
            if s.frame_final_start <= new_f < s.frame_final_end and not getattr(s, "mute", False)
        ]
        here_txt = ". Играет: " + ", ".join(here[:4]) if here else ". Пустой участок"
        _speak_3d(f"Время {_fmt_tc(new_f, fps)}, кадр {new_f}{here_txt}", 1)
        return {'FINISHED'}


class ACCESS_OT_vse_grab(bpy.types.Operator):
    bl_idname = "sequencer.access_vse_grab"
    bl_label = "Захватить или отпустить видеодорожку"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0 or not context.scene:
            return {'PASS_THROUGH'}
        scn = _get_sequencer_scene(context)
        se = scn.sequence_editor
        fps = _vse_fps(scn)
        if se is None or not se.strips:
            _speak_3d("Нет дорожек для захвата. Нажмите Shift+A для добавления", 1)
            return {'FINISHED'}

        if _state.get("vse_grab_active", False):
            _state["vse_grab_active"] = False
            st = se.active_strip
            if st is not None:
                _speak_3d(
                    f"Дорожка зафиксирована: {st.name}, канал {st.channel}, "
                    f"с {_fmt_tc(st.frame_final_start, fps)} по {_fmt_tc(st.frame_final_end, fps)}",
                    1,
                )
            else:
                _speak_3d("Захват дорожки отпущен", 1)
            return {'FINISHED'}

        target = se.active_strip
        if target is None:
            cur_f = int(scn.frame_current)
            overlapping = [s for s in se.strips if s.frame_final_start <= cur_f < s.frame_final_end]
            target = overlapping[0] if overlapping else _sorted_vse_strips(se)[0]
            for s in se.strips:
                s.select = False
            target.select = True
            se.active_strip = target

        _state["vse_grab_active"] = True
        _speak_3d(
            f"Захвачена дорожка {target.name} (канал {target.channel}). "
            f"Влево/Вправо — сдвиг по времени (+Shift по 1 сек), Вверх/Вниз — смена канала, E — зафиксировать",
            1,
        )
        return {'FINISHED'}


class ACCESS_OT_vse_split(bpy.types.Operator):
    bl_idname = "sequencer.access_vse_split"
    bl_label = "Разрезать дорожку на текущем кадре"
    bl_options = {'REGISTER', 'UNDO'}

    hard_cut: bpy.props.BoolProperty(default=False)

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0 or not context.scene:
            return {'PASS_THROUGH'}
        scn = _get_sequencer_scene(context)
        se = scn.sequence_editor
        fps = _vse_fps(scn)
        if se is None or not se.strips:
            _speak_3d("Нет дорожек для разрезания", 1)
            return {'FINISHED'}

        cur_f = int(scn.frame_current)
        sel_under = [s for s in se.strips if s.select and s.frame_final_start < cur_f < s.frame_final_end]
        if not sel_under:
            if se.active_strip and se.active_strip.frame_final_start < cur_f < se.active_strip.frame_final_end:
                se.active_strip.select = True
                sel_under = [se.active_strip]
            else:
                under = [s for s in se.strips if s.frame_final_start < cur_f < s.frame_final_end]
                for s in under:
                    s.select = True
                sel_under = under

        if not sel_under:
            _speak_3d(f"На кадре {cur_f} ({_fmt_tc(cur_f, fps)}) нет дорожки для разреза", 1)
            return {'FINISHED'}

        cut_names = ", ".join(s.name for s in sel_under[:3])
        cut_mode = 'HARD' if self.hard_cut else 'SOFT'
        try:
            new_parts = []
            for s in list(sel_under):
                rhs = s.split(frame=cur_f, split_method=cut_mode)
                if rhs is not None:
                    new_parts.append(rhs)
            if new_parts:
                for s in se.strips:
                    s.select = False
                new_parts[0].select = True
                se.active_strip = new_parts[0]
            _speak_3d(
                f"Разрезано ({'жёсткий срез' if self.hard_cut else 'мягкий срез'}) на {_fmt_tc(cur_f, fps)} "
                f"(кадр {cur_f}): {cut_names}. Всего кусков на столе: {len(se.strips)}",
                1,
            )
        except Exception as exc:
            _speak_3d(f"Не удалось разрезать дорожку: {exc}", 1)
        return {'FINISHED'}


class ACCESS_OT_vse_delete(bpy.types.Operator):
    bl_idname = "sequencer.access_vse_delete"
    bl_label = "Удалить выбранную дорожку"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0 or not context.scene:
            return {'PASS_THROUGH'}
        scn = _get_sequencer_scene(context)
        se = scn.sequence_editor
        if se is None or not se.strips:
            _speak_3d("Нет дорожек для удаления", 1)
            return {'FINISHED'}
        _state["vse_grab_active"] = False
        to_del = [s for s in se.strips if s.select]
        if not to_del and se.active_strip is not None:
            to_del = [se.active_strip]
        if not to_del:
            _speak_3d("Дорожка не выбрана", 1)
            return {'FINISHED'}
        names = ", ".join(s.name for s in to_del[:3])
        for s in to_del:
            try:
                se.strips.remove(s)
            except Exception:
                pass
        _speak_3d(f"Удалено: {names}. Осталось дорожек: {len(se.strips)}", 1)
        return {'FINISHED'}


class ACCESS_OT_vse_info(bpy.types.Operator):
    bl_idname = "sequencer.access_vse_info"
    bl_label = "Сводка видеоредактора"

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0 or not context.scene:
            return {'PASS_THROUGH'}
        scn = _get_sequencer_scene(context)
        se = scn.sequence_editor
        fps = _vse_fps(scn)
        cur_f = int(scn.frame_current)
        strips = _sorted_vse_strips(se) if se else []
        total_dur = (int(scn.frame_end) - int(scn.frame_start) + 1) / fps
        parts = [
            f"Видеоредактор: время {_fmt_tc(cur_f, fps)} (кадр {cur_f} из {scn.frame_end}, {fps:g} кадр/с, проект {total_dur:.1f} сек)",
            f"Всего дорожек: {len(strips)}",
        ]
        here = [s.name for s in strips if s.frame_final_start <= cur_f < s.frame_final_end and not getattr(s, "mute", False)]
        if here:
            parts.append("Сейчас в кадре/звуке: " + ", ".join(here[:5]))
        if se and se.active_strip in strips:
            idx = strips.index(se.active_strip)
            parts.append("Выбрана — " + _describe_vse_strip(se.active_strip, idx, len(strips), fps))
        _speak_3d(". ".join(parts), 1)
        return {'FINISHED'}


# =====================================================================
# 2. NODE EDITOR (Shader Nodes, Geometry Nodes, Compositor Nodes)
# =====================================================================

def _get_active_node_tree(context):
    sp = _find_space_of_types(context, {'NODE_EDITOR'})
    if sp is not None:
        tree = getattr(sp, "edit_tree", None) or getattr(sp, "node_tree", None)
        if tree is not None:
            return tree
    active = context.view_layer.objects.active if getattr(context, "view_layer", None) else None
    if active is not None and getattr(active, "active_material", None) and active.active_material.node_tree:
        return active.active_material.node_tree
    return None


def _ordered_nodes(tree):
    if tree is None:
        return []
    return sorted(list(tree.nodes), key=lambda n: (round(float(n.location.x), 1), -round(float(n.location.y), 1), n.name))


def _node_title(node):
    lbl = str(getattr(node, "label", "")).strip()
    bl_lbl = str(getattr(node, "bl_label", "")).strip()
    base = lbl or bl_lbl or node.name
    if base != node.name:
        return f"{base} ({node.name})"
    return base


def _node_sockets(node):
    items = []
    for s in node.outputs:
        if getattr(s, "enabled", True) and not getattr(s, "hide", False):
            items.append(("OUT", s))
    for s in node.inputs:
        if getattr(s, "enabled", True) and not getattr(s, "hide", False):
            items.append(("IN", s))
    return items


def _format_socket_value(sock):
    if not hasattr(sock, "default_value"):
        return ""
    val = sock.default_value
    if isinstance(val, bool):
        return "включено" if val else "выключено"
    if isinstance(val, (int, float)):
        return _fmt_num(float(val), 0.001)
    if isinstance(val, str):
        return f"«{val}»" if val else "пусто"
    try:
        vals = [float(x) for x in val]
        if len(vals) == 4:
            return f"R {_fmt_num(vals[0], 0.01)}, G {_fmt_num(vals[1], 0.01)}, B {_fmt_num(vals[2], 0.01)}, A {_fmt_num(vals[3], 0.01)}"
        if len(vals) == 3:
            return f"X {_fmt_num(vals[0], 0.01)}, Y {_fmt_num(vals[1], 0.01)}, Z {_fmt_num(vals[2], 0.01)}"
        return ", ".join(_fmt_num(x, 0.01) for x in vals)
    except Exception:
        return ""


def _describe_socket(tree, io_kind, sock, idx, total):
    dir_ru = "Выход" if io_kind == "OUT" else "Вход"
    conns = []
    for lnk in tree.links:
        if io_kind == "OUT" and lnk.from_socket == sock:
            conns.append(f"{_node_title(lnk.to_node)} ({lnk.to_socket.name})")
        elif io_kind == "IN" and lnk.to_socket == sock:
            conns.append(f"{_node_title(lnk.from_node)} ({lnk.from_socket.name})")
    if conns:
        rel = "идёт в " if io_kind == "OUT" else "от "
        detail = rel + ", ".join(conns[:3])
    elif io_kind == "IN":
        v_str = _format_socket_value(sock)
        detail = f"значение: {v_str}" if v_str else "свободен"
    else:
        detail = "не подключён"
    return f"{dir_ru} {idx + 1} из {total}: {sock.name} ({detail})"


class ACCESS_OT_node_nav(bpy.types.Operator):
    bl_idname = "node.access_node_nav"
    bl_label = "Навигация по узлам и сокетам"

    direction: bpy.props.StringProperty(default="RIGHT")

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0:
            return {'PASS_THROUGH'}
        tree = _get_active_node_tree(context)
        if tree is None:
            _speak_3d("Активное дерево узлов не выбрано. Создайте материал или модификатор узлов", 1)
            return {'FINISHED'}
        nodes = _ordered_nodes(tree)
        if not nodes:
            _speak_3d("В дереве нет узлов. Нажмите Shift+A для добавления узла", 1)
            return {'FINISHED'}

        act = tree.nodes.active
        if act not in nodes:
            act = nodes[0]
            tree.nodes.active = act

        if self.direction in ("LEFT", "RIGHT"):
            n_idx = nodes.index(act)
            step_n = 1 if self.direction == "RIGHT" else -1
            n_idx = (n_idx + step_n) % len(nodes)
            target = nodes[n_idx]
            for n in nodes:
                n.select = False
            target.select = True
            tree.nodes.active = target
            _state["node_sock_idx"] = 0
            socks = _node_sockets(target)
            link_cnt = sum(1 for l in tree.links if l.from_node == target or l.to_node == target)
            mute_txt = ", выключен (Mute)" if getattr(target, "mute", False) else ""
            first_sock = f". {_describe_socket(tree, socks[0][0], socks[0][1], 0, len(socks))}" if socks else ""
            _speak_3d(
                f"Узел {n_idx + 1} из {len(nodes)}: {_node_title(target)} "
                f"(контактов: {len(socks)}, связей: {link_cnt}{mute_txt}){first_sock}",
                1,
            )
            return {'FINISHED'}

        # UP / DOWN: step sockets of active node
        socks = _node_sockets(act)
        if not socks:
            _speak_3d(f"У узла {_node_title(act)} нет открытых входов или выходов", 1)
            return {'FINISHED'}
        s_idx = int(_state.get("node_sock_idx", 0))
        step_s = -1 if self.direction == "UP" else 1
        s_idx = (s_idx + step_s) % len(socks)
        _state["node_sock_idx"] = s_idx
        io_k, sock = socks[s_idx]
        _speak_3d(f"{_node_title(act)} — {_describe_socket(tree, io_k, sock, s_idx, len(socks))}", 1)
        return {'FINISHED'}


class ACCESS_OT_node_link(bpy.types.Operator):
    bl_idname = "node.access_node_link"
    bl_label = "Соединить или разъединить сокеты узлов"
    bl_options = {'REGISTER', 'UNDO'}

    disconnect: bpy.props.BoolProperty(default=False)

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0:
            return {'PASS_THROUGH'}
        tree = _get_active_node_tree(context)
        if tree is None or tree.nodes.active is None:
            _speak_3d("Нет выбранного узла", 1)
            return {'FINISHED'}
        act = tree.nodes.active
        socks = _node_sockets(act)
        if not socks:
            _speak_3d("У этого узла нет контактов", 1)
            return {'FINISHED'}
        s_idx = max(0, min(len(socks) - 1, int(_state.get("node_sock_idx", 0))))
        io_k, sock = socks[s_idx]

        if self.disconnect:
            _state["node_picked_wire"] = None
            to_rem = [l for l in tree.links if (l.from_socket == sock if io_k == "OUT" else l.to_socket == sock)]
            if not to_rem:
                _speak_3d(f"На контакте {sock.name} нет подключённых связей", 1)
                return {'FINISHED'}
            for l in to_rem:
                tree.links.remove(l)
            _speak_3d(f"Отключено связей на {sock.name}: {len(to_rem)}", 1)
            return {'FINISHED'}

        picked = _state.get("node_picked_wire")
        if not picked or picked.get("tree_name") != tree.name:
            _state["node_picked_wire"] = {
                "tree_name": tree.name,
                "node_name": act.name,
                "io": io_k,
                "sock_id": sock.identifier,
                "sock_name": sock.name,
            }
            dir_word = "Выхода" if io_k == "OUT" else "Входа"
            target_word = "входу" if io_k == "OUT" else "выходу"
            _speak_3d(
                f"Взят провод от {dir_word} {sock.name} узла {_node_title(act)}. "
                f"Перейдите стрелками к нужному {target_word} другого узла и нажмите E",
                1,
            )
            return {'FINISHED'}

        src_node = tree.nodes.get(picked["node_name"])
        if src_node is None or (src_node == act and picked["io"] == io_k):
            _state["node_picked_wire"] = None
            _speak_3d("Провод сброшен", 1)
            return {'FINISHED'}

        src_pool = src_node.outputs if picked["io"] == "OUT" else src_node.inputs
        src_sock = next((s for s in src_pool if s.identifier == picked["sock_id"]), None)
        if src_sock is None or picked["io"] == io_k:
            _state["node_picked_wire"] = {
                "tree_name": tree.name,
                "node_name": act.name,
                "io": io_k,
                "sock_id": sock.identifier,
                "sock_name": sock.name,
            }
            _speak_3d(
                f"Нужно соединять Выход со Входом. Перезахвачен контакт {sock.name} узла {_node_title(act)}",
                1,
            )
            return {'FINISHED'}

        out_sock = src_sock if picked["io"] == "OUT" else sock
        in_sock = sock if picked["io"] == "OUT" else src_sock
        out_node = src_node if picked["io"] == "OUT" else act
        in_node = act if picked["io"] == "OUT" else src_node

        tree.links.new(out_sock, in_sock)
        _state["node_picked_wire"] = None
        _speak_3d(
            f"Соединено: {_node_title(out_node)} ({out_sock.name}) → {_node_title(in_node)} ({in_sock.name})",
            1,
        )
        return {'FINISHED'}


class ACCESS_OT_node_edit_socket(bpy.types.Operator):
    bl_idname = "node.access_node_edit_socket"
    bl_label = "Изменить значение входа узла"
    bl_options = {'REGISTER', 'UNDO'}

    val_input: bpy.props.StringProperty(name="Значение", default="")

    def draw(self, context):
        layout = self.layout
        layout.activate_init = True
        layout.prop(self, "val_input", text="Значение")

    def invoke(self, context, event):
        if _is_popup_open() or _get_zone() != 0:
            return {'PASS_THROUGH'}
        tree = _get_active_node_tree(context)
        if tree is None or tree.nodes.active is None:
            return {'PASS_THROUGH'}
        act = tree.nodes.active
        socks = _node_sockets(act)
        if not socks:
            return {'PASS_THROUGH'}
        s_idx = max(0, min(len(socks) - 1, int(_state.get("node_sock_idx", 0))))
        io_k, sock = socks[s_idx]
        if io_k != "IN" or not hasattr(sock, "default_value"):
            _speak_3d("Этот контакт не имеет ручного поля ввода (используйте E для соединения проводом)", 1)
            return {'FINISHED'}
        if any(l.to_socket == sock for l in tree.links):
            _speak_3d(f"Вход {sock.name} занят проводом. Нажмите Shift+E, если хотите отключить провод", 1)
            return {'FINISHED'}

        dv = sock.default_value
        if isinstance(dv, bool):
            sock.default_value = not dv
            _speak_3d(f"{sock.name}: {'включено' if sock.default_value else 'выключено'}", 1)
            return {'FINISHED'}

        if isinstance(dv, (int, float)):
            self.val_input = _fmt_num(float(dv), 0.0001)
        elif isinstance(dv, str):
            self.val_input = dv
        else:
            try:
                self.val_input = ", ".join(_fmt_num(float(x), 0.001) for x in dv)
            except Exception:
                return {'PASS_THROUGH'}

        def _auto_focus():
            if _bridge is not None:
                try:
                    _bridge.ActivateZoneButtonBySubstring(5, "Значение".encode('utf-8'))
                except Exception:
                    pass
            return None

        _speak_3d(f"Введите значение для входа {sock.name} (сейчас {self.val_input}) и нажмите Enter", 1)
        bpy.app.timers.register(_auto_focus, first_interval=0.06)
        return context.window_manager.invoke_props_dialog(self, width=360)

    def execute(self, context):
        tree = _get_active_node_tree(context)
        if tree is None or tree.nodes.active is None:
            return {'CANCELLED'}
        socks = _node_sockets(tree.nodes.active)
        if not socks:
            return {'CANCELLED'}
        s_idx = max(0, min(len(socks) - 1, int(_state.get("node_sock_idx", 0))))
        io_k, sock = socks[s_idx]
        if io_k != "IN" or not hasattr(sock, "default_value"):
            return {'CANCELLED'}
        dv = sock.default_value
        raw = self.val_input.strip()
        try:
            if isinstance(dv, bool):
                sock.default_value = raw.lower() in ('1', 'true', 'да', 'вкл', 'on')
            elif isinstance(dv, int):
                sock.default_value = int(round(float(raw.replace(',', '.'))))
            elif isinstance(dv, float):
                sock.default_value = float(raw.replace(',', '.'))
            elif isinstance(dv, str):
                sock.default_value = raw
            else:
                nums = [float(p) for p in re.split(r'[\s,;]+', raw.replace(',', ' ')) if p]
                n_len = len(dv)
                if len(nums) == 1:
                    nums = nums * n_len
                    if n_len == 4:
                        nums[3] = float(dv[3])
                elif len(nums) == 3 and n_len == 4:
                    nums.append(float(dv[3]))
                if len(nums) != n_len:
                    _speak_3d(f"Нужно ввести {n_len} числа через пробел", 1)
                    return {'CANCELLED'}
                sock.default_value = tuple(nums)
            _speak_3d(f"Установлено {sock.name}: {_format_socket_value(sock)}", 1)
            return {'FINISHED'}
        except Exception as exc:
            _speak_3d(f"Ошибка ввода значения: {exc}", 1)
            return {'CANCELLED'}


class ACCESS_OT_node_delete(bpy.types.Operator):
    bl_idname = "node.access_node_delete"
    bl_label = "Удалить активный узел"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0:
            return {'PASS_THROUGH'}
        tree = _get_active_node_tree(context)
        if tree is None or tree.nodes.active is None:
            return {'FINISHED'}
        act = tree.nodes.active
        title = _node_title(act)
        _state["node_picked_wire"] = None
        tree.nodes.remove(act)
        rem = _ordered_nodes(tree)
        if rem:
            tree.nodes.active = rem[0]
            rem[0].select = True
        _speak_3d(f"Удалён узел: {title}. Осталось узлов: {len(tree.nodes)}", 1)
        return {'FINISHED'}


class ACCESS_OT_node_info(bpy.types.Operator):
    bl_idname = "node.access_node_info"
    bl_label = "Сводка дерева узлов"

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0:
            return {'PASS_THROUGH'}
        tree = _get_active_node_tree(context)
        if tree is None:
            _speak_3d("Активное дерево узлов отсутствует", 1)
            return {'FINISHED'}
        nodes = _ordered_nodes(tree)
        links = list(tree.links)
        parts = [f"Дерево узлов {tree.name}: узлов {len(nodes)}, связей {len(links)}"]
        if tree.nodes.active:
            parts.append(f"Выбран узел: {_node_title(tree.nodes.active)}")
        if links:
            l_strs = [
                f"{_node_title(l.from_node)} ({l.from_socket.name}) → {_node_title(l.to_node)} ({l.to_socket.name})"
                for l in links[:6]
            ]
            parts.append("Связи: " + "; ".join(l_strs))
        _speak_3d(". ".join(parts), 1)
        return {'FINISHED'}


# =====================================================================
# 3. ANIMATION EDITORS (Dope Sheet, Graph Editor, NLA Editor)
# =====================================================================

def _collect_object_fcurves(obj):
    if obj is None or getattr(obj, "animation_data", None) is None:
        return []
    act = obj.animation_data.action
    if act is None:
        return []
    fcurves = []
    if hasattr(act, "layers"):
        for layer in act.layers:
            for strip in getattr(layer, "strips", []):
                for cbag in getattr(strip, "channelbags", []):
                    fcurves.extend(list(getattr(cbag, "fcurves", [])))
    elif hasattr(act, "fcurves"):
        fcurves.extend(list(act.fcurves))
    return fcurves


def _fcurve_label_ru(fc):
    dp = str(getattr(fc, "data_path", ""))
    idx = int(getattr(fc, "array_index", 0))
    if (dp, idx) in _ANIM_PATH_RU:
        return _ANIM_PATH_RU[(dp, idx)]
    axis = {0: "X", 1: "Y", 2: "Z", 3: "W"}.get(idx, str(idx))
    return f"{dp} [{axis}]"


def _collect_nla_strips(obj):
    if obj is None or getattr(obj, "animation_data", None) is None:
        return []
    out = []
    for tr in obj.animation_data.nla_tracks:
        for st in tr.strips:
            out.append((tr, st))
    return out


class ACCESS_OT_anim_nav(bpy.types.Operator):
    bl_idname = "anim.access_anim_nav"
    bl_label = "Навигация по анимации (ключи, кривые, NLA)"
    bl_options = {'REGISTER', 'UNDO'}

    direction: bpy.props.StringProperty(default="RIGHT")
    fine: bpy.props.BoolProperty(default=False)

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0 or not context.scene:
            return {'PASS_THROUGH'}
        scn = context.scene
        active = context.view_layer.objects.active if getattr(context, "view_layer", None) else None
        sp = _find_space_of_types(context, {'NLA_EDITOR', 'DOPESHEET_EDITOR', 'GRAPH_EDITOR'})
        is_nla = (sp is not None and sp.type == 'NLA_EDITOR')

        if active is None:
            _speak_3d("Нет выбранного объекта для анимации", 1)
            return {'FINISHED'}

        # NLA Editor mode
        if is_nla:
            nla_items = _collect_nla_strips(active)
            if not nla_items:
                _speak_3d(f"У объекта {_obj_display_name(active)} нет NLA-клипов", 1)
                return {'FINISHED'}
            idx = max(0, min(len(nla_items) - 1, int(_state.get("anim_nla_idx", 0))))
            tr, st = nla_items[idx]

            if _state.get("anim_grab_active", False) and self.direction in ("LEFT", "RIGHT"):
                delta_f = (-1 if self.direction == "LEFT" else 1) * (10 if self.fine else 1)
                length = float(st.frame_end - st.frame_start)
                st.frame_start = float(st.frame_start) + delta_f
                st.frame_end = float(st.frame_start) + length
                scn.frame_set(int(round(st.frame_start)))
                _speak_3d(f"Сдвиг клипа {st.name}: кадры {int(st.frame_start)}..{int(st.frame_end)}", 1)
                return {'FINISHED'}

            if self.direction in ("UP", "DOWN"):
                idx = (idx + (-1 if self.direction == "UP" else 1)) % len(nla_items)
                _state["anim_nla_idx"] = idx
                tr, st = nla_items[idx]
                scn.frame_set(int(round(st.frame_start)))
                _speak_3d(
                    f"NLA клип {idx + 1} из {len(nla_items)}: {st.name} (дорожка {tr.name}), "
                    f"кадры {int(st.frame_start)}..{int(st.frame_end)}, повтор {_fmt_num(st.repeat)}",
                    1,
                )
                return {'FINISHED'}

            step_f = (-1 if self.direction == "LEFT" else 1) * (10 if self.fine else 1)
            scn.frame_set(max(0, int(scn.frame_current) + step_f))
            _speak_3d(f"Кадр {scn.frame_current}", 1)
            return {'FINISHED'}

        # Dope Sheet / Graph Editor mode (Layered F-Curves)
        fcurves = _collect_object_fcurves(active)
        if not fcurves:
            _speak_3d(
                f"У объекта {_obj_display_name(active)} нет ключевых кадров. "
                "Нажмите I в 3D-сцене для вставки первого ключа",
                1,
            )
            return {'FINISHED'}

        fc_idx = max(0, min(len(fcurves) - 1, int(_state.get("anim_fc_idx", 0))))
        fc = fcurves[fc_idx]
        kps = sorted(list(fc.keyframe_points), key=lambda k: float(k.co.x))

        # Grabbed keyframe edit: Left/Right = move frame, Up/Down = adjust value
        if _state.get("anim_grab_active", False) and kps:
            kp_idx = max(0, min(len(kps) - 1, int(_state.get("anim_kp_idx", 0))))
            kp = kps[kp_idx]
            if self.direction in ("LEFT", "RIGHT"):
                df = (-1.0 if self.direction == "LEFT" else 1.0) * (0.1 if self.fine else 1.0)
                new_x = round(float(kp.co.x) + df, 4)
                cur_y = float(kp.co.y)
                kp.co.x = new_x
                fc.update()
                scn.frame_set(int(round(new_x)))
                _speak_3d(
                    f"Сдвиг ключа {_fcurve_label_ru(fc)}: кадр {_fmt_num(new_x)}, значение {_fmt_num(cur_y)}",
                    1,
                )
                return {'FINISHED'}
            if self.direction in ("UP", "DOWN"):
                dv = _state["step_size"] * (0.1 if self.fine else 1.0) * (1.0 if self.direction == "UP" else -1.0)
                cur_x = float(kp.co.x)
                new_y = round(float(kp.co.y) + dv, 6)
                kp.co.y = new_y
                fc.update()
                scn.frame_set(int(round(cur_x)))
                _speak_3d(
                    f"Значение ключа {_fcurve_label_ru(fc)} на кадре {_fmt_num(cur_x)}: {_fmt_num(new_y, abs(dv))}",
                    1,
                )
                return {'FINISHED'}

        if self.direction in ("UP", "DOWN"):
            fc_idx = (fc_idx + (-1 if self.direction == "UP" else 1)) % len(fcurves)
            _state["anim_fc_idx"] = fc_idx
            _state["anim_kp_idx"] = 0
            fc = fcurves[fc_idx]
            kps = sorted(list(fc.keyframe_points), key=lambda k: float(k.co.x))
            cur_val = fc.evaluate(scn.frame_current)
            _speak_3d(
                f"Канал {fc_idx + 1} из {len(fcurves)}: {_fcurve_label_ru(fc)} "
                f"(ключей: {len(kps)}, на кадре {scn.frame_current} значение {_fmt_num(cur_val)})",
                1,
            )
            return {'FINISHED'}

        # Left / Right: with Shift = step 1 frame; without Shift = jump between keyframes on active F-Curve!
        if self.fine or not kps:
            df = -1 if self.direction == "LEFT" else 1
            scn.frame_set(max(0, int(scn.frame_current) + df))
            val_now = fc.evaluate(scn.frame_current)
            _speak_3d(f"Кадр {scn.frame_current}: {_fcurve_label_ru(fc)} = {_fmt_num(val_now)}", 1)
            return {'FINISHED'}

        kp_idx = max(0, min(len(kps) - 1, int(_state.get("anim_kp_idx", 0))))
        kp_idx = (kp_idx + (-1 if self.direction == "LEFT" else 1)) % len(kps)
        _state["anim_kp_idx"] = kp_idx
        kp = kps[kp_idx]
        for k in fc.keyframe_points:
            k.select_control_point = False
        kp.select_control_point = True
        scn.frame_set(int(round(kp.co.x)))
        _speak_3d(
            f"Ключ {kp_idx + 1} из {len(kps)} ({_fcurve_label_ru(fc)}): "
            f"кадр {_fmt_num(kp.co.x)}, значение {_fmt_num(kp.co.y)} ({kp.interpolation})",
            1,
        )
        return {'FINISHED'}


class ACCESS_OT_anim_grab(bpy.types.Operator):
    bl_idname = "anim.access_anim_grab"
    bl_label = "Захватить или отпустить ключевой кадр / NLA-клип"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0:
            return {'PASS_THROUGH'}
        if _state.get("anim_grab_active", False):
            _state["anim_grab_active"] = False
            _speak_3d("Ключ анимации зафиксирован", 1)
            return {'FINISHED'}
        active = context.view_layer.objects.active if getattr(context, "view_layer", None) else None
        fcurves = _collect_object_fcurves(active)
        nla = _collect_nla_strips(active)
        if not fcurves and not nla:
            _speak_3d("Нет ключевых кадров или NLA-клипов для захвата", 1)
            return {'FINISHED'}
        _state["anim_grab_active"] = True
        _speak_3d(
            "Захвачен элемент анимации. Влево/Вправо — сдвиг по кадрам, Вверх/Вниз — изменить значение на шаг СИ, E — зафиксировать",
            1,
        )
        return {'FINISHED'}


class ACCESS_OT_anim_delete(bpy.types.Operator):
    bl_idname = "anim.access_anim_delete"
    bl_label = "Удалить текущий ключевой кадр"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0:
            return {'PASS_THROUGH'}
        _state["anim_grab_active"] = False
        active = context.view_layer.objects.active if getattr(context, "view_layer", None) else None
        fcurves = _collect_object_fcurves(active)
        if not fcurves:
            _speak_3d("Нет ключевых кадров для удаления", 1)
            return {'FINISHED'}
        fc_idx = max(0, min(len(fcurves) - 1, int(_state.get("anim_fc_idx", 0))))
        fc = fcurves[fc_idx]
        kps = sorted(list(fc.keyframe_points), key=lambda k: float(k.co.x))
        if not kps:
            _speak_3d("На этом канале нет ключей", 1)
            return {'FINISHED'}
        kp_idx = max(0, min(len(kps) - 1, int(_state.get("anim_kp_idx", 0))))
        kp = kps[kp_idx]
        fr = kp.co.x
        fc.keyframe_points.remove(kp)
        fc.update()
        _state["anim_kp_idx"] = max(0, kp_idx - 1)
        _speak_3d(f"Удалён ключ на кадре {_fmt_num(fr)} ({_fcurve_label_ru(fc)}). Осталось ключей: {len(fc.keyframe_points)}", 1)
        return {'FINISHED'}


class ACCESS_OT_anim_info(bpy.types.Operator):
    bl_idname = "anim.access_anim_info"
    bl_label = "Сводка анимации активного объекта"

    def execute(self, context):
        if _is_popup_open() or _get_zone() != 0 or not context.scene:
            return {'PASS_THROUGH'}
        active = context.view_layer.objects.active if getattr(context, "view_layer", None) else None
        if active is None:
            _speak_3d("Нет выбранного объекта", 1)
            return {'FINISHED'}
        fcurves = _collect_object_fcurves(active)
        nla = _collect_nla_strips(active)
        scn = context.scene
        parts = [f"Анимация {_obj_display_name(active)}: текущий кадр {scn.frame_current} из {scn.frame_end}"]
        if fcurves:
            total_k = sum(len(fc.keyframe_points) for fc in fcurves)
            ch_names = ", ".join(_fcurve_label_ru(fc) for fc in fcurves[:5])
            parts.append(f"Каналов кривых: {len(fcurves)} ({ch_names}), всего ключей: {total_k}")
        if nla:
            parts.append(f"NLA-клипов: {len(nla)}")
        if not fcurves and not nla:
            parts.append("Ключевых кадров пока нет (нажмите I в 3D-сцене для записи ключа)")
        _speak_3d(". ".join(parts), 1)
        return {'FINISHED'}
