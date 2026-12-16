# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project uses PEP 440 numeric release segments (`A.B.C[.D...]`);
routine patches keep the first three segments stable unless the maintainer
explicitly approves a larger bump.

## [Unreleased]

## [0.2.0.4] - 主线构建

- 趋势筛选逐项报告筛选前的条件值覆盖。条件值全部缺失时提示可显式补数，展示列继续按命中行统计。
- 趋势筛选和图证默认只读本机交易日历。命令行、网页和 MCP 拦截行业空项与未知名称，显式同步先核对行业再补行情。

## [0.2.0.3] - 主线构建

- `kan trend --industry` 支持中英文逗号和重复参数。空项、未知行业或缺少行业目录时明确报错。
- 趋势摘要和计数输出逐列报告命中股票中的有效、缺失和零值数量。整列缺失时提示可显式使用 `--sync`，零命中单列。

## [0.2.0.2] - 主线构建

- 核对缓存日线的跨日复权连续性。预检列出可疑区间，显式同步同批复查并保留旧截面。旧研究结果仍可按原样打开。
- 研究程序支持 1–1,260 个交易日和下一交易日可见的筹码成本、获利筹码占比及变化。网页可导入程序与结果并核对来源和有效数。
- 成交模拟可选持满 N 场后在下一场开盘退出。行情、条件可判、价格路径及模拟成交分别计数。
- 市场观察支持单日窗口。全市场分布列出价差来源与分母，涨跌停事件区分未在榜、截面不完整和缺资料。

## [0.2.0.1] - 主线构建

- MCP 的 `kan_program`、`kan_replay` 统一用 `view` 选择操作和报告，删除旧选项。空调用 `kan_program` 先给可校验示例，执行默认返回概览。用临时 `run_id` 查看明细、追问反例或复算。升级后请重连 MCP，刷新工具列表。
- `kan ai --format json` 返回研究入口，完整命令目录改用 `--commands`。程序和复查都支持 `--brief` 和 `--to-web`。校验失败时标出相关字段和修改方法。
- 网页支持从「本机研究」打开主动保存的结果，或粘贴程序和完整结果。打开时保留原始证据，运行前可检查条件和实际截止日。

## [0.2.0] - 主线构建

- 同一份研究程序可以核对条件贡献与落选反例、走势与行业扩散、按日因子与验证期、相似案例、自定义风格和题材。各项共用程序的范围与数据，可单独读取报告。
- 增加 `kan program --from-trend`，在原筛选范围上保留联合条件或拆开核对。跨日条件检验按信号日价格判断，后续路径采用复权变化。
- 增加 `kan cohorts` 和 `kan dossier`，分别用于多批原池与独立分组比较、按披露日核对多季财务与事件。程序可导入注明来源和可见日的数值序列。
- 增加研究备注、实验版本、`--save-run`、`kan replay` 和 MCP 对应工具。可以只读原结果，或固定实际截止日重新计算并核对差异。
- 网页可将筛选转成程序，导入、调整和查看五项专项分析。载入外部完整结果时标记尚未复算。

### 主线构建 0.1.3.1

- 研究程序新增「逐日变化」。按交易日查看命中占比和分母，核对新增、持续、退出以及资料或范围变化。点击前后两日状态可查日线。
- 支持直接追踪某天的一组股票，也可用 `kan follow --from-day` 和 `--from-change` 读取含逐日名单的完整结果。取原日、原名单，不重跑条件。

## [0.1.3] - 2026-12-12

- 在「我的研究」按历史时点还原股票范围，或锁定一批成员反复比较条件。可按行业与市场环境分组，在指定日期之前和之后分别验证参数。
- 同一份程序可以核对财报披露、资金净额、已完成周月线和盘中区间。成交模拟单列受限、未到期和资料不足的事件。追踪原名单可使用指数或 ETF 基准。
- 修复临界涨跌幅和成交量上限的浮点尾差、缺失公告日期时的计算错误及包含分隔符的行业名称导入，明确不同订单规模的资金净额口径。
- 本次公开版包含以下三次主线构建。升级后重启本机网页与 MCP 服务以加载新版本。

### [0.1.2.3] - 主线构建

- 研究程序按每日上市、退市、简称和行业还原股票范围，可导入有效期名册。支持全市场涨跌分布、成交额与多个指数或 ETF 的条件。
- 增加参数组合、相邻参数敏感性及按日期分割的验证样本。跨界事件单列，未到期与缺失分别统计。
- 支持财报公告、估值、资金、已完成周月线与分钟区间输入。扩展研究使用信号日原价判断绝对门槛，按事件日基准核对价格路径。
- 增加可配置的历史成交约束和费用模拟，展示阻断、缺口和单次费用。可在网页表单、CLI、MCP 与 Python 使用同一份定义。

### [0.1.2.2] - 主线构建

- 研究程序新增固定范围。网页、CLI、MCP 与 Python 可将截止日和事件筛选前的完整成员、简称、行业保存为可重跑的程序。比较公式时沿用相同成员，补齐行情不再改变固定范围。

### [0.1.2.1] - 主线构建

- 研究公式增加 15 个函数，涵盖条件排名、范围与行业参与度、事件发生时取值、滚动统计和 ETF 对照。函数签名、类型、回看长度和计算集中定义。
- 支持独立条件比较、同一批事件按数值或日期分组、共同完整样本、指定日期采样与逐股核查。预检可在运行前显示所需资料和缺失日期。
- 路径统计新增次日跳空、次日开盘至窗口末日、最深收盘回撤、同期指数或 ETF 超额及分位数。每种口径单列可用分母。
- 网页和 `kan follow` 可按原名单、原日期复查之后的路径。支持从研究程序或多组实验中选取指定分组复筛或追踪。支持明细偏移和完整主事件 JSONL 导出。

## [0.1.2] - 2026-12-12

- 新增研究程序。Web、`kan program`、MCP `kan_program` 与 Python `run_program` 共用 JSON 定义。支持命名公式、事件顺序、行业与范围对照、基准指数和多个后续观察窗口。
- 新增 14 个量价指标，包括前期高点、均线绝对间距、相邻区间均量与均额、涨跌日均量比、高低点抬高和波动率。日线目录共 60 项，除需参照的形态距离，其他均可用于公式。
- 历史事件可检查回撤、首次触发、收复与条件重现，分别列出已完整、未到期和缺行情的样本。可导入导出程序和结果，命中名单可在 `trend` 和 `program` 间继续查询。
- 本次公开版包含下列四个主线构建。升级后运行 `kan` 打开网页，原 TUI 和 `kan tui` 已移除。AI 与脚本请用 `kan ai` 查询完整命令目录。

### [0.1.1.4] - 主线构建

- 增加均线差、均线变化、前期涨跌、上涨区间数、剔除指定天数后的表现等可组合指标。区间换手支持最高值与自由流通口径，新增三类交易日事件计数。
- `kan schema --section metrics` 与 MCP 可查指标参数。筛选、展示、对照与历史研究支持双参数和每组最多 32 项条件，长组突出显示变化的阈值。
- 当日查询只在指定日期判断阈值，历史研究保留当次事件资料与换手率证据。

### [0.1.1.3] - 主线构建

- 趋势筛选和条件对照支持按上市板块限定范围。总市值、当日和多日换手率与走势条件可以一起查询，按交易日核对缺口。
- 新增只展示不筛除的指标列、连续段累计涨跌幅排序，以及下载结果与隔日导入复筛。可在网页主动补齐本次资料并重筛。
- `kan trend` 和 MCP 提供纯计数与精简结果。CLI 可直接从文件或标准输入复筛前次命中名单。条件对照也可显式同步。

### [0.1.1.2] - 主线构建

- `kan` 直接打开本机网页，`kan 600519` 打开个股。日常帮助精简为常用操作，完整命令目录见 `kan ai`。移除 TUI、`kan tui` 和 Textual 依赖。
- 新增条件对照。网页、`kan experiment`、MCP 和 Python 共用同一个计算，支持交并集、差一项、前后日期变化与逐项证据。支持导入条件、复制给 AI 和导出固定范围的复查文件。
- 重做市场首页、趋势筛选和移动导航。新增全局搜索、个股日线、默认自选管理与持仓盈亏列。网页刷新可在同一标签页恢复会话。
- 普通浏览读取本机上市名单和行业归属。全市场首次准备或显式补日线时，连接可用会同步名单和行业。缺失成员过半时先提示资料不足，由用户决定查看已有统计或改用其他日期。

### [0.1.1.1] - 主线构建

- 市场观察、趋势筛选和单股证据都可以使用按交易日保存的原始行情与复权因子。逐股文件落后时仍可核对目标收盘日，未成交、缺因子和历史不足的股票保留缺口。
- 趋势筛选可组合不同窗口，核对三段收益、均线偏离、去掉两日后的复合收益和最大收盘回撤。结果显示区间日期与实际值，风险警示名称仅在明确选择时排除。
- 命令行和 MCP 可在筛选时显式补数，数据页支持只补指定期间缺失的交易日截面。

## [0.1.1] - 2026-11-18

- 修复英文 Windows 重定向中文启动页时的编码错误。CLI 默认通过 UTF-8 管道输出；MCP stdio 使用 UTF-8 传输中文请求和回答。

## [0.1.0] - 2026-11-18

- 市场观察改为趋势工作台。切换 5、20 或 60 日窗口，按行业相对整个范围的涨跌差和上涨参与变化读图，下钻到行业、成员与实际日线。保存行业观察时同时冻结成员和参照范围。
- 提供免配置的交互历史样本。官网与本地使用同一份真实全市场聚合数据及行业图，显示截止日和有效家数。
- 趋势筛选支持搜索指标、追加条件。结果表展示所选指标的实际值和计量单位，手机可切换编辑与查看结果。
- 优化逐股日线的读取与交易日对齐，减少全范围计算等待。
- 桌面采用侧边导航，手机采用底部导航。研究记录可按观察笔记和条件研究查找。

### 主线构建 [0.0.6.9.48] - 2026-11-07

#### Added

- 观察复看支持按两次方向迁移下钻成员，并切换原观察与本次日期核对日线；保留原成员、窗口与想法，明确当前日线和存档统计的区别。

#### Fixed

- 区分未获取、文件损坏、空日线与明确标记的原价／复权因子冲突；发现页汇总无法判断的实际原因，已有文件不再一概提示未获取。
- 截止日没有成交日线但有复权因子时，仍以该日因子更新已有历史；因子行不生成报价，最新窗口继续按缺行情处理。旧原始截面只补本次截止日因子，保留原有报价字段。

### 主线构建 [0.0.6.9.47] - 2026-11-07

#### Fixed

- 未核实复权口径的缓存仍保留已有有效日期范围，短窗口更新会扩窗，缺少旧有效日期的新响应拒绝覆盖；旧价格仍不参与计算或与新价格拼接。

### 主线构建 [0.0.6.9.46] - 2026-11-07

#### Fixed

