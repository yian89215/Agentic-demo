# 以 LangGraph 與 MCP 實作學術寫作 Agentic Workflow

這個專案將學術寫作的流程拆成 **規劃 → 研究 → 撰寫 → 審稿**，用 LangGraph 的共享狀態與條件路由串接成可修訂的迴圈。模型在本機 Ollama 執行，外部工具全部透過 MCP 呼叫，並附上即時視覺化網頁觀察每個節點的執行過程。

**Demo：** <http://127.0.0.1:8000/>（本機啟動後開啟，作法見「快速開始」）

## 我希望透過這個作品呈現三個實作重點

1. **LangGraph 節點與迴圈設計**：規劃、研究、撰寫、審稿各自獨立成節點，由 `gate` 依審稿結果決定交付，或回到研究補查後重寫。
2. **State 設計**：各節點只讀寫自己需要的共享記憶欄位（`task`、`plan`、`content`、`draft`、`critique`），流程可追蹤、可復查。
3. **MCP 工具動態調用**：搜尋與資料讀取封裝成 MCP Server，模型依任務自行選工具，Python 負責驗證與次數上限。

## 流程

```text
START → planner → research_plan → generate → reflect → gate
                                      ↑                  │
                                      └ research_critique ┘（未通過且未達修訂上限）
gate → answer → END（通過審稿，或已達修訂上限）
```

| 階段 | 做什麼 |
| --- | --- |
| Plan | 產出大綱、核心主張與待查證問題 |
| Research | 搜尋 arXiv，過濾不相關論文，為來源指定固定編號 |
| Write | 依大綱與來源寫出全文，只能引用已收錄的編號 |
| Review | 審閱整篇稿件與引用來源，決定通過或退回修訂 |

修訂上限可設 0 到 3 次（預設 2）。達上限時仍會交付當前稿件。

## 實作重點

- **限制引用來源，防止幻覺引用**
  Research 為通過相關性檢查的論文指定編號（如 `[[cite:R3]]`）。Writer 只能用這些編號，Python 會移除未知編號，並拒絕手寫網址、DOI、作者年份等引用方式。最後由程式依首次引用順序產生 `[1]`、`[2]` 與書目。
- **分離寫作風格與檢索關鍵字**
  題目若含「參照某會議寫法」之類的風格描述，會干擾論文搜尋。解法是先讓模型產出精簡查詢詞，再用程式過濾風格指令後才檢索。
- **用 MCP 取代寫死的工具呼叫**
  原課程範例是固定呼叫工具，擴充性有限。改為 MCP Server 封裝後，模型可依需求選擇工具（`search_papers`、`extract_info`）。
- **視覺化執行過程**
  網頁即時顯示執行路徑、各節點輸出，以及 State 的讀寫變化，方便定位問題與調整。

## 技術架構

| 技術 | 責任 |
| --- | --- |
| LangGraph | `StateGraph(EssayState)` 管理狀態、節點順序與修訂迴圈 |
| LangChain messages | `SystemMessage` 定義角色規則，`HumanMessage` 傳入任務與資料 |
| MCP | 將搜尋與資料讀取封裝成可探索、可呼叫的工具 |
| Ollama | 規劃、選工具、寫作、審稿（預設本機 `qwen3.5:4b`） |
| Python HTTP / SSE | 提供本機網頁與執行 API，即時推送節點狀態 |

註：受限於本機容量，目前各階段只使用一個本地模型。

## 快速開始

需要 Python 3.10+ 與 [uv](https://docs.astral.sh/uv/)。預設需先啟動 Ollama 並備妥 `qwen3.5:4b`；改用 Anthropic 則需 API 金鑰。

```bash
cp .env.example .env
uv sync --frozen
uv run --frozen mcp-demo-web
```

開啟 <http://127.0.0.1:8000/>，輸入主題後按「開始寫作」。Windows Git Bash 可用 `bash ./scripts/start.sh --web`。

## 已知限制

審稿與生成目前共用同一個本機模型。實務上建議審稿使用不同模型以降低同源偏誤，但受限於本機硬體與儲存空間，暫未實作。

## 程式碼導覽

| 路徑 | 內容 |
| --- | --- |
| [essay_workflow.py](src/mcp_demo/workflows/essay_workflow.py) | `EssayState`、各階段 prompt、`_build_graph()` 的節點與路由 |
| [trace.js](src/mcp_demo/web/trace.js) | 前端顯示各節點讀寫的 State 與提示詞 |
| [llm_client.py](src/mcp_demo/client/llm_client.py) | Ollama / Anthropic 模型介接 |
| [server_registry.json](config/server_registry.json) | MCP 子程序啟動與檔案存取範圍 |

## 學習參考

- [LangGraph/LangChain 學習影片](https://youtu.be/cUfLrn3TM3M)、[AI Agents in LangGraph](https://www.deeplearning.ai/courses/ai-agents-in-langgraph)：沿用 Plan → Research → Write → Review 的基礎迴圈
- [MCP: Build Rich-Context AI Apps with Anthropic](https://www.deeplearning.ai/courses/mcp-build-rich-context-ai-apps-with-anthropic)：MCP Server 與多伺服器 Client 架設
- 改寫重點：將教學 Notebook 改成可在本機獨立運行的專案，雲端模型換成本機 Ollama，並補上完整流程的觀察介面