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

脚本会创建或更新 Provider `ecdict-write-review`，创建每日间隔 24 小时的 Task Definition，配置自动验证规则，并立即运行一次。首次任务会导入到该周期定义下，而不是另建一个 Provider 默认输出定义。

## 任务形态

每个有待复习单词的日期生成一个 TaskInstance：

- 稳定键：`ecdict-write-review-YYYY-MM-DD`
- 日历类型：`date_only`
- 日历日期：ECDICT 周计划分配的日期
- 标题：ECDICT 写单词复习
- 描述：当天写本待复习词数及操作说明

没有待复习词的日期不会创建空任务。任务由 Provider 每 24 小时刷新；TaskMesh 的平台日程覆盖只影响平台日历呈现，不会改写 ECDICT 原始复习计划。

## 执行与自动回报

1. Provider 生成任务时，ECDICT 同时保存该日期的单词分配快照；更新到本集成版本后，应先重新运行一次 Provider 以保存现有任务日期的快照。
2. 在 TaskMesh 任务详情中点击「在 ECDICT 中开始写词检测」。TaskMesh 创建一条执行记录，并通过本机深链接传递 TaskInstance、TaskExecution 和稳定 external key。
3. ECDICT 根据 external key 找到对应日期的周计划，创建可恢复的检测会话；会话只包含该日期分配的写本单词。
4. 每个单词完成拼写作答或被标记为不认识后，ECDICT 将本次会话进度与既有检测历史一起保存。
5. 当计划中的全部单词均完成后，ECDICT 自动调用 TaskMesh Provider execution report API，汇报成功及统计结果。若本机回调暂时失败，可以在 ECDICT 页面重试汇报。
6. TaskMesh 接收执行结果后，根据对应 TaskDefinition 的验证规则检查计划数量、完成数量、已保存标记和复习日期；全部满足时自动验证通过并将任务标记为完成。若规则未配置或证据不完整，则保留人工验证流程。

注册脚本会自动为 `ECDICT Write Vocabulary Review Plan` 配置以下 TaskMesh 验证规则；也可以在 TaskMesh「调度规则」中查看或修改：

```json
{
  "type": "all_planned_words_completed",
  "require_persisted": true,
  "require_review_date_match": true
}
```

ECDICT 的掌握状态、检测历史和下次复习日期仍由 ECDICT 保存。TaskMesh 只检查 Provider 提交的完成证据，不修改这些数据。默认回调地址为 `http://127.0.0.1:5080`，可通过环境变量 `TASKMESH_BASE_URL` 覆盖。两个应用均应保持本机回环地址监听，不要将未认证的服务暴露到 LAN 或公网。


TaskMesh 自动验证证据还包含 `persisted: true`，表示所有单词的检测结果和会话进度均已先写入 ECDICT 数据库，再提交执行成功回报。