- 保存观察前核对已展示事实的内容版本；成员或行情变化时不写入，保留草稿供用户重新核对，避免自己的文字对应另一份事实。
- 全范围观察记录入口移到市场事实之后、行业拆解之前；行业记录仍在对应剖面，保存范围明确。
- 刷新后行业移出当前范围时保留草稿，停止显示该行业图表，不用全市场数据冒充原行业。

### 主线构建 [0.0.6.9.45] - 2026-11-07

#### Added

- 市场观察：完整范围的涨跌分布、行业剖面、相邻等长窗口参与变化与方向迁移；固定成员历史轨迹单独显示分母，分组可下钻全部成员与日线。
- Web、终端、`kan discover`、Python 与 MCP `kan_discover` 共用确定性聚合；旧数据日期显式选择，缺口不生成趋势。
- 观察笔记保存当时的范围、成员事实与自己的想法；显式复看冻结成员和窗口，按两次共同完整者比较，不覆盖原记录。CLI `kan observe`、MCP `kan_observe` 与 Web 同源。
- 首用数据准备贯通：网页配置来源、环境变量状态与实际来源一致，补数带原观察范围、日期和窗口，完成后返回重算。

#### Changed

- 重做观察、行业与证据的页面层级、响应式布局和交互；趋势筛选位于 `/explore`，保留明确条件、波段、形态及历史研究。
- 删除旧 Screen/AI plan/ScreenRun 执行链和专属任务；个人池只管理成员和笔记，已有 SQLite 原始资产保留。独立严格 OHLC 命令为 `kan ohlc`。
- 精简实现形状、文案与重复安装检查；真实 PTY 验证反馈、JSON 分流和退出恢复，发布使用代表性平台组合。
- 更新前端构建与测试依赖至修复版本，锁文件同步。

#### Fixed

- 稳定收益分布精确边界的浮点尾差；单股缓存缺日期列计入缺口，不中断整批观察。
- 持仓读取故障返回真实错误，不伪装为空账户；候选更新保留的来源信息与数据库一致。
- 短窗口刷新扩展到已有缓存最早日；新整段缺少旧有效交易日时拒绝覆盖，不混接不同复权基准。取数失败保留实际脱敏来源原因。

## [0.0.6.9.44] - 2026-11-05

### Fixed

- wheel 与源码包排除包根目录的本地 JSON 数据，安装验证同时检查该边界。

### Added

- 波段结构筛选与图证：按可调的收盘反向幅度确认峰谷，区分最近确认结构、当前未完成段、确认日期及当前越过结构边界；确认点不足与缺行情保持未知。
- 区间阳阴线数量及差、对数价格斜率和趋势效率；Web、TUI、CLI、MCP及历史研究共用计算，保存筛选与两日对照保留波段参数。
- Web提供中文波段选择与确认点图证；终端支持波段与阳阴组合输入，CLI增加 `--swing`、`--reversal-pct`、`--bull-excess`、`--return-above` 等明确条件。

## [0.0.6.9.43] - 2026-11-02

### Added

- 当前筛选支持显式上一交易日或指定日期对照：新出现、持续匹配、已退出与无法确认，保留两日条件值和原因，支持切换两日图证。
- Web、TUI、CLI 与 MCP 共用同一次缓存读取和条件计算，不新增研究记录、历史事件或缓存层；形态自匹配与未知单独计数。

### Fixed

- 明确重新筛选时刷新目标结果与图证，避免同日更新行情后仍看到旧详情。
- TUI 增加明确截止日期和主要缓存日期操作；带日期、前后条件顺序不同的已存筛选可回填。
- 修复 TUI 将真实 `> 0` 附加条件误当作内部辅助条件删除的问题；不能由简易表单完整表达的条件保留并锁定，明确新建才重置。

## [0.0.6.9.42] - 2026-11-02

### Changed

- 首页重构为趋势筛选：直接表达连涨、连跌、阴阳线、前后连续段和区间涨跌天数；表格、地图、位置与日线证据联动。
- 当前筛选与历史研究分开，筛选不自动创建研究；命名保存只保存条件，显式核对历史时才计算事件并留存。
- 重写 `kan trend`、TUI 条件输入与 MCP 当前筛选，删除旧默认天数、旧参数和无消费者的截面/导出实现，不保留历史兼容。

### Added

- 前一连续涨跌段与最近 N 日涨跌计数，共用市场交易日及连续段计算，平盘和缺口中断，下界与精确值分别展示。
- 当前连续段起点、本段变化、逐日证据、行业完整范围及主要缓存日期提示；数据未更新时可明确选择已有数据日。

### Fixed

- 板块/Python 连续涨跌同步严格平盘中断，按原值判断方向，取消 30 日人为上限；本段变化按端点价格计算，保留实际正负号。

## [0.0.6.9.41] - 2026-10-29

### Changed

- 产品主线改为趋势搜索与定位：同日趋势地图、多周期轨迹、行业分布、区域选择与历史验证连贯操作；重做 Web 与终端研究界面。
- 开发不做历史兼容，删除旧页面、旧 HTTP 栈、第二套内存任务及仅服务旧测试的适配分支。
- CI 收敛为一次主环境功能回归与两平台安装检查，移除硬覆盖率、纯文件形状门禁和重复矩阵；发布共用真实安装检查。

### Added

- 共享研究引擎与 `kan study`：同一明确条件计算当前匹配与历史事件，分别统计完整、未成熟与缺行情样本，支持逐事件冻结图证、分页、保存及显式最新重跑。
- 基于实际参照窗口的形态距离检索，保存归一化距离、参照事实和自匹配排除；历史相似检索明确为事后研究。
- 地图坐标与历史条件共用指标，常用周期一次计算后切换显示；优化实际全池路径的重复数据对象构造。

### Fixed

- TuShare 时序改用原始日线与复权因子统一计算，停止拼接缺少统一基准的逐日前复权截面；旧的未验证行情缓存显式失效，更新后重建。
- 同条件重跑固定形态参照，按原日期复算绑定实际原日期；修正长连续条件预热不足、自匹配占用采样间隔及移出股票池被误判为条件失效的问题。

## [0.0.6.9.40] - 2026-10-29

### Added

- 个人关注快照合并已有自选、持仓和人工候选，显示缓存日期、相邻行情涨跌、多周期位置及较上一条行情的变化；首屏不联网，按关注池更新复用持久任务。
- 观察笔记复用候选记录，复看保存当时的数据日、价格、位置和笔记；同日相同内容幂等，新数据日重新待复看。
- 新增 `kan tui` 键盘工作台，支持关注搜索、添加、详情、笔记、复看、显式更新与帮助；脚本模式保留原 CLI/JSON。

### Changed

- Web 默认进入“我的关注”，采用列表与详情并列的研究桌面；发现、条件筛选和板块复看归入二级研究入口，账户与数据保留独立入口。
- 全站统一清晰的文字层级、留白、交互反馈与窄屏导航，补齐个股研究加入关注反馈及观察入口。

## [0.0.6.9.39] - 2026-09-21

### Fixed

- TuShare `40203` 同时用于限频和接口权限拒绝；明确无权限时保留原始错误，但不再重试、冷却或降低批量并发，也不影响其他接口。题材 CLI 同步显示权限原因，真实限频仍按原有退避处理。

### Added

- 新增 `kan screen ohlc`：按用户显式指定的沪深主板范围、区间、低点日期窗口、位置上限及连续天数，计算每一天同时 `close > open` 且 `close > previous_close` 的交集。平盘、缺行和无效因子不穿透，结果保留完整匹配列表、覆盖率、未达标事实与逐日证据。
- 日线证据使用 `daily × adj_factor / 截止日 adj_factor` 固定前复权基准，缓存原始事实，避免把不同时间生成的历史 qfq 截面直接拼接。该入口不复用旧位置缓存，不内置阈值、综合分或默认策略；当前支持最近完整交易日，历史时点股票池暂不支持。

## [0.0.6.9.38] - 2026-09-05

### Added

- 新增 `kan research`、公开 Python `ResearchRequest → ResearchBundle` 和 MCP `kan_research`：按明确代码与所选维度组织来源、日期、单位、缺失和可引用事实，支持部分失败保留，不读取个人持仓、不调用模型。
- 新增 `income,balancesheet,cashflow` 三表研究维度，按需获取28个关键金额科目，分别保留报告期、公告日、实际公告日和合并报表口径；区分年初累计与期末余额。JSON 使用元，终端大金额标注万元/亿元。

### Changed

- 财务指标缓存由90天改为按查询触发的24小时检查，并保留公告日与来源检查时间；`research --refresh` 可重新获取请求维度，单独研究财务不依赖历史行情。`find @fundamentals` 同步返回时间信息。
- `kan range` 改为按下跌/上涨分组、同档位各周期相邻的历史证据表；指定 `--down/--up` 时，先用文字回答到过多少天、收盘收回/收涨或守住/未守住多少次。条件比例同时保留分子/分母，零触及明确标为无样本。
- 批量终端按输入顺序逐股保留全部请求档位和收盘结果，修复旧紧凑表隐藏 75/85 档、遗漏条件结果的问题；公共说明与小样本提示只显示一次。计算与 JSON 契约不变。
- 日涨跌幅、折算基准、短窗口重叠与样本边界改用直接说明；帮助页和中国用户快速开始补齐读表路径。收盘中位和最高至收盘回落等诊断明细保留在 JSON。

### Fixed

- 修复 Screen 补充指标后仍被统计为缺失的问题，以及自然语言部分解析结果仍可执行的问题。
- 研究入口不再额外获取未请求的估值；缺少源交易日的日频指标不补造查询日期，行情失败仍保留其他可用研究材料。
- 研究帮助页的维度列表支持窄终端换行，避免三表等可选维度被截断。

## [0.0.6.9.37] - 2026-09-04

### Added

- 新增 `kan range <股票代码>` 个股日内范围复核：以前收为基准，默认展示近 5/15 个完整交易日的 75/85/90/95 四档上下行经验边界，并区分触及、收回、收正、收盘站在线上/线下、跳空和冲高回吐等历史事实；支持 terminal / JSON 与用户显式 `--down`、`--up` 阈值。
- 新增 `kan range --codes <代码列表>` 批量横向复核；每条阈值同时返回按 A 股 0.01 元价位、十进制四舍五入得到的 `reference_price`。经验档的触及与覆盖统一按公开四位阈值计算，使 JSON 阈值原样传给 `--down` / `--up` 时证据可稳定复现。

## [0.0.6.9.36] - 2026-08-24

### Added

