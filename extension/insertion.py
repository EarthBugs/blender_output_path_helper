"""Choose and apply the separator for a variable inserted from the menu."""

import re

import bpy


DEFAULT_SEPARATOR = "_"
SEPARATOR_CHARACTERS = "_-. +~=,@·‐‑–—"
SEPARATORS = re.compile(f"[{re.escape(SEPARATOR_CHARACTERS)}]+")
PATH_SLASHES = "/\\"
PATH_BOUNDARY = re.compile(f"[{re.escape(PATH_SLASHES)}]")
ADJACENT_BOUNDARIES = SEPARATOR_CHARACTERS + PATH_SLASHES
TEMPLATE = re.compile(r"\{\{|\}\}|\{[^{}]*\}?")


def valid_separator(value):
    return bool(value) and all(char in SEPARATOR_CHARACTERS for char in value)


def variable_text(value, first, last, token, default=DEFAULT_SEPARATOR):
    prefix, suffix = value[:first], value[last:]
    component = PATH_BOUNDARY.split(prefix)[-1]
    # Variable names can have underscores that are not filename separators.
    component = TEMPLATE.sub("\0", component)
    separator = default if valid_separator(default) else DEFAULT_SEPARATOR
    for match in SEPARATORS.finditer(component):
        separator = match.group()
    before = separator if prefix and prefix[-1] not in ADJACENT_BOUNDARIES else ""
    after = separator if suffix and suffix[0] not in ADJACENT_BOUNDARIES else ""
    return before + token + after


def preference_separator(context):
    addon = context.preferences.addons.get(__package__)
    return addon.preferences.default_separator if addon else DEFAULT_SEPARATOR


def mark_preferences_dirty(_shortcut, context):
    context.preferences.is_dirty = True


class OUTPUTPATH_Shortcut(bpy.types.PropertyGroup):
    text: bpy.props.StringProperty(name="Shortcut String", update=mark_preferences_dirty)


class OUTPUTPATH_OT_edit_shortcuts(bpy.types.Operator):
    bl_idname = "outputpath.edit_shortcuts"
    bl_label = "Edit Shortcut Strings"
    bl_options = {"INTERNAL"}

    index: bpy.props.IntProperty(default=-1, options={"SKIP_SAVE"})

    def execute(self, context):
        preferences = context.preferences
        shortcuts = preferences.addons[__package__].preferences.shortcuts
        if self.index == -1:
            shortcuts.add()
        elif 0 <= self.index < len(shortcuts):
            shortcuts.remove(self.index)
        else:
            return {"CANCELLED"}
        preferences.is_dirty = True
        return {"FINISHED"}


class OUTPUTPATH_Preferences(bpy.types.AddonPreferences):
    bl_idname = __package__

    shortcuts: bpy.props.CollectionProperty(type=OUTPUTPATH_Shortcut)

    default_separator: bpy.props.StringProperty(
        name="Default Variable Separator",
        description="Used when the current path component has no separator before the cursor",
        default=DEFAULT_SEPARATOR,
        maxlen=12,
    )

    def draw(self, context):
        chinese = bpy.app.translations.locale.startswith("zh")
        row = self.layout.row()
        row.alert = not valid_separator(self.default_separator)
        row.prop(self, "default_separator", text="默认变量分隔符" if chinese else "Default Variable Separator")
        if row.alert:
            self.layout.label(
                text=("请输入有效的分隔符，例如 _、- 或 ." if chinese
                      else "Enter a valid separator, such as _, - or ."),
                icon="ERROR",
            )

        box = self.layout.box()
        box.label(text="自定义快捷字符串" if chinese else "Custom Shortcut Strings", translate=False)
        for index, shortcut in enumerate(self.shortcuts):
            row = box.row(align=True)
            row.prop(shortcut, "text", text="")
            row.operator("outputpath.edit_shortcuts", text="", icon="X").index = index
        box.operator(
            "outputpath.edit_shortcuts",
            text="新增字符串" if chinese else "Add String",
            icon="ADD",
            translate=False,
        ).index = -1
