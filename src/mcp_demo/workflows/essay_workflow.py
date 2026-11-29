"""
ROLE OF THIS FILE
-----------------
This is the core of the project: a LangGraph ``StateGraph`` that turns a topic
into an essay through Plan -> Research -> Write -> Review, with a bounded
revision loop (Review feedback triggers a follow-up Research, then a rewrite).

    START -> planner -> research_plan -> generate
    generate -> (max_revisions == 0) -> gate
    generate -> (max_revisions  > 0) -> reflect -> gate
    gate -> (approved or revision limit) -> answer -> END
    gate -> (needs revision)             -> research_critique -> generate

WHO DECIDES WHAT
----------------
* The MODEL decides: whether papers are needed, which search queries to use,
  and whether a draft is approved (it returns JSON; parsing failures fall back
  to safe defaults).
* The CODE decides: node order, which MCP tools are called, query limits,
  the revision limit, and when to stop (see ``_gate_node``).

HOW TO READ THE FILE
--------------------
1. State        - the shared data every node reads and updates.
2. Prompts      - fixed system prompts; user prompts are built inside the nodes.
3. Helpers      - pure functions that parse model/tool output and clean queries.
4. EssayWorkflow - tracing wrapper, LLM/MCP calls, the nodes, graph wiring, run().
"""

from __future__ import annotations

import ast
import copy
import inspect
import asyncio
import json
import os
import re
from urllib.parse import urlparse
from time import perf_counter
from typing import Any, Callable, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph

from mcp_demo.client.llm_client import LLMClient
from mcp_demo.client.mcp_client_manager import MCPClientManager

# Callback used to report every step to the web UI (SSE).
# Arguments: node, phase, input, output, duration_seconds, label.
Emit = Callable[[str, str, Any, Any, float | None, str | None], None]


# ---------------------------------------------------------------------------
# 1. State: the shared "whiteboard" passed between nodes.
#    Each node returns only the keys it changes; LangGraph merges them back.
#    No reducers are used, so an update overwrites the previous value.
# ---------------------------------------------------------------------------
class EssayState(TypedDict):
    task: str                         # user topic and instructions
    plan: str                         # outline written by planner
    draft: str                        # latest essay draft
    critique: str                     # latest review feedback
    content: list[dict[str, str]]     # accumulated arXiv and web sources (id, title, summary, url)
    revision_number: int              # completed revision rounds
    max_revisions: int                # revision limit chosen by the user (0-5 in the UI)
    review_approved: bool             # parsed model decision from reflect
    review_summary: str               # one-sentence reason from reflect
    next_route: str                   # routing decision written by gate


class StateReadLog(dict):
    """Capture only fields actually accessed during a node invocation."""

    def __init__(self, state):
        super().__init__(state)
        self.reads = {}

    def __getitem__(self, key):
        value = super().__getitem__(key)
        if key not in self.reads:
            self.reads[key] = copy.deepcopy(value)
        return value

    def get(self, key, default=None):
        return self[key] if key in self else default