- 新增 Web“趋势发现”首页：行业/题材、收盘连续/阳线连续、方向、天数与排序共用板块趋势契约；支持近日日涨跌轨迹复核，并把选中板块的成分股池带入 Screen。
- 新增严格 `BoardTrendQuery / BoardTrendSnapshot` 领域模型与共享 application service，并从 `kan.api` 和 `GET /api/v1/boards/trends` 暴露；CLI `kan board trend` 改为调用同一服务。
- 新增 `BoardPulseQuery / BoardPulseSnapshot` 成员结构服务与 `GET /api/v1/boards/{kind}/{value}/pulse`：按同一最新完整交易日统计上涨/下跌/平盘家数、中位涨跌、覆盖率和涨跌靠前成员；缺行只进入 `missing`，不当作 0。
- 新增 Web“每日复看”与 `BoardDailyReview`：保存行业/题材 latest-complete 趋势事实，跨日区分连续天数延长/缩短、方向切换和数据可用性变化；相同 result hash 幂等复用。页面同时复用现有 ScreenRun diff 与候选备注，不自动改写规则或候选状态。
- 新增 Web“板块历史复核”与 `BoardHistoryStudy`：按用户显式设置的连续口径、方向、天数、未来窗口、历史范围和样本规则，复核板块原生指数的历史事件分布，并与沪深 300 精确同日比较；不使用当前成分股回填过去，也不自动寻找最优参数。

### Changed

- Web 视觉统一为苹果式黑白灰界面，颜色只保留在价格/板块走势和涨跌图形等需要区分的数据可视化中；桌面与窄屏导航、趋势表和下钻卡片同步适配。
- 趋势详情新增“历史复核”和“用本板块选股”两个独立出口；历史页展示样本散点、分布统计、逐事件证据与 point-in-time 边界，桌面和手机均使用同一黑白灰视觉系统。
- 从趋势页进入 Screen 时只预填 `universe.kind/value`，不预置阈值、排除项或排序；用户添加明确规则前仍不可保存或运行。

## [0.0.6.9.35] - 2026-08-23

### Added

- 新增 `kan board trend --kind industry|theme`，把申万行业或 THS 概念题材指数作为 OHLC 序列，支持 `--up`、`--down`、`--min-streak`、`--latest`、`--sort`、`--level` 与 terminal / Markdown / JSON / CSV 输出。
- 新增 `--candle` 阳线阴线口径；默认口径仍是今日收盘与前日收盘比较，JSON 通过 `mode=close|candle` 明确区分。

### Fixed

- 修复 TuShare 题材 catalog 实际请求 `type=I` 行业指数却按题材展示的问题；现在请求并本地复核 `exchange=A,type=N`，旧行业口径缓存不会再被题材路径读取。

## [0.0.6.9.34] - 2026-08-23

### Added

- 新增可复跑选股领域：版本化 `Screen`、不可变 `ScreenRun`、独立 `CandidateList` 和 3–10 股 `CompareSet`；运行固化规则/结果哈希、覆盖率、缺字段、逐条件证据、来源、数据日及相邻运行新增/移出/排名变化。
- 新增 `kan screen` 规则发现、保存、版本、恢复、运行和运行历史 CLI，并从 `kan.api` 暴露同一 Python application service。
- 新增 `/api/v1` Pydantic/OpenAPI 契约与生成的 TypeScript 类型；MCP 新增 `kan_screen_parse / plan / run / get / explain`，直接调用 Python service，不通过 shell，也不让模型重算金融事实。
- 新增 SQLite WAL 工作台 repository 和 `kan workspace status / migrate / rollback`；旧配置、自选、持仓和现金迁移前保留 `.vnext-backup`，重复迁移幂等，回滚先导出迁移后的当前值。
- 新增 ScreenRun 与默认池/全市场行情刷新持久任务、SSE、`partial` 终态、进程中断恢复和缓存复用水位。

### Changed

- `kan web` 默认入口迁移为 React + TypeScript 选股研究工作台，覆盖规则构建、版本历史、运行证据、候选研究、横向对比、个股研究、市场数据、持仓和设置；旧 `/find`、`/stock/{symbol}`、`/hold` URL 映射到新页面。
- Web、CLI、Python API、typed HTTP 与 MCP 统一执行 `ScreenSpec → ScreenRun`；27 类条件继续复用既有 find registry，全市场按数据能力开放 23 类，未知/重复排序与结果字段 fail-fast。
- 前端构建产物随 wheel/sdist 打包；CI 增加 OpenAPI drift、TypeScript、Vitest、Vite build、三平台 fresh Web asset 和缓存应用路径性能门。

### Removed

- 删除旧 Jinja 页面、Alpine/ECharts 手写业务前端及对应 vendor 静态资源；终端用户仍只需安装 Python 包，不需要 Node。

### Performance

- 500 行已缓存 ScreenRun 应用层基准 30 轮实测 p95 32.31ms，低于 500ms 交互门槛；CI 固化同口径性能守门。

### Security

- 工作台数据库、迁移备份和敏感状态保持本地 XDG 路径与 `0600` 权限；Web 继续只监听回环地址，并保留随机会话、Host、Origin 和写请求 header 校验。

## [0.0.6.9.33] - 2026-08-01

### Fixed

- `kan fetch --all --force` 的全市场进度明确区分“360 个交易日”和“约 5500 只股票”：每日截面显示交易日单位、日期与当日股票数，逐股缓存阶段显示已写入股票数、总行情行数和并发数，避免把交易日总数误读成股票总数。

## [0.0.6.9.32] - 2026-08-01

### Added

- Web 找股票与核心 `kan find` registry 对齐：六类候选池共提供 27 类条件；全市场开放其中 23 类，ROE 与三类股东条件继续要求缩小候选池。支持 AND / OR、六种比较符、2-360 日周期、动态排序和每页 50 只分页。
- `kan find` 新增 `--dv OP:VAL` 股息率 TTM 裸值筛选，并贯通 DSL、数据缺口诊断、排序、CLI、JSON 和 Web。
- 对比页改用 2-5 只股票批量接口，估值与资金流截面只读取一次，并展示行情、估值和资金流日期。
- 本地没有个股缓存时，详情页可直接补行情，且不会顺带修改自选列表。

### Changed

- Web 结果不再静默截断前 50 只；完整命中集在浏览器内分页，批量加入仅作用于当前页。
- 移动端导航、搜索、筛选表单和 2-5 股横向对比改为窄屏可操作布局；快捷键扩展为 1-5 对应今日、找股票、对比、持仓和设置。
- `kan fetch --all` 改为按交易日批量拉取全市场截面，再以 12 路网络并发、最高 32 路缓存写入物化逐股 K 线；不再为约 5500 只股票逐只请求。新增 `--workers/-j`（1-32）显式并发上限，普通逐股 TuShare 路径的自适应上限同步提高到 32。
- 全市场刷新不再同时保留完整日截面与 5500 份逐股结果，也跳过仅为拆分缓存服务的 200 万行全表排序。真实 5534 只、360 交易日、强制刷新两轮耗时 286-393 秒（旧路径实测 4839 秒），成功率 5534/5534；峰值内存由 1.34 GB 降至约 1.00 GB。

### Fixed

- 修复 Web 换手率和股息率条件虽可填写却未进入核心 `ConditionSet`、估值维度只由 PE 触发、组合估值条件可能掩盖单字段缺数的问题。
- 修复 `py_mini_racer` 兼容补丁覆盖命名空间包元数据，导致 AkShare 交易日历失效并错误降级为工作日的问题。
- 修复首页热力图和个股 K 线首屏 resize 与 ECharts 异步模型提交竞态产生的 `getAxesOnZeroOf` 异常。
- 修复个股页高低点距离出现双符号、`formatMoney` 未定义、无历史快照产生 404、已有自选仍显示可添加的问题。
- 修复对比页逐只串行加载、失败后仍显示单股对比、估值与资金流长期为空，以及筛选结果非自选按钮被意外禁用的问题。
- 修复首页新手引导文案与自动更新行为不一致、`R` 快捷键可能误触引导按钮、添加后的更新状态长期停留在“正在更新”的问题。
- 修复 TuShare/PanShu 单次网络抖动会打开 5 分钟全局熔断，导致剩余数千只股票静默退化到单线程 Baostock 的问题；可重试错误现在短退避后继续，批量源整体不可用时快速明确失败，不再制造一小时级串行长尾。
- 修复最新交易日 `stk_factor_pro` generation 尚未完整时整批失败：仅在最新交易日使用已通过全市场完整性校验的 `daily` 截面补齐；历史交易日仍严格保持前复权口径。
- 修复有效的北交所 920 段在慢速降级链路中被误报无数据；真实全市场基准覆盖 331/331 只 920 股票。
- 修复 Web 全市场筛选和详情事实只读取默认自选分组、对比接口不接受 `SH600519` / `600519.SH` 等常见代码格式，以及 AND / OR 单选框缺少同组语义的问题。

## [0.0.6.9.31] - 2026-07-25

### Added

- Web 全局搜索框：Header 支持股票代码/名称快速搜索，下拉候选 + 回车直达详情页。
- 个股详情页 K 线走势图：ECharts 蜡烛图 + 成交量副图，支持 60/120/250 日切换。
- 术语平民化提示：位置百分位、共振、PE、PB、换手率、股息率、量比、一手等 8 个关键术语添加 "?" 提示气泡。
- 一手计算器：个股详情页显示一手金额、占你现金比例、距 180 日高低点距离。
- 新手引导浮层：首次打开（无数据）时显示 3 步引导，localStorage 记录完成状态。
- 数据更新进度条：更新数据时显示进度百分比和当前处理股票名。
- 找股票增强：新增“全市场”池、换手率/股息率筛选条件、结果排序。
- 市场情绪面板：首页显示全市场涨跌家数、涨停跌停数量、180 日中位位置。
- 持仓预警：180 日位置进入高位区(>90%)或低位区(<10%)时醒目标注。
- 盈亏速算：持仓页显示回本价和距回本还差 X%。
- 自选股分组筛选：首页支持按分组筛选自选股。
- 对比模式：新增 /compare 页面，2-5 只股票并排对比位置/估值/资金流。
- 智能日报增强：kan daily 输出增加 180 日位置变动 TOP3 和持仓今日最大贡献。
- 移动端卡片视图：首页数据表在窄屏自动切换为卡片列表。

### Changed

- 持仓 CSV 导出增加回本价、距回本、位置预警列。
- 导航栏新增“对比”入口。

## [0.0.6.9.30] - 2026-07-24

### Changed

- A 股代码表缓存新鲜窗口从 7 天缩短到 1 天：新上市股票 24 小时内可 `kan add`（刷新走启动期后台 worker，前台无感）。

### Fixed

- `kan hold --format csv --mask` 脱敏输出从空列改为 `***`，与 markdown 口径一致（JSON 路径保持 null + masked 标志）。

## [0.0.6.9.29] - 2026-07-24

### Added

- `kan status` K 线缓存行显示全市场覆盖率（缓存只数 / universe 只数 + 百分比），全交易所覆盖状态一眼可查。

### Fixed

- `kan scan --codes` 无数据报错提示不再指向不支持代码参数的 `kan fetch`，改为说明停牌/覆盖情况并给出 `kan add <代码> --fetch` 可行路径；补充北交所为 920 段的提示。

## [0.0.6.9.28] - 2026-07-24

### Fixed

