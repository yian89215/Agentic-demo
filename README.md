# 以 LangGraph 與 MCP 實作學術寫作 Agentic Workflow

這個 Essay Writer 以 LangGraph 的 `State`、節點（Node）與條件邊（Conditional Edge）組成多階段寫作流程，並透過 MCP（Model Context Protocol）搜尋 arXiv 上的國際學術論文，搭配審稿與補查形成的 Agentic Loop 反覆精煉稿件。網頁介面支援中英雙語切換（預設為繁體中文，Agent 節點名稱統一維持英文），並提供排版閱讀器檢視最終文章與執行紀錄。

**網頁動態Demo: http://127.0.0.1:8000/**
| 組成面向 | 實作重點 |
| --- | --- |
| LangGraph（State、Node、條件邊） | 以 `StateGraph(EssayState)` 串接 `Planning Agent`、`Researcher Agent`、`Writer Agent`、`Review Agent` 與 `gate` 條件邊，依狀態決定進入修訂迴圈或結束輸出。 |
| MCP 與工具呼叫 | `Researcher Agent` 透過 Research MCP Server 呼叫 `search_papers` 檢索論文，再以 `extract_info` 擷取摘要與連結，作為寫作與補查的外部證據。 |
| Agentic Loop | `Review Agent` 提出修改意見後由 `gate` 判斷交付或回到 `Researcher Agent` 補查；接著由，`Writer Agent` 依據回饋改寫稿件。 |
| Prompt 與介面設計 | `Planning Agent` 與 `Writer Agent` 產出結構化大綱與 Markdown 稿件；`Researcher Agent` 與 `Review Agent` 要求輸出 JSON 供程式解析決策。 |

因為本機硬體容量有限，目前各節點預設共用 Ollama 的 `qwen3.5:4b`，也可整體切換為 Anthropic 模型；後續規劃進一步支援逐節點指定模型。[模型設定](.env.example)

## 為什麼這樣安排順序？

- **Planning Agent 放在 Writer Agent 之前。** 先建立主張、段落架構與所需證據問題，讓後續撰寫有清楚脈絡可依循。目前首次檢索聚焦於原題與核心概念，至 `Writer Agent` 階段再將大綱與研究筆記整合撰寫。
- **Review Agent 之後才決定是否補查。** 先產出實際稿件再進行審稿；若需要修訂，下一輪 `Researcher Agent` 就能針對具體缺口補充檢索，也能判斷當輪只需改寫文字而不必額外查論文。
- **由程式決定停止條件。** 兼顧模型對稿件品質的判斷與工作流執行的可預期終點：審稿通過可提前結束，達到修訂上限則交付當前稿件，並於事件紀錄中區分結束原因。

## 為什麼這樣安排順序？

- **Planning 放在 Write 之前。** 我想讓 Write 有主張和段落可依循，所以先留下大綱。雖然大綱也會列出所需證據，目前首次 Research 只讀原題，直到 Write 才把大綱和研究筆記放在一起。
- **Review 之後才決定是否補查。** 我讓模型先看實際寫出的稿件。若需要修訂，下一輪 Research 就有具體意見可用，也能判斷這次只需改寫文字。
- **由程式決定停止。** 我想保留模型判斷稿件是否符合要求的空間，也希望一次執行有明確終點。所以 Review 可以提早通過，額度用完則交付當前稿，事件會分別記下原因。

## Prompt 做過哪些調整？

查詢測試裡有個例子：題目是 `Cough to music system HCI research`，後面卻接著 `write like ACM CSCW, ACM CHI`。文風要留給 Write；我在 Research 的 prompt 要求保留主題、排除文風，再用程式清理查詢。測試檢查清理後的字串只剩研究主題。

Research returns `use_tools`, `use_arxiv`, `queries`, `use_tavily`, and `tavily_queries`. The model chooses arXiv, Tavily, both, or neither; Python validates and executes the bounded MCP calls. Missing queries fall back to the topic only for a selected provider. Invalid decision JSON preserves the arXiv fallback and never enables Tavily. Review returns `decision`, `reason`, and `feedback`; only a parsed `approve` counts as approval.

Write must cite URLs supplied by Research and avoid invented citations. Tavily excerpts are web search evidence, not full paper verification. These changes have not been evaluated systematically for writing quality.

<details>
<summary>各節點的 system prompt 原文</summary>

以下對應目前工作流常數；文字輸出使用臺灣繁體中文，論文原名與搜尋語法保留原文。

Planning

```text
You are an expert essay planner. Make a useful outline for the topic. Include a thesis, section notes, and what evidence is needed. Interpret 'X to Y' as transforming X into Y unless the user says otherwise. Output only a numbered outline, not a draft. No sources have been retrieved yet: do not invent papers, authors, years, findings, or URLs. Mark evidence needs as questions. Use Taiwan Traditional Chinese (Taiwan vocabulary such as 程式碼、除錯、資料) for all outline text; preserve original paper titles.
```

Research

