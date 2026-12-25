# Output Path Helper for Blender

[简体中文](README.md)

Output Path Helper adds a searchable variable menu and full path previews to the main render output and compositor File Output nodes in Blender 5.2 LTS.

![Output Path Helper cover](docs/images/featured-en.png)

## Install

Download the ZIP from [GitHub Releases](https://github.com/EarthBugs/output_path_helper/releases). In Blender, open Preferences → Add-ons and choose **Install from Disk**. The add-on is listed as `output_path_helper`.

## Use

- Click the render output path in Output Properties to open the variable menu. The resolved path appears at the top. Search by variable name or description, then click a variable to insert it at the cursor.
- In the compositor, click the directory or filename on the File Output node. You can also edit these fields in the Node sidebar.
- Add frequently used path snippets in the add-on preferences. There you can also configure the default separator and the project version prefix, such as `v` or `ver`.
- Enable **Save Still on F12** in Output Properties to write the current frame to the main output path. Enabled File Output nodes with connected inputs save through Blender's compositor.

![Searchable variable menu and full path preview on a compositor File Output node](docs/images/preview-en.png)

The add-on also provides `{proj_name}`, `{proj_ver}`, `{render_color_space}`, `{range}`, and `{renderer}`. For example, with prefix `v`, `project_v04_postfix.blend` resolves to `project_postfix` and `v04` for the first two variables.

Source code is in [extension/](extension/) and is licensed under [GNU GPL v3 or later](LICENSE). The [Chinese README](README.md#从哪里改) includes the source map and build instructions.
