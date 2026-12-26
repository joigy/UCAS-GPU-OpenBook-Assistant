# 内容许可与来源

本项目独立编写，与中国科学院大学、NVIDIA、华为和昇腾社区没有隶属关系。项目名、产品名和商标归各自权利人所有。

## 代码

项目原创程序、网页模板、工具脚本及其软件文档依 [MIT 许可证](LICENSE) 发布。下列教学资料有独立许可。打包程序和教学资料时请同时保留本页及相关许可文件。

## NVIDIA 教学资料

原作为 [NVIDIA 与贡献者的 Accelerated Computing Hub · CUDA C++ 教程](https://github.com/NVIDIA/accelerated-computing-hub/tree/bb3d1dbc6bda28922afe3a4dfe56b75b23df7857/tutorials/cuda-cpp)。本项目依据 2026-12-10 版本中的 19 个公开练习编写中文情境、设问、选项及解析，改变了部分参数、表述与题型。保留原资料的署名与版本链接。项目未转载完整的教学 notebook、示范程序或闭卷认证考试资料。

- `banks/nvidia.json` 和 `banks/reference.json`、`banks/transfer.json`、`tests/validation.json` 中 `vendor` 为 NVIDIA 的改编教学内容，含其导出网页中的相应文字部分，按 [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) 发布。须署名，限非商业使用，改编后以相同许可分享。详见[许可全文](banks/licenses/NVIDIA-LICENSE.txt)与[上游仓库许可](https://github.com/NVIDIA/accelerated-computing-hub/tree/bb3d1dbc6bda28922afe3a4dfe56b75b23df7857)。
- 项目源程序可依 MIT 复用。如需另行商用，须排除上述受限教学内容，或单独取得有关授权。MIT 不会改变第三方许可。
- 每题和每条技术资料通过 `sources` 关联 [版本清单](banks/sources.json)。清单包含原始链接、仓库提交、文件标识、版本日期和核对日期。网页只有点击来源时才打开外站。

## 昇腾与课程资料

CANN 选择题和技术笔记用中文独立编写，引用 API 名和公开技术事实，没有打包昇腾项目中的实现源码、原始讲义或作业提交。原始链接、版本和日期亦记录于版本清单。以下日期是所用仓库版本日期，资料核对日期为 2026-12-26。

| 项目 | 版本日期 | 参考范围 |
|---|---|---|
| [Ascend/canncamp](https://github.com/Ascend/canncamp) | 2023-02-15 | 模型、算子和应用训练营。学员示例单独标明 |
| [Ascend/samples](https://github.com/Ascend/samples) | 2023-06-11 | AscendCL 课程与 Ascend C 算子示例 |
| [Ascend/agent-skills](https://github.com/Ascend/agent-skills) | 2026-05-07 | TPipe、TQue 等资源管理接口参考 |
| [Ascend/op-plugin](https://github.com/Ascend/op-plugin) | 2026-12-25 | TorchNPU 扩展示例 |

课程概念卡和练习包含原作者所用 2026 秋讲义的参考页码。课件、教材、历年试卷及讲评、录屏、原题的 OCR、用户材料与模型权重均不随本项目发布。请自行确认本地资料的使用和分享权限。模型、Ollama、Poppler、Python 依赖与系统框架遵循各自许可证。
