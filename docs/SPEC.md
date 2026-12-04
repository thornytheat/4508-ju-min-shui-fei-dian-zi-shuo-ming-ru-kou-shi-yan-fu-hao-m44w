# 接口与运行数据

## 业务链路

实验配置和成熟反馈 → 同互斥层稳定分桶 → 比例失衡或错账回退 → 分流签。按水费账户稳定选择互斥实验；去重和成熟窗口后监测样本比例和故障率，超过门限回到标准入口。当业务集合为空时，响应包含结构化裁决与空的 `channels` 列表。业务查询以当前进程时钟为上界。

- 查询请求字段有 `id`、`text`、`at`、`start`、`stop`、`limit`、`region`、`filters`。时刻用 UTC Unix 秒表示。`start` 计入，`stop` 排除。`id` 在同一库中唯一。回执随业务版本或受限文书的可见窗口变化而失效。
- 名录列包括 `key`、`title`、`content`、`aliases`、`region`、`family`、`source`、`starts`、`ends`、`roles` 和 `attrs`。业务属性为 `arm`、`campaign`、`quota`、`layer`、`statement`、`delivery`、`priority`、`experiment_bps`、`salt`、`destination`、`large_print`、`languages`、`quarters`。字段类型、检索通道权重与时效窗见 `configs/operations.json`。
- 观测版式为 `outcome.v1`（account、outcome）。只有采样与到达均不晚于查询的样本可参与计算。无有效观测时按下游规则读取保守登记值，来源随结果返回。
- 词典条目声明触发词 `from`、目标词 `to`、`replace` 或 `expand`、优先级与可选地区、事项、时间范围。改写帧将原文字位持久绑定到查询回执。
- 限制按登记号、范围、来源、类别或区域命中。受限资料同时需要身份符合 `roles` 与当前操作范围授权。历史 `at` 只适用于非保密业务，保密问答始终检查当前有效文书。

## 写入与恢复

使用 `stage --file <json>` 或 `POST /api/changes/stage` 提交 `ticket`、`channel`、`base` 与 `operations`。`channel` 可为 `catalog`、`dictionary`、`policy`、`signals`。行级拒绝返回原因。`publish` 使用 `ticket` 和 `effective` 签发有效行。`cancel` 使用 `ticket` 放弃未发布草稿。`rollback` 使用新的 `ticket`、`base`、较早的 `target` 和 `effective` 生成补偿版本。已撤销的目录标识持续保留墓碑，重新签发须使用新标识。相同变更重试返回相同的发布结果，旧基础世代无法覆盖新数据。

查询和回执在 SQLite 事务内绑定索引、词典、限制与观测。`GET /api/editions` 可查看历史与投影摘要。`SERVICE_OPERATOR_KEY` 配置变更接口的 Bearer 凭据。`SERVICE_READERS` 采用 `{"<token>":{"name":"<id>","roles":["<role>"]}}`，无凭据按通用身份处理。CLI 的身份文件供本机维护使用。
