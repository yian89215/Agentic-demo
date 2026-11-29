// Outcomes come from recorded State and gate events, never from presentation text.
const L=(zh,en)=>lang==='en'?en:zh;
Object.assign(words['zh-TW'],{subtitle:'輸入題目後，系統會擬定大綱、查找論文並撰寫文章。點選流程中的任一步驟，可以查看這次執行的結果。',examples:'範例題目',limit:'修訂次數上限',limitHelp:'設為 0 時，系統會直接交付初稿。',flowTitle:'四個節點，一個修訂迴路',resultsHeading:'03 / 執行紀錄',resultsTitle:'各步驟的執行結果',revision:'第 {n} 次修訂',replay:'紀錄重播'});
Object.assign(words.en,{subtitle:'Enter a topic to plan an outline, find papers, and write an essay. Select any workflow step to inspect the results of this run.',examples:'Example topics',limit:'Revision limit',limitHelp:'Set to 0 to deliver the first draft directly.',flowTitle:'Four nodes, one revision loop',resultsHeading:'03 / Run records',resultsTitle:'Results from each step',revision:'Revision {n}',replay:'Run replay'});
const tabLabels={planner:['規劃','Planning'],research_plan:['研究','Research'],generate:['寫作','Writing'],reflect:['審稿','Review'],final:['完成稿件','Completed essay']};
words['zh-TW'].topic='學術文章主題';words.en.topic='Academic essay topic';
const defaultTopic='將非自發的身體聲音 轉化為即時音樂的人機互動應用系統 參考ACM CHI, CSCW, DIS, UIST 等頂級會議的論述與寫作方法。';
if(!$('#question').value)$('#question').value=defaultTopic;
words['zh-TW'].flowTitle=words.en.flowTitle='State Graph';
const labelFor=node=>L(...tabLabels[node]);
const cards=[...document.querySelectorAll('main > section.card')];
cards[0].classList.add('intro-card');cards[1].classList.add('flow');cards[2].classList.add('inspection');
$('.flow-actions').hidden=true;$('.flow > p').remove();
const graph=$('.graph'),frameworks=make('div','frameworks');
const frameworkOverview=make('details','framework-overview'),frameworkSummary=make('summary');
frameworkOverview.append(frameworkSummary,frameworks);cards[1].append(frameworkOverview);
const finalTab=make('button');finalTab.dataset.tab='final';finalTab.setAttribute('role','tab');finalTab.onclick=()=>selectTab('final');$('.tabs').append(finalTab);
let finalVersion=null;
selectTab=function(node){finalVersion=null;chosenVersion=null;selected=node;render();};
function stateRecord(node,round){return events.find(e=>e.node==='state'&&e.input?.node===node&&e.input?.round===round);}
// Sparse node histories are indexed by their own State round, not a global offset.
function nodeRows(node){
  return (node==='research_plan'?researchRuns():runs(node)).map((run,index)=>{
    const actual=run.start.node,trace=events.find(e=>e.node==='state'&&e.input?.node===actual&&e.seq>run.start.seq);
    const inferred=actual==='planner'||actual==='research_plan'?0:actual==='research_critique'?completed('generate').filter(r=>r.end.seq<run.start.seq).length:actual==='reflect'?Math.max(0,completed('generate').filter(r=>r.end.seq<run.start.seq).length-1):index;
    return {run,trace,round:trace?.input?.round??inferred};
  });
}
const draftRows=()=>nodeRows('generate').filter(row=>row.run.end?.status==='complete');
function activeRound(){
  if(selected==='planner')return 0;
  if(selected==='final')return finalVersion??draftRows().at(-1)?.round??0;
  const rows=nodeRows(selected);
  return rows.find(row=>row.round===chosenVersion)?.round??rows.at(-1)?.round??0;
}
function roundOutcome(round){
  const gate=events.find(e=>e.node==='gate'&&e.status==='complete'&&e.output?.reviewed_version===round),review=nodeRows('reflect').find(row=>row.round===round);
  const writes=review?.trace?.output?.writes,reads=stateRecord('gate',round)?.input?.reads,raw=parseObject(review?.run.end?.output);
  const approved=typeof writes?.review_approved==='boolean'?writes.review_approved:typeof reads?.review_approved==='boolean'?reads.review_approved:raw?.decision?raw.decision==='approve':gate?.output?.reason==='approved';
  const max=gate?.input?.max_revisions??reads?.max_revisions;
  const kind=!gate?'pending':max===0&&!review?'direct':approved?'approved':gate.output.route==='research_critique'?'revise':gate.output.route==='answer'?'limit':'pending';
  return {round,gate,review,approved,max,kind,reason:writes?.review_summary??raw?.reason??gate?.output?.summary??'',feedback:writes?.critique??raw?.feedback??''};
}
function deliveryOutcome(){const answer=events.find(e=>e.node==='answer'&&e.status==='complete');return {answer,outcome:roundOutcome(answer?.input?.revisions??draftRows().at(-1)?.round??0)};}
function paragraph(parent,text){parent.append(make('p','',text));}
function section(parent,title,cls=''){const box=make('section',`inspection-section ${cls}`);box.append(make('h3','',title));parent.append(box);return box;}
function disclosure(parent,label,value){const details=make('details','trace-detail'),body=make('div','detail-body');details.append(make('summary','',label),body);parent.append(details);if(value!==undefined)field(body,'',value);return body;}
function article(parent,text,cls=''){const el=make('article',`essay ${cls}`);simpleMarkdown(el,text);parent.append(el);return el;}
const baseMarkdown=simpleMarkdown;
simpleMarkdown=function(parent,text){
  baseMarkdown(parent,text);
  for(const node of parent.querySelectorAll('p,li,h1,h2,h3,h4')){
    const value=node.textContent,pattern=/\*\*([^*]+)\*\*|\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)|(https?:\/\/[^\s<)]+)/g;
    if(node.tagName==='P'&&value.trim()==='---'){
      node.replaceWith(make('hr'));
      continue;
    }
    let position=0,match;const pieces=[];
    while((match=pattern.exec(value))){pieces.push(document.createTextNode(value.slice(position,match.index)));if(match[1])pieces.push(make('strong','',match[1]));else{const link=make('a','',match[2]||match[4]);link.href=(match[3]||match[4]).replace(/[.,，。；;]+$/,'');link.target='_blank';link.rel='noopener noreferrer';pieces.push(link);}position=pattern.lastIndex;}
    if(pieces.length){pieces.push(document.createTextNode(value.slice(position)));node.replaceChildren(...pieces);}
  }
};
function renderFrameworks(){
  frameworkSummary.textContent=L('使用框架與任務分工','Frameworks used and task responsibilities');
  const messagesOpen=frameworks.querySelector('.langchain-messages')?.open??false;
  frameworks.replaceChildren();
  const g=section(frameworks,L('LangGraph 節點','LangGraph nodes'));
  const nodes=make('details','framework-detail');nodes.append(make('summary','',L('Node：各節點的責任與安排原因','Nodes: responsibilities and why they are here')));
  const reasons=[['planner','先確立主張、段落與證據需求，規劃只執行一次。','Establish a thesis, sections, and evidence needs once before research.'],['research_plan','research_plan 依原題查找；research_critique 依審稿意見補查。來源依 ID 去重保留，模型可決定不呼叫工具。','research_plan uses the topic; research_critique investigates feedback. Sources are deduplicated by ID; the model may skip tools.'],['generate','整合題目、大綱、累積來源、上一稿與審稿意見，產生本輪稿件。','Combine the topic, outline, sources, previous draft, and feedback into this round’s draft.'],['reflect','讀取本輪實際稿件，提出是否通過、理由與修訂意見；停止條件交由 Gate 執行。','Read the actual draft and return approval, reason, and feedback; the gate applies the stopping rules.']];
  for(const [node,zh,en] of reasons){const p=make('p');p.append(make('strong','',`${labelFor(node)} · ${node==='research_plan'?'research_plan / research_critique':node}: `),document.createTextNode(L(zh,en)));nodes.append(p);}g.append(nodes);
  const edges=disclosure(g,L('Edge 與 Gate：實際條件','Edges and gate: actual conditions'));
  field(edges,L('固定路徑','Fixed edges'),'START → planner → research_plan → generate');
  field(edges,L('條件路徑','Conditional edges'),'generate → (max_revisions == 0) → gate\ngenerate → (max_revisions > 0) → reflect → gate\ngate → (review_approved) → answer → END\ngate → (!review_approved && revision_number >= max_revisions) → answer → END\ngate → (!review_approved && revision_number < max_revisions) → research_critique → generate');
  const messages=make('details','framework-detail langchain-messages');
  messages.open=messagesOpen;
  messages.append(make('summary','',L('LangChain 訊息','LangChain messages')));frameworks.append(messages);
  paragraph(messages,L('每次模型呼叫依序傳入以下兩種訊息。以下為寫作節點的簡化範例；實際訊息可在各分頁的「提示詞」查看。','Each model call receives these two messages in order. These are simplified writing-node examples; inspect Prompts in each tab for the actual messages.'));
  const messageExamples=make('ul','message-examples');
  for(const [label,example] of [
    [L('SystemMessage（角色與規則）','SystemMessage (role and rules)'),L('範例：「你是一位學術文章寫作者。依原始需求決定輸出語言，並只引用 Research 提供的來源。」','Example: “You are an academic essay writer. Follow the output language of the original brief and cite only sources supplied by Research.”')],
    [L('HumanMessage（本輪任務與資料）','HumanMessage (this round’s task and data)'),L('範例：「主題：大型語言模型如何協助程式設計教育？大綱：學習輔助、應用限制。研究資料：所提供的論文摘要。請根據以上資料撰寫本輪稿件。」','Example: “Topic: How can large language models support programming education? Outline: learning support and limitations. Research: supplied paper abstracts. Write this round’s draft using this material.”')],
  ]){const item=make('li');item.append(make('strong','',`${label}：`),document.createTextNode(example));messageExamples.append(item);}messages.append(messageExamples);
  const mcp=section(frameworks,'MCP Server');
  const table=make('table','server-table');
  const rows=[['Server',L('用途／工具','Purpose / tools')],['Research',L('查找 arXiv：search_papers；讀取論文資訊：extract_info。模型決定是否使用各工具。','Search arXiv: search_papers; retrieve paper metadata: extract_info. The model chooses which tools to use.')]];
  rows.forEach((values,i)=>{const row=make('tr');values.forEach(value=>row.append(make(i?'td':'th','',value)));table.append(row);});mcp.append(table);
}
function drawStateEdges(){
  const stack=graph.querySelector('.flow-stack'),svg=stack?.querySelector('.state-edges');if(!svg)return;
  const bounds=stack.getBoundingClientRect(),nodes=[...stack.querySelectorAll('[data-graph-node]')];
  svg.replaceChildren();svg.setAttribute('viewBox',`0 0 ${bounds.width} ${bounds.height}`);
  const ns='http://www.w3.org/2000/svg',defs=document.createElementNS(ns,'defs'),marker=document.createElementNS(ns,'marker'),arrow=document.createElementNS(ns,'path');
  marker.id='state-arrow';marker.setAttribute('viewBox','0 0 10 10');marker.setAttribute('refX','9');marker.setAttribute('refY','5');marker.setAttribute('markerWidth','7');marker.setAttribute('markerHeight','7');marker.setAttribute('orient','auto');arrow.setAttribute('d','M 0 0 L 10 5 L 0 10 z');marker.append(arrow);defs.append(marker);svg.append(defs);
  const boxes=nodes.map(node=>{const r=node.getBoundingClientRect();return {x:r.left-bounds.left,y:r.top-bounds.top,w:r.width,h:r.height};}),vertical=matchMedia('(max-width:650px)').matches;
  const path=(d,dashed=false)=>{const p=document.createElementNS(ns,'path');p.setAttribute('d',d);p.setAttribute('class',dashed?'conditional-edge':'fixed-edge');svg.append(p);};
  for(let i=0;i<boxes.length-1;i++){const a=boxes[i],b=boxes[i+1];path(vertical?(i===2?`M ${a.x+a.w+2} ${a.y+a.h/2} H ${bounds.width-3} V ${b.y+b.h/2} H ${b.x+b.w+5}`:`M ${a.x+a.w/2} ${a.y+a.h+2} L ${b.x+b.w/2} ${b.y-5}`):`M ${a.x+a.w+2} ${a.y+a.h/2} L ${b.x-5} ${b.y+b.h/2}`,i===4);}
  const server=stack.querySelector('.research-mcp').getBoundingClientRect(),source=boxes[2];
  path(`M ${source.x+source.w/2} ${source.y+source.h+2} V ${server.top-bounds.top-5}`);
  svg.lastElementChild.classList.add('mcp-edge');
  const review=boxes[4],research=boxes[2];
  path(vertical?`M ${review.x-2} ${review.y+review.h/2} H ${research.x-23} V ${research.y+research.h/2} H ${research.x-5}`:`M ${review.x+review.w/2} ${review.y+review.h+2} V ${review.y+review.h+38} H ${research.x+research.w*0.82} V ${research.y+research.h+5}`,true);
  const label=document.createElementNS(ns,'text');label.textContent=L('修訂：研究 → 寫作','Revise: research → writing');label.setAttribute('x',vertical?research.x-30:(review.x+research.x+research.w)/2);label.setAttribute('y',vertical?(review.y+research.y)/2:review.y+review.h+60);label.setAttribute('text-anchor','middle');if(vertical)label.setAttribute('transform',`rotate(-90 ${research.x-30} ${(review.y+research.y)/2})`);svg.append(label);
}
new ResizeObserver(drawStateEdges).observe(graph);
renderGraph=function(){
  document.title=L('以 LangGraph 與 MCP 實作學術寫作 Agentic Workflow','Academic writing workflow with LangGraph and MCP');$('header strong').textContent=document.title;
  const round=activeRound();
  const nodeStatuses=new Map(Object.keys(tabLabels).filter(node=>node!=='final').map(node=>{
    const rows=nodeRows(node);
    const running=rows.find(row=>!row.run.end);
    return [node,{running:!!running,row:running??rows.find(row=>row.round===(node==='planner'?0:round))}];
  }));
  for(const tab of $$('[data-tab]')){
    const {running,row}=nodeStatuses.get(tab.dataset.tab)??{};
    tab.classList.toggle('running',!!running);
    tab.classList.toggle('complete',tab.dataset.tab==='final'?!!deliveryOutcome().answer:row?.run.end?.status==='complete');
    tab.textContent=labelFor(tab.dataset.tab);tab.classList.toggle('selected',selected===tab.dataset.tab);tab.setAttribute('aria-selected',String(selected===tab.dataset.tab));tab.id=`tab-${tab.dataset.tab}`;tab.setAttribute('aria-controls','result');
  }
  $('#result').setAttribute('aria-labelledby',`tab-${selected}`);
  graph.replaceChildren();
  const stack=make('div','flow-stack');graph.append(stack);
  const edgeLayer=document.createElementNS('http://www.w3.org/2000/svg','svg');edgeLayer.classList.add('state-edges');edgeLayer.setAttribute('aria-hidden','true');stack.append(edgeLayer);
  const input=make('div','graph-terminal',L('使用者輸入','User input'));input.dataset.graphNode='input';stack.append(input);
  const descriptions={planner:['擬定文章大綱','Plan the outline'],research_plan:['搜尋論文、整理來源','Find papers and sources'],generate:['撰寫本輪稿件','Write this round’s draft'],reflect:['判斷是否需要修訂','Review the current draft']};
  for(const node of ['planner','research_plan','generate','reflect']){const {running,row}=nodeStatuses.get(node),button=make('button','node');button.dataset.node=node;button.type='button';button.classList.toggle('selected',selected===node);button.classList.toggle('active',running);button.classList.toggle('error',row?.run.end?.status==='error');button.classList.toggle('complete',row?.run.end?.status==='complete');const status=row?.run.end?.status==='complete'?t('complete'):row?.run.end?.status==='error'?t('failed'):row?t('running'):t('waiting');button.append(make('strong','',labelFor(node)),make('small','',L(...descriptions[node])),make('em','',status));button.onclick=()=>{selectTab(node);cards[2].scrollIntoView({block:'start'});};stack.append(button);}
  for(const button of stack.querySelectorAll('.node'))button.dataset.graphNode=button.dataset.node;
  const final=make('button','graph-terminal',L('定稿','Final essay'));final.type='button';final.dataset.graphNode='final';final.onclick=()=>selectTab('final');stack.append(final);
  const server=make('section','research-mcp');server.append(make('strong','','MCP Server'));const toolList=make('ul');for(const name of ['search_papers','extract_info'])toolList.append(make('li','',name));server.append(toolList);stack.append(server);
  requestAnimationFrame(drawStateEdges);
  const gate=events.filter(e=>e.node==='gate'&&e.status==='complete').at(-1);
  $('#revisionCount').textContent=t('revisions',{n:Math.max(0,draftRows().length-1),max:gate?.input?.max_revisions??replay?.max_revisions??Number($('#revisions').value)});
  renderFrameworks();
};
function roundPicker(parent,rows,final=false){if(rows.length<2)return;const label=make('label','version-select',L(final?'查看版本':'執行輪次',final?'View version':'Execution round')),select=make('select');select.setAttribute('aria-label',label.textContent);rows.forEach(row=>{const option=make('option','',versionName(row.round));option.value=row.round;select.append(option);});select.value=String(activeRound());select.onchange=()=>{if(final)finalVersion=Number(select.value);else chosenVersion=Number(select.value);render();};label.append(select);parent.append(label);}
function showSources(parent,sources,emptyLabel){if(!sources?.length){hint(parent,emptyLabel);return;}for(const source of sources){const card=make('article','source'),link=make('a','',source.title||source.id);if(/^https?:\/\//.test(source.url||'')){link.href=source.url;link.target='_blank';link.rel='noopener noreferrer';}card.append(link);if(source.summary)disclosure(card,L('查看摘要（原文）','Read abstract (original)'),source.summary);parent.append(card);}}
function renderToolDetails(parent,run){const calls=toolCalls(run);if(!calls.length)return;const body=disclosure(parent,L(`查看 ${calls.length} 次 MCP 工具呼叫的參數與回傳`,`Inspect arguments and results of ${calls.length} MCP calls`));calls.forEach((call,i)=>{const row=make('div','tool-record');row.append(make('h4','',`${i+1}. ${call.start.input?.tool}`));field(row,L('參數','Arguments'),call.start.input?.arguments);field(row,L('狀態','Status'),call.end?.status==='complete'?t('complete'):call.end?.status==='error'?t('failed'):t('running'));field(row,L('回傳內容','Returned content'),call.end?.output??t('waiting'));body.append(row);});}
function renderTechnical(parent,row,node){
  const inputs=section(parent,L('送進 LLM 的資訊','Information sent to the LLM'));
  const noRecord=L('本輪尚無紀錄。','No record for this round yet.');
  disclosure(inputs,L('共享記憶（State）的讀取','Shared memory (State) read'),row.trace?.input?.reads??noRecord);
  const prompts=disclosure(inputs,L('提示詞','Prompts'));
  const modelRun=node==='research_plan'?runs('queries').find(q=>q.start.seq>row.run.start.seq&&q.start.seq<(row.run.end?.seq??Infinity)):row.run;
  if(modelRun?.start.input?.system){
    field(prompts,'SystemMessage',modelRun.start.input.system);
    field(prompts,'HumanMessage',modelRun.start.input.prompt);
  }else{
    paragraph(prompts,noRecord);
  }

  const writes=row.trace?.output?.writes;
  const written=make('section','inspection-section state-writes');
  parent.append(written);
  disclosure(written,L('此輪寫回共享記憶的項目','Shared memory written back this round'),
    writes===undefined?noRecord:Object.keys(writes).length?writes:L('本輪沒有寫回項目。','This round wrote no fields.'));
}
function renderFinal(parent){
  const rows=draftRows(),delivery=deliveryOutcome();roundPicker(parent,rows,true);const row=rows.find(r=>r.round===activeRound());
  const withoutCitations=delivery.answer?.input?.citation_count===0;
  heading(parent,L('完成稿件','Completed essay'),withoutCitations?L('已交付草稿','Draft delivered'):delivery.answer?L('已交付','Delivered'):L('尚未交付','Not delivered yet'));
  if(!row){hint(parent,L('尚無已完成的稿件版本。','No completed draft version yet.'));return;}
  const delivered=delivery.answer?.input?.revisions===row.round;
  if(delivered&&withoutCitations)hint(parent,L('這份草稿沒有引用 Research 找到的來源。','This draft does not cite any sources found by Research.'));
  article(parent,delivered?delivery.answer.output:(row.trace?.output?.writes?.formatted_draft??row.run.end.output),'delivered-essay');
}
function renderWriting(parent,row){
  if(!row.run.end){
    hint(parent,L('正在撰寫本輪稿件。','Writing this round’s draft.'));
    const previous=draftRows().filter(draft=>draft.round<row.round).at(-1);
    if(previous){
      parent.append(make('h4','',L('上一版稿件','Previous draft')));
      article(parent,previous.trace?.output?.writes?.formatted_draft??visibleCitations(previous.run.end.output),'draft-preview');
    }
    return;
  }
  const draft=row.run.end.output;
  const formatted=row.trace?.output?.writes?.formatted_draft;
  if(formatted){
    article(parent,formatted,'draft-preview');
    if(!draft.includes('[[cite:'))hint(parent,L('這份草稿沒有引用 Research 找到的來源。','This draft does not cite any sources found by Research.'));
    return;
  }
  article(parent,visibleCitations(draft),'draft-preview');
  const sources=row.trace?.input?.reads?.content;
  if(!sources){
    hint(parent,L('此紀錄未保留寫作時讀取的來源。','This record did not retain the sources read by writing.'));
    return;
  }
  const cited=sources.filter(source=>draft.includes(`[[cite:${source.cite_id}]]`));
  parent.append(make('h4','',L('本輪實際引用的論文','Papers cited in this draft')));
  showSources(parent,cited,L('這份草稿沒有引用 Research 找到的來源。','This draft does not cite any sources found by Research.'));
}
function visibleCitations(draft){return draft.replace(/\[\[cite:(R[1-9]\d*)\]\]/g,'[$1]');}
renderResults=function(){
  const parent=$('#result');parent.replaceChildren();if(selected==='final'){renderFinal(parent);return;}
  const rows=nodeRows(selected),row=selected==='planner'?rows[0]:rows.find(r=>r.round===activeRound());roundPicker(parent,rows);
  heading(parent,`${labelFor(selected)} · ${versionName(row?.round??activeRound())}`,row?.run.end?.status==='complete'?t('complete'):row?.run.end?.status==='error'?t('failed'):row?t('running'):t('waiting'));
  const columns=make('div','result-columns'),context=make('aside','round-context');parent.append(columns);
  const output=section(columns,L('本輪成果','This round’s result'),'round-output');columns.append(context);
  if(selected==='planner'||selected==='generate')output.classList.add('long-preview');
  if(!row){hint(output,selected==='reflect'&&deliveryOutcome().outcome.kind==='direct'?L('修訂上限為 0，本次未執行審稿，系統直接交付初稿。','The revision limit is 0: review was skipped and the first draft was delivered directly.'):L('此節點尚無執行紀錄。','No execution record for this node yet.'));return;}
  const result=row.run.end?.output;
  if(row.run.end?.status==='error')field(output,L('執行失敗原因','Failure reason'),result);
  else if(selected==='research_plan'){
    const tools=[...new Set(toolCalls(row.run).map(call=>call.start.input?.tool))];paragraph(output,`${L('實際使用的工具','Tools actually called')}: ${tools.join('、')||L('未呼叫工具','None')}`);output.append(make('h4','',L('新增來源','New sources')));
    if(row.run.end)showSources(output,result?.sources,L('本輪未新增來源','No new sources this round'));for(const warning of result?.warnings||[])hint(output,warning);renderToolDetails(output,row.run);
  }else if(selected==='reflect'&&row.run.end){const o=roundOutcome(row.round);field(output,L('是否通過','Review approval'),o.approved?L('通過','Approved'):L('未通過','Not approved'));field(output,L('判斷理由','Reason'),o.reason||L('未提供可解析的理由','No parseable reason provided'));field(output,L('具體修訂意見','Actionable feedback'),o.feedback||L('未提供','Not provided'));
  }else if(selected==='generate')renderWriting(output,row);
  else if(row.run.end)article(output,result,'outline-preview');
  else hint(output,L('等待本輪節點完成。','Waiting for this step to finish.'));
  renderTechnical(context,row,selected);
  const error=events.find(e=>e.node==='run'&&e.status==='error');if(error)field(parent,L('流程失敗原因','Run failure'),error.output);
};
render=function(){renderGraph();renderResults();};
const originalReset=reset;reset=function(tab){finalVersion=null;originalReset(tab);};
$('#runButton').classList.add('start-highlight');
$('#questionForm').addEventListener('submit',()=>$('#runButton').classList.remove('start-highlight'),{capture:true});
changeLanguage('zh-TW');reset();
fetch('/showcase-run.json').then(response=>{if(!response.ok)throw Error('No captured run available');return response.json();}).then(data=>{if(currentRun||$('#runButton').disabled)return;loadReplay(data,{preserveForm:true});}).catch(error=>hint($('#result'),L(`預載紀錄：${error.message}。可輸入新題目執行。`,`Replay preload: ${error.message}. Enter a new topic to run.`)));
