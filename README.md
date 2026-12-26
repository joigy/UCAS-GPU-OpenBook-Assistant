# UCAS-GPU架构与编程开卷助手

在本机查资料、核对 CUDA 计算、识别纸质选择题，并用 Ollama 分析新题。面向中国科学院大学《GPU 架构与编程》课程的个人学习项目。使用前请确认当次考试允许的工具和资料范围。

**先试用**　Python 3.12 和带 FTS5 的 SQLite 即可打开示例、题库、全文检索和计算核对。只有生成新答案和语义检索需要本机模型。macOS 另支持 Apple Vision 拍照识题。

| 入口 | 功能 |
|---|---|
| [答题助手](http://127.0.0.1:18765/) | 输入完整题干和选项，或用题号直接查找。支持单选、多选和选项换序 |
| [NVIDIA / CANN 选择题](http://127.0.0.1:18765/bank) | 120 道中文选择题（两个方向各 60 道，含 40 道综合变式），附 30 条技术笔记。支持按方向、题型和关键词筛选，核对答案后可重做错题 |
| [课程练习](http://127.0.0.1:18765/practice) | 四套卷共 104 道选择题。前三卷 72 道课程题，[第四卷](http://127.0.0.1:18765/practice#V01) 为 32 道 NVIDIA / CANN 题。多选须集合完全一致才得分 |
| [计算核对](http://127.0.0.1:18765/calculator) | 线程网格、分支发散、资源占用率、访存与 bank 冲突 |
| [导入题库](http://127.0.0.1:18765/exams) | 默认提供 3 道导入示例，可替换成自己的题库 |

以上链接在启动本地服务后生效。项目不含原课件、教师试卷、教材、扫描件、私人数据库或模型权重。

## 快速启动

```sh
git clone https://github.com/joigy/UCAS-GPU-OpenBook-Assistant.git
cd UCAS-GPU-OpenBook-Assistant
python3.12 -B server.py --open
```

第一次启动会在本机生成索引和练习页。也可运行 `python3.12 -B prepare.py`，直接用浏览器打开生成的 `扩展题库.html` 和 `自编题练习.html`。更新仓库后重新运行该命令即可刷新内置题库和页面，保留已有课程索引。网页练习进度只在当前页面中保存，刷新后会清空。macOS 可以在终端运行 `/bin/zsh 启动考试助手.command`。已有程序占用端口时加 `--port 18766` 指定其他回环端口。按 Ctrl+C 停服。

1. 在「题库优先」输入 `NV01` 或 `CA01`，核对题文、参考答案和解析。只有匹配原题或验证完整换序后才直接采用题库答案。
2. 在「仅查资料」输入 `SIMT stack` 或 `TPipe InitBuffer`，展开课程笔记或技术资料。这个模式不生成答案。
3. 在扩展题页面点「把题文送至独立答题」。只填入当前题干与选项，确认后再提交。独立答题只检索课程材料和技术说明，不调用题库查标答。程序可核对的计算题会显示推导，其他题仍可能误选或漏选。
4. 在第四卷中点「复制完整题文」，贴入独立答题框。第四卷和前三套自编题都不写入检索库。每题可单独查看解析，交卷后可复盘错选、漏选和未作答的题。

模型会先给出字母，也可能在后文修改答案。请等回复完成。若检测到不同的独立答案行，页面会标出变化，例如 A → C。达到输出上限时会提示截断。原始回复保留供核对。这些提示只识别规范的答案行，无法判断所有解释和字母是否一致。

可以在「独立答题」粘贴下题，核对无需生成模型的计算流程。应得到 C，因为均值为 4，平方差之和为 20，总体方差为 5。

```text
【单选】输入 [1,3,5,7] 的总体方差是多少？
A. 3
B. 4
C. 5
D. 6
```

## 可选的本机模型与向量检索

安装 [Ollama](https://ollama.com/download) 并启动本机服务。桌面版已运行时一般无需再运行 `ollama serve`。首次安装依赖与下载权重需要网络。在项目目录执行以下命令，之后用同一虚拟环境启动。

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
ollama pull qwen3.5:4b
ollama pull nomic-embed-text
python -B prepare.py
python -B course_vectors.py
python -B lookup.py --embed
python -B server.py --open
```

生成模型默认 `qwen3.5:4b`，上下文 8192，关闭思考输出。可通过 `GPU_EXAM_MODEL` 指定已下载、带标签且支持当前 Ollama 接口的本地模型。向量模型固定为 768 维的 `nomic-embed-text:latest`。课程和题干分别建索引。运行时结合中英文术语、SQLite FTS5、BM25、FAISS 与本地公式。没有可用向量索引时仍能进行全文检索。

Apple M4、16 GB 统一内存是开发测试环境。Ollama 的 GPU 百分比表示模型驻留比例，不表示实时利用率。没有验证 Windows 或 Linux 的完整安装流程。模型、依赖和开发工具遵循各自许可。

## 导入自己的资料

- **课程资料**　把具有使用权限的 UTF-8 `.md`、`.txt` 或文字版 `.pdf` 放进 `materials/` 顶层。仅放需要参与检索的笔记和讲义，答案与题库放在专用 JSON 文件中。PDF 导入需要 pypdf，原页预览另需 Poppler 的 `pdftoppm`。扫描 PDF 不会自动做整书 OCR。
- **题库**　按 [examples/questions.json](examples/questions.json) 的格式创建 `materials/questions.json`。每道题有唯一编号、主题、带【单选】或【多选】的题干、逐行选项、排序后的答案字母和解析。可选 `context`、`paper`、`basis`、`review`。导入成功后将替换示例题，不影响内置扩展库。
- **更新**　停服后运行 `python3.12 -B prepare.py --rebuild`。这会替换生成的本地索引和网页。如启用向量检索，接着重跑上面的两条向量命令。重建不会改写用户源文件。带 `--ucas-layout` 的严格周次映射和 `--archive` 的专用 Markdown 导入仅适合同版资料，详见 [导入说明](docs/import.md)。

独立模式会把命中的资料作为提示交给本机模型。为保持评测隔离，不要把答案、题目解析或评测报告当成课程笔记导入。

## 拍照识题

macOS 需要 Xcode 命令行工具。第一次识别在本地用 clang 编译 [Vision 识别程序](ocr/scan.m)。可以拍照、拖放、粘贴或选取图片。框选一道题，检查小数点、单位、否定词、运算符、字母和代码，再点击提交。图片通过回环接口在内存中处理，不自动作答。其他平台可直接粘贴文本。

在「题库优先」模式识别后，点击「对照相似题目」可比较导入题和 120 道扩展题。黄色标出输入，绿色标出题库文字，点「在题框定位」可手动核对。若纸面是 FP32 而题库是 FP16，请保留纸面参数。对照只读题面，不会改动输入或提交回答。四套练习均不参与对照。Vision 请求短暂中断时，程序会在原有时间预算内重试一次。

## 测试

```sh
python3.12 -B prepare.py
python3.12 -B -m unittest discover -s tests -p 'check_*.py'
python3.12 -B tests/verify_isolation.py
python3.12 -B tests/check_parameters.py --fresh
node tests/calculator.cjs
node tests/routes.cjs
```

最后两条需要 Node.js，分别检查公式计算器和流式回答的提示与状态。可选的图片预览测试需要 macOS、命令行工具和 Pillow。隔离测试 `verify_isolation.py` 在读入评测题文后，禁止助手访问历年题表和扩展题库，逐题检查全文检索、公式及送往模型的提示。它使用模拟生成器，不会测得模型准确率。

扩展库共有 81 道单选、39 道多选。题号 NV10 的二维数组坐标按（行，列）判定。第四套练习中 NVIDIA 和 CANN 各 16 道，合计 20 道单选、12 道多选。第四卷单独存放在 [tests/validation.json](tests/validation.json)，技术资料的标识与题目链接只在核对答案后展示。运行模型评测前请完成本机模型和向量准备。

```sh
python3.12 -B assess_banks.py practice nvidia cann transfer validation --version checked --tag run01
```

每题只把题文和选项送入独立模式，结束后由评测端核对答案。响应、题文摘要、检索来源、模型摘要和耗时保存在 `reports/banks/`。同标签可断点续跑，代码、模型或数据改变后请换标签。未解析出选项按错误计，解释不评分。命中已导入题的回查率与模型推理准确率分开统计。

| 测试参数 | 运行路径 |
|---|---|
| `--version original` | 课程资料和原有公式 |
| `--version expanded` | 增加技术资料、SIMT 栈与 Triton 等计算，模型先给选项再给简短依据 |
| `--version checked` | 网页默认路径，另核对分段归约、总体方差、直方图、分片与数据搬运等。输入条件不足或无法唯一判断时交回检索与模型 |

若从未安装模型，可先运行不含生成推理的测试。已安装 Playwright 和 Chromium 的开发环境还可启动本机服务后运行 `node tests/bank_browser.cjs http://127.0.0.1:18765`，检查选择题、错题、第四卷、技术资料与移动端布局。

## 数据保护与许可

服务只绑定 `127.0.0.1`。不会自动下载模型或上传试卷。外部资料只在主动点击链接时打开。不要把服务经端口转发暴露给他人。导入的个人资料、生成的数据库、向量、答卷记录和内嵌数据的 HTML 默认由 `.gitignore` 排除，分享前仍需复核待提交文件。

程序按 [MIT](LICENSE) 开源。NVIDIA 教程改编文字适用 [CC BY-NC-SA 4.0](banks/licenses/NVIDIA-LICENSE.txt)，复用时请注意非商业、署名与相同方式共享条件。详情见 [内容许可与来源](THIRD_PARTY.md) 和 [各题的版本记录](banks/sources.json)。本项目不含 NVIDIA 或昇腾的非公开认证考试题，和各机构不存在官方合作关系。