```text
You are an academic researcher. Decide whether to use arXiv search_papers (followed by extract_info), Tavily tavily_search for web sources, both, or neither. Return JSON only: {"use_tools": true or false, "use_arxiv": true or false, "queries": [one or two short English arXiv queries], "use_tavily": true or false, "tavily_queries": [one or two web queries]}. Use only available tools. Tavily can find conference papers and other web sources outside arXiv. Choose tools only when they help; use_tools=false skips all searches. Keep the topic's core concept in every query. Exclude writing instructions, output format, and venue names mentioned only as style examples. Keep search queries in English; any explanatory text must use Taiwan Traditional Chinese. Use arXiv field syntax and AND between two or three core concepts, e.g. all:"large language models" AND all:programming AND all:education.
```

Write

```text
You are an essay writer. Write a coherent essay following the outline and the user's requested length and style. Write in Taiwan Traditional Chinese, preserving original paper titles. Use the research notes only where relevant. Cite the supplied source URL when making a sourced claim. Web search excerpts are not full papers; do not infer unsupported findings. Never invent sources, citations, facts, or search results. If research is missing, do not claim the essay is source-backed. The outline and previous draft are not evidence. Cite only titles and URLs present in Research notes. Separate research findings from your own examples and suggestions. Use Taiwan vocabulary such as 程式碼、除錯、資料.
```

Review

```text
You are an essay editor. Review the draft against the user's topic. Return JSON only: {"decision": "approve" or "revise", "reason": "one sentence explaining the decision", "feedback": "specific actionable comments"}. Approve when the draft meets the request. Do not rewrite the essay. Write reason and feedback in Taiwan Traditional Chinese; preserve original paper titles.
```

</details>

<details>
<summary>Research 的上限、錯誤處理與修訂計數</summary>

- Each provider accepts at most two queries per round and requests two results per query. arXiv parsing retains at most three IDs. Queries are limited to 120 characters (80 for fallback text); source summaries are capped at 1,800 characters. Web sources are deduplicated by URL across rounds.
- Search failures record warnings and writing continues. An arXiv HTTP 429 stops the remaining arXiv queries for that round; independently selected Tavily searches can still run. Invalid model JSON never enables Tavily.
- 網頁可選修訂 0–5 次，預設 2 次；模型審稿通過便提前結束，未通過則修訂至所選上限。首稿不占額度；每次經過 Research 補查節點，計數加一。上限為 0 時直接略過 Review，現行程式同樣記為 `revision_limit`。
- `answer` 只用當前稿件發出完成事件，不寫入 State。

</details>

<details>
<summary>我目前看見的限制</summary>

- Research uses arXiv and optionally Tavily web search. arXiv relevance filtering is basic; web search results and excerpts still require human relevance and source verification.
- Review 只比較原題與稿件。要知道一篇論文是否支持文中的主張，還要逐項核對來源。
- 狀態只保留在單次執行中，工作流沒有設定 checkpoint，服務重啟後無法接續。預載 JSON 是獨立的歷史紀錄。

</details>

<details>
<summary>哪些沿用範例，哪些是我的練習？</summary>

本機 LangGraph Essay Writer notebook 提供 Planning、Research、Write、Review、補查與限制修訂次數的骨架；MCP 課程範例提供論文工具與多伺服器 CLI。<br>
The notebook calls TavilyClient directly. This integration first used arXiv MCP, then added optional Tavily search as `tavily_search` on the same local Research MCP Server. Provider selection, tracing, query cleanup, early approval, and the web UI are project adaptations. Original course files are unchanged.

</details>

## 快速開始

準備 Python 3.10+ 與 uv。要用預設模型寫自己的題目，請先啟動 Ollama 並備妥 `qwen3.5:4b`。在專案根目錄用 Bash 執行：

```bash
cp .env.example .env
uv sync --frozen
uv run --frozen mcp-demo-web
```

在瀏覽器開啟 `http://127.0.0.1:8000` 即可查看預載的實際執行紀錄。服務直接在本機執行。

終端機聊天介面另需 Node.js/npx 與 uvx。先執行 `uv run --frozen mcp-demo --check-config` 檢查設定，再用 `uv run --frozen mcp-demo` 啟動。

Windows Git Bash 可用 `bash ./scripts/start.sh --web` 啟動網頁，或用 `bash ./scripts/start.sh` 啟動 CLI；腳本會檢查 Node.js。首次安裝套件與搜尋 arXiv 需要網路。模型設定見 [.env.example](.env.example)，實際金鑰請放在本機 `.env`。

## 參考學習資源

Optional Tavily setup: obtain an API key from [Tavily](https://app.tavily.com/) and set `TAVILY_API_KEY=your-key` in the local `.env`, then restart the web service or CLI. Leave it empty for arXiv-only research. The web workflow advertises Tavily to the model only when the key is set and the connected server exposes `tavily_search`. The tool uses the [Tavily Search API](https://docs.tavily.com/documentation/api-reference/endpoint/search) with a 30-second timeout and basic search, through Python's standard library; no extra package or MCP process is required. Tool arguments and run records never include the key. Calls use the configured Tavily account's quota; real searches require network access.

- [YouTube 學習影片](https://youtu.be/cUfLrn3TM3M)
- [MCP: Build Rich-Context AI Apps with Anthropic](https://www.deeplearning.ai/courses/mcp-build-rich-context-ai-apps-with-anthropic)
- [AI Agents in LangGraph](https://www.deeplearning.ai/courses/ai-agents-in-langgraph)


