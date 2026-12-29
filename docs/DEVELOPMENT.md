# 开发说明

## 模块

- `garden/ui.py`：账号队列、任务线程与运行历史。
- `garden/widgets.py`：Windows 蓝主题、圆角按钮和卡片。
- `garden/core.py`：队列、暂停/停止、身份绑定及 SQLite 存储。
- `garden/windows.py`：Windows 窗口发现、后台截图与输入。
- `garden/vision.py`：截图识别、登录、周常和返回登录的执行流程。
- `garden/quick.py` 负责棋盘与奖励页的局部图像匹配。识别特征保存在 `garden/assets/garden-text.npz`，发布时需要保留该文件。
- `garden/evidence.py` 负责局内动作日志、关键截图和失败时的最近画面。
- `garden/cleanup.py` 和 `garden/cleanup_ui.py` 负责临时文件扫描、预览和手动清理。新增诊断文件时，请在 `category()` 中限定其目录、文件名和类型，并补充清理测试。清理测试使用独立临时目录。
- `garden/cn_login.py`、`weekly.py`、`play.py`、`return_login.py`：页面判定和动作决策。

用户界面仅保留日常执行功能，开发时的单步诊断、采集指南、乐园入口验证、试运行与单独返回登录按钮已移除。

## 验证

从项目根目录运行测试：

```powershell
python -m unittest discover -s tests
```

可选只读截图验证工具（不会点击游戏）：

```powershell
python -m tools.verify_login_images path/to/login.png
python -m tools.verify_guide_images path/to/guide.png
```

使用虚拟环境时，将 `python` 换为 `.\.venv\Scripts\python.exe`。自动测试无需运行游戏，但 Windows 输入模块依赖 Windows。页面样本位于 `tests/fixtures/`，请仅提交脱敏的 OCR 文字与坐标，不提交含有账号或 UID 的原始截图。

## 修改原则

局内动作日志的 `source` 字段中，`template` 表示奖励页模板识别，`board_roi` 表示棋盘模板和局部文字识别，`ocr` 表示全屏文字识别。模板识别的画面可能没有 OCR 结果。检查提速效果时，可以用相邻操作的 `time` 差值比较相同流程，单次图像处理耗时不包含游戏动画。

更新局内模板时，从本机 2560 × 1440 游戏画面提取 `quick.REGIONS` 中的小块文字特征。对奖励页的 `skip` 和 `refresh`、棋盘的 `next`、`week`、`details` 和 `stage` 分别调用 `quick.descriptor(image, name)`，将返回的灰度数组按相同名称用 `numpy.savez_compressed` 打包。请同时回放有遮罩和无遮罩的样本。

先观察页面，再发出动作；页面未转移时不得假定操作成功。重试必须有上限，并支持停止。修改登录流程时保留身份绑定检查，修改周常流程时保留实际进度复核。

提交修改时说明触发场景、修复行为、测试结果和实机验证范围。失败截图和诊断只放在 `data/`。不要将游戏凭据、个人账号信息、第三方模型缓存或虚拟环境加入仓库。