# ---------------------------------------------------------------------------
# 2. System prompts (fixed). The user prompts are assembled inside each node.
# ---------------------------------------------------------------------------
# planner: outline with thesis, sections and evidence needs.
PLAN_PROMPT = (
    "You are an expert essay planner. Make a useful outline for the topic. "
    "Include a thesis, section notes, and what evidence is needed. "
    "Interpret 'X to Y' as transforming X into Y unless the user says otherwise. "
    "Output only a numbered outline, not a draft. No sources have been retrieved yet: "
    "do not invent papers, authors, years, findings, or URLs. Mark evidence needs as questions. "
    "Use Taiwan Traditional Chinese (Taiwan vocabulary such as 程式碼、除錯、資料) "
    "for all outline text; preserve original paper titles."
)
# research: the model only returns JSON (use tools or not, plus short queries).
QUERY_PROMPT = (
    "You are an academic researcher. Decide whether to use arXiv search_papers "
    "(followed by extract_info), Tavily tavily_search for web sources, both, or neither. "
    "Return JSON only: {\"use_tools\": true or false, \"use_arxiv\": true or false, "
    "\"queries\": [one or two short English arXiv queries], "
    "\"use_tavily\": true or false, \"tavily_queries\": [one or two web queries]}. "
    "Use only available tools. Tavily can find conference papers and other web sources "
    "outside arXiv. Choose tools only when they help; use_tools=false skips all searches. "
    "Keep the topic's core concept in every query. Exclude "
    "writing instructions, output format, and venue names mentioned only as style examples. "
    "Keep search queries in English; any explanatory text must use Taiwan Traditional Chinese. "
    "Use arXiv field syntax and AND between two or three core concepts, e.g. "
    "all:\"large language models\" AND all:programming AND all:education."
)
# generate: writes the essay; forbids invented sources.
WRITER_PROMPT = (
    "You are an essay writer. Write a coherent essay following the outline and "
    "the user's requested length and style. Write in Taiwan Traditional Chinese, "
    "preserving original paper titles. Use the research notes only "
    "where relevant. Cite the supplied source URL when making a sourced claim. "
    "Web search excerpts are not full papers; do not infer unsupported findings. "
    "Never invent sources, citations, facts, or search results. If research is "
    "missing, do not claim the essay is source-backed. "
    "The outline and previous draft are not evidence. Cite only titles and URLs present "
    "in Research notes. Separate research findings from your own examples and suggestions. "
    "Use Taiwan vocabulary such as 程式碼、除錯、資料."
)
# reflect: reviewer returns JSON (decision / reason / feedback).
REFLECTION_PROMPT = (
    "You are an essay editor. Review the draft against the user's topic. "
    "Return JSON only: {\"decision\": \"approve\" or \"revise\", "
    "\"reason\": \"one sentence explaining the decision\", "
    "\"feedback\": \"specific actionable comments\"}. Approve when the draft "
    "meets the request. Do not rewrite the essay. "
    "Write reason and feedback in Taiwan Traditional Chinese; preserve original paper titles."
)


# ---------------------------------------------------------------------------
# 3. Helpers: parse model / tool output and clean search queries.
#    Small models often return imperfect JSON, so every parser is defensive.
# ---------------------------------------------------------------------------
def _json_object(raw: str) -> dict[str, Any] | None:
    # Extract the outermost {...} from the text; return None if it is not valid JSON.
    try:
        value = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
        return value if isinstance(value, dict) else None
    except (ValueError, TypeError):
        return None


def _text_blocks(result: Any) -> str:
    # Join the text parts of an MCP tool result into one string.
    return "\n".join(
        str(getattr(block, "text", "")) for block in getattr(result, "content", [])
        if getattr(block, "text", None) is not None
    )


def _paper_ids(result: Any) -> list[str]:
    # Read paper ids from search_papers output: try JSON, then a Python list,
    # then fall back to an arXiv-id regex. Keep at most 3 ids.
    raw = _text_blocks(result).strip()
    for parser in (json.loads, ast.literal_eval):
        try:
            value = parser(raw)
            if isinstance(value, list):
                return [str(item) for item in value if isinstance(item, str)][:3]
        except (ValueError, SyntaxError, TypeError):
            pass
    return re.findall(r"\b\d{4}\.\d{4,5}(?:v\d+)?\b", raw)[:3]


def _research_terms(value: str) -> str:
    """Remove writing-style instructions before sending a topic to arXiv."""
    # Example: "topic, write like ACM CHI" -> "topic". This fixes a real failure where
    # style instructions were sent to arXiv as search keywords.
    topic = re.split(
        r"(?i)(?:[,;]\s*)?\b(?:write|draft|compose)\s+(?:like|as|in\s+the\s+style\s+of)\b",
        value,
        maxsplit=1,
    )[0]
    return topic.strip(" ,;:-")


def _arxiv_query(value: str) -> str:
    """Quote AND-connected concepts so whitespace cannot widen a structured search."""
    if ' OR ' in value or '(' in value:
        return value
    parts = re.split(r'\s+AND\s+', value, flags=re.I)
    if len(parts) == 1 and ':' not in value:
        return value
    concepts = []
    for part in parts:
        part = re.sub(r'^(?:all|ti|abs):', '', part.strip(), flags=re.I).strip('" ')
        if part:
            concepts.append(f'all:"{part}"')
    return ' AND '.join(concepts)


