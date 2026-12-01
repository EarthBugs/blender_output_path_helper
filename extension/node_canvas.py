"""Route clicks on the native File Output fields in the compositor canvas."""

import blf
import bpy
import gpu
from bpy.app.handlers import persistent

from . import skin
from .paths import template_for

FIELDS = ("directory", "file_name")
_listeners = {}
_enabled = False
_draw_handle = None


def usable(node):
    return (node.bl_idname == "CompositorNodeOutputFile" and node.show_options
            and not node.hide and not node.mute and node.id_data.is_editable)


def _view_rect(node, scale):
    x, y = (round(value * scale) for value in node.location_absolute)
    return x, y - node.dimensions.y, x + node.dimensions.x, y


def body_fields(region, node, scale):
    view = region.view2d
    x, y = (round(value * scale) for value in node.location_absolute)
    unit = round(20 * scale)
    left = x + unit // 2
    right = x + node.width * scale - unit // 2 - unit
    for index, field in enumerate(FIELDS):
        # Blender 5.2 uses a one-unit header, then two stacked path rows.
        top = y - unit * (1.25 + 1.25 * index)
        x0, y0 = view.view_to_region(left, top - unit, clip=False)
        x1, y1 = view.view_to_region(right, top, clip=False)
        if x1 > x0 and y1 > y0:
            yield field, (x0, y0, x1, y1)


def contains(rect, x, y):
    left, bottom, right, top = rect
    return left <= x < right and bottom <= y < top


def visible_bounds(area, region):
    left, bottom, right, top = 0, 0, region.width, region.height
    for item in area.regions:
        if item == region or item.width <= 2 or item.height <= 2:
            continue
        x, y = item.x - region.x, item.y - region.y
        if item.alignment == "TOP":
            top = min(top, y)
        elif item.alignment == "BOTTOM":
            bottom = max(bottom, y + item.height)
        elif item.alignment == "LEFT":
            left = max(left, x + item.width)
        elif item.alignment == "RIGHT":
            right = min(right, x)
    return left, bottom, right, top


def _regions_at(screen, x, y):
    for area in screen.areas:
        if area.type != "NODE_EDITOR" or area.ui_type != "CompositorNodeTree":
            continue
        region = next((item for item in area.regions if item.type == "WINDOW"), None)
        if region is None or not contains((region.x, region.y, region.x + region.width,
                                          region.y + region.height), x, y):
            continue
        if any(item != region and item.width > 2 and item.height > 2
               and contains((item.x, item.y, item.x + item.width, item.y + item.height), x, y)
               for item in area.regions):
            continue
        return area, region
    return None


def _hit(area, region, x, y, scale):
    tree = area.spaces.active.edit_tree
    if tree is None:
        return None
    view_x, view_y = region.view2d.region_to_view(x, y)
    overlapping = [
        (index, node) for index, node in enumerate(tree.nodes)
        if node.type != "FRAME" and contains(_view_rect(node, scale), view_x, view_y)
    ]
    if not overlapping:
        return None
    _, node = max(overlapping, key=lambda item: (item[1].select, item[1] == tree.nodes.active, item[0]))
    if usable(node):
        for field, bounds in body_fields(region, node, scale):
            if contains(bounds, x, y):
                return node, field
    return None


def _draw_templates():
    context = bpy.context
    area, region = context.area, context.region
    if not area or not region or area.ui_type != "CompositorNodeTree":
        return
    tree = area.spaces.active.edit_tree
    if not tree:
        return
    style = context.preferences.themes[0].user_interface.wcol_text
    scale = context.preferences.system.ui_scale
    points = context.preferences.ui_styles[0].widget.points
    view = visible_bounds(area, region)
    for node in tree.nodes:
        if not usable(node):
            continue
        for field, bounds in body_fields(region, node, scale):
            template = template_for(context.scene, node, field)
            if template == getattr(node, field):
                continue
            left, bottom, right, top = bounds
            if not (view[0] <= left < right <= view[2] and view[1] <= bottom < top <= view[3]):
                continue
            if _hit(area, region, (left + right) // 2, (bottom + top) // 2, scale) != (node, field):
                continue
            height = top - bottom
            if height < 7:
                continue
            font_id = skin.font(template)
            size = points * height / 20
            pad = height * .29
            blf.size(font_id, size)
            label = skin.fit_text(font_id, template, right - left - 2 * pad)
            skin.rounded(bounds, style.roundness * height, tuple(style.inner),
                         outline=tuple(style.outline), square_right=True)
            skin.text(font_id, label, left + pad, (bottom + top) / 2 - size * .34, (*style.text, 1.0))
    gpu.state.blend_set("NONE")


class OUTPUTPATH_OT_watch_canvas(bpy.types.Operator):
    bl_idname = "outputpath.watch_canvas"
    bl_label = "Watch File Output Fields"
    bl_options = {"INTERNAL"}

    def invoke(self, context, event):
        self.window = context.window
        self.key = self.window.as_pointer()
        if not _enabled or self.key in _listeners:
            return {"CANCELLED"}
        _listeners[self.key] = self
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if not _enabled or _listeners.get(self.key) is not self:
            return {"CANCELLED", "PASS_THROUGH"}
        if event.type != "LEFTMOUSE" or event.value != "PRESS":
            return {"PASS_THROUGH"}
        from .editor import ACTIVE
        if self.key in ACTIVE or event.ctrl or event.alt or event.oskey:
            return {"PASS_THROUGH"}
        target = _regions_at(self.window.screen, event.mouse_x, event.mouse_y)
        if not target:
            return {"PASS_THROUGH"}
        area, region = target
        hit = _hit(area, region, event.mouse_x - region.x, event.mouse_y - region.y,
                   context.preferences.system.ui_scale)
        if hit:
            node, field = hit
            with context.temp_override(window=self.window, area=area, region=region):
                result = bpy.ops.outputpath.edit("INVOKE_DEFAULT", path_field=field, body_node=node.name)
            if "RUNNING_MODAL" in result:
                return {"RUNNING_MODAL"}
        return {"PASS_THROUGH"}


def _watch_windows():
    if not _enabled or bpy.app.background:
        return None
    manager = bpy.context.window_manager
    if manager:
        visible = {window.as_pointer(): window for window in manager.windows}
        for key in tuple(_listeners):
            if key not in visible:
                _listeners.pop(key)
        for key, window in visible.items():
            if key in _listeners or not window.screen:
                continue
            area = next((area for area in window.screen.areas
                         if area.type == "NODE_EDITOR" and area.ui_type == "CompositorNodeTree"), None)
            if area:
                with bpy.context.temp_override(window=window, area=None, region=None):
                    bpy.ops.outputpath.watch_canvas("INVOKE_DEFAULT")
    return 0.4


@persistent
def _reset_after_load(*_):
    _listeners.clear()


def register():
    global _enabled, _draw_handle
    _enabled = True
    if bpy.app.background:
        return
    _draw_handle = bpy.types.SpaceNodeEditor.draw_handler_add(_draw_templates, (), "WINDOW", "POST_PIXEL")
    bpy.app.handlers.load_post.append(_reset_after_load)
    bpy.app.timers.register(_watch_windows, first_interval=0.0, persistent=True)


def unregister():
    global _enabled, _draw_handle
    _enabled = False
    _listeners.clear()
    if _reset_after_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_reset_after_load)
    if bpy.app.timers.is_registered(_watch_windows):
        bpy.app.timers.unregister(_watch_windows)
    if _draw_handle is not None:
        bpy.types.SpaceNodeEditor.draw_handler_remove(_draw_handle, "WINDOW")
        _draw_handle = None
