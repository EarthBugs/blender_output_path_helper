"""Inline path editor with a click-through suggestion list."""

from dataclasses import dataclass, field
import re

import blf
import bpy
import gpu

from . import skin
from .insertion import preference_separator, variable_text
from .node_canvas import body_fields, visible_bounds
from .paths import VARIABLES, main_preview, node_preview, set_template, template_for


ACTIVE = {}
WORD = re.compile(r"\w+|[^\w\s]+")


def chinese():
    return bpy.app.translations.locale.startswith("zh")


def localized(en, zh):
    return zh if chinese() else en


def inside(bounds, x, y):
    left, bottom, right, top = bounds
    return left <= x <= right and bottom <= y <= top


def clean_input(value):
    return value.replace("\r", "").replace("\n", "").replace("\0", "")


@dataclass
class Buffer:
    value: str
    caret: int = 0
    anchor: int = 0
    undo: list = field(default_factory=list)
    redo: list = field(default_factory=list)

    def move(self, pos, select=False):
        self.caret = max(0, min(len(self.value), pos))
        if not select:
            self.anchor = self.caret

    def selection(self):
        return sorted((self.anchor, self.caret))

    def replace(self, value):
        left, right = self.selection()
        self.undo.append((self.value, self.caret, self.anchor))
        self.redo.clear()
        self.value = self.value[:left] + value + self.value[right:]
        self.move(left + len(value))

    def restore(self, source, destination):
        if source:
            destination.append((self.value, self.caret, self.anchor))
            self.value, self.caret, self.anchor = source.pop()

    def boundary(self, direction):
        if direction < 0:
            return max((m.start() for m in WORD.finditer(self.value) if m.start() < self.caret), default=0)
        return next((m.end() for m in WORD.finditer(self.value) if m.end() > self.caret), len(self.value))


@dataclass(frozen=True)
class Suggestion:
    text: str
    en: str = ""
    zh: str = ""
    shortcut: bool = False

    def matches(self, query):
        searchable = f"{self.text} {self.en} {self.zh}".casefold()
        return all(word in searchable for word in query)