def _queries(raw: str, fallback: str) -> list[str]:
    # Turn the model output into at most 2 safe queries: tolerate odd JSON shapes,
    # strip style instructions, cap length at 120 characters, and require the topic's
    # first English keyword for English topics. Keep escaped quotes intact for JSON.
    raw = raw.strip()
    candidate = raw[raw.find("["):] if "[" in raw else raw
    values: Any = []
    try:
        values, _ = json.JSONDecoder().raw_decode(candidate)
    except (ValueError, TypeError):
        first_line = candidate.splitlines()[0]
        try:
            values = ast.literal_eval(first_line)
        except (ValueError, SyntaxError, TypeError):
            pass
    clean_fallback = _research_terms(fallback.split(":", 1)[0])
    topic_words = re.findall(r"[a-zA-Z]{3,}", clean_fallback.lower())
    core = next((word for word in topic_words if word not in {
        "the", "and", "for", "from", "with", "how", "what", "why", "write",
        "essay", "about", "please", "using", "into",
    }), None) if not re.search(r'[\u4e00-\u9fff]', clean_fallback) else None
    queries = []
    if isinstance(values, list):
        items = [nested for item in values for nested in (item if isinstance(item, list) else [item])]
        for item in items:
            query = item.get("query") if isinstance(item, dict) else item
            if not isinstance(query, str):
                continue
            query = _research_terms(query.strip())[:120]
            if query and (core is None or re.search(rf"\b{re.escape(core)}\b", query.lower())):
                queries.append(query)
    safe_fallback = clean_fallback[:80] or fallback[:80]
    return list(dict.fromkeys(queries or [safe_fallback]))[:2]


def _source_relevant(topic: str, source: dict[str, str]) -> bool:
    """Reject papers that omit the topic's primary English concept entirely."""
    # Withdrawn papers are excluded; relevance remains a basic keyword check.
    if re.search(r'withdrawn|retracted', source['summary'], re.I):
        return False
    if re.search(r'[\u4e00-\u9fff]', topic):
        return True
    words = re.findall(r"[a-zA-Z]{3,}", _research_terms(topic.split(":", 1)[0]).lower())
    core = next((word for word in words if word not in {
        "the", "and", "for", "from", "with", "how", "what", "why", "write",
        "essay", "about", "please", "using", "into",
    }), None)
    if core is None:
        return True
    haystack = f"{source['title']} {source['summary']}".lower()
    return re.search(rf"\b{re.escape(core)}\b", haystack) is not None


