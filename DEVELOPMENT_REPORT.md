# ECDICT-Local 项目开发报告与技术交接文档

> 文档版本：1.0  
> 基准日期：2026-11-28  
> 仓库：dazhou-star/ECDICT-Local  
> 基准分支：feature/word-mastery-read  
> 编写依据：本分支当前远端文件树、README、后端源码、数据库初始化逻辑、前端入口及测试文件  
> 用途：作为后续开发、代码审查、故障排查和 AI 助手接手项目时的长期技术基线

---

## 1. 项目概述

ECDICT-Local 是一个运行在个人 Windows 电脑上的本地英汉词典与英语词汇学习系统。项目以 ECDICT 原始词典数据为核心，使用 SQLite 保存词典和学习数据，FastAPI 提供本地 HTTP API，原生 HTML/CSS/JavaScript 构成前端。

项目不是单纯的查词网页，而是逐步发展为一个完整的个人词汇管理工作台，核心场景包括：

1. 查词：英汉释义、英文释义、音标、词性、词频、考试标签、词形变化及词语辨析。
2. 词汇积累：将单词分别放入“读单词本”和“写单词本”。
3. 义项管理：拆分单词的多个义项及释义片段，允许逐项启用、忽略或保留待审核状态。
4. 复习检测：读词检测侧重“英文单词—中文含义”识别；写词检测侧重“中文提示—英文拼写”主动回忆。
5. 图片导词：通过本机视觉模型识别纸质词汇表，人工检查识别结果，再批量导入指定单词本。
6. 纸条打印：将学习计划转换为可打印的实体复习材料，降低对电子设备的依赖。
7. 本地数据持久化：学习记录、复习状态、导入原图和词汇表均保存在本机。

### 1.1 项目目标与明确取舍

- 完全本地化运行；词典查询和学习数据不依赖云端服务。
- 以 ECDICT 已有字段为优先，不为了堆叠功能盲目下载大量外部语料。
- 当前不需要音频功能；不要擅自恢复音频下载、播放或音频数据源建设。
- 图片识别可以依赖本机 Ollama/Gemma，但这属于可选能力，不应影响普通查词、复习和打印。
- 读与写是两个独立用途的单词本，数据和学习进度必须隔离。
- 纸质打印是正式学习流程的一部分，不是网页打印的附属装饰功能。
- 所有词汇识别与纠错结果都应允许用户检查；不得将模型猜测当成确定事实直接写入学习数据。

---

## 2. 当前仓库与分支状态

- GitHub：dazhou-star/ECDICT-Local
- 当前开发分支：feature/word-mastery-read
- 本报告所依据的分支 HEAD：500b68ddaa9427e8d2175acd9189063778318ec4
- 本报告新增为仓库内文档，不涉及 master，不合并分支。
- 用户本地工作目录：E:\ECDICT
- 本地启动方式：运行 启动.bat；首次部署运行 一键部署.bat。
- 用户本地数据库不在 Git 版本控制中。

重要协作约定：

1. 后续功能默认继续在 feature/word-mastery-read 分支开发。
2. 未经用户明确要求，不修改 master、不合并、不重置分支。
3. 用户本地工作树由用户自己管理；远端提交后，用户在 E:\ECDICT 执行 git pull。
4. 修改远端文件前必须先读取该分支最新文件和 blob SHA；不能用旧对话中的旧文件内容覆盖新代码。
5. 同一文件的多次更新必须串行执行，不能并行覆盖。
6. 对打印相关文件尤其谨慎：用户曾经手动调整过打印样式，修改前必须重新读取当前版本。
7. 报告、README、代码注释应区分“已实现”“计划中”“未验证”，不能把设想写成现状。

---

## 3. 技术栈与运行架构

| 层次 | 技术 | 职责 |
|---|---|---|
| Web 服务 | FastAPI | 路由、参数校验、业务协调、静态文件托管 |
| ASGI 服务 | Uvicorn | 启动 HTTP 服务 |
| 数据库 | SQLite | 词典、单词本、义项、复习状态、检测历史、图片元数据 |
| 前端 | HTML / CSS / 原生 JavaScript | 页面交互、词条展示、学习工作区、打印页面 |
| 词典数据 | ECDICT CSV | 原始词条与词汇元数据 |
| 词形资源 | lemma.en.txt、ECDICT exchange | 离线词形还原 |
| 词语辨析 | resemble.txt | 词语辨析内容 |
| 图片识别 | 本机 Ollama + Gemma 4 Vision | 纸质词汇表转录为结构化行数据 |
| 可选 OCR 组件 | PaddleOCR / PaddlePaddle | 仓库中保留的 CPU OCR 组件；当前主识别入口以 Gemma 4 完整图像转录为准 |
| 测试 | unittest | 后端业务逻辑回归测试 |

### 3.1 请求链路

浏览器
→ frontend/index.html、app.js、style.css
→ FastAPI（backend/main.py）
→ 业务模块（search.py / mastery.py / book_mastery.py / image_ocr.py / lemma.py）
→ SQLite（backend/db.py 管理连接）
→ JSON 返回前端渲染。