- A 股代码表补齐北交所 920 段：baostock 不覆盖北交所导致 920xxx 代码无法 `kan add`、名称显示为代码本身；现合并全市场 universe(tushare stock_basic)缺失代码与名称，只补缺不覆盖，universe 不可用时静默退回原覆盖范围。

## [0.0.6.9.27] - 2026-07-24

### Added

- `kan web` 首页新增「池内 180 日位置趋势」卡：近 10 个快照日中位位置迷你柱图 + 趋势摘要（与 `kan history --pool` 同口径），快照不足或读取失败时自动隐藏不影响首页。

## [0.0.6.9.26] - 2026-07-24

### Added

- `kan history --pool` 池级位置趋势：按快照日聚合池内位置中位数、低位≤20% 与高位≥80% 只数，带旧→新趋势摘要；残缺快照日（自定义周期/分组扫描遗留）自动跳过；默认周期 180，支持 `-p` 与 `--format json`。

## [0.0.6.9.25] - 2026-07-24

### Fixed

- `kan web` 个股详情页组件 init 被 x-data 自动调用与 x-init 重复执行两次（历史数据重复拉取）。
- `kan web` 持仓页饼图渲染从 x-effect 改为 $watch：x-effect 会把渲染内部对 pieChart 的响应式读写收进依赖，首次赋值即重触发自身造成双渲染。

## [0.0.6.9.24] - 2026-07-24

### Changed

- `kan web` 首页默认视图从全量数据表改为位置热力图（分页展示），与「先看关键变化和极端位置，需要时再展开全部数据」的设计对齐；移动端首屏高度从约 13000px 降到约 3300px。

### Fixed

- `kan web` 位置热力图首屏经常渲染失败（格子全空）：ECharts 5.6 首屏异步管线 race，视图渲染先于坐标系/数据就绪。组合修复：lazyUpdate 整批更新、merge 保持坐标系、移除 setOption 后的 resize 触发、硬指标自检（坐标系 + 已绘元素数）失败自动重渲。
- `kan web` 首页组件 init 被 x-data 自动调用与 x-init 重复执行两次。

## [0.0.6.9.23] - 2026-07-24

### Added

- 新增 `kan status` 本地数据状态一览：K 线缓存只数与最新截止、滞后只数、代码表、快照天数、自选/持仓/现金、tushare 凭证与 endpoint、数据源熔断状态；纯本地读取零网络，单项损坏不影响整页；支持 `--format json`。

## [0.0.6.9.22] - 2026-07-24

### Added

- `kan daily` 新增今日收盘方向分布（涨 / 跌 / 平家数，terminal / JSON / md / csv 同步）。

### Fixed

- `kan daily` 长股票名单折行时续行顶格的问题，改为按显示宽度折行并悬挂缩进。

## [0.0.6.9.21] - 2026-07-24

### Added

- `kan daily` 新增位置变化对比（与上一份快照比较）与池内 180 日中位位置。
- `kan find` 终端输出新增 180 日位置分布摘要；`--format json` stats 新增 position_180_distribution。
- `kan history` 新增趋势摘要行（旧→新位置序列 + 整体方向判断）。
- `kan hold --format csv` 支持（BOM 头，Excel 兼容）。

### Fixed

- 修复 mini-racer 0.14+ 在 macOS 上缺少 `__init__.py` 导致 `from py_mini_racer import MiniRacer` 失败（题材/同花顺 Cookie 生成链路）。
- `kan web` 个股 180 日位置变化（p180_change）计算中 dict→float 的 TypeError。
- `kan find` 窄终端表格列截断。
- `kan scan --sort pos` 高点模式改为降序；无效 `--group` 在 `--format json` 下输出结构化错误。
- `kan scan` 空结果报错区分「候选池为空」与「数据未拉取」。
- `kan trend` / `kan compare` / `kan info` 等命令 `--format json` 错误统一结构化 envelope，trend/compare 输出补 `ok` + `schema_version`。
- `kan daily` / `kan trend` / `kan low` / `kan high` / `kan info` / `kan index` / `kan compare` / `kan history` / `kan board rank` / `kan theme trend` 的 `--format csv` 输出正确 CSV（此前静默输出 Markdown）。

## [0.0.6.9.20] - 2026-07-24

### Fixed

- `kan low` / `kan high` 表格标题不再折行：数据截止与拉取时间从长标题移到表格下方 caption 小字（low/high 表只有 5 列，长标题必在表宽处折行且断点难看）；`kan scan` / `kan trend` 的标题裁剪逻辑统一为共享 helper。

## [0.0.6.9.19] - 2026-07-24

### Fixed

- `kan scan` 每日快照(`last_scan.json` + `snapshots/` 日归档)只允许「全池 + 默认周期 + 无分组」的扫描写入：此前分组扫描、自定义 `--periods` 扫描会用子集数据覆盖完整快照，导致 `kan history` 位置历史大面积显示占位值 50%、周期数据断档。

## [0.0.6.9.18] - 2026-07-24

### Fixed

- `kan web` 个股详情页 `/stock/{code}` 不再 500：行业位置对照序列化误读模型上不存在的 `stock_pct`/`rank` 字段，已对齐真实模型 `position_pct`/`rank_low_to_high`/`sample` 并补真实模型回归测试。
- `kan web` 页面内联 SVG favicon，浏览器不再因自动请求 `/favicon.ico` 被会话校验拦截而在控制台报 401。

## [0.0.6.9.17] - 2026-07-24

### Fixed

- `kan trend` 累计涨跌幅带显式 +/- 号，管道、重定向或无色终端丢失颜色时涨跌方向仍可读（题材连续涨跌榜同步修复）。
- `kan trend` 表格标题与 `kan scan` 同一策略按终端宽度省略「拉取时间」「数据截止」后缀，窄终端标题折行明显收敛。

## [0.0.6.9.16] - 2026-07-24

### Fixed

- `kan scan --compact` 周期列数随终端宽度自适应：90 列以下只保留 30/180 两个周期，80 列窄终端（含涨停/持仓标记行）表格不再被裁掉右边框。
- `kan scan` / `kan find` 表格标题随终端宽度省略后缀：先舍「拉取时间」、再舍「数据截止」，避免长标题把表格撑宽导致窄终端裁边；Markdown 导出始终保留完整标题。

## [0.0.6.9.15] - 2026-07-24

### Changed

- `--all` 股票池恢复字面全市场语义，保留主板、创业板、科创板、北交所和 ST；需要排除板块时继续使用命令已有的显式过滤项。
- `kan trend --all` 新增 `--force/-f`，可强制重拉每日全市场截面缓存；每个网络请求等待期间持续显示确定进度，不再停留在"开始每日截面"。
- TuShare 适配器只发送官方接口参数：`stock_basic(list_status=L)` 与 `stk_factor_pro(trade_date=...)`，不注入或消费兼容端点自定义的分页规则。
- 数据新鲜度警告区分「全池滞后」与「部分滞后」：部分股票已到最新交易日时按「N/M 只股票数据滞后 · 最新 X · 最旧 Y」提示，不再用「当前缓存到最旧日」与标题数据截止日自相矛盾。

### Fixed

- 全市场股票列表和近期单日 K 线截面在落盘前执行完整性校验；明显不足的响应会返回 `tushare_data_contract_error` 并停止处理，不再缓存或把第一页冒充全市场。
- `kan fetch --force --all` 现在会同时强制刷新全市场股票列表，避免强刷 K 线时仍沿用旧的部分股票池缓存。
- `kan trend --all` 的新鲜度以最新截面日判断，不再把 31 日历史窗口的第一天误报为全市场截止日；新股、停牌等历史不足单独提示，不再误报为市场数据整体滞后。
- `kan scan` 终端表格「量价」列不再被截断成「量缩·…」，宽终端下完整显示「量缩·收跌」等量价事实。
- `kan web` 启动时打印的访问地址立即 flush，stdout 重定向（`> log` / nohup）下也能看到本次会话链接。
- `kan scan --codes` 指定的代码全部无数据时，报错点名具体代码并引导检查代码正确性，不再只给泛泛的 `kan fetch` 提示。

## [0.0.6.9.14] - 2026-07-22

### Added

- `kan web` 首页 180 日位置新增变化指示（↑/↓对比上一份快照），散户一眼看到位置变化方向。
- `kan web` 首页位置分布条旁新增变化概况（↑N ↓N），整体位置变化方向一目了然。
- `kan web` 个股详情页关键周期卡片新增「距低/距高」百分比距离。
- `kan web` 个股详情页基础字段新增股息率 TTM 和量比。
- `kan web` 个股详情页新增「导出位置历史 CSV」按钮。
- `kan web` 新增键盘快捷键帮助浮层（按 ? 或点击 header 的 ? 按钮）。
- `kan web` 持仓页新增「导出 CSV」按钮。

## [0.0.6.9.13] - 2026-07-22

### Added

- `kan web` 找股票结果新增「+ 自选」快捷按钮：筛选结果卡片上一键加入自选，找到即加入一步到位。
- `kan web` 找股票新增「全部加入自选」批量操作：筛选出一批符合条件的股票后可一键全部加入。
- `kan web` 首页新增「导出 CSV」按钮：一键导出当前排序后的位置扫描数据，BOM 头确保 Excel 正确识别中文。

## [0.0.6.9.12] - 2026-07-22

### Added

- `kan web` 首页新增池内概况统计：涨停/跌停数量 + 连阳≥3天股票数，散户一眼看到自选池极端状态。
- `kan web` 首页新增 180 日位置分布条：绿(低位)→灰(中位)→红(高位) 渐变色彩条，直观展示自选池整体位置区间。
- `kan web` 首页 freshness banner 新增具体更新时间显示（更新于 YYYY-MM-DD HH:MM）。
- `kan web` 数据表格单元格新增内联位置条：每个位置百分比下方 3px 彩色进度条，不读数字即可扫出关键位置。
- `kan web` 个股详情页新增「加入自选」快捷按钮：看完个股后一键加入，不必返回首页输入代码。

## [0.0.6.9.11] - 2026-07-22

### Added

- `kan web` 新增暗色模式：跟随系统 `prefers-color-scheme` 自动切换，也可手动点击 header 🌙/☀️ 按钮或按 D 键切换，偏好持久化到 localStorage。
- `kan web` 新增全局键盘快捷键：1-4 切换页面、D 深色模式、R 更新数据、/ 聚焦添加自选输入框。
- `kan web` 新增市场相位指示器：header 实时显示盘前/盘中/已收盘/休市状态。
- `kan web` 新增操作 toast 通知：添加/移除自选、更新数据、筛选完成等操作即时视觉反馈。
- `kan web` 新增最近浏览记录：首页展示最近查看的 8 只股票快捷标签（localStorage）。
- `kan web` 新增持仓仓位分布环形饼图（多只持仓时自动展示，含现金占比）。
- `kan web` 个股详情页新增迷你位置标尺（渐变轨道 + 动画圆点），关键周期位置值颜色编码。
- `kan web` 新增回到顶部悬浮按钮（滚动超过 400px 显示）。
- `kan web` 设置页新增使用提示区（每日更新、快捷键、数据安全、终端等价）。

