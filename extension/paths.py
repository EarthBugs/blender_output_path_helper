"""Resolve preview paths and synchronize assistant templates to Blender RNA."""

import os
import re

import bpy
from bpy.app.handlers import persistent

from .insertion import SEPARATOR_CHARACTERS, version_prefix
from .still_output import saves_on_f12


VARIABLES = (
    ("blend_name", "Blend file name", "工程文件名"),
    ("proj_name", "Project name without version", "去除版本号的工程名"),
    ("proj_ver", "Project version from file name", "文件名中的工程版本号"),
    ("blend_dir", "Blend file folder", "工程文件目录"),
    ("blend_name_lib", "Source library file name", "链接源文件名"),
    ("blend_dir_lib", "Source library folder", "链接源文件目录"),
    ("scene_name", "Render scene", "渲染场景名"),
    ("camera_name", "Render camera", "渲染摄像机名"),
    ("fps", "Scene frame rate", "场景帧率"),
    ("resolution_x", "Output width", "实际输出宽度"),
    ("resolution_y", "Output height", "实际输出高度"),
    ("node_name", "File Output node name", "文件输出节点名"),
    ("render_color_space", "Linear working space", "线性工作空间"),
    ("range", "Render frame range", "渲染起止帧"),
    ("renderer", "Render engine", "渲染引擎"),
)

CUSTOM_NAMES = {"render_color_space", "range", "renderer", "proj_name", "proj_ver"}
NATIVE_NAMES = {name for name, _, _ in VARIABLES} - CUSTOM_NAMES
NUMERIC_NAMES = {"fps", "resolution_x", "resolution_y"}
FORMAT_SPEC = re.compile(r"#*(?:\.#+)?")
ILLEGAL_COMPONENT = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
FRAME_RUN = re.compile(r"#+")
MOVIE_EXTENSIONS = {
    "MPEG4": (".mp4", ".mpg", ".mpeg"),
    "MKV": (".mkv",),
    "WEBM": (".webm",),
    "AVI": (".avi",),
    "DV": (".dv",),
    "FLASH": (".flv",),
    "MPEG1": (".mpg", ".mpeg"),
    "MPEG2": (".dvd", ".vob", ".mpg", ".mpeg"),
    "OGG": (".ogv", ".ogg"),
    "QUICKTIME": (".mov",),
}
META_PREFIX = "output_path_helper_"
LEGACY_META_PREFIX = "output_path_" + "assistant_"

EXTENSIONS = {
    "BMP": (".bmp",),
    "IRIS": (".rgb", ".sgi"),
    "PNG": (".png",),
    "JPEG": (".jpg", ".jpeg"),
    "JPEG2000": (".jp2", ".j2c"),
    "TARGA": (".tga",),
    "TARGA_RAW": (".tga",),
    "CINEON": (".cin",),
    "DPX": (".dpx",),
    "OPEN_EXR": (".exr",),
    "OPEN_EXR_MULTILAYER": (".exr",),
    "HDR": (".hdr",),
    "TIFF": (".tif", ".tiff"),
    "WEBP": (".webp",),
    "AVIF": (".avif",),
}


def parts(template):
    pos = 0
    while pos < len(template):
        char = template[pos]
        if char not in "{}":
            end = pos + 1
            while end < len(template) and template[end] not in "{}":
                end += 1
            yield template[pos:end], None, ""
        elif template[pos:pos + 2] in ("{{", "}}"):
            end = pos + 2
            yield template[pos:end], None, ""
        elif char == "{":
            end = template.find("}", pos + 1) + 1
            if not end:
                raise ValueError(template[pos:])
            name, _, spec = template[pos + 1:end - 1].partition(":")
            yield template[pos:end], name, spec
        else:
            raise ValueError(template[pos:])
        pos = end


def camera_at_frame(scene):
    camera = scene.camera
    previous = None
    first = None
    for marker in scene.timeline_markers:
        if not marker.camera:
            continue
        if first is None or marker.frame < first.frame:
            first = marker
        if marker.frame <= scene.frame_current and (
            previous is None or previous.frame < marker.frame
        ):
            previous = marker
    if previous:
        return previous.camera
    return first.camera if first else camera


def engine_name(render):
    engine = render.engine
    entry = render.bl_rna.properties["engine"].enum_items.get(engine)
    if entry:
        return entry.name
    builtins = {"CYCLES": "Cycles", "BLENDER_EEVEE": "EEVEE", "BLENDER_WORKBENCH": "Workbench"}
    for render_engine in bpy.types.RenderEngine.__subclasses__():
        if getattr(render_engine, "bl_idname", None) == engine:
            return render_engine.bl_label
    return builtins.get(engine, engine)