打印页面独立使用 print.html、print.js、print.css，从打印数据 API 获取内容后生成适合纸张排版的页面。

### 3.2 设计边界

- main.py 是 API 入口和业务协调层，不应继续无限堆积复杂 SQL 或学习算法。
- search.py 负责词典搜索、词条读取、随机词、词根/词形/辨析等查词数据能力。
- mastery.py 负责义项拆分、片段处理、读词题目、答题记录、掌握度和读本打印计划。
- book_mastery.py 负责读/写单词本的学习流程协调，尤其是写词题目、同义词接受、提示进度和单词本打印。
- image_ocr.py 负责图片预处理、本机 Ollama 请求、JSON 解析和原始行转录。
- paddle_ocr.py 是独立 OCR 能力模块，不应误认为它当前必然参与主识别链路。
- lemma.py 负责单词原型归一化；图片导入和词形搜索应复用该模块，不应各自实现一套互相冲突的词形规则。
- db.py 负责连接和启动时的表初始化/迁移；具体业务 SQL 尽量留在对应业务模块。

---

## 4. 当前仓库结构

以下为当前远端分支文件树的主要内容。此结构来自仓库实际文件，不代表每个文件都应随意扩张职责。

    ECDICT-Local/
    ├─ backend/
    │  ├─ __init__.py
    │  ├─ config.py
    │  ├─ db.py
    │  ├─ main.py
    │  ├─ search.py
    │  ├─ lemma.py
    │  ├─ mastery.py
    │  ├─ book_mastery.py
    │  ├─ image_ocr.py
    │  └─ paddle_ocr.py
    ├─ frontend/
    │  ├─ index.html
    │  ├─ app.js
    │  ├─ style.css
    │  ├─ panel_styles.css
    │  ├─ print.html
    │  ├─ print.js
    │  └─ print.css
    ├─ scripts/
    │  ├─ build_database.py
    │  ├─ check_database.py
    │  └─ check_python.py
    ├─ tests/
    │  ├─ test_book_mastery.py
    │  ├─ test_mastery.py
    │  ├─ test_search.py
    │  ├─ test_stardict_export.py
    │  └─ test_vocabulary_books.py
    ├─ database/
    │  └─ .gitkeep
    ├─ contributions/
    │  └─ translation-updates-20261020/
    ├─ ecdict.csv
    ├─ ecdict.mini.csv
    ├─ lemma.en.txt
    ├─ resemble.txt
    ├─ wordroot.txt
    ├─ stardict.7z
    ├─ dictutils.py
    ├─ linguist.py
    ├─ stardict.py
    ├─ del_bfz.py
    ├─ requirements.txt
    ├─ 一键部署.bat
    ├─ 启动.bat
    ├─ README.md
    └─ LICENSE

### 4.1 关键文件职责

| 文件 | 当前职责 | 修改注意事项 |
|---|---|---|
| backend/main.py | FastAPI app、API 路由、请求校验、服务初始化、静态页面 | 新 API 在这里注册；复杂算法应下沉业务模块 |
| backend/config.py | 项目根目录、数据库目录、图片目录、Host/Port 环境变量 | 路径应使用 pathlib；支持 ECDICT_DB 等环境变量 |
| backend/db.py | SQLite 连接、PRAGMA、基础表和单词本表初始化 | 迁移必须非破坏性，不能启动时重建数据库 |
| backend/search.py | 搜索、词条、随机词、词频、辨析、词根和 lemma 查询 | 注意搜索性能、大小写不敏感和 ECDICT 字段缺失兼容 |
| backend/lemma.py | 词形原型归一化、候选 lemma | 处理歧义形式，不能把所有同形词强行改成同一个 lemma |
| backend/mastery.py | 义项/释义片段、读词题、复习状态、掌握度和读本打印 | 义项粒度是复习核心，避免退化为单词字符串记忆 |
| backend/book_mastery.py | 单词本掌握概览、写词题、同义词校验、提示进度、打印数据 | 写词每个单词打印一道题；读/写数据必须按 mode 隔离 |
| backend/image_ocr.py | Gemma 4 图片转录、图像压缩、JSON Schema、结果清洗 | 只转录图片，不允许模型自行纠正原文 |
| backend/paddle_ocr.py | PaddleOCR CPU 识别与行布局分析 | 当前主流程不应被误改为强制依赖 PaddleOCR |
| frontend/index.html | 页面骨架、页眉、导航、主工作区挂载点 | 保持语义结构；静态资源变更时更新缓存版本 |
| frontend/app.js | 前端状态、API 调用、页面渲染和事件绑定 | 体积已较大；新增功能应尽量按职责拆分，避免继续堆叠全局状态 |
| frontend/style.css | 主页面基础样式、页眉、Hero、词条和布局 | 维护现有设计系统；支持浅色/深色模式和响应式 |
| frontend/panel_styles.css | 词汇、义项、图片导入、检测等扩展面板样式 | 与 style.css 一起加载，避免误删面板专用样式 |
| frontend/print.* | 独立打印页及打印专用 CSS/JS | 用户重视纸面效果；修改前必须读取当前远端版本并做针对性改动 |
| scripts/build_database.py | 从 ECDICT CSV 创建 SQLite 词典表和索引 | 这是初始化/重建工具，不是日常升级脚本 |
| scripts/check_*.py | Python 版本与数据库结构检查 | Windows bat 通过脚本调用，避免 CMD 括号解析问题 |
| tests/ | 后端自动化测试 | 新业务应同时补测试；本地测试结果必须如实报告 |

