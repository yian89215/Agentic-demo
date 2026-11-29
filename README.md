# 以 LangGraph 與 MCP 實作學術寫作 Agentic Workflow

這個專案將學術寫作拆成規劃、研究、撰寫與整篇審稿，再以 LangGraph 的共享狀態與條件路由串接，形成可補查、改寫並追蹤執行過程的 Agentic Workflow。我希望透過這個作品呈現三個實作重點：如何分配模型與程式的責任、如何讓外部證據進入修訂迴圈，以及如何讓使用者檢視每次決策的依據。

**展示網址：<http://127.0.0.1:8000/>**

我製作此專案的動機是為了透過實際動手開發，深入理解 **LangGraph**、**LangChain** 與 **MCP（Model Context Protocol）** 的運作邏輯與系統整合方式，作為個人學習歷程的初步驗證與成果展示，目標是從零建立可運作的完整 Agentic Workflow，驗證多節點狀態流轉與工具調用機制。

* **學習教材與參考基礎**：
  * 參考 [LangGraph/LangChain 學習影片](https://youtu.be/cUfLrn3TM3M) 與 [AI Agents in LangGraph](https://www.deeplearning.ai/courses/ai-agents-in-langgraph)，沿用其基礎寫作框架與核心 Agentic Loop（`Plan` → `Research` → `Write` → `Review`）。
  * 參考 [MCP: Build Rich-Context AI Apps with Anthropic](https://www.deeplearning.ai/courses/mcp-build-rich-context-ai-apps-with-anthropic)，導入 MCP Server 與多伺服器 Client 的架設方式。
* **本地化改寫與系統整合**：
  * 將原本的教學用 Notebook 改寫為可部署於本機獨立運行的完整專案，並將雲端模型替換為串接本機 **Ollama** 推理。
  * 把外部工具呼叫整合進 MCP 架構中，並補上**完整流程的運作介面：<http://127.0.0.1:8000/>**，方便觀察每一步驟與節點的實際狀態，進而針對實作過程遇到的問題逐步調整細節。

### 實作問題與延伸優化

在開發與測試過程中，進行了以下架構拆解與功能擴充：

* **限制 Writer 的引用來源**
  * Research 為通過相關性檢查的 arXiv 論文指定本次執行的固定編號。Writer 只能用收到的編號，例如 `[[cite:R3]]`。Python 移除未知編號，遇到手寫網址、DOI、常見作者年份、數字引用或書目標題時拒絕接受該稿。
* **分離寫作風格與檢索關鍵字**
  * **問題**：若題目包含「參照 XX 會議的寫法」等風格描述，直接送入論文檢索會干擾搜尋精準度。
  * **解法**：改為先讓模型產出精簡的查詢詞，再透過程式邏輯過濾掉風格指令後才執行檢索。
* **導入 MCP 工具動態調用**
  * **問題**：原 LangGraph 課程範例中採用直接寫死的工具呼叫方式，擴充性受限。
  * **解法**：全數改用 MCP Server 架構封裝工具，讓模型依據當前任務需求自由選擇並執行工具。
* **網頁動態追蹤執行過程**
  * 製作動態視覺化網頁，即時呈現 Agentic Workflow 的實際運作路徑、各節點輸出與 State 讀寫變化，幫助理解整體流程並快速定位可優化的環節。
### 限制

* **審稿與生成共用同一模型：** 實務上審稿階段通常會配置與研究、撰寫不同的模型以降低同源偏誤，但受限於本機硬體與儲存容量，目前各階段暫時使用相同的本機模型。


## 技術架構與分工

| 技術 | 在本專案中的責任 |
| --- | --- |
| LangGraph | 以 `StateGraph(EssayState)` 管理共享狀態、節點執行順序與修訂迴圈。 |
| LangChain messages | 使用 `SystemMessage` 定義角色與規則，使用 `HumanMessage` 傳入當輪任務與資料。 |
| MCP | 將搜尋、資料讀取與提示詞能力封裝成可探索、可呼叫的工具及資源。 |
| Ollama／Anthropic | 執行規劃、工具選擇、寫作與審查等模型任務；目前整個流程共用一組模型設定。 |
| Python HTTP／SSE | 提供本機網頁與執行 API，持續將節點狀態和執行紀錄送至瀏覽器。 |

模型負責提出搜尋選擇、產生文章及審查意見。Python 負責驗證結構化輸出、限制工具呼叫、檢查來源相關性、驗證引用並執行停止條件。

## LangGraph：State、Node 與路由

### State：節點之間共享的資料

`EssayState` 定義一次寫作執行需要的欄位。節點讀取需要的資料並回傳更新，後續節點會共享讀取更新後的 State。

核心欄位是 `task`、`plan`、`content`、`draft`、`critique`。其餘欄位用於記錄研究截止日、控制修訂與保存交付稿件。

<details>
<summary>展開查看 <code>EssayState</code> 欄位</summary>

| 欄位 | 型別 | 代表意義 |
| --- | --- | --- |
| `task` | `str` | 使用者輸入的文章主題與寫作要求。 |
| `research_date` | `str` | 執行開始時的伺服器當地日期，格式為 `YYYY-MM-DD`，提供給搜尋提示作為參考日期。 |
| `plan` | `str` | Planning 產生的大綱、主張與證據需求。 |
| `draft` | `str` | 目前完整稿件，含 `[[cite:R1]]` 等引用標記。每次改寫後更新。 |
| `final_essay` | `str` | 交付的文章，含轉換後的引用標記及 Python 產生的書目。 |
| `critique` | `str` | Reflect 回傳的修訂意見，供補查與改寫使用。 |
| `content` | `list[dict[str, str]]` | 各輪累積且通過相關性檢查的 arXiv 論文，含引用編號、標題、摘要及網址。 |
| `revision_number` | `int` | 修訂輪次。初稿為第 0 版，補查節點執行後加一。 |
| `max_revisions` | `int` | 初稿之後允許改寫的次數。網頁與 HTTP API 接受 0–3，預設為 2。 |
| `review_approved` | `bool` | 模型回傳 `approve` 且草稿至少引用一筆 Research 來源時為真。 |
| `review_summary` | `str` | 當輪審稿結果的理由。 |
| `next_route` | `str` | `gate` 決定的下一步，為 `answer` 或 `research_critique`。 |

</details>

### Node：各階段的任務

新執行依序顯示 Planning、Research、Writing、Review。歷史紀錄保留原本的節點與稿件。

<details>
<summary>展開查看 <code>Node</code> 全部欄位</summary>

- **Planning規劃**
  - `planner`：建立大綱、核心主張與待查證問題；尚未取得來源時不應捏造引用。
    證據需求可寫成問句或帶標籤的陳述句。驗證失敗時，事件保留被退回的大綱與具體原因，供檢視重試結果。
- **Research研究**
  - `research_plan`：從 `state['task']` 尋找初始寫作資料，決定是否搜尋 arXiv。
  - `research_critique` 依 `state['critique']` 的審稿意見決定是否補查，並將修訂輪數加一。即使跳過工具也會計數。
  - Research 對搜尋結果執行相關性檢查後，直接收錄論文，不查詢出版登錄資料。
- **Writing寫作**
  - `generate` 結合題目、大綱與引用目錄。修訂時也帶入上一稿和審稿意見，產生本輪完整稿件。
- **Review審稿**
  - `reflect` 將題目、完整草稿、引用位置及已引用的來源摘錄一起送進模型，回傳 `decision`、`reason` 與 `feedback`。
- **交付**
  - `answer` 轉換引用標記、產生書目，並將交付稿寫入 `state['final_essay']`。

</details>

### Edge：固定路徑與條件路徑
<details>
<summary>展開查看 <code>Edge</code> 全部欄位</summary>

固定路徑先規劃、研究，再產生草稿。

```text
START → planner → research_plan → generate
generate → reflect → gate（修訂上限大於 0）
generate → gate（修訂上限為 0，略過 Reflect）
```

到達 `gate` 後，依 State 選擇條件路徑。

| 條件 | 下一步 | 紀錄結果 |
| --- | --- | --- |
| 修訂上限為 0 | `answer → END` | `revision_limit`，直接交付初稿。 |
| 審稿通過 | `answer → END` | `approved`，提前交付或在最後一輪通過後交付。 |
| 審稿未通過，且修訂輪數小於上限 | `research_critique → generate` | `needs_revision`，依回饋決定是否補查，再改寫全文。 |
| 審稿未通過，且已達修訂上限 | `answer → END` | `revision_limit`，交付當前稿件。 |

</details>

每次執行以伺服器當地日期作為搜尋提示的參考日期。Research 的搜尋提示也會考量題目指定的時間範圍；系統不另行核對論文出版日期。

引用目錄收錄通過相關性檢查的 arXiv 論文，不要求 DOI 或正式出版版本。每輪最多搜尋兩次，每次最多取得兩筆論文。

Reflect 審閱整篇稿件，並查看當中引用的來源摘錄。草稿沒有引用 Research 來源時，審稿會要求補上相關引用。達修訂上限時，系統仍可交付當前稿件。

每輪寫作完成後，Python 依正文首次引用的順序產生編號如 `[1]`、`[2]`，並在稿末列出參考文獻。每篇來源只列一次，書目包含可取得的作者、出版年、篇名、期刊或會議名稱及 DOI 連結。Writing 頁和交付稿使用相同格式；內部標記仍供審稿定位使用。

一般研究可先用具辨識度的術語搜尋 arXiv，必要時才加入第二個條件。

## MCP：外部工具如何進入工作流

網頁工作流只連接本機 Research MCP Server。模型選擇搜尋工具，Python 驗證後執行有次數上限的呼叫。引用編號表示來源已由 Research 收錄，論述是否符合摘錄由 Reflect 檢查。

| 工具 | 用途 |
| --- | --- |
| `search_papers` | 依題目搜尋 arXiv 論文並儲存資料。 |
| `extract_info` | 讀取已儲存論文的出版資料、摘要與連結，作為研究及查核的輸入。 |



## 快速開始

需要 Python 3.10+ 與 uv。使用預設模型時，請先啟動 Ollama 並備妥 `qwen3.5:4b`；使用 Anthropic 時則需 API 金鑰。在專案根目錄以 Bash 執行：

```bash
# Copy only when setting up a new local environment.
cp .env.example .env
uv sync --frozen
uv run --frozen mcp-demo-web
```

開啟 <http://127.0.0.1:8000/> 可查看預載紀錄，或輸入自己的主題並按下「開始寫作」。修訂上限為 0–3，預設 2。模型提示詞使用英文。大綱、文章與審稿意見優先使用題目指定的輸出語言，其次依原始輸入的主要語言，並區分繁體、簡體和地區用語。論文原名保留原文。

Windows Git Bash 可使用 `bash ./scripts/start.sh --web` 啟動網頁，或使用 `bash ./scripts/start.sh` 啟動 CLI。

## 程式碼導覽

| 路徑 | 內容 |
| --- | --- |
| [essay_workflow.py](src/mcp_demo/workflows/essay_workflow.py) | 先看 `EssayState` 與各階段的 prompt，再從 `EssayWorkflow._build_graph()` 查看節點順序。Gate 決定交付或讓 Research 依整篇審稿回饋進入下一輪。 |
| [trace.js](src/mcp_demo/web/trace.js) | 顯示各節點實際讀取與寫回的 State、提示詞及執行結果。 |
| [llm_client.py](src/mcp_demo/client/llm_client.py) | Ollama／Anthropic 模型介接。 |
| [server_registry.json](config/server_registry.json) | MCP 子程序啟動與檔案存取範圍。 |

Reflect 回傳整篇審稿意見。需要修訂時，Research 依這些意見判斷是否呼叫搜尋工具。Writer 再帶入研究資料和上一版草稿，產生下一版全文。
