// Run: node tests/test_log_viewer.cjs [logs/session.jsonl]
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const file = path.resolve(__dirname, '../tools/log_viewer.html');
const html = fs.readFileSync(file, 'utf8');
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
assert.equal(scripts.length, 1);
new vm.Script(scripts[0][1]); // Syntax-check the complete UI, not only the parser.
const core = /\/\* CORE_START:[\s\S]*?\*\/([\s\S]*?)\/\* CORE_END \*\//.exec(html)[1];
const context = {TextDecoder, atob};
vm.runInNewContext(core + '\nthis.api={parseLog,buildView,outputOf,toolState};', context);
const {parseLog, buildView, outputOf, toolState} = context.api;
function record(sequence, input, output, session='session') {
  return {sequence, session_id:session, request:{path:'/v1/responses',body:{input}},
    response:{status_code:200,complete:true,sse:{final_response:{output}}}};
}
const tool = {type:'function_call',name:'exec_command',call_id:'one',arguments:'{"cmd":"echo ok"}'};
const result = {type:'function_call_output',call_id:'one',output:'Process exited with code 0\nOutput:\nok'};
const a = record(1,[{role:'user',content:'<script>alert(1)</script>'}],[tool]);
const b = record(2,[result],[{type:'message',content:[{type:'output_text',text:'done'}]}]);
let view = buildView([b,a]);
assert.equal(view.requests[0].sequence,1);
assert.equal(view.tools.length,1);
assert.equal(view.tools[0].results.length,1);
assert.equal(view.tools[0].results[0].exit,0);
assert.equal(toolState(view.tools[0]).text,'退出 0');
assert.equal(view.requests[0].inputs[0].item.content,'<script>alert(1)</script>');
assert.equal(view.raw[0],b);
assert.equal(buildView([record(1,[result],[tool])]).tools[0].results.length,0);
assert.equal(buildView([a,record(2,[result],[],'different-session')]).tools[0].results.length,0);
view=buildView([a,b,record(3,[result],[])]);
assert.equal(view.tools[0].results.length,1); // repeated request history is not execution twice
const custom={type:'custom_tool_call',name:'apply_patch',call_id:'patch',input:'patch input'};
view=buildView([record(1,[],[custom]),record(2,[{type:'custom_tool_call_output',call_id:'patch',output:'rejected'}],[])]);
assert.equal(view.tools[0].args,'patch input');
assert.equal(toolState(view.tools[0]).text,'已回传 · 退出码未识别');
const chat={request:{body:{}},response:{body_base64:Buffer.from(JSON.stringify({choices:[{message:{tool_calls:[{id:'chat1',function:{name:'weather',arguments:'{}'}}]}}]})).toString('base64')}};
assert.equal(outputOf(chat).items[0].name,'weather');
assert.equal(parseLog('\uFEFF'+JSON.stringify(a)+'\n'+JSON.stringify(b)).length,2);
assert.equal(parseLog(JSON.stringify([a,b],null,2)).length,2);
assert.throws(()=>parseLog(JSON.stringify(a)+'\n{"request":'),/第 2 行/);
assert.throws(()=>parseLog('{}'),/缺少 request/);
assert.throws(()=>parseLog(''),/日志为空/);
assert(!/\.innerHTML\s*=/.test(html),'Log data must not be interpolated into HTML');
assert(!/<script[^>]+src=/.test(html),'No external scripts');
assert(html.includes("connect-src 'none'"));
console.log('PASS: UI syntax, matching, session isolation, deduplication, raw preservation, malformed input, safe text rendering');
// Exercise actual rendering and filter handlers with a minimal in-memory DOM.
// This does not claim a real-browser visual test.
class Element {
  constructor(tag='div'){this.tag=tag;this.children=[];this.dataset={};this.value='';this.checked=false;this.hidden=false;this.textContent='';this.classList={toggle(){},add(){},remove(){}};}
  append(...nodes){this.children.push(...nodes);}
  replaceChildren(...nodes){this.children=[...nodes];}
  addEventListener(){}
  click(){if(this.onclick)this.onclick();}
}
const elements=new Map();
const document={getElementById(id){if(!elements.has(id))elements.set(id,new Element());return elements.get(id);},
  createElement(tag){return new Element(tag);},createTextNode(text){return {textContent:text};}};
const ui={document,TextDecoder,atob,Option:function(text,value){this.textContent=text;this.value=value;},
  setTimeout,Blob,URL,console};
vm.runInNewContext(scripts[0][1],ui);
const testData=JSON.stringify([a,b]);
vm.runInNewContext(`DATA=buildView(parseLog(${JSON.stringify(testData)}));
  for(const r of DATA.requests)r.search=JSON.stringify(r).toLowerCase();
  $('stateFilter').value='all';filter();
  if($('nav').children.length!==2)throw new Error('Request navigation failed');
  $('stateFilter').value='calls';filter();
  if($('nav').children.length!==1)throw new Error('Tool filtering failed');
  mode='tools';switchMode();
  if($('toolView').hidden)throw new Error('Tool view failed');
  $('search').value='does-not-exist';filter();
  if(visible.length!==0)throw new Error('Search failed');`,ui);
console.log('PASS: request rendering, navigation, tool filter, tool table, empty search (DOM simulation)');
if(process.argv[2]){
  const records=parseLog(fs.readFileSync(process.argv[2],'utf8'));
  view=buildView(records);
  console.log(JSON.stringify({requests:view.requests.length,tools:view.tools.length,
    matched:view.tools.filter(t=>t.results.length).length,
    nonzero:view.tools.filter(t=>t.results.some(r=>r.exit!==null&&r.exit!==0)).length}));
}
