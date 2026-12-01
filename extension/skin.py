"""Theme-aware drawing primitives for the inline path editor."""

import os
import re

import blf
import bpy
import gpu
from gpu_extras.batch import batch_for_shader


_fonts = {}
_round_shader = None
_cjk = re.compile(r"[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef]")


def font(value=""):
    preferences = bpy.context.preferences
    folder = bpy.utils.system_resource("DATAFILES", path="fonts")
    filename = "Noto Sans CJK Regular.woff2" if _cjk.search(value) else "Inter.woff2"
    path = preferences.view.font_path_ui or os.path.join(folder or "", filename)
    path = bpy.path.abspath(path)
    if path not in _fonts:
        loaded = blf.load(path) if os.path.isfile(path) else -1
        _fonts[path] = loaded
    return max(0, _fonts[path])


def release():
    global _round_shader
    for path, font_id in _fonts.items():
        if font_id >= 0:
            blf.unload(path)
    _fonts.clear()
    _round_shader = None


def _quad(shader, bounds):
    left, bottom, right, top = bounds
    vertices = ((left, bottom), (right, bottom), (right, top), (left, top))
    return batch_for_shader(shader, "TRI_FAN", {"pos": vertices})


def rect(shader, bounds, color):
    gpu.state.blend_set("ALPHA")
    shader.bind()
    shader.uniform_float("color", color)
    _quad(shader, bounds).draw(shader)


def _shader():
    global _round_shader
    if _round_shader is None:
        interface = gpu.types.GPUStageInterfaceInfo("output_path_coordinates")
        interface.smooth("VEC2", "pixel")
        info = gpu.types.GPUShaderCreateInfo()
        info.vertex_in(0, "VEC2", "pos")
        info.vertex_out(interface)
        info.fragment_out(0, "VEC4", "fragColor")
        info.push_constant("VEC4", "transform")
        info.push_constant("VEC4", "bounds")
        info.push_constant("VEC4", "radii")
        info.push_constant("VEC4", "fill")
        info.push_constant("VEC4", "outline")
        info.push_constant("FLOAT", "stroke")
        info.push_constant("FLOAT", "feather")
        info.vertex_source("""
            void main()
            {
                pixel = pos;
                gl_Position = vec4(pos * transform.xy + transform.zw, 0.0, 1.0);
            }
        """)
        info.fragment_source("""
            void main()
            {
                vec2 half_size = (bounds.zw - bounds.xy) * 0.5;
                vec2 local_pos = pixel - (bounds.xy + half_size);
                float radius = local_pos.x < 0.0
                    ? (local_pos.y < 0.0 ? radii.x : radii.w)
                    : (local_pos.y < 0.0 ? radii.y : radii.z);
                vec2 edge = abs(local_pos) - half_size + radius;
                float distance = min(max(edge.x, edge.y), 0.0)
                               + length(max(edge, vec2(0.0))) - radius;
                float coverage = 1.0 - smoothstep(-feather, feather, distance);
                float interior = 1.0 - smoothstep(-0.5, 0.5, distance + stroke);
                vec4 color = stroke == 0.0 ? fill : mix(outline, fill, interior);
                fragColor = vec4(color.rgb, color.a * coverage);
            }
        """)
        _round_shader = gpu.shader.create_from_info(info)
    return _round_shader


def rounded(bounds, radius, fill, *, outline=None, square_right=False, feather=0.5):
    left, bottom, right, top = bounds
    radius = min(radius, (right - left) / 2, (top - bottom) / 2)
    right_radius = 0.0 if square_right else radius
    shader = _shader()
    gpu.state.blend_set("ALPHA")
    shader.bind()
    # POST_PIXEL in both target regions uses an axis-aligned, orthographic transform.
    matrix = gpu.matrix.get_projection_matrix() @ gpu.matrix.get_model_view_matrix()
    shader.uniform_float("transform", (matrix[0][0], matrix[1][1], matrix[0][3], matrix[1][3]))
    shader.uniform_float("bounds", bounds)
    shader.uniform_float("radii", (radius, right_radius, right_radius, radius))
    context = bpy.context
    if context.area and context.area.type == "NODE_EDITOR" and context.region.type == "WINDOW":
        # The compositor canvas is drawn into a linear viewport framebuffer.
        # Theme colors are stored in sRGB, unlike colors sent by the UI shader.
        fill = _linear_color(fill)
        if outline is not None:
            outline = _linear_color(outline)
    shader.uniform_float("fill", fill)
    shader.uniform_float("outline", outline or fill)
    shader.uniform_float("stroke", float(outline is not None))
    shader.uniform_float("feather", feather)
    pad = max(0.5, feather)
    _quad(shader, (left - pad, bottom - pad, right + pad, top + pad)).draw(shader)