### Changed

- `kan web` 首屏性能优化：ECharts 改为按需懒加载（仅在热力图/个股走势/仓位饼图可见时加载），减少首屏 JS 体积约 1MB。
- `kan web` 视觉全面升级：卡片阴影层次、按钮 hover/active 微交互、fade-in 入场动画、表格斑马纹、数字等宽对齐、概览列表 hover 位移。
- `kan web` 数据过期时 freshness banner 脉冲提醒动画。
- `kan web` 表格行点击直接跳转个股详情页（首页和找股票页）。
- `kan web` 空数据状态改为带图标的引导卡片，明确告诉新用户下一步操作。
- `kan web` 移动端响应式增强：概览卡片纵向堆叠、工具栏自适应折行、添加自选输入框全宽。
- `kan web` header 改为 sticky 定位，滚动时导航栏固定。
- `kan web` 排序按钮增加方向箭头指示（↓ 降序 / ↑ 升序）。
- `kan web` 中文字体栈优化（PingFang SC / Microsoft YaHei）+ 抗锯齿渲染。

## [0.0.6.9.10] - 2026-07-13

### Fixed

- `kan fetch --force --all` / `kan compare` 拉取进度数字丢失：调度器心跳事件覆盖进度事件导致渲染时检测不到 PROGRESS kind，修复后进度后缀和股票代码正确显示。

## [0.0.6.9.9] - 2026-07-13

### Added

- 新增统一操作生命周期反馈层：所有需网络 I/O 的 CLI 命令从启动到输出完毕显示连续、准确、可诊断的阶段状态（处理中/等待/降级/较慢/疑似停滞），替换旧版 `_with_heavy_imports_spinner` 机制；短命令不强制闪动画。
- 新增 provider-aware 动态调度器 (`kan/data/scheduler.py`)：每个数据源 lane（Baostock/TuShare/data-hub/EM）独立 AIMD 并发窗口，自动识别 40203/429 限流并退避，Baostock 固定单并发避免全局锁排队数百个无用 worker。
- 新增 provider 能力契约 (`kan/data/protocols.py` / `provider_contracts.py`)：结构化区分 success/empty/invalid/限流/timeout/transport/circuit-open 结果，fallback 成功不再掩盖上一 provider 的背压事实。
- 新增 DoH DNS 解析器 (`kan/infra/doh_dns.py`)：绕过 Clash fake-ip DNS 劫持，确保 akshare 访问同花顺/申万研究等金融数据站点时拿到真实 IP。

### Changed

- `kan fetch --all` 统一走 `fetch_batch`/调度器，不再在命令层逐股调用 `fetch_kline`。
- `kan trend --all` 生命周期覆盖完整阶段：交易日历→逐日截面获取→concat→sort→symbol filter→趋势计算→freshness→输出构造，不再在 100% 进度冻结。
- `kan board rank --kind theme` / `kan theme trend` 优先走 data-hub TuShare batch K 线，150/200 题材匹配，不再依赖单题材逐次 EM API。
- 所有裸 `ThreadPoolExecutor` 获取点（relative_strength/info/compare/index/scan enrichment 等）迁移至 `run_provider_jobs` 统一调度。
- 题材数据源线程安全加固：`py_mini_racer` (V8) 加全局锁，THS/EM 成分股拉取串行化，防止并发初始化导致 segfault。

### Fixed

- 修复 `kan board rank --kind theme` 因 `mini_racer` 多线程并发初始化 V8 导致的 segfault (exit 133)。
- 修复 `kan theme trend` 因 `ths_index` type=N(883xxx) 与 `ths_daily` 返回 code(700xxx) 编码错位导致 0 条 K 线匹配的超时 (exit 124)。
- 修复 `kan find --industry` 因 Clash fake-ip DNS 劫持导致申万研究 API 无法访问，返回 `BoardDataUnavailableError` 的问题。
- 修复题材选股 `kan find --industry` 成分股缓存过期后无 stale fallback 直接抛异常的问题。

## [0.0.6.9.8] - 2026-07-10

### Added

- 新增 `kan web` 本地看盘台:数据表 / 位置热力图双视图、个股位置标尺与走势、持仓页、筛选页(带等价 CLI 命令)、token 设置页;仅监听本机回环,补数据走后台任务加进度流。
- 首页新增大盘指数多周期位置对照(上证/深证/创业板/沪深300),数据不可用时中性降级。
- 指数日线在 TuShare 无 token 或接口未覆盖时 fallback 到 akshare 新浪源,指数位置对照对零 token 用户可用。
- 今日页新增数据截止日 / 正常应截止日、180 日高低位、自选关键变化和上一份不同交易日快照对比;默认聚焦 30 / 60 / 180 日,完整周期在个股页按需展开。
- 数据更新区分空股票池、已是最新、部分失败和全部失败;Web 每日快照与 CLI diff/history 隔离,不会覆盖命令行基线。
- 持仓与现金支持在 Web 内新增、修改和删除,普通用户不必返回终端完成日常管理。

### Changed

- 看盘台补数据进度从两档粗粒度改为逐股推送(SSE 显示当前刷新的股票与完成计数)。
- 持仓名称为代码占位时自动用本地股票名称缓存解析,CLI 与看盘台同时生效。
- 产品入口调整为普通 A 股散户优先:`kan`、`kan guide`、安装脚本、README 和官网都先引导 `kan web`;CLI / JSON / MCP 保持兼容并作为 AI / 开发者第二入口。
- 找股票页改用中文条件和可直接尝试的示例,高级 DSL 与等价 CLI 折叠展示。
- 普通命令结束后不再弹出 shell completion / MCP 注册询问;这些开发者设置只在用户主动运行 `kan setup`、`kan completion` 或 `kan mcp install` 时出现。

### Fixed

- `kan find --help` 只注册筛选命令所需模块,不再为一个帮助页加载完整 CLI 命令图,降低冷启动等待与 TTY 性能抖动。
- 自托管 CI 的测试数据目录与 `uv tool` 安装目录按 run / job / Python 版本隔离,特性分支统一由 PR 门禁验证,避免 push / PR 重复任务争抢 runner 后误报 TTY 性能失败。
- 题材成分股按上游真实页数完整拉取并限制异常页数,THS 会话 Cookie 失效会刷新重试;东财名称未匹配不再误触发全局熔断。
- Windows 自选文件的冲突令牌统一按原始字节计算,CRLF 不再导致同一文件误报“已被其他窗口修改”。
- Web 更新不存在的持仓返回 404,非法代码仍返回 400;题材/行业上游异常详情只写 debug 日志,不再直接展示给用户。
- 移除会与 AkShare 新版 `mini-racer` 覆盖同名包的 `adata` 依赖,题材数据改走内置 AkShare / 公开 HTTP 适配器;全新 macOS / Windows 安装不再因 ABI 混装导致交易日历失效。
- `kan` 空参数改为精简的普通用户启动页;`kan --help` / `kan help` 才展示完整命令表。
- `kan add 123` 等非 6 位纯数字输入立即提示格式错误,不再先加载全市场名称表。
- Web 新鲜度同时校验截止日与 180 日历史覆盖,短历史缓存会补拉;新股完成 180 日范围请求后不会永久误报陈旧。
- 持仓追加写入重新执行完整字段校验,拒绝 NaN、负数和越界数值;损坏持仓文件时隐藏写入表单并提示先备份。
- Parquet 改用同目录唯一临时文件写入数据和请求周期 metadata 后单次原子替换,并发写不再共用固定 `.tmp`。
- 非 ASCII 或超长 Web 会话值会被直接拒绝,不再让单个畸形回环请求触发 500。
- `kan scan --all` 不再覆写默认池的 diff 快照。
- 交易日历依赖的 py_mini_racer 在 dylib 加载失败机器上不再向终端输出裸 traceback。
- 自适应并发测试不再依赖真实线程调度时序,消除 CI 偶发失败。
- 看盘台序列化对 NaN/Inf 统一归一为 None(与 AI 导出口径对齐),避免个别股票非法浮点在 JSON 渲染阶段触发 500(该阶段在路由 return 之后,路由内 try/except 兜不住)。
- 补数据进度流(SSE)改为 async 生成器,不再占用请求线程池 worker;多标签页或客户端中途断开不会拖垮其他页面。
- 自选和配置写入补齐进程内锁及 POSIX / Windows 文件锁,并统一使用唯一 `0600` 临时文件;多标签页或 Web / CLI 并发不再丢更新、共用临时文件或留下宽权限 token 文件。
- `kan web` 每次启动生成随机会话链接,页面 / API / SSE 分别校验会话参数或请求头,不会把可重放 Cookie 共享给其他回环端口;同时禁止第三方页面 iframe 嵌入。
- Web 添加自选的非法代码提示改为页面内可执行的 6 位代码说明,不再引导普通用户跳回 CLI。
- Web 首次添加精确代码只读取已有名称缓存;缓存为空时先立即入池并提示名称加载中,不再同步等待全市场名称表。
- 看盘台个股历史周期越界改由 service 校验返回 400 并带范围提示,与 CLI 报错一致(此前被 Query 层通用 422 掩盖)。

## [0.0.6.9.7] - 2026-07-02

### Changed

- `kan trend --all` 改用近 31 个交易日的全市场 daily 截面计算连续涨跌,避免全市场扫描逐股补 K 线触发数千次请求；输出严格限制在目标股票池内,并同步每日截面缓存提示。

### Fixed

- 公开档案隐私自检不再因维护者本地环境说明和 runner 临时目录清理模式命中。

## [0.0.6.9.6] - 2026-06-26

### Changed

- 全市场 K 线补缓存从固定并发改为自适应并发:默认从现有启发式并发起跑,健康窗口内最多探到 20；遇到限流、超时、背压或失败会快速降并发。`KAN_WORKERS` 和调用方显式 `max_workers` 仍作为硬上限。

## [0.0.6.9.5] - 2026-06-26

### Added

- `kan scan --all` / `kan trend --all` / `kan low --all` / `kan high --all` / `kan fetch --all` 支持全市场股票池；`find --all` 补齐与分组、自选池限制参数的互斥校验，避免把全市场扫描误跑成自选池或混合池。
- `kan trend all` 等误用参数会提示改用显式 `--all`；`scan --all --diff` 保持拒绝，避免全市场快照污染自选池日内 diff。

## [0.0.6.9.4] - 2026-06-26

### Fixed

- TuShare 兼容网关的可重试业务错误（限流、排队、超时、异步排队）不再触发本地 5 分钟 TuShare 熔断；命令会短重试，避免临时波动后整批 K 线降级到 baostock。
- K 线数值清洗将空白字符串按缺失值处理，不再把 baostock 返回的空 `volume` / `amount` 误报为“无法解析的数值”。
- `kan find --dry-run --format json` 查询计划补回顶层 `disclaimer`，与普通 `find` JSON 和公开文档保持一致。