def safe_component(value):
    return ILLEGAL_COMPONENT.sub("_", value).rstrip(". ") or "_"


def project_parts(name, prefix):
    matches = list(re.finditer(re.escape(prefix) + r"[0-9]+", name))
    if not matches:
        return name, ""

    version = matches[-1]
    left, right = name[:version.start()], name[version.end():]
    left_name = left.rstrip(SEPARATOR_CHARACTERS)
    right_name = right.lstrip(SEPARATOR_CHARACTERS)
    if not left_name or not right_name:
        return left_name + right_name, version.group()
    if left_name != left:
        right = right_name
    return left + right, version.group()


def custom_values(scene):
    filepath = bpy.data.filepath
    filename = os.path.splitext(os.path.basename(filepath))[0] if filepath else "Unsaved"
    name, version = project_parts(filename, version_prefix(bpy.context.preferences))
    return {
        "proj_name": safe_component(name) if name else "",
        "proj_ver": safe_component(version) if version else "",
        "render_color_space": safe_component(bpy.data.colorspace.working_space),
        "range": f"{scene.frame_start}_{scene.frame_end}",
        "renderer": safe_component(engine_name(scene.render)),
    }


def native_values(scene, node):
    filepath = bpy.data.filepath
    library = node.id_data.library if node else scene.library
    libpath = bpy.path.abspath(library.filepath) if library else filepath
    camera = camera_at_frame(scene)
    render = scene.render
    return {
        "blend_name": safe_component(bpy.path.display_name_from_filepath(filepath)) if filepath else "Unsaved",
        "blend_dir": os.path.dirname(filepath),
        "blend_name_lib": safe_component(bpy.path.display_name_from_filepath(libpath)) if libpath else "Unsaved",
        "blend_dir_lib": os.path.dirname(libpath),
        "scene_name": safe_component(scene.name),
        "camera_name": safe_component(camera.name) if camera else "",
        "fps": render.fps / render.fps_base,
        "resolution_x": render.resolution_x * render.resolution_percentage // 100,
        "resolution_y": render.resolution_y * render.resolution_percentage // 100,
        "node_name": safe_component(node.name) if node else "",
    }


def formatted(value, spec):
    if not spec:
        return str(value)
    integer, _, decimal = spec.partition(".")
    width = len(integer) + (len(decimal) + 1 if decimal and integer else 0)
    return f"{value:0{width}.{len(decimal)}f}"


def resolve(template, scene, node=None, *, preview=False):
    custom = custom_values(scene)
    native = native_values(scene, node) if preview else {}
    result = []
    for text, name, spec in parts(template):
        if name is None:
            result.append(text[0] if preview and text in ("{{", "}}") else text)
        elif name in CUSTOM_NAMES and ":" not in text:
            value = custom[name]
            if not preview:
                value = value.replace("{", "{{").replace("}", "}}")
            result.append(value)
        elif name in NATIVE_NAMES and (name != "node_name" or node):
            if ":" in text and (name not in NUMERIC_NAMES or not spec or not FORMAT_SPEC.fullmatch(spec)):
                raise ValueError(text)
            result.append(formatted(native[name], spec) if preview else text)
        else:
            raise ValueError(text)
    return "".join(result)


def target(scene, node, field):
    return (node, node) if node else (scene, scene.render)


def template_for(scene, node, field):
    store, owner = target(scene, node, field)
    current = getattr(owner, field)
    key = metadata_key(store, field)
    baseline = store.get(key + "_compiled")
    if baseline is not None and current.replace("\\", "/") == baseline.replace("\\", "/"):
        return store.get(key, current)
    return current


def metadata_key(store, field):
    key = META_PREFIX + field
    return LEGACY_META_PREFIX + field if key not in store else key


def set_template(scene, node, field, template):
    store, owner = target(scene, node, field)
    compiled = resolve(template, scene, node)
    key = META_PREFIX + field
    if compiled != getattr(owner, field):
        setattr(owner, field, compiled)
    if compiled != template:
        store[key] = template
        store[key + "_compiled"] = getattr(owner, field)
    elif key in store:
        del store[key]
        del store[key + "_compiled"]
    legacy_key = LEGACY_META_PREFIX + field
    for name in (legacy_key, legacy_key + "_compiled"):
        if name in store:
            del store[name]


