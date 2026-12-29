# InkWire

Personal local tool for Joseph (`@leow8oq`). Once a day it fetches AI and finance news, deduplicates and ranks the items, picks the top 5 to 10, and writes bilingual (Simplified Chinese + English) X post drafts.

**InkWire only produces drafts.** It never posts to X and never calls any X write API. Copy the drafts and post by hand.

---

## Setup

Python 3.11+ is required.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
source .venv/bin/activate
pip install -e ".[dev]"
copy .env.example .env   # Windows
# cp .env.example .env   # macOS / Linux
```

Edit `.env`:

- `INKWIRE_CONTACT_EMAIL` — 写入 HTTP User-Agent，SEC EDGAR fair access 需要联系邮箱。
- `INKWIRE_LLM_PROVIDER` — `mock`（默认，无需 API key）、`xai`、`openai` 或 `openai_compatible`。
- `INKWIRE_LLM_API_KEY` — 仅在非 mock 时需要。不要把密钥写进仓库。
- `INKWIRE_LLM_BASE_URL` — xAI 用 `https://api.x.ai/v1`，OpenAI 用 `https://api.openai.com/v1`。

密钥只从环境变量或已被 gitignore 的 `.env` 读取。

---

## Config

主配置文件是 [`config/default.yaml`](config/default.yaml)。

| 区块 | 作用 |
| --- | --- |
| `sources` | 可插拔来源列表：RSS、EDGAR、Hacker News |
| `edgar.watchlist` | 关注的 ticker / CIK |
| `hackernews.keywords` | HN 标题关键词过滤 |
| `ranking` | 可解释打分权重与每日选取条数（5–10） |
| `drafting` | 英文 280 字上限、引用词数上限、财经免责声明 |
| `guardrails.advice_phrases` | 买卖建议相关短语 |

来源在 2026-12-29 核对过：

- OpenAI News RSS `https://openai.com/news/rss.xml` — 可用
- Google AI Blog RSS — 可用
- Google DeepMind RSS — 可用
- Hugging Face Blog RSS — 可用
- Mistral News RSS `https://mistral.ai/news/rss` — 可用
- NVIDIA Generative AI RSS — 可用
- Hacker News 官方 Firebase API — 可用
- SEC EDGAR — 默认走 `data.sec.gov` submissions API（见 Compliance）
- Anthropic 目前没有公开 RSS；xAI news 返回 403；Meta AI blog RSS 会跳到 HTML。这些没有放进默认列表。

---

## Adding sources

在 `config/default.yaml` 的 `sources` 里追加一项即可。RSS 示例：

```yaml
  - id: my_blog
    type: rss
    name: Example AI Blog
    url: https://example.com/feed.xml
    weight: 1.0
    topics: [ai]
    enabled: true
```

新类型需要实现 fetcher，并在 `inkwire.fetchers.base.build_fetcher` 注册。每个 fetcher 只通过共用的 HTTP 客户端访问网络，从而自动带上 User-Agent、robots.txt 检查和限速。

查看当前来源：

```bash
python -m inkwire sources
```

---

## Running

无 API key 的端到端 dry run（mock LLM）：

```bash
python -m inkwire run --dry-run
```

使用真实模型时，把 `.env` 里的 provider 和 key 配好，然后：

```bash
python -m inkwire run
```

草稿会写入：

- SQLite：`data/inkwire.db`
- Markdown：`output/drafts/YYYY-MM-DD.md`（已 gitignore）

本地审阅页（仅绑定本机）：

```bash
python -m inkwire review
# 打开 http://127.0.0.1:8765
```

页面可以查看、编辑、复制草稿，并标记为已用或已拒绝。

流水线阶段：

1. Fetch — RSS / EDGAR / HN
2. Store — SQLite 保存条目与 content hash
3. Dedup — URL 规范化 + 标题相似度（embeddings 可选）
4. Rank — 来源权重、时效、关键词、HN 分数
5. Draft — 只把抓到的原文交给模型，要求 JSON，claim 必须带 source URL
6. Fact-check — 草稿里的每个数字都必须出现在原文中
7. Guardrail — 拦截 buy / sell / 建议买入 / 目标价 等措辞
8. Output — Markdown + 审阅 UI

---

## Daily schedule

Joseph 使用 Windows。推荐用 Task Scheduler 每天跑一次。

1. 打开 Task Scheduler → Create Basic Task
2. Trigger：Daily
3. Action：Start a program
4. Program：`powershell.exe`
5. Arguments：`-ExecutionPolicy Bypass -File C:\path\to\inkwire\scripts\run_daily.ps1`
6. Start in：仓库根目录

如果已经激活 venv，也可以：

- Program：`C:\path\to\inkwire\.venv\Scripts\python.exe`
- Arguments：`-m inkwire run --dry-run`
- Start in：仓库根目录

cron（macOS / Linux / WSL）：

```cron
0 8 * * * cd /path/to/inkwire && .venv/bin/python -m inkwire run --dry-run
```

仓库里有一份 **默认关闭** 的 GitHub Actions workflow（`.github/workflows/daily.yml`）。它没有 `schedule`，只能手动 `workflow_dispatch`。

---

## Compliance

个人项目，按新加坡使用场景自我约束：

- **No auto-posting.** 不调用 X API，不写推，不申请发帖权限。
- **No monetization.** 无广告、无支付、无分析回传、无第三方 tracking。
- **Finance = factual summary only.** 不做买卖建议、不给目标价、不做个性化投资建议。LLM prompt 禁止建议；事后检查会标记 `buy`、`sell`、`建议买入`、`目标价` 等短语，草稿状态变为 `needs_review`。涉及股票或加密货币的草稿会附上中英双语“不构成投资建议”。
- **Copyright.** 草稿是自己的话写的短摘要，并附原文链接。不复制长段原文。直接引用上限约 25 词。
- **SEC EDGAR fair access.** 请求携带描述性 User-Agent 和配置中的联系邮箱；对 `sec.gov` 主机限速约 2 req/s，远低于 10 req/s。遵守 robots.txt。SEC 的 `robots.txt` 禁止 `/cgi-bin`，而经典 latest 8-K Atom feed 正好在该路径下，因此默认改用官方 `data.sec.gov` submissions JSON，再按 watchlist 过滤 8-K。Atom 解析器仍保留，并用录制 fixture 测试。
- **Other sources.** 遵守各站 robots.txt 与合理频率。HN 使用官方 Firebase API，不爬 HTML 讨论页。
- **Secrets.** API key 不进仓库。

---

## Tests

```bash
pytest -q
```

覆盖：用录制 fixture 的 fetchers、dedup、ranking、数字 fact-check、建议类 guardrail，以及一次离线 mock pipeline。

---

## Roadmap

- 可选 embeddings 去重（已留接口，默认关闭）
- Anthropic / xAI 在出现稳定公开 feed 后再接入
- 更细的引用对齐（claim 句子级定位）
- 审阅 UI 里直接显示 fact-check 高亮
- 按主题拆分每日草稿（AI 一条线程、财经一条线程）
- 导出纯文本以便手机复制

---

## Architecture notes for learning RAG / grounding

- `pipeline/drafting.py` 是 grounding 的核心：检索结果只有当前这条已抓取新闻，prompt 把 `SOURCE_TEXT` 标成唯一证据。
- 模型必须返回结构化 JSON，每条 claim 映射到 source URL。
- `pipeline/factcheck.py` 不信任模型，用程序核对数字。
- `llm/mock.py` 让你在没有 key 的情况下观察整条链路。
- `llm/openai_compat.py` 是可替换的 provider 接口，xAI 与 OpenAI 走同一套 chat completions。