## [0.0.6.9.3] - 2026-06-23

### Fixed

- `kan scan` 在窄终端默认输出不再等待 PE/PB、资金流和除权事件等外部增强字段；这些字段未展示时直接走本地 K 线扫描，避免盘中资金流缓存过期后每次卡在外部刷新超时边界。
- `kan scan` 外部增强超时或异常降级时仍保留一手金额、现金占比、交易权限等本地散户事实字段；窄终端渲染不会因此额外挤出“1手元/权限”等列，保持原有紧凑表格。

## [0.0.6.9.2] - 2026-06-23

### Fixed

- `kan scan` 的 PE/PB、资金与除权事件等可选增强字段增加 8 秒硬超时；外部数据源慢或卡住时自动降级为本地 K 线位置扫描，避免主命令长时间无输出。
- `kan scan` 除权除息标记只读本地 dividend 缓存（允许过期），不再在扫描主路径逐股刷新远端 dividend 数据；完整缓存刷新仍交给显式数据更新流程。

## [0.0.6.9.1] - 2026-06-23

### Added

- 散户体验事实字段与入口：`scan` / `find` / `info` 输出一手金额、占已录入现金比例、科创/北交/创业板权限提示、距区间高低点距离和量价方向组合；新增 `--exclude-star` / `--exclude-bj` 权限过滤、`kan guide` 意图导航、`kan daily` 默认池一日事实概览，以及 `find --fields @retail` 字段 preset。
- 新增 `docs/contributor-quickstart.md`，面向首次贡献者补齐 good first issue 选择、本地 smoke、验证命令、PR 自检和 AI 协作边界；README、docs index、SUPPORT、issue contact links 和 site footer 同步入口。
- 许可证迁移至 GNU Affero General Public License v3.0（`AGPL-3.0-only`）；README、site、安装脚本、PyPI classifier、NOTICE 和合规边界同步更新，明确项目许可证覆盖代码 / 文档，不替代第三方行情数据、API、SDK 或投资合规义务。
- GitHub Discussions 已启用；`SUPPORT.md`、issue contact links、README 文档导航和 site footer 同步区分 Discussions / Issues / Security 的支持入口。
- 新增 `docs/china-quickstart.md`，面向中国 A 股用户和中国开发者补齐国内网络、PyPI 镜像、TuShare token、代理、Windows / PowerShell、issue 反馈信息的首用路径；README、docs index、SUPPORT、site 和 issue contact links 同步入口。
- 新增 `docs/mcp.md` 和 `SUPPORT.md`，补齐 MCP 客户端接入、dry-run 写入规则、agent 解释边界、issue 分流和安全报告入口；GitHub issue template config 增加 AI / MCP / security contact links。
- 公开仓库新增 `AGENTS.md` 和 `docs/ai-quickstart.md`，分别服务 AI 编程助手贡献代码、AI agent 首次调用 CLI/JSON/MCP；README、site、`skills/manmankan-skill.md` 和 `kan examples` 同步为“结构 smoke / 真实行情坐标 / MCP dry-run”三步首用路径。
- `kan scan --periods` 支持显式选择 2-360 周期集合，`--compact` / `--wide` 支持终端窄屏与全周期展示手动切换。
- `kan board rank --period`、`kan compare --periods`、`kan history --period` 的周期边界统一到 2-360；`compare` 会按用户指定周期实际计算。
- `kan info <code>` 增加所属申万一级行业的位置均值与低到高排名对照；无行业映射或本地样本不足时自动降级不展示。
- `kan hold` 真实持仓账本：用户手动录入成本 / 股数 / 现金，本地计算今日盈亏、累计盈亏、仓位和 30/60/180 日位置；`scan` / `find` 默认池扩展为自选 ∪ 持仓，并支持 `--only-holdings`。
- **`kan find --rs-index / --rs-board`** · 相对强度 filter · 个股区间涨幅 − 对照（大盘指数 / 所属申万一级行业）区间涨幅的客观差值 · `PERIOD:OP:VAL`（2-360 周期 · 差值可正可负）· K 线池与全市场 `--all` 两路支持 · `--rs-index-code` 可改大盘对照指数（默认沪深300 · `--rs-index` 依赖 tushare `index_daily`，需 2000 积分）· 对照缺失（周期不足 / 个股行业未知 / 指数无权限）按周期降级不命中、不当 0 · `--format json` 带 `@relative_strength` 字段（个股/对照原始涨幅 + 差值 + 行业 + 对照指数）与 triggered 审计 · 只输出客观差值裸值、不判强弱龙头 · disclaimer 强制

### Fixed

- `tty-test` CI 的 `uv tool install` 增加 `--force`，避免自托管 runner 已存在 `kan` wrapper 时因 entry point 冲突失败。
- **MCP server 全部工具修复** · root callback 此前用 `len(sys.argv) == 1` 判断"用户未敲子命令"，但 `kan-mcp` 进程的 `sys.argv` 长度恒为 1，导致每个工具经 in-process `CliRunner` invoke 时都被误判为无子命令 → 打印命令速记并 `raise Exit`，`kan_info` / `kan_scan` / `kan_find` / `kan_index` / `kan_fields` / `kan_hold` / `kan_examples` 全部塌缩成同一段 help、永远拿不到真数据。改用 `ctx.invoked_subcommand`（读 Click 解析结果，对真 CLI 与 in-process invoke 都正确），并补 argv 长度 1 下的回归测试（pytest 进程 argv 长度 > 1 会掩盖此 bug，故 monkeypatch argv 复现）。

## [0.0.6.9] - 2026-06-04

### Changed

- README 首屏强化为 GitHub 仓库首页入口:突出本地 A 股数据筛选器、CLI/JSON、AI 可读数据层和不替用户决策的边界。
- PyPI / package metadata keywords 与 homepage 补充 AI workflow、JSON 和项目站点入口。

### Fixed

- 自升级安装后 smoke 改为验证 runtime version、package metadata 和公开 `kan.api`,不再导入历史内部模块路径导致成功安装被误判失败。
- PyPI package summary 更新为「告诉你坐标,不替你决策」定位,避免公开包列表页继续沿用旧版用户面文案。

## [0.0.6.8] - 2026-06-04

### Added

- **`kan find --pe / --roe / --moneyflow`** · 估值 + 质量（ROE / 净利·营收增速）+ 资金（主力净额）filter · K 线池（`--industry` / 自选）与全市场 `--all` 截面两路支持（`--roe` 逐股 · `--all` 不支持）· 按用户 filter 输出原始值 · `--format json|md` 带 triggered 审计 · disclaimer 强制
- **`kan find --all`** · 全市场截面取数 · 一次拉全市场估值 / 量价 / 市值 + 行业内分位 + 行业中位对照 · 供外部 AI 筛选 · `--format json|md` · 需 tushare token · 排北交所 · 含 ST · disclaimer 强制
- **`kan find --codes`** · 支持逗号 / 空格 / 换行分隔的自定义代码池,`--codes -` 可从 stdin 读取 · 外部候选集可回传后继续叠加位置 / 共振 / 估值 / 资金 / 技术过滤
- **`kan scan --codes` / `kan scan <codes>`** · 支持指定 1-N 只代码直接扫描 · 输出仅包含显式代码池 · 不写入自选扫描快照
- **scan 行内联 AI 消费字段** · 每行增加 PE TTM、近 5 个交易日主力净额合计、10/20 日线、近 20 日低价与除权除息事件标记(有数据时显示)
- **`kan find --all` K 线预计算筛选** · 全市场模式新增位置 / 共振 / 区间涨幅 / 连阳裸值快照,支持 `--pos` / `--resonance` / `--gain` / `--up-days` / `--exclude-st` 与截面 filter 组合
- **`kan board rank`** · 板块级榜单 · 支持行业 / 题材按主力净额、区间涨幅、位置百分位排序 · `--format json|md`
- **`kan theme trend --min-streak / --sort`** · 题材连续涨跌榜开放 1 天阈值,新增按最新单日涨幅 / 题材资金排序
- **`kan find --format json --compact` / `--fields`** · 低字段量 JSON 输出和字段白名单 · 保留代码/名称/价格、触发 filter、位置/共振和已请求维度摘要;full / compact / fields JSON 均新增 `data_availability` 顶层统计,区分缺数据、未请求和当前模式不支持
- **find filter / field registry** · 集中登记 filter 数据源、频率、`--all` 支持度、缺数据语义和 `--fields` 白名单,避免 CLI / export / docs 的字段契约继续散落
- **`kan find --format json --compact --no-compact-context`** · compact 可显式省略 `positions` / `low_resonance` / `high_resonance` / `gains` / `up_days`;`--all` 无 K 线 filter 时不再为 compact 输出主动取全市场 K 线快照
- **`kan find --format json --fields @preset`** · 字段 preset 支持 `@core` / `@context` / `@valuation` / `@valuation_context` / `@moneyflow` / `@technical` / `@sentiment` / `@chip` / `@shareholder`,仅展开客观字段集合,不改变筛选规则或排序

### Changed

- `kan find --all --format json --compact|--fields` 现在按 filter、compact 摘要和字段白名单反向驱动截面维度取数;未请求的 moneyflow / technical / sentiment / chip 不再无条件拉取,`data_availability` 对应维度显示 `not_requested`
- `kan find` JSON schema version 升至 `0.0.6.8`
- 首次运行 `kan` 时后台静默初始化 A 股代码-名称表;首次 / 无 cache 的 `kan add <6位代码...>` 走数字代码快路径,不等待名称表下载完成
- `kan help` / README / site 去除用户面硬编码发布版本号;具体版本仅保留在包元数据、CHANGELOG、JSON schema 和 `kan update` 等版本功能中
- README / site 统一调整为「告诉你坐标,不替你决策」定位,强调人和 AI 共用的本地数据筛选器,并压缩 README 的命令手册式内容
- 代码注释、测试说明和 CI 文案中的历史发布版本标记改为中性描述,降低公开仓库的版本噪音

### Fixed

- `kan find --format json --codes ...` 的非法 / 空代码池错误现在返回 `ok:false` JSON envelope,不再退回纯文本错误,保持 AI / 脚本消费契约一致
- `kan find --codes ... --format json` 无 filter 时走轻量 code-pool JSON,不再为外部代码池隐式触发 K 线 / 交易日历网络链路
- `kan history --format json` 的无历史、未命中和非法周期错误统一返回机器可读 JSON envelope
- `kan update` 升级后 smoke test 改用真实公开 API / 模块,并在指定目标版本时校验 runtime version
- K 线源同 priority race 改用 daemon worker,避免慢 loser 在已中标后继续拖住 CLI 进程退出
- 扫描快照写入改走原子 JSON 写入并保持 `0600` 文件权限
- debug 日志脱敏补齐 JSON token / Authorization / Bearer token 常见泄漏形态
- 东方财富飙升榜在上游字段缺失时改走更稳的 fallback,避免 `kan scan --hot surge` 因单一接口漂移直接不可用
- 北交所 2024 新启用 `920xxx` 代码段被误判为上证（`.SH`）· 修正 `ts_code` 交易所后缀映射为 `.BJ`（影响北交所个股的 tushare K 线 / 截面拉取）
- `kan compare` 不再在超过 8 只时直接拒绝 · 终端自动按 8 只一页展示,JSON / Markdown 保留全量输出
- TuShare K 线顶档源改用 `stk_factor_pro` 前复权 OHLC,并给 K 线缓存写入 `_adjust=qfq`;旧版 TuShare 未复权缓存会自动判 stale 重新拉取,避免除权除息日前后位置跳变