---

## 5. 数据源与词典基础

### 5.1 ECDICT

核心数据文件 ecdict.csv，仓库当前文件大小约 66 MB。build_database.py 将 CSV 字段导入 SQLite 的 words 表，原始字段按 TEXT 保存，以尽量保留 ECDICT 数据。

常用字段：

- word：词条主键。
- phonetic：音标。
- definition：英文释义。
- translation：中文释义。
- pos：词性及其语料分布。
- collins：柯林斯星级。
- oxford：牛津核心词标记。
- tag：考试/词汇范围标签。
- bnc：传统 BNC 词频排名。
- frq：当代语料库词频排名。
- exchange：动词时态、名词复数、比较级及 lemma 等词形变化。
- detail：扩展 JSON 信息。
- audio：原始数据可能存在音频 URL 字段，但本项目当前不开发音频功能。

ECDICT 词频排名通常数值越小表示排名越靠前、频率越高。搜索和随机抽词应基于这个含义使用 frq；缺失值需要单独处理，不能把 0 当成最高频。

### 5.2 其他随仓库提供的数据

- lemma.en.txt：由语料库生成的词形与 lemma 映射，优先用于离线原型还原。
- resemble.txt：词语辨析材料，按组标题和正文组织。
- wordroot.txt：词根相关数据。
- ecdict.mini.csv：小型样本数据，主要用于开发或演示。
- stardict.7z：原始 StarDict 相关数据归档。
- contributions/translation-updates-20261020：翻译修订贡献数据。

### 5.3 词语辨析

search.py 中的 get_word_comparisons() 从 SQLite 的 resemble_raw 表检索辨析组。标题中以逗号分隔的词条需要做精确成员匹配，避免 quite 与 quiet 这类相近拼写误命中。

注意：当前数据库若没有 resemble_raw 表或未导入 resemble.txt，页面不会凭空显示辨析内容。应提供单独、可重复、非破坏性的补充导入能力；不要要求用户为了补充辨析而重建整个词典数据库。

---

## 6. 数据库设计与数据所有权

项目使用一个 SQLite 文件，默认位置：

    database/dictionary.db

默认图片原图目录：

    database/image_imports/

config.py 支持通过环境变量覆盖数据库路径、数据库目录和图片目录。db.py 创建连接时启用外键约束和 30 秒 busy timeout。

### 6.1 核心表

| 表 | 用途 | 数据性质 |
|---|---|---|
| words | ECDICT 完整词典词条 | 基础只读数据，除非明确开发词典修订功能 |
| metadata | 词典导入来源、条目数等元信息 | 初始化元数据 |
| favorites | 旧版兼容的收藏/历史单词表 | 迁移兼容，不应作为新读写本的唯一存储 |
| vocabulary_books | 读/写两个单词本的成员关系与学习日期 | 用户核心数据 |
| image_imports | 图片文件名、哈希、大小、日期范围、识别条数等 | 用户核心数据 |
| word_senses | 每个单词在 read/write 模式下拆分的义项 | 用户核心学习数据 |
| sense_fragments | 一个义项内可单独使用的释义片段 | 用户核心学习数据 |
| sense_mastery | 义项级复习间隔、状态、连续正确次数和统计 | 用户核心学习数据 |
| mastery_questions | 读词检测题目快照、选项和作答时间 | 检测过程数据 |
| sense_test_history | 每次检测结果的历史快照 | 用户学习历史 |
| word_recognition | 单词级“不认识”标记 | 跨读/写模式共享的单词状态 |
| write_question_progress | 写词题的提示/尝试进度 | 写词检测过程数据 |

### 6.2 读/写单词本模型

vocabulary_books 通过 mode 区分 read 和 write，唯一约束为 (word, mode)。因此同一个英文单词可以同时存在于读本和写本，但两个集合互不替代。

- read：服务于阅读理解，核心是看到英文能识别中文含义。
- write：服务于主动写作，核心是看到中文提示能回忆并拼写英文。
- study_date：学习日期，决定初始复习日期及纸面计划分配。
- added_at：加入单词本的时间。
- 旧 favorites 数据仅在 vocabulary_books 首次创建时迁移到 read 模式。该迁移只运行一次，避免每次启动都把用户已删除的单词重新加入。

### 6.3 义项与复习模型

word_senses 的唯一键为 word + mode + source_order。同一个词的读本义项和写本义项独立存在。

- review_state：draft / active / ignored。
- draft：待确认或暂不参与复习。
- active：参与复习和检测。
- ignored：保留数据但不参与常规复习。
- sense_fragments：把一个义项内部的多个中文解释拆成独立片段；片段可启用/停用。
- sense_mastery：按义项、按模式记录复习状态。

