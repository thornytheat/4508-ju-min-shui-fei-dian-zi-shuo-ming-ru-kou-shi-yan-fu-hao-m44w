# 居民水费电子说明入口实验运行约束

AI/ML - 搜索与推荐。实验配置和成熟反馈 → 同互斥层稳定分桶 → 比例失衡或错账回退 → 分流签。

## 功能模块

| 职责 | 执行动作 | 对外入口 | 源码 | 单元测试 |
|---|---|---|---|---|
| M1 账单说明请求 | 解释查询并核对词语范围 | `词典变更与查询` | `src/meterdispatch/statement_intent/contracts.py` `src/meterdispatch/statement_intent/phrases.py` `src/meterdispatch/statement_intent/service.py` | `tests/test_statement_intent.py` |
| M2 说明入口目录 | 审核更正与索引条目 | `目录变更与回滚` | `src/meterdispatch/explanation_channels/contracts.py` `src/meterdispatch/explanation_channels/postings.py` `src/meterdispatch/explanation_channels/service.py` | `tests/test_explanation_channels.py` |
| M3 投放约束 | 核对权限与生效窗 | `限制变更与查询` | `src/meterdispatch/launch_guard/contracts.py` `src/meterdispatch/launch_guard/eligibility.py` `src/meterdispatch/launch_guard/service.py` | `tests/test_launch_guard.py` |
| M4 说明入口检索 | 读取匹配与候选来源 | `route-statement` | `src/meterdispatch/help_recall/contracts.py` `src/meterdispatch/help_recall/matching.py` `src/meterdispatch/help_recall/service.py` | `tests/test_help_recall.py` |
| M5 去重曝光事件 | 核对可见的站点观测 | `观测变更与查询` | `src/meterdispatch/exposure_events/contracts.py` `src/meterdispatch/exposure_events/history.py` `src/meterdispatch/exposure_events/service.py` | `tests/test_exposure_events.py` |
| M6 账号互斥实验 | 输出可执行的业务结果 | `route-statement` | `src/meterdispatch/account_trials/contracts.py` `src/meterdispatch/account_trials/selection.py` `src/meterdispatch/account_trials/service.py` | `tests/test_account_trials.py` |
| M7 曝光签 | 写入并回读版本凭据 | `GET /api/receipt/{id}` | `src/meterdispatch/exposure_receipt/contracts.py` `src/meterdispatch/exposure_receipt/audit.py` `src/meterdispatch/exposure_receipt/service.py` | `tests/test_exposure_receipt.py` |

## 已知边界与回归

| 登记号 | 条件 | 系统处理 | 实现 | 用例 |
|---|---|---|---|---|
| TRAP-19 | 同短语的候选规则竞争 | 按明确优先级与稳定标识选择 | `src/meterdispatch/statement_intent/phrases.py` | `tests/test_statement_intent.py::TestQueryUnderstanding::test_overlapping_dictionary_priority_is_deterministic` |
| TRAP-23 | 邻接窗口共用一个时点 | 开始计入且结束排除 | `src/meterdispatch/launch_guard/eligibility.py` | `tests/test_launch_guard.py::TestEligibilityRules::test_adjacent_window_does_not_block` |
| TRAP-26 | 两个草稿基于同一世代同时签发 | 按事务内的世代比较拦截迟到提交 | `src/meterdispatch/operations.py` | `tests/test_register_workflow.py::TestRegisterWorkflow::test_two_prepared_changes_do_not_overwrite_each_other` |
| TRAP-35 | 授权条件过滤后没有可用条目 | 空集合不计排名与关联词 | `src/meterdispatch/help_recall/service.py` | `tests/test_help_recall.py::TestCandidateDiscovery::test_empty_acl_mask_produces_no_rank_scores` |
| TRAP-42 | 已采样数据在请求完成后才到达 | 同时检查时间窗与观测可见时点 | `src/meterdispatch/exposure_events/history.py` | `tests/test_exposure_events.py::TestObservations::test_excludes_future_and_late_observation` |
| TRAP-43 | 没有相关词项时计算权重 | 空召回给明确结果 | `src/meterdispatch/help_recall/matching.py` | `tests/test_help_recall.py::TestCandidateDiscovery::test_no_relevant_token_yields_empty_lexical_index` |
| TRAP-45 | 全角字符和组合重音混排 | 存储到原文字符区间的映射 | `src/meterdispatch/statement_intent/phrases.py` | `tests/test_statement_intent.py::TestQueryUnderstanding::test_normalized_phrase_keeps_original_unicode_span` |
| TRAP-50 | 通道的原始得分尺度不同 | 按名次归并保留来源 | `src/meterdispatch/help_recall/matching.py` | `tests/test_help_recall.py::TestCandidateDiscovery::test_lane_scale_invariant_and_derived_from_ranks` |
| TRAP-53 | 长短查询混跑导致上下文串扰 | 每次检索单独处理请求的候选与上下文 | `src/meterdispatch/help_recall/service.py` | `tests/test_help_recall.py::TestCandidateDiscovery::test_mixed_query_sequence_does_not_poison_the_recall` |
| TRAP-54 | 授权窗口或上游版本变化 | 拒绝旧回执的回读与复用 | `src/meterdispatch/exposure_receipt/audit.py` | `tests/test_exposure_receipt.py::TestReceiptGuard::test_reverification_rejects_changed_document_window` |
| TRAP-58 | 召回预算截断后活动缺臂 | 缺臂活动整组不进召回与分流 | `src/meterdispatch/help_recall/service.py` `src/meterdispatch/activities.py` | `tests/test_help_recall.py::TestRecallBudget::test_partial_activity_never_enters_recall` |
| TRAP-59 | 补齐最贴题活动挤掉其他可投放活动 | 按可容纳的完整活动数打包，再按名次挑选 | `src/meterdispatch/help_recall/service.py` | `tests/test_help_recall.py::TestRecallBudget::test_oversized_activity_is_skipped_for_a_smaller_complete_one` |
| TRAP-60 | 标准入口排在截断线之后 | 标准入口始终保留，供回退使用 | `src/meterdispatch/help_recall/service.py` | `tests/test_help_recall.py::TestRecallBudget::test_baseline_survives_past_the_cutoff` |
| TRAP-61 | 实验臂离开投放窗 | 引用该活动的曝光签回读失效 | `src/meterdispatch/exposure_receipt/audit.py` `src/meterdispatch/exposure_receipt/service.py` | `tests/test_exposure_receipt.py::TestActivityReceiptWindow::test_any_arm_past_window_expires_receipt` |