def absolute(path, scene, node=None):
    library = node.id_data.library if node else scene.library
    return os.path.normpath(bpy.path.abspath(path, library=library))


def add_extension(path, extensions):
    if not extensions or path.lower().endswith(extensions):
        return path
    stem, suffix = os.path.splitext(path)
    if suffix.lower() in bpy.path.extensions_image:
        path = stem
    return path + extensions[0]


def preview_frame(scene):
    return max(scene.frame_start, min(scene.frame_current, scene.frame_end))


def main_preview(scene, template):
    path = resolve(template, scene, preview=True)
    render = scene.render
    if render.is_movie_format:
        if resolve(template, scene).replace("\\", "/") == render.filepath.replace("\\", "/"):
            return absolute(render.frame_path(), scene)
        return absolute(movie_draft_path(scene, path), scene)
    if saves_on_f12(scene):
        frame = scene.frame_current
        if resolve(template, scene).replace("\\", "/") == render.filepath.replace("\\", "/"):
            return absolute(render.frame_path(frame=frame), scene)
        if not FRAME_RUN.search(os.path.basename(path)):
            path += "####"
        path = insert_frame(path, frame)
        if render.use_file_extension:
            path = bpy.path.ensure_ext(path, render.file_extension)
        return absolute(path, scene)
    if not path or path.endswith(("/", "\\")):
        path += "Untitled"
    path = insert_frame(path, preview_frame(scene))
    if render.use_file_extension and render.file_extension:
        extensions = EXTENSIONS.get(render.image_settings.file_format, (render.file_extension,))
        path = add_extension(path, extensions)
    return absolute(path, scene)


def movie_draft_path(scene, path):
    # Match Blender's movie naming while the draft is still outside the RNA property.
    render = scene.render
    extensions = MOVIE_EXTENSIONS[render.ffmpeg.format]
    if render.use_file_extension and path.lower().endswith(extensions):
        return path
    offset = max(path.rfind("/"), path.rfind("\\")) + 1
    runs = list(FRAME_RUN.finditer(path, offset))
    if runs or render.use_file_extension:
        start, end = runs[-1].span() if runs else (len(path), len(path))
        width = end - start or 4
        path = f"{path[:start]}{scene.frame_start:0{width}d}-{scene.frame_end:0{width}d}{path[end:]}"
    return path + extensions[0] if render.use_file_extension else path


def insert_frame(path, frame):
    offset = max(path.rfind("/"), path.rfind("\\")) + 1
    runs = list(FRAME_RUN.finditer(path[offset:]))
    if not runs:
        return path
    run = runs[-1]
    start = offset + run.start()
    end = start + len(run.group())
    return path[:start] + f"{frame:0{end - start}d}" + path[end:]


def node_preview(scene, node, directory, filename):
    directory = resolve(directory, scene, node, preview=True)
    filename = resolve(filename, scene, node, preview=True)
    outputs = [
        (item, socket)
        for item, socket in zip(node.file_output_items, node.inputs)
        if socket.is_linked and socket.enabled
    ]
    if not outputs:
        return []
    if node.format.media_type == "MULTI_LAYER_IMAGE":
        items = [(filename or "Untitled", node.format)]
    else:
        items = [
            (
                filename + resolve(item.name, scene, node, preview=True),
                item.format if item.override_node_format else node.format,
            )
            for item, _ in outputs
        ]
    filenames = []
    for file, fmt in items:
        path = os.path.join(directory, file) if directory else file
        path = insert_frame(path, preview_frame(scene))
        if node.use_file_extension:
            path = add_extension(path, EXTENSIONS.get(fmt.file_format, ()))
        filenames.append(absolute(path, scene, node))
    return filenames


def output_nodes(tree, visited):
    if not tree or tree.as_pointer() in visited:
        return
    visited.add(tree.as_pointer())
    for node in tree.nodes:
        if node.bl_idname == "CompositorNodeOutputFile":
            yield node
        elif node.type == "GROUP":
            yield from output_nodes(node.node_tree, visited)


def sync_field(scene, node, field):
    storage, _ = target(scene, node, field)
    key = metadata_key(storage, field)
    if key in storage and (node.id_data if node else scene).is_editable:
        template = template_for(scene, node, field)
        if template == storage[key]:
            set_template(scene, node, field, template)


@persistent
def prepare_render(scene, *_):
    sync_field(scene, None, "filepath")
    if scene.render.use_compositing:
        for node in output_nodes(scene.compositing_node_group, set()):
            sync_field(scene, node, "directory")
            sync_field(scene, node, "file_name")
