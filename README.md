# 以 LangGraph 與 MCP 實作學術寫作 Agentic Workflow

這個專案將學術寫作的流程拆成 **規劃 → 研究 → 撰寫 → 審稿（→ 研究 → 撰寫 Loop ）**，用 LangGraph 的共享狀態與條件路由串接成可修訂的迴圈。模型在本機 Ollama 執行，外部工具全部透過 MCP 呼叫，並附上即時視覺化網頁觀察每個節點的執行過程。

**公開 Demo：** [開啟 Essay Writer](https://elections-parliament-separation-judges.trycloudflare.com/)

### Windows background startup

To start the local Essay Writer and a Cloudflare Quick Tunnel after signing in to Windows, install `cloudflared` and run `powershell -ExecutionPolicy Bypass -File .\scripts\install-web-startup.ps1` from the project root. The installer adds a shortcut to the current Windows user's Startup folder and starts the services immediately. The current public URL is written to `.cache/background-web/public-url.txt`; logs are in `.cache/background-web/`. Quick Tunnel URLs can change after restart. This setup runs after user sign-in, requires this computer to stay on and connected, and does not provide a fixed domain.

## 我希望透過這個作品呈現三個實作重點

1. **LangGraph 節點與迴圈設計**：規劃、研究、撰寫、審稿各自獨立成節點，由依審稿結果決定交付，或回到研究補查資料後重寫，像是一個研究生反覆的做研究。
2. **State 設計**：透過State裡面的參數設計，讓整個流程能保有Context，各節點針對自己任務所需要的資訊讀取並更新共享記憶參數。
3. **MCP 工具動態調用**：搜尋與資料讀取封裝成 MCP Server，模型依任務自行選工具。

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

## 學習參考

- [LangGraph/LangChain 學習影片](https://youtu.be/cUfLrn3TM3M)、[AI Agents in LangGraph](https://www.deeplearning.ai/courses/ai-agents-in-langgraph)
- [MCP: Build Rich-Context AI Apps with Anthropic](https://www.deeplearning.ai/courses/mcp-build-rich-context-ai-apps-with-anthropic)：