def _linear_color(color):
    return (*(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in color[:3]), color[3])


def text(font_id, value, x, y, color):
    blf.color(font_id, *color)
    blf.position(font_id, round(x), round(y), 0)
    blf.draw(font_id, value)


def fit_text(font_id, value, width):
    """Elide the end without changing the surrounding widget font size."""
    if width <= 0:
        return ""
    if blf.dimensions(font_id, value)[0] <= width:
        return value
    if blf.dimensions(font_id, "…")[0] > width:
        return ""
    left, right = 0, len(value)
    while left < right:
        middle = (left + right + 1) // 2
        if blf.dimensions(font_id, value[:middle] + "…")[0] <= width:
            left = middle
        else:
            right = middle - 1
    return value[:left] + "…"


def wrap_text(font_id, value, width):
    lines = []
    while value:
        low, high = 1, len(value)
        while low < high:
            middle = (low + high + 1) // 2
            if blf.dimensions(font_id, value[:middle])[0] <= width:
                low = middle
            else:
                high = middle - 1
        count = low
        if count < len(value):
            boundary = max(value.rfind(mark, 0, count) for mark in "/\\_- .")
            if boundary >= count * 0.6:
                count = boundary + 1
        lines.append(value[:count])
        value = value[count:]
    return lines or [""]


def field_center(bounds, click_y, style):
    """Find the center of the freshly laid out native text field.

    UILayout does not expose button rectangles. Read a small stripe inside
    this field once, before painting over it, to anchor at either click edge.
    """
    left, bottom, right, top = bounds
    height = int(top - bottom)
    vx, vy, width, viewport_height = gpu.state.viewport_get()
    sample_width = 9
    x = min(round(left + (right - left) * 0.69), width - sample_width)
    y = max(0, click_y - height - 3)
    rows = min(viewport_height - y, 2 * height + 7)
    if x < 0 or rows < height:
        return None
    colors = [tuple(round(channel * 255) for channel in color[:3])
              for color in (style.inner, style.inner_sel)]

    def is_fill(pixel):
        return any(max(abs(a - b) for a, b in zip(pixel[:3], color)) <= 12 for color in colors)

    try:
        data = gpu.state.active_framebuffer_get().read_color(vx + x, vy + y, sample_width, rows, 4, 0, "UBYTE")
        data.dimensions = (rows, sample_width, 4)
        lines = data.to_list()
    except (RuntimeError, ValueError, TypeError):
        return None
    start = None
    for index, line in enumerate(lines + [[]]):
        if sum(is_fill(pixel) for pixel in line) >= 6:
            if start is None:
                start = index
        elif start is not None:
            if height - 5 <= index - start <= height + 3 and y + start - 2 <= click_y <= y + index + 1:
                return round(y + (start + index) / 2)
            start = None
    return None


def search_icon(shader, x, y, size, color):
    radius = size * 0.36
    rounded((x - radius, y - radius, x + radius, y + radius), radius,
            (0.0, 0.0, 0.0, 0.0), outline=color)
    shader.bind()
    shader.uniform_float("color", color)
    vertices = ((x + radius * .58, y - radius * .78),
                (x + radius * .78, y - radius * .58),
                (x + size * .61, y - size * .52),
                (x + size * .52, y - size * .61))
    batch_for_shader(shader, "TRI_FAN", {"pos": vertices}).draw(shader)