当前复习间隔常量为 1、3、7、15、30、60、90、120 天。实际更新逻辑以 mastery.py 当前实现为准，不要在前端自行计算复习日期。

### 6.4 数据保护原则

数据库和图片原图不能进入普通 Git 提交。升级代码不等于重建数据库。

- 不删除 database/。
- 不在启动流程中重新导入 CSV 覆盖已有 words 表。
- 新增字段优先采用 ALTER TABLE 或 CREATE TABLE IF NOT EXISTS。
- 数据迁移必须可重复执行，或明确设计为只执行一次。
- 不要通过 DROP TABLE、清空表或重建 dictionary.db 来解决普通功能问题。
- 需要调整表结构时，先写清迁移前后结构、默认值、历史数据如何保留。
- 图片导入原图必须保留；用户依赖它们回看识别来源。

---

## 7. 后端业务模块与 API

### 7.1 API 路由概览

以下为当前 main.py 中注册的主要 API 路由：

| 路由 | 方法 | 功能 |
|---|---|---|
| /api/health | GET | 服务健康检查 |
| /api/stats | GET | 词库统计 |
| /api/search | GET | 搜索建议/词条匹配 |
| /api/word/{word} | GET | 完整词条详情 |
| /api/random | GET | 随机词 |
| /api/similar | GET | 相似词/词语辨析相关检索 |
| /api/root | GET | 词根信息 |
| /api/lemma | GET | lemma/词形归一化信息 |
| /api/books/{mode} | GET / POST | 读取或添加指定读/写单词本 |
| /api/books/{mode}/bulk | POST | 批量导入指定单词本 |
| /api/books/{mode}/{word} | DELETE | 从指定单词本删除单词 |
| /api/favorites | GET / POST | 旧收藏接口兼容 |
| /api/favorites/import | POST | 旧版批量导入兼容 |
| /api/favorites/bulk | POST | 旧版批量导入兼容 |
| /api/favorites/{word} | DELETE | 旧收藏删除兼容 |
| /api/mastery/{mode}/overview | GET | 读/写掌握度概览 |
| /api/mastery/{mode}/senses | GET | 指定模式的义项列表 |
| /api/mastery/{mode}/senses/{sense_id}/state | POST | 修改义项状态 |
| /api/mastery/read/question | GET | 生成读词选择题 |
| /api/mastery/read/answer | POST | 提交读词答案 |
| /api/mastery/write/guess | POST | 写词输入与同义词核验、渐进提示 |
| /api/mastery/write/question | POST | 获取/创建写词题 |
| /api/mastery/write/answer | POST | 提交写词答案 |
| /api/words/{word}/unknown | POST | 标记/取消标记不认识 |
| /api/print/{mode}/data | GET | 获取读/写纸面打印数据 |
| /api/image-import/status | GET | 图片识别引擎状态 |
| /api/image-import/normalize | POST | 词形归一化与候选处理 |
| /api/image-import/recognize | POST | 上传图片并执行识别 |
| /api/image-import/images/{image_id} | GET | 读取已保存的原始图片 |
| /api/image-import/correct | POST | 校正图片识别候选/释义 |

API 的精确参数和响应字段以 main.py 的 Pydantic 模型及路由实现为准。新增接口应同步更新 README 或本报告。

### 7.2 搜索排序

当前 search_words() 的基本策略：

1. 精确/前缀/包含候选先从 SQLite words 表获取。
2. 对长度至少 4 的查询，额外建立有限规模的模糊候选集合。
3. 模糊候选包括相同首字母且长度接近的词，以及包含查询 n-gram 的候选。
4. SequenceMatcher 计算拼写相似度，按查询长度采用不同阈值。
5. 精确匹配固定优先；其他候选主要按 ECDICT frq 排名，词频相同时再考虑匹配类型和相似度。
6. 搜索结果附带 match_type / similarity 等辅助字段供前端显示。

性能约束：候选集合有上限，不是对整个几十万词条做全量编辑距离排序。若用户反馈搜索慢，先检查 SQL 扫描和候选数量，不要简单扩大候选集。

已知限制：短于 4 个字符不做模糊匹配；offset 是在有限候选集合上切片，并非完整全库分页。若未来将搜索接口用作完整分页，应重新设计查询策略。

### 7.3 词形归一化

优先级原则：

1. ECDICT exchange 的 0: lemma 信息。
2. lemma.en.txt 离线索引。
3. 受控的规则或候选回退。

歧义词形不能强行归并。例如一个词形既可能是另一个词的变形，也可能有自己的独立词条和词性/释义，应保留候选并标记不确定。导入单词本时优先保存 lemma，不能将普通屈折变化误当作新的基础词条。

---

## 8. 读/写单词本与学习流程

### 8.1 读单词本（read）

目的：服务阅读理解。用户在文章中遇到单词时，将其加入读本；学习目标是看到英文词形后能理解中文意思。

