"""Route F12 through Blender's output pipeline for a single frame."""

import bpy


KEYMAP_ITEMS = []


def saves_on_f12(scene):
    return scene.render.save_output and scene.output_path_helper_save_on_f12


class OUTPUTPATH_OT_render_frame(bpy.types.Operator):
    bl_idname = "outputpath.render_frame"
    bl_label = "Render and Save Current Frame"
    bl_options = {"INTERNAL"}

    @classmethod
    def poll(cls, context):
        return context.scene is not None and saves_on_f12(context.scene) and bpy.ops.render.render.poll()

    def execute(self, context):
        return self.render_frame(context, "EXEC_DEFAULT")

    def invoke(self, context, _event):
        return self.render_frame(context, "INVOKE_DEFAULT")

    def render_frame(self, context, execution):
        frame = context.scene.frame_current
        result = bpy.ops.render.render(
            execution, animation=True, use_viewport=True, frame_start=frame, frame_end=frame,
        )
        # Blender owns the render job and its modal handler.
        return {"FINISHED"} if "RUNNING_MODAL" in result else result


def register():
    bpy.types.Scene.output_path_helper_save_on_f12 = bpy.props.BoolProperty(
        name="Save Still on F12",
        description="Render the current frame and save it using the scene's output path and format",
        default=False,
    )
    keyconfig = bpy.context.window_manager.keyconfigs.addon
    if keyconfig is not None:
        keymap = keyconfig.keymaps.new(name="Screen", space_type="EMPTY")
        item = keymap.keymap_items.new(OUTPUTPATH_OT_render_frame.bl_idname, "F12", "PRESS", head=True)
        KEYMAP_ITEMS.append((keymap, item))


def unregister():
    for keymap, item in KEYMAP_ITEMS:
        keymap.keymap_items.remove(item)
    KEYMAP_ITEMS.clear()
    del bpy.types.Scene.output_path_helper_save_on_f12
