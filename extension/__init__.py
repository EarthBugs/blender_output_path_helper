# SPDX-FileCopyrightText: 2026 EarthBugs
# Applies to original contributions by EarthBugs.

"""Output Path Assistant for Blender 5.2."""

import os

import bpy
from bl_ui import properties_output, space_node

from . import node_canvas, skin, still_output, widgets
from .editor import ACTIVE, OUTPUTPATH_OT_edit, localized
from .insertion import OUTPUTPATH_OT_edit_shortcuts, OUTPUTPATH_Preferences, OUTPUTPATH_Shortcut
from .paths import main_preview, node_preview, prepare_render, preview_frame, set_template, template_for


class OUTPUTPATH_OT_browse(bpy.types.Operator):
    bl_idname = "outputpath.browse"
    bl_label = "Browse Output Path"
    bl_options = {"INTERNAL", "UNDO"}

    filepath: bpy.props.StringProperty(
        subtype="FILE_PATH", options={"SKIP_SAVE", "PATH_SUPPORTS_BLEND_RELATIVE"}
    )
    directory: bpy.props.StringProperty(
        subtype="DIR_PATH", options={"SKIP_SAVE", "PATH_SUPPORTS_BLEND_RELATIVE"}
    )
    path_field: bpy.props.StringProperty(default="filepath")
    relative_path: bpy.props.BoolProperty(name="Relative Path", default=True)

    def invoke(self, context, event):
        self.scene = context.scene
        self.node = context.active_node if self.path_field != "filepath" else None
        if self.path_field == "directory":
            self.directory = bpy.path.abspath(self.node.directory)
        elif self.path_field == "file_name":
            self.filepath = bpy.path.abspath(os.path.join(self.node.directory, self.node.file_name))
        else:
            self.filepath = self.scene.render.filepath
        self.relative_path = bool(bpy.data.filepath and context.preferences.filepaths.use_relative_paths)
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        scene = getattr(self, "scene", context.scene)
        node = getattr(self, "node", None)
        selected = self.filepath
        if node and self.path_field == "directory":
            selected = self.directory
        elif node and self.path_field == "file_name":
            selected = os.path.basename(selected)
        try:
            set_template(scene, node, self.path_field, selected)
        except (RuntimeError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class OUTPUTPATH_OT_copy_preview(bpy.types.Operator):
    bl_idname = "outputpath.copy_preview"
    bl_label = "Copy Output Path"
    bl_options = {"INTERNAL"}

    path: bpy.props.StringProperty(options={"SKIP_SAVE"})

    @classmethod
    def description(cls, context, properties):
        return properties.path

    def execute(self, context):
        context.window_manager.clipboard = self.path
        self.report({"INFO"}, localized("Path copied", "已复制路径"))
        return {"FINISHED"}


def path_field(layout, scene, node, field):
    row = layout.row(align=True)
    row.enabled = (node.id_data if node else scene).is_editable
    row.prop(node if node else scene, widgets.displayed_property(bpy.context, scene, node, field), text="")
    row.operator(OUTPUTPATH_OT_browse.bl_idname, text="", icon="FILE_FOLDER").path_field = field


def preview_line(layout, path):
    row = layout.row(align=True)
    row.alignment = "LEFT"
    row.operator(
        OUTPUTPATH_OT_copy_preview.bl_idname, text=path, translate=False, icon="FILE", emboss=False
    ).path = path


def warning(layout, exc):
    layout.label(text=localized("Invalid template ", "无效模板 ") + str(exc), icon="ERROR", translate=False)


# The standard output settings in this panel follow Blender's properties_output.py.
# SPDX-FileCopyrightText: 2018-2023 Blender Authors
def draw_main(self, context):
    layout = self.layout
    layout.use_property_split = False
    layout.use_property_decorate = False

    scene = context.scene
    render = scene.render
    image_settings = render.image_settings
    options = layout.column()
    options.active = render.save_output
    path_field(options, scene, None, "filepath")

    if render.save_output:
        try:
            preview_line(layout, main_preview(scene, template_for(scene, None, "filepath")))
        except (ValueError, RuntimeError) as exc:
            warning(layout, exc)
    else:
        layout.label(text=localized("Main output is disabled", "主输出已禁用"), icon="INFO", translate=False)

    options = layout.column()
    options.active = render.save_output
    options.use_property_split = True
    col = options.column(heading="Saving")
    col.prop(scene, "output_path_helper_save_on_f12", text=localized("Save Still on F12", "F12 保存单帧"),
             translate=False)
    col.prop(render, "use_file_extension")
    col.prop(render, "use_render_cache")
    options.template_image_settings(image_settings, color_management=False)
    if not render.is_movie_format:
        col = options.column(heading="Image Sequence")
        col.prop(render, "use_overwrite")
        col.prop(render, "use_placeholder")


class OUTPUTPATH_UL_items(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index=0):
        layout.prop(item, "name", text="", emboss=False)


# The standard File Output controls below follow Blender's node_composite_file_output.cc.
# SPDX-FileCopyrightText: 2006 Blender Authors
def draw_node_format(layout, scene, owner):
    col = layout.column(align=True)
    col.use_property_split = True
    col.use_property_decorate = False
    col.prop(owner, "save_as_render")
    col.template_image_settings(owner.format, color_management=owner.save_as_render)
    if not owner.save_as_render:
        col.prop(owner.format.linear_colorspace_settings, "name", text="Color Space")
    if scene.render.use_multiview:
        col.template_image_views(owner.format)


def draw_node_items(layout, scene, node, multilayer):
    row = layout.row()
    row.template_list(OUTPUTPATH_UL_items.__name__, "", node, "file_output_items", node, "active_item_index", rows=3)
    col = row.column(align=True)
    col.operator("node.file_output_item_add", text="", icon="ADD")
    col.operator("node.file_output_item_remove", text="", icon="REMOVE")
    col.separator()
    for direction in ("UP", "DOWN"):
        op = col.operator("node.file_output_item_move", text="", icon=f"TRIA_{direction}")
        op.direction = direction
    if not 0 <= node.active_item_index < len(node.file_output_items):
        return
    item = node.file_output_items[node.active_item_index]
    col = layout.column(align=True)
    col.use_property_split = True
    col.use_property_decorate = False
    col.prop(item, "socket_type")
    if item.socket_type == "VECTOR":
        col.prop(item, "vector_socket_dimensions")
    if not multilayer:
        col.prop(item, "override_node_format")
        if item.override_node_format:
            head, body = layout.panel("item_format")
            head.label(text="Item Format")
            if body:
                draw_node_format(body, scene, item)


def draw_node(self, context):
    node = context.active_node
    if not node or node.bl_idname != "CompositorNodeOutputFile":
        return NATIVE_NODE_DRAW(self, context)
    scene = context.scene
    layout = self.layout
    layout.use_property_decorate = False
    path_field(layout, scene, node, "directory")
    path_field(layout, scene, node, "file_name")
    draw_node_preview(layout, scene, node)

    layout.prop(node.format, "media_type", expand=True)
    multilayer = node.format.media_type == "MULTI_LAYER_IMAGE"
    header, body = layout.panel("node_format")
    header.label(text="Node Format")
    if body:
        draw_node_format(body, scene, node)
    header, body = layout.panel("file_output_items")
    header.label(text="Layers" if multilayer else "Images")
    if body:
        draw_node_items(body, scene, node, multilayer)
    header, body = layout.panel("output_paths", default_closed=True)
    header.label(text="Output Paths")
    if body:
        body.prop(node, "use_file_extension")


def draw_node_preview(box, scene, node):
    if node.mute or not scene.render.use_compositing:
        box.label(text=localized("File Output is inactive", "文件输出未启用"), icon="INFO", translate=False)
        return
    try:
        paths = node_preview(
            scene, node, template_for(scene, node, "directory"), template_for(scene, node, "file_name")
        )
    except (ValueError, RuntimeError) as exc:
        warning(box, exc)
        return
    if not paths:
        box.label(text=localized("No connected inputs", "没有已连接的输入"), icon="INFO", translate=False)
        return
    frame = preview_frame(scene)
    box.label(
        text=localized(f"Preview · Frame {frame}", f"预览 · 第 {frame} 帧"),
        translate=False,
    )
    for path in paths:
        preview_line(box, path)


CLASSES = (
    OUTPUTPATH_Shortcut, OUTPUTPATH_Preferences, OUTPUTPATH_OT_edit_shortcuts,
    OUTPUTPATH_OT_edit, OUTPUTPATH_OT_browse, OUTPUTPATH_OT_copy_preview,
    OUTPUTPATH_UL_items, node_canvas.OUTPUTPATH_OT_watch_canvas, still_output.OUTPUTPATH_OT_render_frame,
)
NATIVE_DRAW = None
NATIVE_NODE_DRAW = None


def register():
    global NATIVE_DRAW, NATIVE_NODE_DRAW
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    still_output.register()
    widgets.register()
    node_canvas.register()
    render_draws = properties_output.RENDER_PT_output._dyn_ui_initialize()
    NATIVE_DRAW = render_draws[0]
    render_draws[0] = draw_main
    node_draws = space_node.NODE_PT_active_node_properties._dyn_ui_initialize()
    NATIVE_NODE_DRAW = node_draws[0]
    node_draws[0] = draw_node
    bpy.app.handlers.render_init.append(prepare_render)


def unregister():
    global NATIVE_DRAW, NATIVE_NODE_DRAW
    if prepare_render in bpy.app.handlers.render_init:
        bpy.app.handlers.render_init.remove(prepare_render)
    for editor in list(ACTIVE.values()):
        editor.close()
    node_canvas.unregister()
    still_output.unregister()
    widgets.unregister()
    skin.release()
    node_draws = space_node.NODE_PT_active_node_properties._dyn_ui_initialize()
    if NATIVE_NODE_DRAW is not None and draw_node in node_draws:
        node_draws[node_draws.index(draw_node)] = NATIVE_NODE_DRAW
    NATIVE_NODE_DRAW = None
    render_draws = properties_output.RENDER_PT_output._dyn_ui_initialize()
    if NATIVE_DRAW is not None and draw_main in render_draws:
        render_draws[render_draws.index(draw_main)] = NATIVE_DRAW
    NATIVE_DRAW = None
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