当前功能：
- 单词按学习日期加入读本。
- 读本义项独立拆分、管理。
- 一个义项中的多个释义片段可以拆分并独立启用。
- 读词检测为四选一：显示英文单词，选择中文含义。
- 可将单词标记为“不认识”，标记后优先复习。
- 支持按正常到期计划检测，也支持用户主动包含未到期词。
- 打印每周读词复习清单，按星期分配，适合纸质复习。

读词检测重点是“意思与词”的映射，不应把一个单词的全部释义拼成一大段，让用户只记住长字符串。

### 8.2 写单词本（write）

目的：服务主动写作。用户希望能根据中文意思准确写出英文词汇。

当前功能：
- 与 read 完全独立。
- 写词检测显示中文释义和词性，要求输入英文单词。
- 若输入词典中存在与提示相符的释义/同义关系，不直接判错，而是接受为有效语义方向并给出逐步提示。
- 提示用于逐步缩小到目标词，不能只给含糊的“争论 n 提交”一类关键词。
- 支持到期检测及包含未到期词。
- 可标记不认识，优先安排复习。
- 写词打印按“每个单词一道题”组织；一个单词有多个启用义项时，将相关中文提示合并成一道题，不能按义项数重复打印多道相同单词拼写题。

同义词识别依赖本地 ECDICT 释义和当前规则，不是通用 LLM 语义理解。词典未收录或释义表达差异较大的同义词可能无法自动识别。修改该逻辑时应同时增加正例、反例测试。

### 8.3 共享“不认识”标记

word_recognition 是单词级共享状态，不是某一个义项的私有状态。读/写检测和单词本可以查看或取消标记。标记后相关义项应被优先复习；检测中标记不认识时还要正确写入错误历史，避免只改变 UI 状态而不影响复习记录。

---

## 9. 图片导词

### 9.1 当前设计

主识别实现位于 image_ocr.py，调用本机 Ollama 的 Gemma 4 视觉模型。图片先进行尺寸/格式预处理，再以结构化 JSON Schema 要求模型按纸面从上到下逐行转录。

模型职责是忠实抄录，而不是根据词典知识擅自改正拼写或重写中文释义。识别结果包括：
- index：原始顺序。
- word：英文单词。
- meaning：对应中文内容，词性缩写也保留在释义中。
- uncertain：是否存在不确定内容。
- note：识别疑点说明。

当前提示词强调：
- 一条纸面横行对应一条记录。
- 不合并相邻行，不拆开一行。
- 不猜测模糊文字；局部不清楚使用 [?]。
- 忽略页面标题、日期区和表头。
- 不输出 Markdown 表格或额外说明。
- 识别结果最多清洗保留 200 行。

### 9.2 导入流程

图片上传
→ 保存原始图片及 image_imports 元数据
→ Gemma 转录
→ 行级结构化结果
→ 词形归一化/词典候选核验
→ 用户人工检查与校正
→ 选择导入 read 或 write
→ 按用户指定日期或日期范围分配 study_date
→ 批量写入 vocabulary_books。

### 9.3 原图与模型边界

- 原图保存在 database/image_imports/，不可因为导入成功就删除。
- Ollama 默认地址为 http://127.0.0.1:11434。
- 默认模型为 gemma4:latest。
- 环境变量：LEXICON_OLLAMA_URL、LEXICON_OLLAMA_MODEL、LEXICON_OLLAMA_TIMEOUT。
- Ollama 不由部署脚本自动安装。
- 普通词典功能不得因为 Ollama 未启动而失败。
- paddle_ocr.py 存在于仓库，但 image_ocr.py 当前的 recognize_vocabulary_image() 走 Gemma 完整图像转录。若未来要切换/比较 OCR 引擎，必须作为显式设计变更并保留可验证的回退行为，不能仅凭文件名推断当前实际调用链。

---

## 10. 打印系统

打印是项目的重要输出形式，尤其考虑到用户日常只有周六使用电子设备，希望其他日子使用纸面材料复习。

相关文件：
- frontend/print.html：独立打印页面。
- frontend/print.js：读取打印数据并生成内容。
- frontend/print.css：纸张版式和字体。

当前设计要求：
1. 读本和写本打印内容分开。
2. 读本生成按星期分配的阅读复习清单。
3. 写本生成中文提示与英文填写区域；每个单词只出现一道拼写题。
4. 打印页面应适合实体纸张，不是把网页卡片直接缩小打印。
5. 版面要充分利用整张纸，不要局限于窄条。
6. 主单词清晰突出，音标/辅助信息次一级；中文提示可读。
7. 缩小不必要的纵向空白，让每页承载量合理。
8. 多行释义在打印版中应压缩为分隔符可读形式（当前历史修复采用竖线分隔）。
9. 字体应有辨识度但优先保证用户电脑有可用回退字体。
10. 不要为了修改主站视觉而顺带改坏打印样式。

打印数据生成主要由 backend/mastery.py 与 backend/book_mastery.py 提供，前端不应自行重新实现复习日期或抽题算法。

---

## 11. 前端界面与视觉约束

