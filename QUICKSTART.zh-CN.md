# Skill Eval Receipts · 中文快速开始

这个工具适合 Skill 维护者在发新版前核对已跑过的成绩。输入是预先定好的题目清单、旧版成绩和新版成绩。工具按题号、权重与评分口径对齐，分别显示表面均分、同题分差和整份清单的结论。缺项保留为未知。

## 先看一遍

在源码目录运行：

```sh
python -B examples/demo.py
```

演示用三个原创的“书签转 Markdown”合成样例。新版的表面均分高了 **3⅓ 个百分点**，相同的两题却低了 **20 个百分点**。第三题缺新版成绩，整份清单只能判为未知，可能的分差是 **−20 到 +30 个百分点**。

先查同一轮的新版 Unicode 标题题。它有 5 项检查，至少通过 3 项才会整体提高；恰好通过 2 项就持平。演示原档中确实通过 2 项，因此新收据显示 **持平**。第一份收据保留不变。若现实中找不到原档，重新测得的成绩应另作一轮记录。

批量核验接着读取三份收据：两份真实生成的合成收据，一份故意改过其中一行的副本。前两份可复算，副本不能。能复算不等于涨分；缺数据但如实记录的收据也可能复算通过。

## 用自己的成绩

按 [README](README.md#install-and-run-the-demo) 用源码或本地 wheel 安装并激活 Python 环境。**先切换到任何 Git 工作目录之外的本地私有文件夹，再放入真实成绩并运行审计。** 不要把成绩、收据或索引放进源码目录，也不要用 `.gitignore` 代替隔离。避免放在自动同步或共享的位置。若不激活环境，可以用已安装的 `skill-eval-receipts` 的绝对路径运行。

在私有审计目录放好三份 UTF-8 JSON。首次运行时先创建 `receipts` 父目录：

```sh
mkdir receipts
skill-eval-receipts audit plan.json old.json new.json --bundle receipts/first
skill-eval-receipts verify receipts/first
```

审计会完整复制输入和结果到新建的 `receipts/first`；不会覆盖已有收据。若需批量核验，在同一私有审计目录创建 `index.json`，按顺序填写要复算的目录，例如 `receipts/first`。格式见 [README](README.md#replay-a-list)。然后运行：

```sh
skill-eval-receipts verify-many index.json --format json
```
默认可读文本，附 `--format json` 可供脚本读取。批量退出码 **0** 表示全部可复算，**2** 表示名单错误或至少一份失败，不代表新版好坏。

收据包含原始输入，请勿随意转发。需要确认整包未被替换时，核验另处保存的原报告 SHA-256；这不是数字签名，不能证明数据来自谁。程序不调模型，不替你跑缺项，也不负责判断能否发布。

本预发行采用 [MIT 许可证](LICENSE)。尚未做 Windows 或手机真机测试。
