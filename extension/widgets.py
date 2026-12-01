"""Use a Blender text field until the path editor takes keyboard focus."""

import bpy

from .editor import ACTIVE
from .paths import set_template, template_for


FIELDS = (
    (bpy.types.Scene, "filepath"),
    (bpy.types.CompositorNodeOutputFile, "directory"),
    (bpy.types.CompositorNodeOutputFile, "file_name"),
)

_pending = {}


def property_name(field, editing=False):
    return f"outputpath_{field}_{'display' if editing else 'focus'}"


def displayed_property(context, scene, node, field):
    active = ACTIVE.get(context.window.as_pointer())
    editing = bool(
        active and active.area == context.area and active.scene == scene
        and active.node == node and active.path_field == field
    )
    return property_name(field, editing)


def _getter(field):
    def get(owner):
        if field == "filepath":
            return template_for(owner, None, field)
        return template_for(None, owner, field)
    return get


def _discard(owner, value):
    pass


def _setter(field):
    def set_value(owner, value):
        # The native search field displays Blender's clear button. Typing is
        # committed by the inline editor once it takes over that field.
        context = bpy.context
        if value or not context.window:
            return
        key = context.window.as_pointer()
        if key in ACTIVE or key in _pending:
            return
        if field == "filepath":
            set_template(owner, None, field, "")
        elif context.scene:
            set_template(context.scene, owner, field, "")
    return set_value


def _search(field):
    def search(owner, context, text):
        if not context.window or not context.area or not context.region:
            return ()
        key = context.window.as_pointer()
        if key in ACTIVE:
            return ()
        window, area, region = context.window, context.area, context.region
        if key not in _pending:
            if not bpy.app.timers.is_registered(_open_scheduled):
                bpy.app.timers.register(_open_scheduled, first_interval=0.0)
        _pending[key] = (window, area, region, owner, field, text)
        return ()
    return search


def _open_scheduled():
    requests = tuple(_pending.items())
    for key, (window, area, region, owner, field, text) in requests:
        try:
            if key in ACTIVE or not window.screen or not any(a == area for a in window.screen.areas):
                continue
            with bpy.context.temp_override(window=window, area=area, region=region):
                target = bpy.context.scene if field == "filepath" else bpy.context.active_node
                if owner == target:
                    bpy.ops.outputpath.edit("INVOKE_DEFAULT", path_field=field, initial_text=text)
        except (ReferenceError, TypeError):
            # The workspace or editor can be closed before the next UI tick.
            pass
        finally:
            _pending.pop(key, None)
    return None


def register():
    for owner_type, field in FIELDS:
        options = {"SKIP_SAVE", "HIDDEN"}
        setattr(owner_type, property_name(field), bpy.props.StringProperty(
            get=_getter(field), set=_setter(field), search=_search(field), options=options,
        ))
        setattr(owner_type, property_name(field, True), bpy.props.StringProperty(
            get=_getter(field), set=_discard, options=options,
        ))


def unregister():
    if bpy.app.timers.is_registered(_open_scheduled):
        bpy.app.timers.unregister(_open_scheduled)
    _pending.clear()
    for owner_type, field in FIELDS:
        delattr(owner_type, property_name(field))
        delattr(owner_type, property_name(field, True))