前端是原生 HTML/CSS/JS，没有引入大型前端框架。页面主要分为：
- 固定/吸顶页眉与品牌区域。
- Hero 搜索区：输入、建议、前缀/包含模式、查询状态。
- 左侧词典工具导航。
- 主内容工作区：查词、读/写单词本、检测、掌握度、打印、最近查询、图片导入等。
- 独立打印页面。

视觉偏好与现有约束：
- 不要堆砌卡片；词典内容应重视信息层级与可读性。
- 页眉品牌标记应克制、简洁，不要使用显得像占位符的巨大字母 Logo 或多余文字胶囊。
- 页眉右侧在线状态使用小型状态点即可，不需要“局域网词典”大胶囊。
- 主界面要同时支持浅色和深色模式。
- 所有新组件应遵循现有 CSS 变量和排版系统。
- 移动端布局应适配窄屏。
- 前端静态文件采用查询参数版本号做缓存更新；修改 CSS/JS 后同步更新 index.html 或 print.html 对应资源版本。
- panel_styles.css 是重要扩展样式表，不能因为 style.css 看起来已经很长就误删或漏加载。

当前 app.js 已接近 100 KB，style.css 和 panel_styles.css 也较大。未来适合逐步按功能拆分模块，但应先建立清晰的依赖边界和回归测试，不宜一次性大规模重写。

---

## 12. Windows 部署与本地运行

### 12.1 用户环境基线

- Windows 10。
- 项目目录 E:\ECDICT。
- Python 3.10 是项目主要运行版本；用户还保留 Python 3.8，其他项目需要继续使用，不要要求卸载。
- 用户明确不希望为本项目再安装第三个 Python。
- 当前部署脚本优先尝试 py -3.10，否则尝试 PATH 中 Python 3.10+。
- 不创建新的 venv。
- 默认 HTTP 端口 8000。
- 服务监听 0.0.0.0，以便局域网其他设备访问。
- 用户本机通过 http://127.0.0.1:8000 访问；局域网通过主机 IP 和端口访问。

### 12.2 一键部署.bat

职责：
1. 检测 Python 版本。
2. 安装 requirements.txt 依赖。
3. 创建 database/ 与 database/image_imports/ 目录。
4. 若 dictionary.db 不存在，则使用 ecdict.csv 首次建库。
5. 若数据库已存在，则仅检查结构，不重建、不覆盖。
6. 调用启动.bat。

CMD 批处理不要在复杂括号块中嵌入容易被 CMD 错误解析的 Python -c 表达式。当前已使用 scripts/check_python.py 和 scripts/check_database.py 规避相关问题。

### 12.3 启动.bat

职责：
- 检查 Python。
- 默认 ECDICT_PORT=8000。
- 在独立命令窗口启动 Uvicorn。
- 自动打开本机浏览器。
- 提示局域网访问地址和停止方式。

### 12.4 依赖

requirements.txt 当前包含：
- fastapi
- uvicorn[standard]
- python-multipart
- Pillow

PaddleOCR/PaddlePaddle 和 Ollama/Gemma 不应被误认为普通查词的强制依赖。若要改变依赖，应考虑安装体积、Windows 兼容性和用户现有 Python 环境。

---

## 13. 测试与质量保障

当前测试文件：
- tests/test_book_mastery.py
- tests/test_mastery.py
- tests/test_search.py
- tests/test_stardict_export.py
- tests/test_vocabulary_books.py

推荐在项目根目录运行：

    python -m unittest discover -s tests -v

### 13.1 必须覆盖的关键回归点

| 功能 | 最低测试要求 |
|---|---|
| 搜索 | 前缀/包含、大小写、frq 排序、拼写错误模糊候选、短词噪声 |
| 词语辨析 | 正确命中组标题、相似拼写不误命中、表缺失时安全返回 |
| lemma | 规则词形、ECDICT exchange、歧义词形、非英文输入 |
| 读/写单词本 | 同词可同时加入两个本、日期保留、批量导入、删除互不影响 |
| 旧数据迁移 | favorites 只迁移一次，不会在每次启动时复活已删除单词 |
| 义项 | 多义项拆分、多个释义片段、状态变更、模式隔离 |
| 读词检测 | 选项质量、正确/错误历史、未到期选项、标记不认识 |
| 写词检测 | 精确答案、词典同义词接受、提示逐步推进、最终答案、标记不认识 |
| 打印 | 周计划日期、词数、写词每词一道题、释义换行压缩 |
| 图片导入 | JSON 清洗、原始顺序、模糊标记、lemma 候选、日期分配、原图保留 |

### 13.2 测试声明规则

- 只有实际运行测试并看到结果，才能说“测试通过”。
- 远端 GitHub 文件修改不等于本地 Windows 环境验证。
- 若无法访问用户本地数据库或运行环境，应明确说明未实测。
- 发生启动 SyntaxError 时，优先根据 traceback 定位具体文件和行号，不要先让用户重装 Python 或重建数据库。
- 每次修复应尽可能增加最小回归测试，防止同类问题复发。

---

## 14. 当前已知风险与待完善项

以下是基于当前代码结构与已知开发历史整理的检查清单，不表示这些问题都正在发生。