class OUTPUTPATH_OT_edit(bpy.types.Operator):
    bl_idname = "outputpath.edit"
    bl_label = "Edit Output Template"
    bl_options = {"INTERNAL", "UNDO"}

    path_field: bpy.props.StringProperty()
    initial_text: bpy.props.StringProperty(options={"SKIP_SAVE", "HIDDEN"})
    body_node: bpy.props.StringProperty(options={"SKIP_SAVE", "HIDDEN"})

    @classmethod
    def description(cls, context, properties):
        node = context.active_node if properties.path_field != "filepath" else None
        return template_for(context.scene, node, properties.path_field)

    def invoke(self, context, event):
        self.scene = context.scene
        self.body = bool(self.body_node)
        if self.body:
            self.node = context.space_data.edit_tree.nodes.get(self.body_node)
        else:
            self.node = context.active_node if self.path_field != "filepath" else None
        if self.path_field != "filepath" and (
            self.node is None or self.node.bl_idname != "CompositorNodeOutputFile"
        ):
            return {"CANCELLED"}
        self.window = context.window
        self.area = context.area
        self.region = (
            next(region for region in self.area.regions if region.type == "UI")
            if self.node and not self.body else context.region
        )
        self.window_key = self.window.as_pointer()
        if self.window_key in ACTIVE:
            return {"CANCELLED"}
        self.original = template_for(self.scene, self.node, self.path_field)
        draft = self.initial_text if self.properties.is_property_set("initial_text") else self.original
        self.buffer = Buffer(clean_input(draft))
        self.query = Buffer("")
        self.searching = False
        self.scale = context.preferences.system.ui_scale
        if not self.body:
            view = self.region.view2d
            span = abs(view.region_to_view(0, 100)[1] - view.region_to_view(0, 0)[1])
            if span:
                self.scale *= 100 / span
        self.font_size = context.preferences.ui_styles[0].widget.points * self.scale
        self.body_rect = dict(body_fields(self.region, self.node, self.scale)).get(self.path_field) if self.body else None
        if self.body and not self.body_rect:
            return {"CANCELLED"}
        addon = context.preferences.addons.get(__package__)
        self.rows = []
        if addon:
            self.rows.extend(
                Suggestion(text, shortcut=True)
                for entry in addon.preferences.shortcuts
                if (text := clean_input(entry.text)).strip()
            )
        self.rows.extend(
            Suggestion("{" + name + "}", en, zh) for name, en, zh in VARIABLES if self.node or name != "node_name"
        )
        if self.node:
            self.rows.append(Suggestion("####", "Frame number, 4 digits", "帧号，补齐四位"))
        else:
            self.rows.append(Suggestion("####", "Sequence frame, 4 digits", "序列帧号，补齐四位"))
        self.y = event.mouse_y - self.region.y
        self.anchor_checked = self.body
        self.hover = None
        self.first = 0
        self.preview_scroll = 0
        self.preview_cache = None
        self.offset = 0
        self.drag = False
        self.error = ""
        self.space = type(context.space_data)
        self.bounds()
        if self.buffer.value == self.original:
            self.buffer.move(self.position(event.mouse_x - self.region.x))
        else:
            self.buffer.move(len(self.buffer.value))
        self.handle = self.space.draw_handler_add(self.draw_editor, (), self.region.type, "POST_PIXEL")
        ACTIVE[self.window_key] = self
        self.area.tag_redraw()
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def bounds(self):
        unit = self.scale
        left = round(17 * unit)
        margin = 57 if self.node else 36
        right = max(left + 40, self.region.width - round(margin * unit))
        height = max(15, round(20 * unit) - 1)
        center = min(self.region.height - height, max(9, self.y))
        bottom = center - height // 2
        self.field_rect = (left, bottom, right, bottom + height)
        if self.body:
            self.field_rect = self.body_rect
            left, bottom, right, _ = self.field_rect
        field_height = self.field_rect[3] - bottom
        self.field_scale = unit * field_height / height
        self.field_font_size = self.font_size * field_height / height
        self.row_height = height
        self.menu_pad = max(3, round(4 * unit))
        self.footer = height + max(12, round(13 * unit)) + self.menu_pad * 2
        gap = max(1, round(unit))
        view_left, view_bottom, view_right, view_top = 0, 0, self.region.width, self.region.height
        if self.body:
            view_left, view_bottom, view_right, view_top = visible_bounds(self.area, self.region)
            width = min(view_right - view_left, max(round(310 * unit), right - left))
            left = max(view_left, min(left, view_right - width))
            right = min(view_right, left + width)
        right = min(right, left + round(400 * unit))
        self.preview_font_size = self.field_font_size
        self.preview_line_height = max(1, round(self.preview_font_size * 1.32))
        preview_text = self.error or self.preview()
        width = max(1, right - left - self.menu_pad * 4)
        cache = (preview_text, width, self.preview_font_size)
        if cache != self.preview_cache:
            self.preview_face = skin.font(preview_text)
            blf.size(self.preview_face, self.preview_font_size)
            self.preview_lines = skin.wrap_text(self.preview_face, preview_text, width)
            self.preview_cache = cache
            self.preview_scroll = 0
        inset = self.menu_pad * 2
        room_for_one = self.footer + height + self.preview_line_height + inset * 2 + self.menu_pad
        room_below = bottom - gap - view_bottom
        room_above = view_top - (self.field_rect[3] + gap)
        above = room_below < room_for_one and room_above > room_below
        available = room_above if above else room_below
        preview_budget = max(self.preview_line_height, available - self.footer - height - inset * 2 - self.menu_pad)
        self.preview_visible = min(len(self.preview_lines), max(1, preview_budget // self.preview_line_height))
        self.preview_scroll = min(self.preview_scroll, len(self.preview_lines) - self.preview_visible)
        preview_height = self.preview_visible * self.preview_line_height + inset * 2
        query = self.query.value.casefold().split()
        self.results = [row for row in self.rows if row.matches(query)]
        capacity = max(1, (available - self.footer - preview_height - self.menu_pad) // self.row_height)
        self.visible = min(len(self.results), capacity)
        self.first = min(self.first, len(self.results) - self.visible)
        menu_height = min(len(self.rows), capacity) * self.row_height + self.footer + preview_height + self.menu_pad
        menu_bottom = self.field_rect[3] + gap if above else bottom - gap - menu_height
        top = menu_bottom + menu_height
        self.menu_rect = (left, menu_bottom, right, top)
        self.preview_rect = (left + self.menu_pad, top - preview_height + self.menu_pad,
                             right - self.menu_pad, top - self.menu_pad)
        self.rows_top = top - preview_height - self.menu_pad
        self.search_rect = (left + self.menu_pad, menu_bottom + self.menu_pad,
                            right - self.menu_pad, menu_bottom + self.menu_pad + height)

    def position(self, x):
        face = skin.font(self.buffer.value)
        blf.size(face, self.field_font_size)
        left = self.field_rect[0]
        start = left + 7 * self.field_scale
        limit = x - start + self.offset
        width = 0.0
        for index, character in enumerate(self.buffer.value):
            char_width = blf.dimensions(face, character)[0]
            if limit < width + char_width / 2:
                return index
            width += char_width
        return len(self.buffer.value)

    def menu_index(self, y):
        top = self.rows_top
        index = (top - y) // self.row_height
        return self.first + index if 0 <= index < self.visible else None

    def preview(self):
        try:
            if self.node:
                directory = self.buffer.value if self.path_field == "directory" else self.node_template("directory")
                filename = self.buffer.value if self.path_field == "file_name" else self.node_template("file_name")
                paths = node_preview(self.scene, self.node, directory, filename)
                return paths[0] if paths else localized("No connected inputs", "没有已连接的输入")
            return main_preview(self.scene, self.buffer.value)
        except (ValueError, RuntimeError) as exc:
            return localized("Invalid template ", "无效模板 ") + str(exc)

    def node_template(self, key):
        return template_for(self.scene, self.node, key)

    def draw_editor(self):
        context = bpy.context
        if context.area != self.area or context.region != self.region:
            return
        theme = context.preferences.themes[0].user_interface
        if not self.anchor_checked:
            self.anchor_checked = True
            center = skin.field_center(self.field_rect, self.y, theme.wcol_text)
            if center is not None:
                self.y = center
        self.bounds()
        shader = gpu.shader.from_builtin("UNIFORM_COLOR")
        gpu.state.blend_set("ALPHA")
        try:
            self.draw_field(shader, theme)
            self.draw_menu(shader, theme)
        finally:
            gpu.state.blend_set("NONE")

    def draw_field(self, shader, theme):
        left, bottom, right, top = self.field_rect
        edit = theme.wcol_text
        fill = tuple(edit.inner if self.searching else edit.inner_sel)
        outline = tuple(edit.outline if self.searching else edit.outline_sel)
        skin.rounded(self.field_rect, edit.roundness * (top - bottom), fill,
                     outline=outline, square_right=True)
        pad = round(7 * self.field_scale)
        width = right - left - 2 * pad
        value = self.buffer.value
        face = skin.font(value)
        blf.size(face, self.field_font_size)
        caret_width = blf.dimensions(face, value[:self.buffer.caret])[0]
        self.offset = min(self.offset, caret_width)
        self.offset = max(0, self.offset, caret_width - width + 2)
        x = left + pad - self.offset
        start, end = self.buffer.selection()
        if start != end:
            sel_start = max(left + 1, x + blf.dimensions(face, value[:start])[0])
            sel_end = min(right - 1, x + blf.dimensions(face, value[:end])[0])
            if sel_end > sel_start:
                skin.rect(shader, (sel_start, bottom + 3, sel_end, top - 3), tuple(edit.item))
        blf.clipping(face, left + 2, bottom, right - 2, top)
        blf.enable(face, blf.CLIPPING)
        try:
            color = edit.text if self.searching else edit.text_sel
            skin.text(face, value, x, (bottom + top) / 2 - self.field_font_size * 0.34, (*color, 1.0))
        finally:
            blf.disable(face, blf.CLIPPING)
        if not self.searching:
            cursor = max(left + 2, min(right - 2, x + caret_width))
            skin.rect(shader, (cursor, bottom + 3, cursor + 1, top - 3), self.cursor_color(theme))

    def baseline(self, bottom, top):
        return (bottom + top) / 2 - self.font_size * 0.34

    def cursor_color(self, theme):
        return (*theme.widget_text_cursor[:3], 1.0)

    def draw_menu(self, shader, theme):
        left, bottom, right, top = self.menu_rect
        menu = theme.wcol_menu_back
        item = theme.wcol_menu_item
        radius = menu.roundness * self.row_height
        shadow_y = round(3 * self.scale)
        shadow = (left, bottom - shadow_y, right, top - shadow_y)
        skin.rounded(shadow, radius, (0.0, 0.0, 0.0, 0.27), feather=max(1.0, 4 * self.scale))
        skin.rounded(self.menu_rect, radius, tuple(menu.inner), outline=tuple(menu.outline))

        inset = self.menu_pad * 2
        text_left, text_right = left + inset, right - inset
        self.draw_preview(shader, theme)
        row_top = self.rows_top
        token_face = skin.font()
        blf.size(token_face, self.font_size)
        for row in range(self.visible):
            index = self.first + row
            suggestion = self.results[index]
            y = row_top - (row + 1) * self.row_height
            hovered = self.hover == index
            if hovered:
                row_rect = (left + self.menu_pad, y, right - self.menu_pad, y + self.row_height)
                skin.rounded(row_rect, item.roundness * self.row_height,
                             tuple(item.inner_sel), outline=tuple(item.outline_sel))
            color = item.text_sel if hovered else item.text
            if row and not suggestion.shortcut and self.results[index - 1].shortcut:
                divider_y = y + self.row_height
                skin.rect(shader, (text_left, divider_y, text_right, divider_y + 1),
                          tuple(menu.outline))
            description = localized(suggestion.en, suggestion.zh)
            name_face = skin.font(suggestion.text)
            blf.size(name_face, self.font_size)
            face = skin.font(description)
            blf.size(face, self.font_size)
            gap = 10 * self.scale
            available = text_right - text_left - gap
            caption_width = blf.dimensions(face, description)[0]
            token_width = available - min(caption_width, available * 0.42)
            name = skin.fit_text(name_face, suggestion.text, token_width)
            remaining = available - blf.dimensions(name_face, name)[0]
            description = skin.fit_text(face, description, remaining)
            description_x = text_right - blf.dimensions(face, description)[0]
            text_y = self.baseline(y, y + self.row_height)
            skin.text(name_face, name, text_left, text_y, (*color, 1.0))
            skin.text(face, description, description_x, text_y, (*color, 0.8))

        muted = (*item.text, 0.75)
        if not self.results:
            message = localized("No matches", "没有匹配项")
            face = skin.font(message)
            blf.size(face, self.font_size)
            skin.text(face, message, text_left, self.baseline(row_top - self.row_height, row_top), muted)
        if self.visible < len(self.results):
            status = f"{self.first + 1}–{self.first + self.visible}/{len(self.results)}"
            blf.size(token_face, self.font_size * 0.9)
            x = text_right - blf.dimensions(token_face, status)[0]
            skin.text(token_face, status, x, self.search_rect[3] + 4 * self.scale, muted)
        self.draw_search(shader, theme)

    def draw_preview(self, shader, theme):
        left, bottom, right, top = self.preview_rect
        style = theme.wcol_text
        skin.rounded(self.preview_rect, style.roundness * self.row_height, tuple(style.inner),
                     outline=tuple(style.outline))
        face = self.preview_face
        blf.size(face, self.preview_font_size)
        lines = self.preview_lines[self.preview_scroll:self.preview_scroll + self.preview_visible]
        y = top - self.menu_pad - self.preview_font_size
        for line in lines:
            skin.text(face, line, left + self.menu_pad, y, (*style.text, 1.0))
            y -= self.preview_line_height
        divider_y = bottom - self.menu_pad
        skin.rect(shader, (left, divider_y, right, divider_y + 1), tuple(theme.wcol_menu_back.outline))

    def draw_search(self, shader, theme):
        left, bottom, right, top = self.search_rect
        style = theme.wcol_text
        fill = tuple(style.inner_sel if self.searching else style.inner)
        outline = tuple(style.outline_sel if self.searching else style.outline)
        skin.rounded(self.search_rect, style.roundness * (top - bottom), fill, outline=outline)
        color = (*style.text, 1.0)
        skin.search_icon(shader, left + 10 * self.scale, (bottom + top) / 2 + self.scale,
                         10 * self.scale, (*style.text, 0.86))
        x = left + 22 * self.scale
        label = self.query.value
        placeholder = localized("Search shortcuts and variables", "搜索快捷字符串和变量")
        face = skin.font(label or placeholder)
        blf.size(face, self.font_size)
        if label:
            if self.searching:
                caret = x + blf.dimensions(face, label[:self.query.caret])[0]
                start, end = self.query.selection()
                if start != end:
                    sel_left = x + blf.dimensions(face, label[:start])[0]
                    sel_right = x + blf.dimensions(face, label[:end])[0]
                    if sel_left < right - 2:
                        skin.rect(shader, (sel_left, bottom + 2, min(sel_right, right - 2), top - 2),
                                  tuple(style.item))
                if caret < right - 2:
                    skin.rect(shader, (caret, bottom + 3, caret + 1, top - 3), self.cursor_color(theme))
        else:
            label = placeholder
            color = (*style.text, 0.62)
            if self.searching:
                skin.rect(shader, (x, bottom + 3, x + 1, top - 3), self.cursor_color(theme))
        blf.clipping(face, x, bottom, right - 4, top)
        blf.enable(face, blf.CLIPPING)
        try:
            skin.text(face, label, x + 1, self.baseline(bottom, top), color)
        finally:
            blf.disable(face, blf.CLIPPING)

    def close(self):
        if getattr(self, "handle", None) is not None:
            self.space.draw_handler_remove(self.handle, self.region.type)
            self.handle = None
        ACTIVE.pop(self.window_key, None)
        try:
            self.area.tag_redraw()
        except ReferenceError:
            pass

    def cancel(self, context):
        self.close()

    def commit(self, *, leaving=False):
        if self.buffer.value != self.original:
            try:
                set_template(self.scene, self.node, self.path_field, self.buffer.value)
            except (ValueError, RuntimeError, TypeError) as exc:
                self.error = localized("Invalid template ", "无效模板 ") + str(exc)
                if not leaving:
                    return False
                self.report({"WARNING"}, self.error)
        self.close()
        return True

    def modal(self, context, event):
        if self.handle is None:
            return {"CANCELLED"}
        try:
            if self.area.type != ("NODE_EDITOR" if self.node else "PROPERTIES"):
                self.close()
                return {"CANCELLED", "PASS_THROUGH"}
            if event.type == "WINDOW_DEACTIVATE":
                self.commit(leaving=True)
                return {"FINISHED", "PASS_THROUGH"}
            return self.handle_event(context, event)
        except ReferenceError:
            self.close()
            return {"CANCELLED", "PASS_THROUGH"}

    def handle_event(self, context, event):
        self.bounds()
        x = event.mouse_x - self.region.x
        y = event.mouse_y - self.region.y
        in_field = inside(self.field_rect, x, y)
        in_menu = inside(self.menu_rect, x, y)
        if event.type == "MOUSEMOVE":
            hover = self.menu_index(y) if in_menu else None
            if self.drag:
                self.buffer.move(self.position(x), select=True)
            if self.drag or self.hover != hover:
                self.hover = hover
                self.area.tag_redraw()
            return {"PASS_THROUGH"}
        if event.type == "LEFTMOUSE" and event.value == "RELEASE":
            self.drag = False
            return {"RUNNING_MODAL"} if in_field or in_menu else {"PASS_THROUGH"}
        if event.value not in {"PRESS", "DOUBLE_CLICK"}:
            return {"PASS_THROUGH"}
        if event.type == "LEFTMOUSE" and in_field:
            self.searching = False
            self.buffer.move(self.position(x), select=event.shift)
            self.drag = True
        elif event.type == "LEFTMOUSE" and inside(self.search_rect, x, y):
            self.searching = True
            self.query.move(len(self.query.value))
        elif event.type == "LEFTMOUSE" and in_menu:
            index = self.menu_index(y)
            if index is not None:
                self.insert_suggestion(context, self.results[index])
                self.searching = False
        elif event.type == "RIGHTMOUSE" and (in_field or in_menu):
            return {"RUNNING_MODAL"}
        elif event.type in {"LEFTMOUSE", "RIGHTMOUSE", "MIDDLEMOUSE"}:
            self.commit(leaving=True)
            return {"FINISHED", "PASS_THROUGH"}
        elif event.type in {"WHEELUPMOUSE", "WHEELDOWNMOUSE"}:
            if not in_menu:
                self.commit(leaving=True)
                return {"FINISHED", "PASS_THROUGH"}
            step = 1 if event.type == "WHEELDOWNMOUSE" else -1
            if inside(self.preview_rect, x, y) and len(self.preview_lines) > self.preview_visible:
                maximum = len(self.preview_lines) - self.preview_visible
                self.preview_scroll = min(maximum, max(0, self.preview_scroll + step))
            else:
                self.first = min(len(self.results) - self.visible, max(0, self.first + step))
        elif event.type == "ESC":
            if self.searching:
                self.query = Buffer("")
                self.searching = False
                self.first = 0
                self.area.tag_redraw()
                return {"RUNNING_MODAL"}
            self.close()
            return {"CANCELLED"}
        elif event.type in {"RET", "NUMPAD_ENTER"} and self.searching:
            if self.results:
                self.insert_suggestion(context, self.results[self.first])
                self.searching = False
        elif event.type == "TAB" and not event.shift:
            self.searching = not self.searching
        elif event.type in {"RET", "NUMPAD_ENTER", "TAB", "F12"}:
            if self.commit():
                return {"FINISHED", "PASS_THROUGH"} if event.type == "F12" else {"FINISHED"}
            self.area.tag_redraw()
            return {"RUNNING_MODAL"}
        elif not self.keyboard(context, event):
            return {"PASS_THROUGH"}
        self.error = ""
        self.area.tag_redraw()
        return {"RUNNING_MODAL"}

    def insert_suggestion(self, context, suggestion):
        if suggestion.shortcut:
            self.buffer.replace(suggestion.text)
            return
        first, last = self.buffer.selection()
        inserted = variable_text(self.buffer.value, first, last, suggestion.text, preference_separator(context))
        self.buffer.replace(inserted)

    def keyboard(self, context, event):
        key = event.type
        buffer = self.query if self.searching else self.buffer
        old_query = self.query.value
        first, last = buffer.selection()
        shortcut = event.ctrl or event.oskey
        clipboard = context.window_manager
        if shortcut and key == "A":
            buffer.anchor, buffer.caret = 0, len(buffer.value)
        elif shortcut and key in {"C", "X"}:
            if first != last:
                clipboard.clipboard = buffer.value[first:last]
                if key == "X":
                    buffer.replace("")
        elif shortcut and key == "V":
            buffer.replace(clean_input(clipboard.clipboard))
        elif shortcut and (key == "Y" or (key == "Z" and event.shift)):
            buffer.restore(buffer.redo, buffer.undo)
        elif shortcut and key == "Z":
            buffer.restore(buffer.undo, buffer.redo)
        elif key in {"LEFT_ARROW", "RIGHT_ARROW", "HOME", "END"}:
            direction = -1 if key in {"LEFT_ARROW", "HOME"} else 1
            if key in {"HOME", "END"}:
                position = 0 if direction < 0 else len(buffer.value)
            elif shortcut:
                position = buffer.boundary(direction)
            elif first != last and not event.shift:
                position = first if direction < 0 else last
            else:
                position = buffer.caret + direction
            buffer.move(position, select=event.shift)
        elif key in {"BACK_SPACE", "DEL"}:
            direction = -1 if key == "BACK_SPACE" else 1
            if first == last:
                position = buffer.boundary(direction) if shortcut else buffer.caret + direction
                buffer.move(position, select=True)
            if buffer.anchor != buffer.caret:
                buffer.replace("")
        elif event.unicode and event.unicode.isprintable() and not shortcut:
            buffer.replace(event.unicode)
        else:
            return False
        if old_query != self.query.value:
            self.first = 0
            self.hover = None
        return True
