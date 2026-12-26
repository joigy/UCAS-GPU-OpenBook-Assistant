# 导入与复现

在仓库根目录操作。常规使用请优先用通用导入。若启动过服务，先按 Ctrl+C 停服。

## 通用导入

1. 把允许本机检索的材料放入 `materials/` 顶层。支持 UTF-8 Markdown、文本以及可提取文字的 PDF。讲义使用原 PDF 页码。笔记按约 900 字分段，每段约 90 字重叠。
2. 自有选择题按 [示例 JSON](../examples/questions.json) 准备。编号须由英文字母、数字、连字符或下划线组成，首位为字母或数字，最长 48 位。不能与内置题号冲突。每题 2–5 个不同选项，按 A 至 E 依次排列且逐行书写。多选答案按字母顺序连写。共用材料和题文合计最多 6000 字。
3. 运行 `python3.12 -B prepare.py --rebuild`。如题目格式无效，原主数据库仍保留。预览 `历年真题检索.html` 核对导入题。该页面包含题文和解析，仅供个人使用。
4. 使用向量检索时，在安装好模型和 Python 依赖的环境中依次执行 `python -B course_vectors.py`、`python -B lookup.py --embed`。重新启动服务。

`questions.json` 仅进入题库。请不要将含答案的 Markdown 混入 `materials/`，所有该目录内的普通笔记都可能参与检索。原始讲义、模型和编译后的可执行文件无需上传。

## 专用格式

- `--ucas-layout` 只读取 [ingest_course.py](../ingest_course.py) 列出的完整同版分周 PDF、背景资料和英文教材，统一放入 `materials/`。校验分周页数后按 1422 张幻灯片映射汇总页上下半页。此选项替代普通笔记导入。
- `--archive` 使用 [ingest_exams.py](../ingest_exams.py) 对应的历史试卷讲评 Markdown，文件放在 `sources/`，文件名见脚本常量 SOURCE。校验标签、总题量、同题引用与辨析标志。此选项替代普通 JSON 导入。其他版式请用通用格式。
- 已有完整授权材料时，可组合执行 `python3.12 -B prepare.py --rebuild --ucas-layout --archive`。不提供原始课程资料下载。

## 排查

本地生成需访问 `127.0.0.1:11434`。看到“模型未就绪”先在终端检查 `ollama list`。若缺少 FTS5，使用带 FTS5 的 Python 发行版。PDF 原页无法预览时可设置环境变量 `PDFTOPPM` 为工具的绝对路径。若系统缺少相机权限，仍可粘贴文本。重建前备份自己编辑过的资料文件和题库，导出的数据库与 HTML 不适合作为唯一副本。
