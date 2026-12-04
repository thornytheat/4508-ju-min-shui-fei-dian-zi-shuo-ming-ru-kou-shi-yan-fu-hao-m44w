> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 居民水费电子说明入口实验

供水账单触达运营员处理居民水费电子通知查阅会话，从本地业务登记册得到经过互斥分配与信号熔断核验的查阅入口。按水费账户稳定选择互斥实验；去重和成熟窗口后监测样本比例和故障率，超过门限回到标准入口。

## 本地操作

Python 3.11 标准库即可运行。命令输出 JSON。首次使用可以先跑包含一次状态变更的完整流程。

```sh
export PYTHONPATH=src
python3 -m meterdispatch demo --dirty
python3 -m unittest discover -s tests -v
```

`demo` 使用独立临时库。`--dirty` 接收无效条目、发布有效增量并重新读库，返回两次查询、变更单和旧回执结果。日常使用可保留状态并逐条提交。

```sh
python3 -m meterdispatch seed
python3 -m meterdispatch route-statement --file sample_data/request.json --use-sample-reader
python3 -m meterdispatch editions
```

## HTTP 服务

```sh
docker compose up --build -d
curl -fsS http://127.0.0.1:18207/healthz
curl -fsS http://127.0.0.1:18207/routes
docker compose exec -T app python3 -m meterdispatch demo --dirty
docker compose exec -T app python3 -m unittest discover -s tests -v
docker compose down
```

`POST /api/route-statement` 接收与 CLI 相同的查询 JSON。`/api/receipt/{id}` 回读证据。Compose 的 `register` 卷保留登记册与回执。变更动作、输入约束和访问凭据说明见 [接口与运行数据](docs/SPEC.md)。