### 14.1 需要持续关注

1. **search.py 模糊搜索性能**：目前通过有限候选集控制成本，但 n-gram LIKE 可能扫描较多数据。后续应以真实响应时间和 SQLite 查询计划为依据优化。
2. **搜索分页语义**：offset 目前作用于有限候选集，不等同于全词库分页。
3. **resemble_raw 导入状态**：代码可查询辨析表，但用户现有数据库是否已经导入该表需要单独确认。缺表时应支持安全补导入。
4. **main.py 与 app.js 体积**：路由和前端状态逻辑都较集中，长期应拆分，但不能以大重构换取短期整洁。
5. **数据库迁移一致性**：多次增加学习功能后，旧数据库需要可靠、幂等的迁移；新表创建与旧数据兼容是升级重点。
6. **写词同义词范围**：依赖本地词典释义和规则，不能宣称具备无限制语义理解。
7. **图片识别引擎认知**：仓库有 PaddleOCR 模块，但当前主识别函数走 Gemma 4。任何切换都要检查真实调用链。
8. **打印回归**：打印样式经过多轮实机调整，应避免无关 CSS 修改影响纸面布局。
9. **缓存版本**：CSS/JS 修改后忘记更新 URL 查询版本，会造成用户误以为代码没有生效。
10. **Windows 批处理**：CMD 语法与括号块行为特殊，修改 bat 后应在 Windows 实机验证。

### 14.2 可规划的工程改进

- 把 app.js 拆成 API client、状态管理、页面模块和渲染工具。
- 把 main.py 中图片导入、单词本、检测等路由逐步拆到独立 router 文件。
- 为数据库迁移建立集中版本号或 migration 脚本，避免迁移散落在多个初始化函数中。
- 增加 resemble.txt → resemble_raw 的独立补充导入脚本。
- 为图片识别、词形归一化和写词同义词匹配建立更完整的边界测试。
- 增加性能测试：搜索延迟、启动时间、词库导入时间、打印大量单词的页面生成时间。
- 保留无 Ollama 环境下所有核心功能可运行的能力。

这些是改进方向，不应在没有用户确认和测试方案的情况下批量重构。

---

## 15. 后续开发约定（给 AI 助手的工作规则）

这是本报告最重要的部分。后续任何 AI 助手接手项目时，应优先遵循：

### 15.1 开始任务前

1. 先确认当前分支和最新 HEAD。
2. 读取将要修改文件的远端最新版本；不要相信旧对话中的代码快照。
3. 判断改动属于哪一层：前端展示、API、业务逻辑、数据库、资源导入或部署。
4. 检查相关测试文件与调用方，尤其是 API 响应结构和数据库迁移。
5. 明确是否会影响用户已有数据库、图片原图、读/写单词本或打印版式。

### 15.2 实施原则

- 优先做局部、可验证、向后兼容的增量修改。
- 不为一个小功能重写整个模块。
- 不复制一套已有算法；先搜索项目中是否已有函数可复用。
- 不把学习算法放在前端；复习日期、出题、掌握度由后端负责。
- 不让 read/write 混用状态或 SQL 条件。
- 不把词形变化误当作新 lemma。
- 不让 OCR 模型自行修正用户原文。
- 不删除用户原图、历史记录或学习状态。
- UI 改动不能破坏深色模式、移动端或打印页。
- 修改静态文件后更新缓存版本。
- 新增业务逻辑时增加自动化测试。

### 15.3 提交与交付

每次交付至少说明：
1. 改了哪些文件。
2. 行为发生了什么变化。
3. 是否修改数据库结构；若修改，迁移如何保护旧数据。
4. 测试运行了什么、结果如何；没运行则明确写明。
5. 远端提交 SHA 和分支。
6. 用户需要执行的命令（通常是 git pull、重启服务、Ctrl+F5）。

未经用户明确要求，不要自动合并到 master。

### 15.4 不应擅自做的事

- 不恢复音频功能。
- 不为了“数据完整”盲目下载大型外部语料库。
- 不把 OCR 原始识别结果未经用户审核直接写入单词本。
- 不重建用户已有 SQLite 数据库。
- 不删除图片导入原图。
- 不把读本和写本合并为一个模式。
- 不把打印改成只依赖浏览器系统打印按钮的普通网页。
- 不把项目迁移到重量级前端框架或额外数据库服务，除非用户明确提出。
- 不要求用户卸载 Python 3.8 或安装第三个 Python。
- 不将远端代码提交描述为“本地测试通过”。

---

## 16. 常用命令与故障排查

### 更新代码

    cd /d E:\ECDICT
    git status
    git pull

### 启动服务

双击 启动.bat，或在项目根目录运行：

    python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000

### 运行测试

    python -m unittest discover -s tests -v

### 检查数据库

    python scripts/check_database.py

### 首次构建数据库（仅在确实没有数据库时）

    python scripts/build_database.py --csv ecdict.csv --db database/dictionary.db

注意：build_database.py 如果目标数据库已存在，会先备份再重建。因此绝不能把它作为日常升级命令，也不能在用户没有备份和明确确认时执行。

