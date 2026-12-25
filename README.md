# Blender 输出路径助手

[English](README.en.md)

输出路径助手为 Blender 5.2 LTS 的主渲染路径和合成器 File Output 节点提供变量菜单与输出路径预览。Blender 偏好设置中的名称和扩展 ID 均为 `output_path_helper`。本项目使用 [GNU GPL v3 或更高版本](LICENSE)，最低 Blender 版本和许可证标识见 [扩展清单](extension/blender_manifest.toml)。

源码在 [extension/](extension/) 下。若工作区中有 `README.local.md`，其中记录本机测试、安装和归档规则。

安装时，从 [GitHub Releases](https://github.com/EarthBugs/output_path_helper/releases) 下载 `output_path_helper-版本号.zip`，再到 Blender 的「偏好设置 → 插件」选择「从磁盘安装」。

![输出路径助手封面](docs/images/featured-zh.png)

## 使用与预期行为

点击路径进入编辑。菜单顶部显示完整的路径和文件名，与输入框字号一致，长路径自动换行。变量名在左，说明右对齐并跟随 Blender 界面语言。底部可以按变量名或中英文说明搜索，Tab 在路径和搜索之间切换。点选变量会在光标处插入，菜单保持打开。按 Enter 或点击外部提交路径，按 Esc 可退出搜索或放弃编辑。编辑框外的路径预览支持点击复制。

在 Blender 的插件偏好设置中用「新增字符串」添加常用路径片段，可编辑或移除。非空字符串显示在预览下方、变量上方，并带分隔线。点选会原样插入到光标处或替换选区，菜单保持打开。搜索框也可按字符串内容筛选。

从菜单插入变量时，插件会沿用同一级目录或文件名内、光标前最近的分隔符。`/` 和 `\` 都是路径边界。光标某一侧紧邻斜杠或已有的连字符，或该侧是整个路径的开头或结尾，就跳过那一侧。当前路径段找不到分隔符时，使用扩展偏好设置中的「默认变量分隔符」，默认为 `_`。

| 额外变量 | 取值 |
|---|---|
| `{proj_name}` | 当前 .blend 文件名去掉扩展名和选中的版本号，保留版本号两侧的名称。 |
| `{proj_ver}` | 文件名中的版本前缀和紧随的数字，例如 `v04`。 |
| `{render_color_space}` | 当前 Blend 文件的场景线性工作空间，例如 `Linear Rec.709` |
| `{range}` | 场景渲染起止帧，例如 `1_250` |
| `{renderer}` | 当前渲染引擎的显示名称，例如 `Cycles` |

在插件偏好中设置「工程版本前缀」，默认是 `v`。填写 `ver` 时，`project_name_ver04_postfix.blend` 的两个变量分别是 `project_name_postfix` 和 `ver04`。纯数字和空值会保留上次的设置。匹配区分大小写，前缀后须紧跟数字。多项匹配时取最靠后的版本，删除该版本后合并连接处的分隔符。没有匹配时，`{proj_name}` 保留文件名，`{proj_ver}` 为空。未保存的工程名显示为 `Unsaved`。

合成器中可以直接点击 File Output 节点本体的目录和文件名，也可以在 N 侧栏的 Node → Properties 中编辑模板、查看各个已连接输出项的文件路径。

![合成器文件输出节点上的搜索菜单与完整路径预览](docs/images/preview-zh.png)

「输出 → 保存」中的「F12 保存单帧」默认关闭，随场景保存在工程中。开启主输出并勾选该项后，F12 将时间线当前帧按主输出路径写入文件，图像模式保存一张图，视频模式保存一帧视频。文件命名、扩展名和覆盖行为沿用 Blender 输出规则。视频模式沿用场景渲染范围生成文件名，因此同一路径下单帧视频和整段动画可能写入同名文件。Ctrl+F12 继续按原范围渲染动画。合成器开启时，已连接且未静音的 File Output 节点会在 F12 时独立保存当前帧。只想保存节点输出时，可以关闭主输出，直接按 F12。

普通图像预览中的 `####` 按渲染范围内最近的帧显示。例如范围为 10–20 时，时间线在 −2 帧显示 `0010`，在 25 帧显示 `0020`。开启「F12 保存单帧」后，主输出图像预览显示 F12 实际写入的当前帧文件名。视频预览使用 Blender 的场景范围文件名。

## 从哪里改

| 要改的行为 | 源码入口 |
|---|---|
| 输出属性、合成器 N 侧栏、文件选择按钮或扩展启停 | [__init__.py](extension/__init__.py) 中的 `draw_main()`、`draw_node()` 和 `register()`。属性面板字段由 [widgets.py](extension/widgets.py) 接入编辑器。 |
| File Output 节点本体上的两个路径框 | [node_canvas.py](extension/node_canvas.py) 负责字段定位、鼠标命中和启动共用编辑器。 |
| 文本编辑、搜索、焦点、快捷字符串和变量菜单 | [editor.py](extension/editor.py) 中的 `OUTPUTPATH_OT_edit`。字号、路径换行和绘制辅助函数在 [skin.py](extension/skin.py)。 |
| 插件偏好、快捷字符串管理、变量插入分隔符 | [insertion.py](extension/insertion.py)。三个编辑入口共用 `variable_text()`。 |
| F12 单帧写盘 | [still_output.py](extension/still_output.py) 注册场景复选框和 F12 快捷键，将当前帧传给 Blender 原生输出流程。 |
| 变量取值、预览文件名、模板保存和渲染时刷新 | [paths.py](extension/paths.py) 中的 `resolve()`、`main_preview()`、`node_preview()`、`set_template()` 和 `prepare_render()`。 |

打开菜单时，编辑器从 `template_for()` 读取模板，输入先写到编辑缓冲区，预览随缓冲区更新。提交时 `set_template()` 将 Blender 自带变量保留在原生路径字段中，只展开插件额外变量。原模板和最近一次写入的路径记录在场景或 File Output 节点的自定义属性里。`prepare_render()` 在渲染开始时刷新插件变量。维护这一流程时要继续读旧版的 `output_path_assistant_*` 属性，并保留 Blender 原生字段被手动改写后的值。写入时使用 `output_path_helper_*`。

视频预览通过 `render.is_movie_format` 识别视频模式。已提交路径由 Blender 的 `render.frame_path()` 计算，未提交草稿由 `movie_draft_path()` 计算，后者不修改场景。`render.file_extension` 在视频模式下仍可能返回图像后缀 `.png`。更改草稿命名逻辑时，在独立测试场景中把同一草稿写入原生字段，再以 `frame_path()` 的结果对照帧范围、手填后缀和容器。

## 验证和打包

用独立的 Blender 5.2 实例测试，测试配置和临时文件使用独立目录。

界面验证覆盖主输出路径、File Output 节点本体和 N 侧栏。检查变量在光标处插入后菜单仍保持打开，并用长路径、两种斜杠和节点缩放核对预览及命中位置。

- **路径插入**可用 `//render\15\` 作为最小复现。在末尾插入 `{blend_name}`，应得到 `//render\15\{blend_name}`。目录之间的分隔符样式不应相互继承，模板变量名内部的下划线也不参与推断。
- **预览和落盘**分别核对主输出 PNG、File Output 单独图像和多层 EXR。测试视频时，去掉手写后缀，开启「文件扩展名」，在 QuickTime、MPEG-4 和 Matroska 之间切换，核对 `.mov`、`.mp4` 和 `.mkv`。关闭该选项后，再与 Blender 原生路径对照。

发布前在清单中递增版本号。从项目根目录执行以下命令，`blender` 指向本机 Blender 5.2。若 `release/` 尚不存在，先创建该目录。

```text
blender -b --factory-startup --command extension build --source-dir extension --output-dir release
blender -b --factory-startup --command extension validate "release/output_path_helper-<version>.zip"
```

校验后，在测试配置的偏好设置中使用「从磁盘安装」，重启测试实例确认扩展已启用。ZIP 留档到项目根目录的 `release/`。

GitHub 源码和安装包均使用 `GPL-3.0-or-later`。打包后核对 ZIP 包含可修改的 Python 源码和 [GPL 许可证全文](extension/LICENSE)。`extension/__init__.py` 的主输出面板沿用了 Blender 的 `properties_output.py`，File Output 侧栏的格式、输出项和分组跟随 `node_composite_file_output.cc`。源码和清单保留两处的 Blender Authors 署名。[Blender 5.2 主输出面板源码](https://github.com/blender/blender/blob/fbe6228777e7/scripts/startup/bl_ui/properties_output.py#L291) · [Blender 5.2 File Output 源码](https://github.com/blender/blender/blob/fbe6228777e7/source/blender/nodes/composite/nodes/node_composite_file_output.cc#L205)

提交官方平台前，需要处理 `extension/__init__.py` 中对原生 Output 面板和合成器 Node 侧栏绘制回调的替换。现有代码使用私有接口 `_dyn_ui_initialize()` 取得回调列表并覆盖原生回调，涉及官方条款第 3.9 条。Blender 5.2 后台原型验证了 `Panel.append()` 可以保留两处原生绘制回调，并绑定助手文本框、预览主输出和节点路径。这个方案需要用户点击额外的助手输入框，尚未做实际界面点击测试。合成器节点本体由 `node_canvas.py` 处理，不依赖这两处替换。[Blender Extensions 平台条款](https://extensions.blender.org/terms-of-service/) · [Blender 5.2 Panel API](https://docs.blender.org/api/5.2/bpy.types.Panel.html)
