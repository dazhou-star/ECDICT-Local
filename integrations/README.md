# TaskMesh 接入

此集成将 ECDICT **写单词本**的既有周复习计划作为 TaskMesh Provider 任务来源。

## 分工

- ECDICT 是单词、义项、拼写检测、掌握状态和 `next_review_date` 的唯一来源。
- TaskMesh 负责接收任务、按日期展示和管理任务生命周期。
- 只导出写单词本；读单词本不生成复习任务。
- 导出过程只读取 `export_book_print("write")` 的周计划，不修改 `study_date`、掌握状态、`next_review_date` 或检测历史。
- 复习日遵循 ECDICT 现有的周日到周五六天计划，周六保留为缓冲日。

## 接入步骤

先分别启动 ECDICT（默认端口 8000）和 TaskMesh（默认端口 5080），再在 ECDICT 仓库根目录运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\integrations\register_taskmesh.ps1
```

可覆盖本地地址或 Python 命令：

```powershell
powershell -ExecutionPolicy Bypass -File .\integrations\register_taskmesh.ps1 -TaskMeshBaseUrl http://127.0.0.1:5080 -EcdictBaseUrl http://127.0.0.1:8000 -PythonExecutable python
```

脚本会创建或更新 Provider `ecdict-write-review`，创建每日间隔 24 小时的 Task Definition，并立即运行一次。首次任务会导入到该周期定义下，而不是另建一个 Provider 默认输出定义。

## 任务形态

每个有待复习单词的日期生成一个 TaskInstance：

- 稳定键：`ecdict-write-review-YYYY-MM-DD`
- 日历类型：`date_only`
- 日历日期：ECDICT 周计划分配的日期
- 标题：ECDICT 写单词复习
- 描述：当天写本待复习词数及操作说明

没有待复习词的日期不会创建空任务。任务由 Provider 每 24 小时刷新；TaskMesh 的平台日程覆盖只影响平台日历呈现，不会改写 ECDICT 原始复习计划。

完成拼写检测后，用户仍需在 TaskMesh 中通过正常任务生命周期确认完成。TaskMesh 不自行更改 ECDICT 的掌握记录。