### 常见故障判断

- Uvicorn import/SyntaxError：根据 traceback 检查指定 Python 文件的准确行号和括号结构。
- 数据库缺表：先检查启动初始化函数和 migration，不要直接删库重建。
- 辨析不显示：检查 resemble_raw 表及数据，不要先重建整个数据库。
- CSS 没变化：检查静态资源 URL 版本和浏览器缓存，执行 Ctrl+F5。
- 图片识别不可用：检查 Ollama 地址、模型名、视觉模型能力和超时；普通词典功能应继续可用。
- 局域网无法访问：检查服务是否监听 0.0.0.0、端口和 Windows 防火墙，不要把服务误配置成只监听 127.0.0.1。

---

## 17. 当前状态摘要

截至 2026-11-28，本分支已经具备以下主要能力：

- ECDICT 本地 SQLite 词典查询。
- 前缀、包含及有限模糊匹配；搜索推荐优先考虑词频。
- 完整词条详情、词形信息、词根/lemma 与词语辨析接口。
- 独立 read/write 单词本。
- 义项和释义片段管理。
- 读词四选一检测。
- 写词输入检测、词典释义/同义词核验和渐进提示。
- 义项级间隔复习。
- 单词级“不认识”标记和优先复习。
- 图片识别、原图留存、候选核验及批量导入。
- 读本/写本独立打印。
- Windows 一键部署和日常启动脚本。
- 多个 unittest 测试模块。

当前不能仅凭仓库文件树确认的事项：
- 用户本地 SQLite 是否已包含所有最新迁移和 resemble_raw 数据。
- 当前用户 Windows 环境是否已拉取本报告基准 HEAD。
- 最近提交后的所有测试是否在用户机器完整运行。
- PaddleOCR 模块是否在用户当前环境安装并可用。
- 远端代码在用户实际浏览器、打印机和局域网环境中的最终表现。

**最终原则：以当前分支真实代码和用户本地数据状态为准；以小步、可回滚、可测试的方式持续演进。**


---

## 18. 个人词汇库（本轮新增）

本轮新增独立的个人词汇库工作区，已提交至当前功能分支。

### 18.1 设计边界

- ECDICT 的 `frq` 是排名字段，正数越小通常越常见；0 / 缺失值不参与词频分层。
- L0–L4 依据当前本机 SQLite 有效词条的分位数动态计算：前 1%、1–5%、5–20%、20–50%、其余。边界存入 `vocabulary_profile`，不硬编码绝对排名。
- `personal_word_status` 独立记录 mastered / unknown / unsure；不从读/写单词本、收藏夹或义项复习状态推断已掌握。
- 每批自测最多 30 个词，按英文词头快速自评；结果写入个人状态，批次及题目快照持久化，支持恢复。
- 文本过滤预览复用 `backend/lemma.py`；当前规则排除 L0/L1 及已掌握词，并保留 lemma 歧义提示。

### 18.2 新增数据表

- `vocabulary_profile`：本机词频分位数边界与词典条目数。
- `personal_word_status`：用户对单词的掌握状态、来源、备注和时间。
- `vocabulary_assessment_sessions`：自测批次、等级、状态和进度。
- `vocabulary_assessment_items`：批次中的词条顺序与作答结果。

所有表通过 `CREATE TABLE IF NOT EXISTS` 创建，不删除或重建既有表。

### 18.3 新增 API

- `GET /api/vocabulary-profile/overview`
- `GET /api/vocabulary-profile/words`
- `POST /api/vocabulary-profile/words/{word}`
- `DELETE /api/vocabulary-profile/words/{word}`
- `POST /api/vocabulary-profile/initialize`
- `GET /api/vocabulary-profile/assessment/active`
- `POST /api/vocabulary-profile/assessment/start`
- `POST /api/vocabulary-profile/assessment/{session_id}/answer`
- `POST /api/vocabulary-profile/filter-preview`

前端新增独立页面 `frontend/vocabulary-profile.html`，避免把个人词汇管理逻辑继续堆入主查词页面的 `app.js`。

### 18.4 验证状态

新增 `tests/test_vocabulary_profile.py`，覆盖分位数计算、个人状态持久化、自测结果写入和乱序作答保护。当前通过 GitHub 远端文件接口准备代码，未在用户 Windows / 本地 SQLite 环境运行 unittest；不得将其描述为测试通过。本次提交未在用户 Windows / 本地 SQLite 环境运行；用户拉取后应运行完整测试。


### 18.5 批量标记界面调整

- 分级自测改为整页平铺网格，不再逐词出题。
- 默认将整批词汇标记为已掌握；左键标记不认识，右键标记不确定，再次左键可恢复已掌握。
- 每次鼠标操作即时保存到个人状态与批次项目。
- 自测期间隐藏普通页面导航与概览区域，网格占满浏览器可视高度；桌面端 5 列 × 6 行展示 30 个词，窄屏按宽度调整列数。
- 新增网格批次启动、单词标记和完成 API；保留原有逐词自测 API。
- 需在用户实际显示器上确认无滚动条与文字可读性。