### Internal

- 增加 find registry → docs / CLI help / field schema 一致性测试,降低 filter 元数据、字段白名单、文档和 help 漂移风险
- `typer` 依赖上界调整为 `<0.27`,并通过 lockfile / package smoke / TTY CI 验证
- 隐私扫描新增用户面硬编码版本号 gate,防止 README / site / `kan help` 再次出现当前具体版本号
- release workflow 新增 tag / version / main ancestry gate,并在 PyPI 发布前跑 dist wheel clean-install smoke
- release workflow 绑定 `pypi` environment,配合仓库环境 reviewer 做发布前人工确认
- GitHub Pages 站点移除浏览器 Tailwind CDN,改用本地静态 CSS,降低站点运行时供应链依赖
- test workflow 将 macOS 全量 pytest 替换为 Python 3.11/3.12 targeted smoke + TTY 覆盖,保留平台信号,避免 GitHub macOS runner 偶发卡住拖慢发版
- 合规文档和路线图澄清 AI 边界:支持 AI 消费 JSON 数据做后续研究 / 筛选,但不输出 AI 选股建议、自动荐股或策略结论
- 截面市场指标数据源接入（`MetricsSource` 责任链 + tushare `daily_basic`）· 估值 / 量价 / 市值维度原始指标 · 复用既有「适配器 + 责任链」架构 · 配 tushare token 可用 · 内部数据层骨架（暂无 CLI 变化）
- 收敛 v0.0.6.6 review gap:中性措辞、JSON 契约和 registry 文档继续由测试守护

## [0.0.6.6] - 2026-05-30

### Added

- **`kan history <代码或名称>`** · 单只股票位置百分位历史回溯 · 纯离线读每日扫描快照（`kan scan` 累积的 240 天归档）· `--period` 切周期（默认 30）· `--format terminal|md|json` · 单周期纵向时间线（新→旧）+ 每日多周期共振标记 · 只覆盖曾在自选且跑过 `kan scan` 的股票 · 不预测涨跌，只回看历史位置

### Internal

- 开发期隐私扫描工具改进（禁词清单外置到本地 gitignored 文件）+ 文档精简

## [0.0.6.5] - 2026-05-27

> 自 v0.0.5.0 起累积的多个内部版本（v0.0.5.1 → v0.0.6.1）一次性发布到 PyPI。

### ⚠️ Breaking

