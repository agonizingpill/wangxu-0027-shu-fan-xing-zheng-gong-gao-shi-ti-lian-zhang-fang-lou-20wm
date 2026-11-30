# 署范 · 行政公告实体联章防漏

南埠街道档案实训室由 1 名复核员、3 名收发员和 2 名观察员组成。实训人员以前在 `道路通行演练稿.docx` 内填责任科室，在纸面盖章登记簿上写模具号，再由复核员抄成收讫单。相似议题经常缺少联合章，改稿后旧章可能错贴新版，实物模具移交后缺少核对。署范接收演练文稿摘要、业务标签、历次核准流程和实物章印回执，输出可以逐章追溯的演练封套。不存在向真实公众发布的渠道。

## 启动

```bash
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl -fsS http://localhost:18606/health
```

网关 18606、FastAPI 19606、PostgreSQL 18106。API 描述见 `/openapi.json`。五服务围绕 Nginx、FastAPI、后台推断、PostgreSQL 和 Redis 心跳。通过 `/auth/login` 获取 JWT，在后续请求使用 Bearer。域模块在 `backend/domain/`，约束在 `backend/migrations/`。本地运行可安装 `backend/requirements.txt`，设置 `PROJECT_ID`、`DATABASE_URL`、`REDIS_URL` 和 `JWT_SECRET`，分别运行 `uvicorn main:app` 及 `python -m core.queue_worker`。播种以自然键记录 8 份历史章链和 5 枚章模。MIT License。

| 角色 | 演示用户名与密码 | 工作入口 |
|---|---|---|
| 收发员 | `operator / operator-wangxu-demo` | 建卷、编排稿次、触发联章建议，核收本人保管的登记章、运行章 |
| 复核员 | `admin / admin-wangxu-demo` | 维护历史、登记章模，核收本人保管的无障碍章、档案章、经费章，核发演练封套 |
| 观察员 | `viewer / viewer-wangxu-demo` | 查阅稿次、回执、模型近邻及已封封套 |

## 示例流程

1. 09:00 为南埠集市临时通道公告创建 `SW-NOTICE-07`。
2. 09:10 提交第一稿，标记场地和行人，显式指定档案章。
3. 09:15 请求链路推断，查看历史样本和来自书面规则的章。对第一稿实收 `DIE-SW-R`。
4. 10:00 按修正路线追加第二稿，使用第一稿作预期版本。并发编辑持有旧版本号时退回载入当前稿。
5. 10:15 生成第二稿章链，尝试用第一稿回执封套遭拒。
6. 10:30 两个保管人分别录当前版的实物章模和回执。非指定保管人的回执退回。
7. 11:00 主管对最新版所有必收章确认后登记封套 `SW-ENVELOPE-07`。
8. 11:30 观察员查阅胶封清单，并按稿次逐章比对。

稀疏标签用 MultiLabelBinarizer 编码，按 Jaccard 相似度排序，取最多五份正相似历史链路，并以相似度作为各责任章共现权重。登记章和每稿的显式章永远必收，模型补充支持度不低于 0.55 的责任章。少于两个正相似样本不生成建议。快照摘要和近邻留存。标签枚举和章枚举定义在 `terms.py` 及迁移中的数组载体。业务状态以当前稿次、章印和封套是否存在推导。

## 单范例敏感与免收

一份范例就能左右某章是否必收。沿用原评分与近邻排序，轮流拿掉一份原近邻，从余下范例重选近邻并重算：任一次重选不足两份正相似范例就不出建议（任务失败，不落章链）。基线必收集合与任一次重选不同即判该章「翻转」，翻转依据（被拿掉的范例及翻转方向）连同近邻前后快照写入章链的 `sensitivity`。

`POST /notices/{code}/editions/{edition}/exemptions` 对翻转章登记免收，需与当前建议同时提交（`plan_id` 指向该稿最新章链，`basis` 为 `receipt` 或 `signoff`）：

- `receipt`：凭实收，须带 `slip_ref`；`signoff`：复核员签认，须由 `admin` 提交且不带 `slip_ref`。
- 登记章和稿上点名的章照收，不可免收。
- 重试原免收单（同章、同依据、同凭据）不重复登记，返回原记录。
- 重算若只改了别的章、当前章翻转依据不变，免收继续有效；若改了该章翻转依据，则撤该章免收，实收照认。
- 依据（最新章链）先被换掉时，旧免收单退回，须按新建议重新提交。

封套 `POST /notices/{code}/rehearsal` 计免收章为已收（须与所封章链同依据），未收亦未免收的必收章照旧拒绝。`GET /notices/{code}/rehearsal/readback` 返回免收签认及其状态（`active`/`revoked`/`superseded`）与翻转前后的近邻。