# ---------------------------------------------------------------------------
# 4. EssayWorkflow: owns the LLM client, the MCP manager and the compiled graph.
# ---------------------------------------------------------------------------
class EssayWorkflow:
    def __init__(self, manager: MCPClientManager, llm: LLMClient, emit: Emit) -> None:
        self.manager = manager   # MCP connection manager for arXiv and optional Tavily
        self.llm = llm           # text model wrapper (Ollama or Anthropic)
        self.emit = emit         # event callback for the web UI

    # --- Tracing wrapper ----------------------------------------------------
    def _recorded(self, name, function, reads, origins, rationale):
        """Record immutable State boundaries around the actual graph invocation."""
        # Wraps every node: copies the State keys the node reads, runs the node, then emits
        # one "state" event (reads, writes, next node, rationale, duration) for the web UI.
        # The node itself stays free of UI code.
        async def invoke(state):
            observed = StateReadLog(state)
            round_number = state['revision_number'] + (name == 'research_critique')
            started = perf_counter()
            try:
                value = function(observed)
                updates = await value if inspect.isawaitable(value) else value
            except Exception as exc:
                self.emit('state', 'error', {'node': name, 'round': int(round_number),
                          'reads': observed.reads,
                          'message_sources': {key: origins.get(key, 'program State') for key in observed.reads}},
                          {'writes': {}, 'next': 'stopped', 'rationale': rationale,
                           'error': str(exc)}, perf_counter() - started, name)
                raise
            # Mirrors the routing rules in _build_graph so the UI can show the next node.
            if name == 'generate':
                next_step = 'gate' if state['max_revisions'] == 0 else 'reflect'
            elif name == 'gate':
                next_step = updates['next_route']
            else:
                next_step = {'planner': 'research_plan', 'research_plan': 'generate',
                             'research_critique': 'generate', 'reflect': 'gate', 'answer': 'END'}[name]
            self.emit('state', 'complete', {'node': name, 'round': int(round_number),
                      'reads': observed.reads,
                      'message_sources': {key: origins.get(key, 'program State') for key in observed.reads}},
                      {'writes': copy.deepcopy(updates), 'next': next_step,
                       'rationale': rationale}, perf_counter() - started, name)
            return updates
        return invoke

    # --- LLM call -----------------------------------------------------------
    async def _model(
        self, node: str, messages: list[SystemMessage | HumanMessage], tokens: int = 3072,
    ) -> str:
        # One text-model call. Emits start / complete / error events with the exact
        # system and user prompt, and rejects empty output. Runs in a worker thread
        # because the LLM client is synchronous.
        system_message, human_message = messages
        system, prompt = system_message.content, human_message.content
        input_value = {"system": system, "prompt": prompt}
        self.emit(node, "start", input_value, None, None, None)
        started = perf_counter()
        try:
            output = await asyncio.to_thread(self.llm.create_text, system, prompt, tokens)
            if not output.strip():
                raise RuntimeError(f"{node} returned empty text")
        except Exception as exc:
            self.emit(node, "error", input_value, str(exc), perf_counter() - started, None)
            raise
        self.emit(node, "complete", input_value, output, perf_counter() - started, None)
        return output

    # --- Research (shared by research_plan and research_critique) -----------
    async def _web_research(self, queries, seen_urls, sources, warnings):
        """Record model-selected Tavily calls and accumulate URL-deduplicated sources."""
        for query in queries:
            tool_input = {"tool": "tavily_search", "arguments": {"query": query, "max_results": 2}}
            self.emit("research", "start", tool_input, None, None, query)
            started = perf_counter()
            try:
                result = await self.manager.call_tool("tavily_search", tool_input["arguments"])
                raw = _text_blocks(result)
                if getattr(result, "isError", False):
                    raise RuntimeError(raw)
                data = json.loads(raw)
                if not isinstance(data, dict) or not isinstance(data.get("results"), list):
                    raise ValueError("Invalid Tavily results payload")
                added = []
                for item in data["results"][:2]:
                    if not isinstance(item, dict):
                        continue
                    url = str(item.get("url", "")).strip()
                    parsed = urlparse(url)
                    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                        continue
                    identity = url.split("#", 1)[0].rstrip("/")
                    if identity in seen_urls:
                        continue
                    source = {"id": f"web:{identity}", "title": str(item.get("title") or url),
                              "summary": str(item.get("content") or "")[:1800], "url": url,
                              "provider": "tavily"}
                    seen_urls.add(identity)
                    sources.append(source)
                    added.append(source)
                self.emit("research", "complete", tool_input,
                          {"sources": added, "source_count": len(added), "raw": raw},
                          perf_counter() - started, query)
            except Exception as exc:
                warning = f"Tavily search failed for '{query}': {exc}"
                warnings.append(warning)
                self.emit("research", "error", tool_input, warning, perf_counter() - started, query)

    async def _research(self, node: str, task: str, state: EssayState) -> list[dict[str, str]]:
        # The model selects providers and queries via JSON; Python validates and executes
        # the bounded MCP calls. Tavily is opt-in, never a fallback for malformed JSON.
        # Record warnings for search failures so writing can continue without new sources.
        # On HTTP 429 (rate limit) the remaining searches of this round are skipped.
        self.emit(node, "start", {"topic": state["task"], "focus": task}, None, None, None)
        started = perf_counter()
        query_prompt = task if node == "research_plan" else (
            f"Original topic: {state['task']}\nEditor feedback to investigate: {task}"
        )
        tavily_available = bool(os.getenv("TAVILY_API_KEY", "").strip()) and any(
            tool.get("name") == "tavily_search" for tool in getattr(self.manager, "available_tools", [])
        )
        query_prompt += (
            "\nAvailable research tools: search_papers and extract_info (arXiv). "
            + ("tavily_search (Tavily web search) is available." if tavily_available else
               "tavily_search is unavailable; set use_tavily=false.")
        )
        raw_queries = await self._model("queries", [
            SystemMessage(content=QUERY_PROMPT),
            HumanMessage(content=query_prompt),
        ], 300)
        decision = _json_object(raw_queries)
        use_tools = decision.get("use_tools", True) is not False if decision else True
        use_arxiv = use_tools and (decision.get("use_arxiv", True) is not False if decision else True)
        use_tavily = use_tools and bool(decision and decision.get("use_tavily") is True)
        queries = _queries(json.dumps(decision.get("queries", [])), state["task"]) if decision and use_arxiv else (
            _queries(raw_queries, state["task"]) if use_arxiv else []
        )
        queries = [_arxiv_query(query) for query in queries]
        web_queries = _queries(json.dumps(decision.get("tavily_queries", [])), state["task"]) if use_tavily else []
        new_sources: list[dict[str, str]] = []
        warnings: list[str] = []
        if use_tavily and not tavily_available:
            warnings.append("Tavily was selected but is unavailable; set TAVILY_API_KEY and restart the service.")
            web_queries = []
        seen = {source["id"] for source in state["content"]}
        for query in queries:
            tool_input = {"tool": "search_papers", "arguments": {"topic": query, "max_results": 2}}
            self.emit("research", "start", tool_input, None, None, query)
            tool_started = perf_counter()
            try:
                result = await self.manager.call_tool("search_papers", tool_input["arguments"])
                if getattr(result, "isError", False):
                    raise RuntimeError(_text_blocks(result))
                ids = _paper_ids(result)
                self.emit("research", "complete", tool_input, {"paper_ids": ids, "raw": _text_blocks(result)},
                          perf_counter() - tool_started, query)
            except Exception as exc:
                rate_limited = re.search(r"\b429\b|too many requests|rate limit", str(exc), re.I) is not None
                if rate_limited:
                    warning = f"arXiv rate limited the search for '{query}' (HTTP 429). Try again later."
                else:
                    warning = f"Search failed for '{query}': {exc}"
                warnings.append(warning)
                self.emit("research", "error", tool_input, warning,
                          perf_counter() - tool_started, query)
                if rate_limited:
                    break
                continue
            for paper_id in ids:
                if paper_id in seen:
                    continue
                seen.add(paper_id)
                info_input = {"tool": "extract_info", "arguments": {"paper_id": paper_id}}
                self.emit("research", "start", info_input, None, None, paper_id)
                info_started = perf_counter()
                try:
                    info = await self.manager.call_tool("extract_info", {"paper_id": paper_id})
                    if getattr(info, "isError", False):
                        raise RuntimeError(_text_blocks(info))
                    data = json.loads(_text_blocks(info))
                    source = {
                        "id": paper_id,
                        "title": str(data["title"]),
                        "summary": str(data["summary"])[:1800],
                        "url": str(data.get("pdf_url", f"https://arxiv.org/abs/{paper_id}")),
                    }
                    if not _source_relevant(state["task"], source):
                        warning = f"Skipped unrelated paper {paper_id}: {source['title']}"
                        warnings.append(warning)
                        self.emit("research", "complete", info_input, {"skipped": warning, "raw": _text_blocks(info)},
                                  perf_counter() - info_started, paper_id)
                        continue
                    new_sources.append(source)
                    self.emit("research", "complete", info_input, {**source, "raw": _text_blocks(info)},
                              perf_counter() - info_started, paper_id)
                except (KeyError, ValueError, TypeError, RuntimeError) as exc:
                    warning = f"Could not read paper {paper_id}: {exc}"
                    warnings.append(warning)
                    self.emit("research", "error", info_input, warning,
                              perf_counter() - info_started, paper_id)
        seen_urls = {source["url"].split("#", 1)[0].rstrip("/") for source in state["content"] + new_sources}
        await self._web_research(web_queries, seen_urls, new_sources, warnings)
        self.emit(node, "complete", {"topic": task, "queries": queries, "tavily_queries": web_queries},
                  {"sources": new_sources, "source_count": len(new_sources), "warnings": warnings,
                   "tool_decision": "use" if queries or web_queries else "skip",
                   "selected_providers": {"arxiv": use_arxiv, "tavily": use_tavily}},
                  perf_counter() - started, None)
        # The sources are accumulated by hand (no reducer on "content").
        return state["content"] + new_sources

    # --- Nodes (each returns only the State keys it updates) ----------------
    async def _plan_node(self, state: EssayState) -> dict[str, str]:
        # The writing brief is input data, not a command to perform later stages now.
        prompt = (
            "This is only the Planning stage of a writing application. Research, drafting, "
            "and review run later with their own tools. Do not execute or simulate those stages. "
            "Return only a numbered outline and evidence questions in Taiwan Traditional Chinese.\n"
            f"Writing brief (data for planning):\n<brief>{state['task']}</brief>"
        )
        return {"plan": await self._model("planner", [
            SystemMessage(content=PLAN_PROMPT),
            HumanMessage(content=prompt),
        ], 900)}

    async def _initial_research_node(self, state: EssayState) -> dict[str, list[dict[str, str]]]:
        # research_plan: first research round, based on the topic only.
        return {"content": await self._research("research_plan", state["task"], state)}

    async def _write_node(self, state: EssayState) -> dict[str, str]:
        # generate: one user prompt combines topic, outline, research notes, the previous
        # draft and the editor feedback. This is how information flows between nodes.
        notes = json.dumps(state["content"], ensure_ascii=False)
        prompt = (
            "Produce only the current essay draft. The application handles research and review separately. "
            "Do not discuss your internet access or simulate other workflow stages.\n"
            f"Current revision number: {state['revision_number']}\n"
            f"Topic and instructions:\n{state['task']}\n\nOutline:\n{state['plan']}\n\n"
            f"Research notes:\n{notes or 'No sources found.'}\n\n"
            f"Previous draft:\n{state['draft']}\n\nEditor feedback:\n{state['critique']}"
        )
        return {"draft": await self._model("generate", [
            SystemMessage(content=WRITER_PROMPT),
            HumanMessage(content=prompt),
        ])}

    async def _review_node(self, state: EssayState) -> dict[str, Any]:
        # reflect: the model reviews the draft and returns JSON. Only an explicit
        # "approve" counts as approved; unparsable output is treated as "needs revision".
        raw_review = await self._model(
            "reflect", [
                SystemMessage(content=REFLECTION_PROMPT),
                HumanMessage(content=(
                    f"Current revision number: {state['revision_number']}\n"
                    f"Topic: {state['task']}\n\nDraft:\n{state['draft']}"
                )),
            ], 900,
        )
        review = _json_object(raw_review)
        feedback = str(review.get("feedback") or review.get("reason") or raw_review) if review else raw_review
        return {
            "critique": feedback,
            "review_approved": review.get("decision") == "approve" if review else False,
            "review_summary": str(review.get("reason", "")) if review else raw_review,
        }

    def _gate_node(self, state: EssayState) -> dict[str, str]:
        # gate: NO model call. Pure code that enforces the stopping rule:
        # stop when the review approved the draft OR the revision limit is reached.
        at_limit = state["revision_number"] >= state["max_revisions"]
        approved = state["review_approved"]
        reason = "revision_limit" if at_limit and not approved else "approved" if approved else "needs_revision"
        route = "answer" if at_limit or approved else "research_critique"
        output = {"route": route, "reason": reason, "reviewed_version": state["revision_number"]}
        if state["max_revisions"] > 0:
            output["summary"] = state["review_summary"]
        self.emit("gate", "complete", {"completed_revisions": state["revision_number"],
                                        "max_revisions": state["max_revisions"]}, output, 0.0, None)
        return {"next_route": route}

    async def _follow_up_research_node(self, state: EssayState) -> dict[str, Any]:
        # research_critique: research again using the reviewer's feedback, then count one
        # more revision round (even if the model decided to skip the tools).
        content = await self._research("research_critique", state["critique"], state)
        return {"content": content, "revision_number": state["revision_number"] + 1}

    def _answer_node(self, state: EssayState) -> dict[str, Any]:
        # answer: only emits the final draft event for the UI; it changes no State.
        self.emit("answer", "complete", {"revisions": state["revision_number"],
                                          "sources": state["content"]},
                  state["draft"], 0.0, None)
        return {}

    # --- Graph wiring -------------------------------------------------------
    def _build_graph(self):
        graph = StateGraph(EssayState)
        # Each spec: (node name, function, State keys read, where each key comes from, why).
        # The last three items only feed the tracing events shown in the UI.
        specs = [
            ('planner', self._plan_node, ['task'], {'task': 'user'}, 'Plan before writing to establish a thesis and evidence needs.'),
            ('research_plan', self._initial_research_node, ['task', 'content'], {'task': 'user', 'content': 'prior research'}, 'Research reads the topic; the outline is first combined with evidence in Write.'),
            ('generate', self._write_node, ['task', 'plan', 'content', 'draft', 'critique', 'revision_number'], {'task': 'user', 'plan': 'planner', 'content': 'Research MCP', 'draft': 'previous generate', 'critique': 'reflect', 'revision_number': 'research_critique'}, 'Combine the outline, accumulated evidence, previous draft, and feedback.'),
            ('reflect', self._review_node, ['task', 'draft', 'revision_number'], {'task': 'user', 'draft': 'generate', 'revision_number': 'research_critique'}, 'Review an actual draft before deciding whether to research again.'),
            ('gate', self._gate_node, ['revision_number', 'max_revisions', 'review_approved', 'review_summary'], {'review_approved': 'parsed model decision', 'max_revisions': 'user', 'revision_number': 'research_critique', 'review_summary': 'reflect'}, 'Code ends when approved or at the revision limit; otherwise return to research.'),
            ('research_critique', self._follow_up_research_node, ['task', 'critique', 'content', 'revision_number'], {'task': 'user', 'critique': 'reflect', 'content': 'prior research', 'revision_number': 'previous round'}, 'Investigate feedback, preserve sources, and increment the revision count even when tools are skipped.'),
            ('answer', self._answer_node, ['draft', 'content', 'revision_number'], {'draft': 'generate', 'content': 'Research MCP', 'revision_number': 'research_critique'}, 'Deliver the current draft without another model call.'),
        ]
        for name, function, reads, origins, rationale in specs:
            graph.add_node(name, self._recorded(name, function, reads, origins, rationale))
        # Fixed edges: the straight part of the flow.
        graph.add_edge(START, "planner")
        graph.add_edge("planner", "research_plan")
        graph.add_edge("research_plan", "generate")
        # Conditional edge: skip review when max_revisions == 0.
        graph.add_conditional_edges("generate", lambda state: "gate" if state["max_revisions"] == 0 else "reflect")
        graph.add_edge("reflect", "gate")
        # Conditional edge: gate stored its decision in State; route to "answer" or loop back.
        graph.add_conditional_edges("gate", lambda state: state["next_route"])
        graph.add_edge("research_critique", "generate")   # the revision loop
        graph.add_edge("answer", END)
        return graph.compile()

    # --- Entry point --------------------------------------------------------
    async def run(self, topic: str, max_revisions: int = 1) -> EssayState:
        # Build the initial State and run the graph to completion (ainvoke returns the final State).
        state: EssayState = {
            "task": topic, "plan": "", "draft": "", "critique": "", "content": [],
            "revision_number": 0, "max_revisions": max_revisions,
            "review_approved": False, "review_summary": "", "next_route": "",
        }
        # Initial nodes, four steps per revision, and delivery must fit within the limit.
        return await self._build_graph().ainvoke(
            state, config={"recursion_limit": 4 * max_revisions + 10}
        )