- **License 由 MIT 切换为 Parity Public License 7.0.0**（source-available · 禁商用 · 禁 SaaS）
  - 个人散户日常自用完全免费 · 无需任何授权
  - 商业使用 / 把本工具打包卖给第三方需先获作者书面授权
  - 二次开发须保留版权 + 显著 attribution「Based on manmankan (https://github.com/piklen/manmankan)」+ 保留 disclaimer
  - 详见 `LICENSE` + `NOTICE`

### Added

- **`kan find`** · 用户主导的条件筛选 DSL：`--pos PERIOD:OP:VAL`（位置百分位筛选）· `--resonance LEVEL:OP:VAL`（共振筛选）· `--exclude-st` · AND 语义 · 输出末尾强制 disclaimer
- **`kan group`** · 多分组管理（create / list / rename / delete / default / copy）· 现有命令新增 `--group` flag · 老用户零感知
- **`kan move`** · 跨组移动单股 · **`kan export`** · CSV 导出
- **数据源适配器 + 责任链架构** · 可注入自定义 `KlineSource` / `ThemeConstituentSource`（Wind / 通达信本地 .blk / 自建数据库）· chain 按 priority 排序 + 失败 fallback
- **公开 Python API** · `from kan.api import scan, low, high, trend, fetch, from_flags, WatchlistSet, ...`
- **`kan theme trend`** · 题材连续涨跌榜
- storage 升级到 v2 schema（多分组）· 老 `watchlist.json` 自动迁移 · 用户零感知

### Migration · v0.0.5.0 → v0.0.6.5

- License 变更（个人自用无影响 · 商业 / 二次开发请先看 LICENSE + NOTICE）
- 新增 `kan find` / `kan group` / `kan move` / `kan export`
- 现有命令新增 `--group`（不带 flag 走默认组「自选」）
- `watchlist.json` 自动迁移 v1 → v2

## [0.0.5.1] - 2026-05-24

### Fixed

- 升级期间显示进度 spinner · 之前选「立即升级」后到结果之间是黑屏静默（10-30s）· 易被误判为卡死 · 非 TTY 环境自动静默不污染 pipe

## [0.0.5.0] - 2026-05-23

### Added

- **东方财富热榜扫描** · `--hot rank|surge` 作临时标的来源 · 加到 scan / low / high / trend / fetch · `--only-watchlist` 取自选 ∩ 热榜
- **TuShare Pro 可选数据源** · `kan config get/set/unset` · 配 token 后顶替 baostock 主路径 · token 自动 mask · 不配 token 行为零变化
- **题材位置扫描** · 9 命令支持 `--theme` · `kan theme list/search` 发现入口
- 成交量异动标签从 2 档扩为 5 档对称（scan 表 / `kan info`）

### Known Issues

- 题材成分股数据源受上游限流 / 接口变更影响可能阶段性不可用 · 触发时给友好提示 · 行业扫描（`--industry`）可用
- Apple Silicon arm64 上某些题材数据路径有 dylib 噪音 · 仅影响 debug log · 可改用 `--industry`

## [0.0.4.8] - 2026-05-16

### Added
- 子命令 `--help` 信息密度提升 · 错误消息加「下一步引导」
- 凌晨 / 晚间日界提示（「今晨 01:00」/「昨晚 23:50」）防误判数据日期
- 批量补数据进度条加 ✅/❌ + 累计失败数
- install.sh / install.ps1 SHA256 在 release notes 公布

### Changed
- 涨跌停状态警告改纯状态描述 · 删除预测性措辞
- 收紧 `pandas>=2.0,<3` 防 pandas 3.0 的 read_parquet 行为变更
- debug 日志脱敏本地路径 + token

### Fixed
- 测试改用真实 CLI runtime · 提升 CLI 命令组覆盖率

## [0.0.4.7.1] - 2026-05-14

### Fixed
- 「检查缓存」阶段分 3 段 spinner · 之前 169 只冷启动时单句提示 5-30s 无反馈 · 易被误判卡死 · 现显示 加载模块 → 交易日历预热 → 数字进度

## [0.0.4.7] - 2026-05-14

### Added
- 🌱 新手专区 + 一键安装脚本（install.sh / install.ps1）· mac / Windows 复制粘贴 2 步装好
- `KAN_DATA_AVAIL_OFFSET_MIN`（跨时区 / WSL2 UTC）+ `KAN_WORKERS`（手动降并发）env var

### Changed
- 日期格式压缩（同年隐藏年份 / 当天只显示时间）· 80 列窄屏不溢出
- stale / 盘中警告改散户语言 · 显式算「滞后 N 天」
- 补数据并发数自适应（cpu_count*2 · 上限 12）

### Fixed
- 交易日历容错 · akshare 失败 + cache 损坏时退化为 weekday 启发式
- 缓存内容 sanity check · 权限校验 · 异常 except 收窄

## [0.0.4.6] - 2026-05-13

### Fixed
- zsh/bash 命令补全报错 hotfix · 补全子进程触发 atexit 询问 prompt 写到 stdout 被 shell 误解析 · 现补全场景完全静默 · isatty 判定从 `or` 改为 `and`

## [0.0.4.5] - 2026-05-13

### Fixed
- **数据时效性核心修复（强烈建议升级）** · 凌晨拉数据后缓存 mtime 是「今天」但 K 线只到「昨天」· 导致 scan 整天显示昨日涨停名单。缓存新鲜度判据由 mtime 改为 K 线 date 列（对比 A 股交易日历）
- 新增交易日历模块 + 市场相位判定（盘前 / 盘中 / 盘后）· 标题分离「数据截止 X 收盘」与「拉取时间」· 盘中相位警告

## [0.0.4.4] - 2026-05-12

### Fixed
- **安装后导入失败修复（强烈建议升级）** · 依赖加 SemVer 上限防拉到不兼容大版本 · 升级改 force-reinstall 避免老 `.so` cache 不重链 · 升级后跑 import smoke test · `scanner.py` 改 lazy import · 顶层 ImportError 兜底给 reinstall 引导
- `kan add` 无效输入不再静默失败 · `kan info` 涨跌符号一致（▼绿 / ▲红）

### Security
- 用户数据目录 0700 · `watchlist.json` / `config.json` 0600（防多账户环境他人读取持仓画像）
- CI workflow 显式声明最小权限 · 加禁词扫描 job

### Added
- release 后 PyPI clean-install smoke matrix（ubuntu/macos × uv/pip × py3.11/3.12）

## [0.0.4.3] - 2026-05-12 [YANKED]

> ⚠️ **本版本已从 PyPI yank** · 安装后即崩溃（依赖版本错位 + 顶层 `import pandas`）。请直接升级到 v0.0.4.4：`uv tool install manmankan --reinstall`

### Performance
- 启动阶段先输出 `⏳ 启动中...` 到 stderr 避免空屏 · `KAN_NO_BOOT_BANNER=1` 可关

## [0.0.4.2] - 2026-05-12

### Changed
- 启动分阶段提示（加载数据模块 → 检查缓存 → 拉取数据）· 单只拉取也进 spinner
- A 股代码表主源失败时显式提示切换备用源

## [0.0.4.1] - 2026-05-12

### Fixed
- `kan fetch / low / high / info / trend` 加载数据模块前先显示 spinner · 避免空屏

## [0.0.4.0] - 2026-05-12

### Fixed
- 数据命令启动反馈缺失 · `fetcher.py` 顶层不再 import akshare/pandas（改按需加载）· 重模块加载前打开 spinner · 首帧反馈从约 500-700ms 提前到 200ms 内

## [0.0.3] - 2026-05-11

### Changed
- 内部重构（零行为变更）· `cli.py` 拆分为八个职责单一的子模块 · 命令组之间零耦合

### Added
- 命令注册守护测试（锁定命令集）

## [0.0.2] - 2026-05-11

### Performance
- 冷启动延迟修复 · `akshare` 改 lazy import（仅 fallback 时才付加载成本）· 用轻量 paths 先决策再 import 重模块 · 启动反馈从约 10s 提前到立即可见

### Added
- **自动更新机制** · `kan update`（`-y` 跳确认 / `--check` 仅查）· 启动 atexit 检查（不阻塞主流程）· 首次发现新版 prompt 询问偏好 · 安装方式自动检测（uv tool / pipx / pip）· daily cache + 3s timeout + 失败静默

## [0.0.1] - 2026-05-10

### Added · 首次公开发布
- **位置扫描** `kan scan` · 多周期（3/5/7/10/15/30/60/90/120/180 日）· `--high` / `-S` / `--diff` / `--exclude-st` · 共振 ×N 标记 · 终端宽度自适应
- **筛选** `kan low N` / `kan high N`（≤5% 低点 / ≥95% 高点 · 多周期）
- **连续涨跌看板** `kan trend` · `--latest` / `--down` / `--up` / `--candle` · 涨跌停跨板块差异化标记
- **单只详情** `kan info` · **自选股管理** `kan add/remove/list/import/clear` · **`kan uninstall`** 一键清数据 + 输出卸载命令
- **数据层** · 多源 K 线 fallback（baostock → 新浪 → 东财 → 腾讯）· 本地 Parquet 缓存（XDG 规范）· 7 天代码-名称缓存
- **Shell 补全** · zsh / bash / fish / powershell
- **合规与隐私** · 强制风险提示 + 关键词黑名单（无买卖建议 / 无目标价 / 无评级）· 数据全本地

[Unreleased]: https://github.com/piklen/manmankan/compare/v0.2.0.4...HEAD
[0.2.0.4]: https://github.com/piklen/manmankan/compare/v0.2.0.3...v0.2.0.4
[0.2.0.3]: https://github.com/piklen/manmankan/compare/v0.2.0.2...v0.2.0.3
[0.2.0.2]: https://github.com/piklen/manmankan/compare/v0.2.0.1...v0.2.0.2
[0.2.0.1]: https://github.com/piklen/manmankan/compare/v0.2.0...v0.2.0.1
[0.2.0]: https://github.com/piklen/manmankan/compare/v0.1.3...v0.2.0
[0.1.3]: https://github.com/piklen/manmankan/compare/v0.1.2...v0.1.3
[0.1.2.3]: https://github.com/piklen/manmankan/pull/323
[0.1.2.2]: https://github.com/piklen/manmankan/pull/322
[0.1.2.1]: https://github.com/piklen/manmankan/pull/321
[0.1.2]: https://github.com/piklen/manmankan/compare/v0.1.1...v0.1.2
[0.1.1.4]: https://github.com/piklen/manmankan/pull/319
[0.1.1.3]: https://github.com/piklen/manmankan/pull/318
[0.1.1.2]: https://github.com/piklen/manmankan/pull/317
[0.1.1.1]: https://github.com/piklen/manmankan/pull/315
[0.1.1]: https://github.com/piklen/manmankan/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/piklen/manmankan/compare/v0.0.6.9.44...v0.1.0
[0.0.6.9.48]: https://github.com/piklen/manmankan/pull/312
[0.0.6.9.47]: https://github.com/piklen/manmankan/pull/311
[0.0.6.9.46]: https://github.com/piklen/manmankan/pull/309
[0.0.6.9.45]: https://github.com/piklen/manmankan/pull/307
[0.0.6.9.44]: https://github.com/piklen/manmankan/compare/v0.0.6.9.43...v0.0.6.9.44
[0.0.6.9.43]: https://github.com/piklen/manmankan/compare/v0.0.6.9.42...v0.0.6.9.43
[0.0.6.9.42]: https://github.com/piklen/manmankan/compare/v0.0.6.9.41...v0.0.6.9.42
[0.0.6.9.41]: https://github.com/piklen/manmankan/compare/v0.0.6.9.40...v0.0.6.9.41
[0.0.6.9.40]: https://github.com/piklen/manmankan/compare/v0.0.6.9.39...v0.0.6.9.40
[0.0.6.9.39]: https://github.com/piklen/manmankan/compare/v0.0.6.9.38...v0.0.6.9.39
[0.0.6.9.38]: https://github.com/piklen/manmankan/compare/v0.0.6.9.37...v0.0.6.9.38
[0.0.6.9.37]: https://github.com/piklen/manmankan/compare/v0.0.6.9.36...v0.0.6.9.37
[0.0.6.9.36]: https://github.com/piklen/manmankan/compare/v0.0.6.9.35...v0.0.6.9.36
[0.0.6.9.35]: https://github.com/piklen/manmankan/compare/v0.0.6.9.34...v0.0.6.9.35
[0.0.6.9.34]: https://github.com/piklen/manmankan/compare/v0.0.6.9.33...v0.0.6.9.34
[0.0.6.9.33]: https://github.com/piklen/manmankan/compare/v0.0.6.9.32...v0.0.6.9.33
[0.0.6.9.32]: https://github.com/piklen/manmankan/compare/v0.0.6.9.31...v0.0.6.9.32
[0.0.6.9.31]: https://github.com/piklen/manmankan/compare/v0.0.6.9.30...v0.0.6.9.31
[0.0.6.9.30]: https://github.com/piklen/manmankan/compare/v0.0.6.9.29...v0.0.6.9.30
[0.0.6.9.29]: https://github.com/piklen/manmankan/compare/v0.0.6.9.28...v0.0.6.9.29
[0.0.6.9.28]: https://github.com/piklen/manmankan/compare/v0.0.6.9.27...v0.0.6.9.28
[0.0.6.9.27]: https://github.com/piklen/manmankan/compare/v0.0.6.9.26...v0.0.6.9.27
[0.0.6.9.26]: https://github.com/piklen/manmankan/compare/v0.0.6.9.25...v0.0.6.9.26
[0.0.6.9.25]: https://github.com/piklen/manmankan/compare/v0.0.6.9.24...v0.0.6.9.25
[0.0.6.9.24]: https://github.com/piklen/manmankan/compare/v0.0.6.9.23...v0.0.6.9.24
[0.0.6.9.23]: https://github.com/piklen/manmankan/compare/v0.0.6.9.22...v0.0.6.9.23
[0.0.6.9.22]: https://github.com/piklen/manmankan/compare/v0.0.6.9.21...v0.0.6.9.22
[0.0.6.9.21]: https://github.com/piklen/manmankan/compare/v0.0.6.9.20...v0.0.6.9.21
[0.0.6.9.20]: https://github.com/piklen/manmankan/compare/v0.0.6.9.19...v0.0.6.9.20
[0.0.6.9.19]: https://github.com/piklen/manmankan/compare/v0.0.6.9.18...v0.0.6.9.19
[0.0.6.9.18]: https://github.com/piklen/manmankan/compare/v0.0.6.9.17...v0.0.6.9.18
[0.0.6.9.17]: https://github.com/piklen/manmankan/compare/v0.0.6.9.16...v0.0.6.9.17
[0.0.6.9.16]: https://github.com/piklen/manmankan/compare/v0.0.6.9.15...v0.0.6.9.16
[0.0.6.9.15]: https://github.com/piklen/manmankan/compare/v0.0.6.9.14...v0.0.6.9.15
[0.0.6.9.14]: https://github.com/piklen/manmankan/compare/v0.0.6.9.13...v0.0.6.9.14
[0.0.6.9.13]: https://github.com/piklen/manmankan/compare/v0.0.6.9.12...v0.0.6.9.13
[0.0.6.9.12]: https://github.com/piklen/manmankan/compare/v0.0.6.9.11...v0.0.6.9.12
[0.0.6.9.11]: https://github.com/piklen/manmankan/compare/v0.0.6.9.10...v0.0.6.9.11
[0.0.6.9.10]: https://github.com/piklen/manmankan/compare/v0.0.6.9.9...v0.0.6.9.10
[0.0.6.9.9]: https://github.com/piklen/manmankan/compare/v0.0.6.9.8...v0.0.6.9.9
[0.0.6.9.8]: https://github.com/piklen/manmankan/compare/v0.0.6.9.7...v0.0.6.9.8
[0.0.6.9.7]: https://github.com/piklen/manmankan/compare/v0.0.6.9.6...v0.0.6.9.7
[0.0.6.9.6]: https://github.com/piklen/manmankan/compare/v0.0.6.9.5...v0.0.6.9.6
[0.0.6.9.5]: https://github.com/piklen/manmankan/compare/v0.0.6.9.4...v0.0.6.9.5
[0.0.6.9.4]: https://github.com/piklen/manmankan/compare/v0.0.6.9.3...v0.0.6.9.4
[0.0.6.9.3]: https://github.com/piklen/manmankan/compare/v0.0.6.9.2...v0.0.6.9.3
[0.0.6.9.2]: https://github.com/piklen/manmankan/compare/v0.0.6.9.1...v0.0.6.9.2
[0.0.6.9.1]: https://github.com/piklen/manmankan/compare/v0.0.6.9...v0.0.6.9.1
[0.0.6.9]: https://github.com/piklen/manmankan/compare/v0.0.6.8...v0.0.6.9
[0.0.6.8]: https://github.com/piklen/manmankan/compare/v0.0.6.6...v0.0.6.8
[0.0.6.6]: https://github.com/piklen/manmankan/compare/v0.0.6.5...v0.0.6.6
[0.0.6.5]: https://github.com/piklen/manmankan/compare/v0.0.5.1...v0.0.6.5
[0.0.5.1]: https://github.com/piklen/manmankan/compare/v0.0.5.0...v0.0.5.1
[0.0.5.0]: https://github.com/piklen/manmankan/compare/v0.0.4.8...v0.0.5.0
[0.0.4.8]: https://github.com/piklen/manmankan/compare/v0.0.4.7.1...v0.0.4.8
[0.0.4.7.1]: https://github.com/piklen/manmankan/compare/v0.0.4.7...v0.0.4.7.1
[0.0.4.7]: https://github.com/piklen/manmankan/compare/v0.0.4.6...v0.0.4.7
[0.0.4.6]: https://github.com/piklen/manmankan/compare/v0.0.4.5...v0.0.4.6
[0.0.4.5]: https://github.com/piklen/manmankan/compare/v0.0.4.4...v0.0.4.5
[0.0.4.4]: https://github.com/piklen/manmankan/compare/v0.0.4.3...v0.0.4.4
[0.0.4.3]: https://github.com/piklen/manmankan/compare/v0.0.4.2...v0.0.4.3
[0.0.4.2]: https://github.com/piklen/manmankan/compare/v0.0.4.1...v0.0.4.2
[0.0.4.1]: https://github.com/piklen/manmankan/compare/v0.0.4.0...v0.0.4.1
[0.0.4.0]: https://github.com/piklen/manmankan/compare/v0.0.3...v0.0.4.0
[0.0.3]: https://github.com/piklen/manmankan/compare/v0.0.2...v0.0.3
[0.0.2]: https://github.com/piklen/manmankan/compare/v0.0.1...v0.0.2
[0.0.1]: https://github.com/piklen/manmankan/releases/tag/v0.0.1
