/**
 * History UI consumer of the ORIGINAL product.v1 contract and semantic links.
 * Runtime validation loads ../../../../packages/contracts/product.v1.schema.json.
 * These small view projections are not parallel wire DTOs. No browser-selected owner.
 */
import type { SendRequest, Answer } from '../mock/transport';
import { conformsToProductV1 } from './product-validation.ts';

export type ConversationView = { id:string; title:string|null; state:string; pinnedAt?:string|null };
export type ConversationSidebar = {title:string|null;folderId:string|null;pinnedAt:string|null};
export type ConversationListView = 'active'|'archived';
export type SidebarMutation = {action:'pin'|'archive';value:boolean}|{action:'rename';value:string}|{action:'move';value:string|null};
export type MessageView = { id:string; conversationId:string; role:'user'|'assistant'; text:string; answerId:string|null };
export type AnswerView = { id:string; conversationId:string; messageId:string; payload:Answer };
export type HistoryPage<T> = { items:T[]; next:string|null; more:boolean; owner:string };
export type MessagePage = HistoryPage<MessageView> & { answers:AnswerView[]; liveAnswers:Record<string,StagingLiveResult>; conversationId:string; sidebar?:ConversationSidebar };
export type CreateOperation = { kind:'create_conversation_request'; contract_version:'product.v1'; client_conversation_id:string; idempotency_key:string; title:string|null };
export type PendingSend = { request:SendRequest; phase:'sending'|'unknown'|'unconfirmed'|'persisted'|'conflict'|'unauthorized'; messageId:string|null; serverId:string|null };
export type HistoryStatus = 'not_found'|'persisted'|'attempt_pending'|'attempt_unknown'|'answer_committed'|'failed'|'cancelled';
export type EnginePreflightState='NOT_STARTED'|'NOT_RECORDED'|'QUEUED'|'RUNNING'|
  'CONTEXT_READY'|'FAILED'|'UNKNOWN';
export type EngineStatus=Readonly<{state:EnginePreflightState;productStatus:HistoryStatus;
  attemptId:string|null;attemptTraceId:string|null;top10Count:number|null;
  generationCalls:number|null;questionHashMatches:boolean|null}>;
export type RetrievedRow=Readonly<{position:number;chunkId:string;sourceId:string|null;
  chunkMatch:'PASS';sourceValidation:'UNVERIFIED';
  locatorValidation:'PENDING_STRUCTURE';verifiedLocators:readonly []}>;
export type RetrievedSources=Readonly<{attemptId:string|null;attemptTraceId:string|null;
  retrievalState:'NOT_AVAILABLE'|'PARTIAL_UNVERIFIED'|'EVIDENCE_INVALID'|'EVIDENCE_NOT_AVAILABLE';
  generationCalls:0|null;rows:readonly RetrievedRow[]}>;

type Wire = Record<string,unknown>;
export type DailyQuota={limit:number;remaining:number}|{limit:null;remaining:null};

function validateQuota(value:unknown):DailyQuota {
  const q=object(value);
  if(q.limit===null&&q.remaining===null)return {limit:null,remaining:null};
  if(typeof q.limit==='number'&&Number.isSafeInteger(q.limit)&&q.limit>0&&
     typeof q.remaining==='number'&&Number.isSafeInteger(q.remaining)&&q.remaining>=0&&q.remaining<=q.limit)
    return {limit:q.limit,remaining:q.remaining};
  return invalid();
}

export async function dailyQuota():Promise<DailyQuota>{
  return validateQuota(await api('daily-quota'));
}


export type ChatErrorCode = 'TIMEOUT'|'UNUSABLE_RESPONSE'|'TEMPORARY_UNAVAILABLE'|
  'NETWORK_OFFLINE'|'QUOTA_OR_SESSION_EXPIRED'|'NOT_IN_SOURCES';
type FailureReason = 'unauthorized'|'conflict'|'invalid'|'unusable'|'unavailable'|'unknown'|'busy'|'quota'|'offline'|'timeout';

export class HistoryFailure extends Error {
  readonly status:number;
  readonly reason:FailureReason;
  readonly dailyQuota?:DailyQuota;
  readonly retryAfterSeconds?:number;
  readonly monthlyUsage?:BillingUsage;
  constructor(status:number,reason:FailureReason,dailyQuota?:DailyQuota,retryAfterSeconds?:number,monthlyUsage?:BillingUsage) {
    super(reason);this.status=status;this.reason=reason;this.dailyQuota=dailyQuota;this.retryAfterSeconds=retryAfterSeconds;this.monthlyUsage=monthlyUsage;
  }
}
function invalid():never{throw new HistoryFailure(0,'invalid');}
function doc(v:unknown,kind:string):Wire {
  if(!conformsToProductV1(v,kind))invalid();
  return v as Wire;
}
function object(v:unknown):Wire{
  if(v===null||typeof v!=='object'||Array.isArray(v))invalid();
  return v as Wire;
}
function text(v:unknown):string{
  if(typeof v!=='string'||!v)invalid();
  return v;
}
function maybeText(v:unknown):string|null{
  return v===null?null:text(v);
}
function list(v:unknown):Wire[]{
  if(!Array.isArray(v))invalid();
  return v.map(object);
}
function unique(values:string[]):void{
  if(new Set(values).size!==values.length)invalid();
}
function timestampMicros(value:string):number{
  // PostgreSQL timestamps have microsecond precision. Date.parse() truncates
  // fractional seconds to milliseconds, which silently destroys the actual
  // SQL (created_at,id) sort order for rapid consecutive History messages.
  // This is critical for cursor pages of 31+ messages and real owner reads.
  const millis=Date.parse(value);
  const fractional=/\.(\d+)(?:Z|[+-]\d\d:\d\d)$/i.exec(value)?.[1]??'';
  if(!Number.isFinite(millis)||
     (fractional.length>6&&/[1-9]/.test(fractional.slice(6))))invalid();
  const submillis=Number(fractional.padEnd(6,'0').slice(3,6));
  const micros=millis*1000+submillis;
  if(!Number.isSafeInteger(micros))invalid();
  return micros;
}
function pagination(o:Wire,requestedLimit:number,numberOfItems:number):{next:string|null;more:boolean}{
  const p=object(o.page);
  if(p.limit!==requestedLimit||numberOfItems>requestedLimit)invalid();
  // The actual shared JSON Schema enforces both directions of cursor/has_more.
  return {next:maybeText(p.next_cursor),more:p.has_more as boolean};
}
function ensureAnswerRelations(answer:Answer):void{
  const claims=new Map(answer.claims.map(c=>[c.claim_id,c]));
  const citations=new Map(answer.citations.map(c=>[c.citation_id,c]));
  if(claims.size!==answer.claims.length||citations.size!==answer.citations.length)invalid();
  for(const claim of answer.claims){
    for(const id of claim.citation_ids)
      if(!citations.has(id)||!citations.get(id)!.claim_ids.includes(claim.claim_id))invalid();
  }
  for(const cite of answer.citations){
    for(const id of cite.claim_ids)
      if(!claims.has(id)||!claims.get(id)!.citation_ids.includes(cite.citation_id))invalid();
  }
  if(answer.provenance.origin==='SYNTHETIC'&&answer.citations.some(c=>
    c.source.resolution_status==='verified'||c.source.attribution_status==='verified'||
    (c.source.display_title!==null&&c.source.display_title!==undefined&&
      c.source.display_title_origin!=='SYNTHETIC')))invalid();
  if(answer.outcome==='error'&&object((answer as unknown as Wire).error).category!=='technical')invalid();
  if(answer.outcome==='partial'&&answer.answer_text===null)invalid();
  if((answer.outcome==='unknown'||answer.outcome==='cancelled')&&answer.claims.length)invalid();
}
function validatedAnswer(raw:unknown):Answer {
  const value=doc(raw,'answer') as unknown as Answer;
  ensureAnswerRelations(value);
  return value;
}
export function newSend(question:string,originalId:string|null):SendRequest {
  return {kind:'send_message_request',contract_version:'product.v1',requested_conversation_id:originalId,
    client_message_id:'uih_'+crypto.randomUUID().replaceAll('-',''),question,
    idempotency_key:'key_'+crypto.randomUUID().replaceAll('-','')};
}
export function newCreate(title:string|null):CreateOperation {
  return {kind:'create_conversation_request',contract_version:'product.v1',
    client_conversation_id:'uih_'+crypto.randomUUID().replaceAll('-',''),
    idempotency_key:'key_'+crypto.randomUUID().replaceAll('-',''),title};
}
export function mergeUnique<T>(left:T[],right:T[],key:(value:T)=>string):T[]{
  const ids=new Set(left.map(key));
  return [...left,...right.filter(value=>{const id=key(value);if(ids.has(id))return false;ids.add(id);return true;})];
}
export async function api(path:string, method:'GET'|'POST'|'PUT'|'PATCH'='GET',payload?:unknown,signal?:AbortSignal,csrf?:string):Promise<unknown>{
  return requestChatJson('/api/history/'+path,{method,cache:'no-store',credentials:'same-origin',
    ...(method==='PUT'?{keepalive:true}:{}),
    headers:payload===undefined?undefined:{'Content-Type':'application/json',...(csrf?{'X-CSRF-Token':csrf}:{})},
    body:payload===undefined?undefined:JSON.stringify(payload)},method==='GET'?8_000:240_000,signal);
}

export async function requestChatJson(url:string, options:RequestInit, timeoutMs:number, signal?:AbortSignal):Promise<unknown>{
  const timeout=AbortSignal.timeout(timeoutMs);
  const method=options.method??'GET';
  let response:Response;
  try{
    response=await fetch(url,{...options,signal:signal?AbortSignal.any([signal,timeout]):timeout});
  }catch(error){
    const transportLost=typeof navigator!=='undefined'&&
      (navigator.onLine===false||(error instanceof TypeError&&!signal?.aborted));
    throw new HistoryFailure(0,timeout.aborted?'timeout':transportLost?'offline':'unknown');
  }
  if(!response.ok){
    if(response.status===401||(method==='GET'&&response.status===403))
      throw new HistoryFailure(response.status,'unauthorized');
    if(method==='POST'&&response.status===429){
      const body=object(await response.json().catch(()=>null));
      if(body.code==='PLAN_QUOTA_EXCEEDED'){
        throw new HistoryFailure(429,'quota',undefined,undefined,validateBillingUsage(body.usage));
      }
      if(body.code!=='DAILY_QUOTA_EXCEEDED')return invalid();
      throw new HistoryFailure(429,'quota',validateQuota(body.daily_quota));
    }
    if(response.status===409)throw new HistoryFailure(409,'conflict');
    if(method==='POST'&&response.status===503){
      const body:unknown=await response.json().catch(()=>null);
      if(conformsToProductV1(body,'error_response')&&
         (body as {error:{code:string}}).error.code==='ENGINE_BUSY'){
        const retryAfter=response.headers.get('Retry-After');
        throw new HistoryFailure(503,'busy',undefined,
          retryAfter&&/^[1-9][0-9]{0,3}$/.test(retryAfter)&&Number(retryAfter)<=3600?Number(retryAfter):undefined);
      }
    }
    const code=response.headers.get('X-Chat-Error-Code');
    if(response.status===504||code==='TIMEOUT')throw new HistoryFailure(response.status,'timeout');
    if(code==='UNUSABLE_RESPONSE')throw new HistoryFailure(response.status,'unusable');
    if(code==='TEMPORARY_UNAVAILABLE')throw new HistoryFailure(response.status,'unavailable');
    throw new HistoryFailure(response.status,response.status>=500?'unavailable':'invalid');
  }
  try{return await response.json();}
  catch(error){
    const offline=typeof navigator!=='undefined'&&(navigator.onLine===false||(error instanceof TypeError&&!signal?.aborted));
    throw new HistoryFailure(0,timeout.aborted?'timeout':offline?'offline':error instanceof SyntaxError?'invalid':'unknown');
  }
}
export async function retryHistoryRead<T>(
  read:()=>Promise<T>, current:()=>boolean,
  pause:(ms:number)=>Promise<void>=ms=>new Promise(resolve=>setTimeout(resolve,ms)),
):Promise<T>{
  for(const ms of [500,1500]){
    try{return await read();}
    catch(error){
      if(!(error instanceof HistoryFailure&&['unknown','unavailable'].includes(error.reason))||!current())
        throw error;
      await pause(ms);
      if(!current())throw error;
    }
  }
  return read();
}
function params(input:Record<string,string|number|null>):string{
  const q=new URLSearchParams();
  for(const [k,v] of Object.entries(input)) if(v!==null)q.set(k,String(v));
  return q.toString();
}
export async function softDeleteConversation(id:string,csrf:string):Promise<void>{
  if(!/^[A-Za-z0-9_-]{1,64}$/.test(id))invalid();
  let response:Response;
  try{
    response=await fetch('/api/history/conversations/'+id+'/soft-delete',{
      method:'POST',credentials:'same-origin',cache:'no-store',
      headers:{'X-CSRF-Token':csrf},signal:AbortSignal.timeout(10_000),
    });
  }catch{throw new HistoryFailure(0,'unknown');}
  if(response.status===401)throw new HistoryFailure(401,'unauthorized');
  if(response.status===404)throw new HistoryFailure(404,'unknown');
  if(!response.ok)throw new HistoryFailure(response.status,'unknown');
  const doc=await response.json().catch(()=>null);
  if(!doc||typeof doc.deleted_at!=='string'||!Number.isFinite(Date.parse(doc.deleted_at)))invalid();
}

export async function updateConversationSidebar(id:string,mutation:SidebarMutation,csrf:string):Promise<void>{
  if(!/^[A-Za-z0-9_-]{1,64}$/.test(id))invalid();
  let response:Response;
  try{
    response=await fetch('/api/history/conversations/'+id+'/sidebar',{
      method:'POST',credentials:'same-origin',cache:'no-store',signal:AbortSignal.timeout(10_000),
      headers:{'X-CSRF-Token':csrf,'Content-Type':'application/json'},body:JSON.stringify(mutation),
    });
  }catch{throw new HistoryFailure(0,'unknown');}
  if(response.status===401)throw new HistoryFailure(401,'unauthorized');
  if(!response.ok)throw new HistoryFailure(response.status,'unknown');
  if((await response.json().catch(()=>null))?.updated!==true)invalid();
}

export type Folder = {id:string;name:string;activeCount:number};
export type FolderMutation = {action:'create';name:string}|{action:'rename';id:string;name:string}|{action:'delete';id:string};

export async function folders():Promise<{owner:string;items:Folder[]}>{
  const result=object(await api('folders'));
  const items=list(result.items).map(value=>{
    const row=object(value),id=text(row.id),name=text(row.name),count=row.active_count;
    if(!/^[0-9a-f]{32}$/.test(id)||!name.trim()||[...name].length>120||
       typeof count!=='number'||!Number.isSafeInteger(count)||count<0)invalid();
    return {id,name,activeCount:count as number};
  });
  unique(items.map(item=>item.id));
  return {owner:text(result.owner_user_id),items};
}

export async function updateFolder(mutation:FolderMutation,csrf:string):Promise<void>{
  let response:Response;
  try{
    response=await fetch('/api/history/folders',{
      method:'POST',credentials:'same-origin',cache:'no-store',signal:AbortSignal.timeout(10_000),
      headers:{'X-CSRF-Token':csrf,'Content-Type':'application/json'},body:JSON.stringify(mutation),
    });
  }catch{throw new HistoryFailure(0,'unknown');}
  if(response.status===401)throw new HistoryFailure(401,'unauthorized');
  if(response.status===409)throw new HistoryFailure(409,'conflict');
  if(!response.ok)throw new HistoryFailure(response.status,'unknown');
}

export async function conversations(limit=20,cursor:string|null=null,view:ConversationListView|null=null,folder:string|null=null):
  Promise<HistoryPage<ConversationView>>{
  const {sidebar,...base}=object(await api('conversations?'+params({limit,cursor,view,folder})));
  if(sidebar!==undefined&&!view)invalid();
  const metadata=sidebar===undefined?null:object(sidebar);
  const o=doc(base,'conversation_page');
  const owner=text(o.scope_user_id);
  const raw=list(o.items),seen:string[]=[];
  const items=raw.map(v=>{
    const c=doc(v,'conversation');
    if(c.owner_user_id!==owner||c.state!=='active')invalid();
    seen.push(text(c.conversation_id));
    const id=text(c.conversation_id);
    const item:ConversationView={id,title:maybeText(c.title),state:text(c.state)};
    if(metadata){
      if(!Object.hasOwn(metadata,id))invalid();
      const meta=object(metadata[id]);
      if(Object.keys(meta).length!==1||!Object.hasOwn(meta,'pinned_at'))invalid();
      item.pinnedAt=maybeText(meta.pinned_at);
    }
    return item;
  });
  unique(seen);
  // Cross-document pagination semantics: owner, size, newest-first ordering.
  if(metadata&&Object.keys(metadata).length!==items.length)invalid();
  const order=raw.map((v,i)=>[
    items[i].pinnedAt?timestampMicros(items[i].pinnedAt!):-Infinity,
    timestampMicros(text(v.created_at)),text(v.conversation_id),
  ] as const);
  for(let i=1;i<order.length;i++)
    if(order[i-1][0]<order[i][0]||
       (order[i-1][0]===order[i][0]&&(order[i-1][1]<order[i][1]||
        (order[i-1][1]===order[i][1]&&order[i-1][2]<order[i][2]))))invalid();
  return {...pagination(o,limit,items.length),items,owner};
}
export async function messages(conversationId:string,limit=2,cursor:string|null=null):Promise<MessagePage>{
  const {staging_live_answers,conversation_sidebar,...page}=object(await api('conversations/'+encodeURIComponent(conversationId)+'/messages?'+
    params({limit,cursor})));
  const o=doc(page,'conversation_messages_page');
  const owner=text(o.owner_user_id);
  if(o.conversation_id!==conversationId)invalid();
  const raw=list(o.items);
  const items=raw.map(v=>{
    const m=doc(v,'message');
    if(m.owner_user_id!==owner||m.conversation_id!==conversationId)invalid();
    if(m.role==='user'&&m.answer_id!==null)invalid();
    if(m.role==='assistant'&&m.answer_id===null)invalid();
    return {id:text(m.message_id),conversationId,role:m.role as 'user'|'assistant',
      text:text(m.text),answerId:maybeText(m.answer_id)};
  });
  unique(items.map(x=>x.id));
  const order=raw.map(v=>[timestampMicros(text(v.created_at)),text(v.message_id)] as const);
  for(let i=1;i<order.length;i++)
    if(order[i-1][0]>order[i][0]||
       (order[i-1][0]===order[i][0]&&order[i-1][1]>order[i][1]))invalid();
  const assistants=items.filter(x=>x.role==='assistant');
  unique(assistants.map(x=>x.answerId!));
  const byAnswer=new Map(assistants.map(x=>[x.answerId!,x.id]));
  const answers=list(o.answers).map(v=>{
    const a=validatedAnswer(v);
    if(a.conversation_id!==conversationId||byAnswer.get(a.answer_id)!==a.message_id)invalid();
    return {id:a.answer_id,conversationId,messageId:a.message_id,payload:a};
  });
  unique(answers.map(x=>x.id));
  // Exact page coverage: no missing, orphaned, duplicate or unrelated Answer.
  if(answers.length!==assistants.length)invalid();
  const visibleQuestions=new Set(items.filter(x=>x.role==='user').map(x=>x.id));
  const liveAnswers:Record<string,StagingLiveResult>=Object.create(null);
  if(staging_live_answers!==undefined){
    for(const [id,value] of Object.entries(object(staging_live_answers))){
      const result=liveResult(value);
      if(!visibleQuestions.has(id)||result.state==='PENDING')invalid();
      liveAnswers[id]=result;
    }
  }
  let sidebar:ConversationSidebar|undefined;
  if(conversation_sidebar!==undefined){
    const value=object(conversation_sidebar);
    const folderId=maybeText(value.folder_id);
    if(folderId!==null&&!/^[0-9a-f]{32}$/.test(folderId))invalid();
    sidebar={title:maybeText(value.title),folderId,pinnedAt:maybeText(value.pinned_at)};
  }
  return {...pagination(o,limit,items.length),items,answers,liveAnswers,conversationId,owner,sidebar};
}
export async function createConversation(original:CreateOperation,folder?:{id:string;csrf:string}):Promise<string>{
  const path=folder?'conversations?'+params({folder:folder.id}):'conversations';
  const o=doc(await api(path,'POST',original,undefined,folder?.csrf),'create_conversation_receipt');
  if(o.client_conversation_id!==original.client_conversation_id||
     o.idempotency_key!==original.idempotency_key)invalid();
  const c=doc(o.conversation,'conversation');
  if(c.owner_user_id!==o.owner_user_id||c.state!=='active'||c.title!==original.title)invalid();
  return text(c.conversation_id);
}
function acceptedReceipt(payload:unknown, original:SendRequest):{id:string;messageId:string}{
  const o=doc(payload,'send_message_receipt');
  if(o.requested_conversation_id!==original.requested_conversation_id||
     o.client_message_id!==original.client_message_id||
     o.idempotency_key!==original.idempotency_key)invalid();
  if(o.disposition==='conflict')throw new HistoryFailure(409,'conflict');
  if(o.disposition!=='created'&&o.disposition!=='replayed')invalid();
  if(original.requested_conversation_id!==null&&
     o.resolved_conversation_id!==original.requested_conversation_id)invalid();
  return {id:text(o.resolved_conversation_id),messageId:text(o.message_id)};
}
export async function sendMessage(original:SendRequest,signal?:AbortSignal,retryMessage?:string):Promise<{id:string;messageId:string}>{
  if(retryMessage&&!/^[A-Za-z0-9_-]{1,64}$/.test(retryMessage))invalid();
  const receipt=acceptedReceipt(await api('messages'+(retryMessage?'?retry='+retryMessage:''),'POST',original,signal),original);
  if(retryMessage&&receipt.messageId!==retryMessage)invalid();
  return receipt;
}
/** Poll is a GET of the original opaque correlators; it must not need the
 * question or accept a newly created Send payload after refresh. */
export type StatusCorrelation=Pick<SendRequest,
  'requested_conversation_id'|'client_message_id'|'idempotency_key'>;
export async function cancelMessage(original:StatusCorrelation,csrf:string):Promise<string|null>{
  const query=params({
    requested_conversation_id:original.requested_conversation_id??'',
    client_message_id:original.client_message_id,idempotency_key:original.idempotency_key
  });
  const response=await fetch('/api/history/message-requests/cancel?'+query,{
    method:'POST',credentials:'same-origin',cache:'no-store',
    headers:{'X-CSRF-Token':csrf},signal:AbortSignal.timeout(8_000),
  });
  if(response.status===404)return null;
  if(!response.ok)throw new HistoryFailure(response.status,'unavailable');
  const doc=await response.json();
  return text(doc.message_id);
}
export type CoachCard=Readonly<{kind:'navigate';target:'profile'|'assessment'|'actions';title:string}>;

export function decodeCoachCards(value:unknown):CoachCard[]{
  if(!Array.isArray(value)||value.length>4)return [];
  return value.flatMap((item:unknown)=>{
    if(!item||typeof item!=='object'||Array.isArray(item))return [];
    const {kind,target,title}=item as Record<string,unknown>;
    return kind==='navigate'&&(target==='profile'||target==='assessment'||target==='actions')&&
      typeof title==='string'&&title.trim()&&[...title].length<=120&&
      !/[\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]/u.test(title)?
      [{kind,target,title:title.trim()}]:[];
  });
}

export type ChatUiCard=
  | {kind:'financial_health';origin:'profile'|'message';dti?:number|null;savings_rate?:number|null;
      emergency_coverage_months?:number|null;score?:number;status?:'سبز'|'زرد'|'قرمز';savings_shortfall_toman?:string}
  | {kind:'capability_ladder';current:string;next:string|null;focus:string}
  | {kind:'action_30d';title:string;category:'budget'|'debt'|'savings'|'emergency'|'planning'}
  | {kind:'purchase_filter_card';annual_rate_pct:number}
  | {kind:'investment_charter_card'}
  | {kind:'three_funds_card';progress_pct:number|null;is_emergency_complete:boolean|null;
      rates_pct:{emergency:number;savings:number;giving:number}|null};

export function decodeChatUiCards(input:unknown):ChatUiCard[]{
  if(!Array.isArray(input)||input.length>3)return [];
  const cards:ChatUiCard[]=[];
  const kinds=new Set<string>();
  const text=(value:unknown,max:number):value is string=>typeof value==='string'&&
    value.trim().length>0&&[...value].length<=max&&!/[\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]/u.test(value);
  for(const item of input){
    if(!item||typeof item!=='object'||Array.isArray(item))continue;
    const value=item as Record<string,unknown>;
    const kind=value.kind;
    if(typeof kind!=='string'||kinds.has(kind))continue;
    const only=(keys:string[])=>Object.keys(value).every(key=>key==='kind'||keys.includes(key));
    if(kind==='financial_health'){
      const ratios=['dti','savings_rate','emergency_coverage_months'];
      if(!only(['origin',...ratios,'score','status','savings_shortfall_toman'])||
         (value.origin!=='profile'&&value.origin!=='message')||
         ![...ratios,'score','status'].some(key=>value[key]!=null)||
         !ratios.every(key=>value[key]===undefined||value[key]===null||
           typeof value[key]==='number'&&Number.isFinite(value[key]))||
         (value.score!==undefined&&(typeof value.score!=='number'||!Number.isInteger(value.score)||value.score<0||value.score>100))||
         (value.status!==undefined&&value.status!=='سبز'&&value.status!=='زرد'&&value.status!=='قرمز')||
         (value.savings_shortfall_toman!==undefined&&
           (typeof value.savings_shortfall_toman!=='string'||!/^[1-9][0-9]{0,20}$/.test(value.savings_shortfall_toman))))
        continue;
      cards.push(value as ChatUiCard);
    }else if(kind==='capability_ladder'){
      if(!only(['current','next','focus'])||!text(value.current,80)||
         (value.next!==null&&!text(value.next,80))||!text(value.focus,160))continue;
      cards.push({kind,current:value.current,next:value.next,focus:value.focus});
    }else if(kind==='action_30d'){
      const category=value.category;
      if(!only(['title','category'])||!text(value.title,160)||
         (category!=='budget'&&category!=='debt'&&category!=='savings'&&category!=='emergency'&&category!=='planning'))continue;
      cards.push({kind,title:value.title,category});
    }else if(kind==='purchase_filter_card'||kind==='investment_charter_card'||kind==='three_funds_card'){
      const pct=(input:unknown):input is number=>typeof input==='number'&&Number.isFinite(input)&&input>=0&&input<=100;
      if(kind==='purchase_filter_card'&&(!only(['annual_rate_pct'])||!pct(value.annual_rate_pct)))continue;
      if(kind==='investment_charter_card'&&!only([]))continue;
      if(kind==='three_funds_card'){
        const rates=value.rates_pct;
        if(!only(['progress_pct','is_emergency_complete','rates_pct'])||
          value.progress_pct!==null&&!pct(value.progress_pct)||
          value.is_emergency_complete!==null&&typeof value.is_emergency_complete!=='boolean'||
          rates!==null&&(!rates||typeof rates!=='object'||Array.isArray(rates)||
            Object.keys(rates).length!==3||
            !['emergency','savings','giving'].every(key=>pct((rates as Record<string,unknown>)[key]))))continue;
      }
      cards.push(value as ChatUiCard);
    }else continue;
    kinds.add(kind);
  }
  return cards;
}

export type StagingLiveResult=Readonly<{
  state:'PENDING'|'READY'|'UNKNOWN'|'REVIEW_REQUIRED'|'CANCELLED';
  outcome:'ANSWER'|'NO_ANSWER'|'CLARIFICATION'|'CONVERSATIONAL'|null;
  reply?:string;
  cards?:readonly CoachCard[];
  ui_cards?:readonly ChatUiCard[];
  answer_markdown?:string;
  error_code?:ChatErrorCode;
  failure?:'TIMEOUT'|'PROVIDER_UNAVAILABLE'|'TECHNICAL_ERROR'|'NO_USABLE_RESPONSE';
  claims:ReadonlyArray<Readonly<{text:string;quote:string;chunk_id:string}>>;
}>;
export async function recoverLiveResult(original:StatusCorrelation,attemptId:string,
  traceId:string|null,signal?:AbortSignal):Promise<StagingLiveResult>{
  const value=await api('message-requests/live-result?'+params({
    requested_conversation_id:original.requested_conversation_id??'',
    client_message_id:original.client_message_id,idempotency_key:original.idempotency_key
  }),'GET',undefined,signal);
  if(!value||typeof value!=='object')return invalid();
  const o=value as Record<string,unknown>;
  if(o.kind!=='arvan_staging_live_result'||o.contract_version!=='staging.arvan_live_result.v1'||
     o.attempt_id!==attemptId||
     o.attempt_trace_id!==traceId||!Array.isArray(o.claims))return invalid();
  return liveResult(o);
}
function liveResult(value:unknown):StagingLiveResult{
  const o=object(value);
  if(!Array.isArray(o.claims))return invalid();
  const {state,outcome,claims}=o;
  if(state==='READY'){
    const cards=decodeCoachCards(o.cards);
    const ui_cards=decodeChatUiCards(o.ui_cards);
    const cardChannel={...(cards.length?{cards}:{}),...(ui_cards.length?{ui_cards}:{})};
    if(o.failure!==undefined)return invalid();
    if((outcome==='CONVERSATIONAL'||outcome==='CLARIFICATION')&&
       claims.length===0&&typeof o.reply==='string'&&
       o.reply.trim().length>0&&o.reply.length<=800)return {state,outcome,claims:[],reply:o.reply,...cardChannel};
    if(outcome==='NO_ANSWER'&&claims.length===0)return {state,outcome,claims:[],...cardChannel,
      ...(o.error_code==='NOT_IN_SOURCES'?{error_code:o.error_code}:{})};
    if(outcome!=='ANSWER'||claims.length<1||claims.length>10)return invalid();
    const markdown=o.answer_markdown;
    if(markdown!==undefined&&(typeof markdown!=='string'||!markdown.trim()||
       [...markdown].length>23000))return invalid();
    return {state,outcome,...cardChannel,...(markdown===undefined?{}:{answer_markdown:markdown}),claims:claims.map(claim=>{
      if(!claim||typeof claim!=='object'||Array.isArray(claim))return invalid();
      const bounded=(key:string,max:number)=>{
        const value=claim[key];
        if(typeof value!=='string'||!value.trim()||[...value].length>max)return invalid();
        return value;
      };
      return {text:bounded('text',2000),quote:bounded('quote',2000),chunk_id:bounded('chunk_id',256)};
    })};
  }
  if((state!=='PENDING'&&state!=='UNKNOWN'&&state!=='REVIEW_REQUIRED'&&state!=='CANCELLED')||
     outcome!==null||claims.length!==0)return invalid();
  if(o.failure!==undefined){
    if(state==='REVIEW_REQUIRED'&&o.failure==='NO_USABLE_RESPONSE')
      return {state,outcome,claims:[],failure:o.failure,
        ...(o.error_code==='UNUSABLE_RESPONSE'?{error_code:o.error_code}:{})};
    if(state!=='UNKNOWN'||(o.failure!=='TIMEOUT'&&o.failure!=='PROVIDER_UNAVAILABLE'&&
      o.failure!=='TECHNICAL_ERROR'))return invalid();
    const code=o.failure==='TIMEOUT'?'TIMEOUT':'TEMPORARY_UNAVAILABLE';
    return {state,outcome,claims:[],failure:o.failure,...(o.error_code===code?{error_code:code}:{})};
  }
  return {state,outcome,claims:[]};
}
export async function recoverStatus(original:StatusCorrelation,signal?:AbortSignal):Promise<{
  status:HistoryStatus;id:string|null;messageId:string|null;answer:Answer|null;
  attemptId:string|null;attemptRequestId:string|null;attemptTraceId:string|null
}>{
  let response:unknown;
  try{response=await api('message-requests/status?'+params({
    requested_conversation_id:original.requested_conversation_id??'',
    client_message_id:original.client_message_id,idempotency_key:original.idempotency_key
  }),'GET',undefined,signal);}catch(e){
    if(e instanceof HistoryFailure&&e.status===404)return {status:'not_found',id:null,messageId:null,answer:null,
      attemptId:null,attemptRequestId:null,attemptTraceId:null};
    throw e;
  }
  const o=doc(response,'message_request_status');
  if(o.requested_conversation_id!==original.requested_conversation_id||
     o.client_message_id!==original.client_message_id||
     o.idempotency_key!==original.idempotency_key)invalid();
  // Full enum and required/null T1/T2/T3 constraints come from product.v1.
  const status=o.status as HistoryStatus;
  const id=maybeText(o.resolved_conversation_id);
  const messageId=maybeText(o.message_id);
  if(id!==null&&original.requested_conversation_id!==null&&
     id!==original.requested_conversation_id)invalid();
  const answer=o.answer===null?null:validatedAnswer(o.answer);
  if(status==='answer_committed'){
    if(!answer||!id||!messageId||answer.answer_id!==o.answer_id||
       answer.answer_id!==o.reserved_answer_id||
       answer.conversation_id!==id||
       answer.message_id===messageId|| // messageId is USER's persisted T1 message.
       answer.request_id!==o.attempt_request_id||
       answer.trace_id!==o.attempt_trace_id||
       answer.state==='unknown'||answer.state==='cancelled')invalid();
  }
  // The current status poll's request_id/trace_id are NOT the historical T2
  // attempt trace. Only the T2 attempt fields may link a committed Answer.
  return {status,id,messageId,answer,
    attemptId:maybeText(o.attempt_id),attemptRequestId:maybeText(o.attempt_request_id),
    attemptTraceId:maybeText(o.attempt_trace_id)};
}
/** API #53 technical GET. It is NOT a product.v1 Answer or a citation.
 * Only the original three correlators are transmitted; no POST or question.
 * Cross-check attempt identity against the independently authenticated Product
 * Status when both reads expose one. Server status is trusted only via BFF.
 */
export async function recoverEngineStatus(original:StatusCorrelation):Promise<EngineStatus|null>{
  const query=params({requested_conversation_id:original.requested_conversation_id??'',
    client_message_id:original.client_message_id,idempotency_key:original.idempotency_key});
  let raw:unknown;
  try{raw=await api('message-requests/engine-status?'+query);}
  catch(e){if(e instanceof HistoryFailure&&e.status===404)return null;throw e;}
  const o=object(raw);
  const fields=['kind','contract_version','request_id','trace_id',
    'attempt_id','attempt_trace_id','product_status','preflight_state',
    'question_sha256_matches','top10_count','generation_calls',
    'dispatch_performed','answer'];
  if(Object.keys(o).sort().join('|')!==fields.sort().join('|')||
     o.kind!=='no_dispatch_execution_status'||
     o.contract_version!=='api.no_dispatch_status.v1'||
     o.dispatch_performed!==false||o.answer!==null)invalid();
  text(o.request_id);text(o.trace_id);
  const attemptId=maybeText(o.attempt_id),attemptTraceId=maybeText(o.attempt_trace_id);
  if(attemptId!==null&&!/^[a-f0-9]{32}$/.test(attemptId))invalid();
  if((attemptId===null)!==(attemptTraceId===null))invalid();
  const statuses:HistoryStatus[]=['not_found','persisted','attempt_pending',
    'attempt_unknown','answer_committed','failed','cancelled'];
  const states:EnginePreflightState[]=['NOT_STARTED','NOT_RECORDED','QUEUED',
    'RUNNING','CONTEXT_READY','FAILED','UNKNOWN'];
  if(!statuses.includes(o.product_status as HistoryStatus)||
     !states.includes(o.preflight_state as EnginePreflightState))invalid();
  if(o.question_sha256_matches!==null&&typeof o.question_sha256_matches!=='boolean')invalid();
  const metric=(v:unknown)=>v===null?null:
    Number.isSafeInteger(v)&&Number(v)>=0?Number(v):invalid();
  const top10Count=metric(o.top10_count),generationCalls=metric(o.generation_calls);
  if(o.preflight_state==='CONTEXT_READY'&&
     (top10Count!==10||generationCalls!==0||o.question_sha256_matches!==true))
    invalid();
  if(o.preflight_state==='NOT_STARTED'&&attemptId!==null)invalid();
  return {state:o.preflight_state as EnginePreflightState,
    productStatus:o.product_status as HistoryStatus,attemptId,attemptTraceId,
    top10Count,generationCalls,
    questionHashMatches:o.question_sha256_matches as boolean|null};
}
/** Distinct C018 retrieval observations, NEVER product.v1 citations or LIVE_VERIFIED.
 * GET uses original signed correlators and must not execute C018 or POST again.
 */
export async function recoverRetrievedSources(original:StatusCorrelation):Promise<RetrievedSources|null>{
  const query=params({requested_conversation_id:original.requested_conversation_id??'',
    client_message_id:original.client_message_id,idempotency_key:original.idempotency_key});
  let raw:unknown;
  try{raw=await api('message-requests/retrieved-sources?'+query);}
  catch(e){if(e instanceof HistoryFailure&&e.status===404)return null;throw e;}
  const o=object(raw);
  const fields=['kind','contract_version','attempt_id','attempt_trace_id',
    'retrieval_state','engine_sha256','chunks_sha256','generation_calls','rows'];
  if(Object.keys(o).sort().join('|')!==fields.sort().join('|')||
     o.kind!=='retrieved_sources'||o.contract_version!=='api.retrieved_sources.v1'||
     o.engine_sha256!=='93233bfdf25e40684fd9120b82ec19c217695fdb632ed4a1f7d2bb2a3abcb17d'||
     o.chunks_sha256!=='3891c4ecad9332ba753cd605bbccd99da9d063f64934a30ee39e495349cffb50')invalid();
  const attemptId=maybeText(o.attempt_id),attemptTraceId=maybeText(o.attempt_trace_id);
  if((attemptId===null)!==(attemptTraceId===null)||
     (attemptId!==null&&!/^[0-9a-f]{32}$/.test(attemptId))||
     (attemptTraceId!==null&&!/^[0-9a-f]{32}$/.test(attemptTraceId)))invalid();
  const states=['NOT_AVAILABLE','PARTIAL_UNVERIFIED','EVIDENCE_INVALID',
    'EVIDENCE_NOT_AVAILABLE'] as const;
  if(!states.includes(o.retrieval_state as typeof states[number])||
     (o.generation_calls!==0&&o.generation_calls!==null)||
     !Array.isArray(o.rows)||o.rows.length>10)invalid();
  const rows:RetrievedRow[]=o.rows.map((rawRow:unknown,index:number)=>{
    const r=object(rawRow);
    const rowFields=['position','chunk_id','chunk_match','source_id','source_validation',
      'locator_validation','verified_locators'];
    if(Object.keys(r).sort().join('|')!==rowFields.sort().join('|')||
       r.position!==index+1||r.chunk_match!=='PASS'||
       r.source_validation!=='UNVERIFIED'||
       r.locator_validation!=='PENDING_STRUCTURE'||
       !Array.isArray(r.verified_locators)||r.verified_locators.length!==0)invalid();
    const chunkId=text(r.chunk_id);
    const sourceId=maybeText(r.source_id);
    if(chunkId.length>256||(sourceId!==null&&sourceId.length>256))invalid();
    return {position:index+1,chunkId,sourceId,chunkMatch:'PASS',
      sourceValidation:'UNVERIFIED',locatorValidation:'PENDING_STRUCTURE',
      verifiedLocators:[]};
  });
  if(o.retrieval_state!=='PARTIAL_UNVERIFIED'&&rows.length>0)invalid();
  if(o.retrieval_state==='PARTIAL_UNVERIFIED'&&
     (attemptId===null||o.generation_calls!==0))invalid();
  return {attemptId,attemptTraceId,
    retrievalState:o.retrieval_state as RetrievedSources['retrievalState'],
    generationCalls:o.generation_calls as 0|null,rows};
}

export function historyErrorCode(err:unknown):ChatErrorCode {
  if(err instanceof HistoryFailure){
    if(err.reason==='unauthorized'||err.reason==='quota')return 'QUOTA_OR_SESSION_EXPIRED';
    if(err.reason==='offline')return 'NETWORK_OFFLINE';
    if(err.reason==='timeout')return 'TIMEOUT';
    if(err.reason==='invalid'||err.reason==='unusable')return 'UNUSABLE_RESPONSE';
  }
  return 'TEMPORARY_UNAVAILABLE';
}

export const CHAT_CONNECTION_MESSAGE='اتصال به سرور برقرار نیست؛ پس از وصل شدن اینترنت دوباره تلاش کنید.';

export function failureLabel(err:unknown):string{
  if(!(err instanceof HistoryFailure))return 'خطای نامشخص؛ وضعیت ثبت تأیید نشده است.';
  if(err.reason==='unauthorized')return 'نشست شما معتبر نیست؛ دوباره از صفحهٔ ورود وارد شوید.';
  if(err.reason==='quota'&&err.monthlyUsage)return 'سقف مصرف ماهانهٔ پلن شما تکمیل شده است. پلن و مصرف را در حساب کاربری بررسی کنید.';
  if(err.reason==='quota'&&err.dailyQuota?.limit!==null&&err.dailyQuota?.limit!==undefined)
    return `سقف مجاز پرسش روزانه شما (${err.dailyQuota.limit.toLocaleString('fa-IR')} پرسش) تکمیل شده است؛ فردا دوباره تلاش کنید.`;
  if(err.reason==='busy'){
    const seconds=err.retryAfterSeconds??0;
    const wait=seconds>=60?`حدود ${Math.ceil(seconds/60).toLocaleString('fa-IR')} دقیقهٔ دیگر`:'چند دقیقهٔ دیگر';
    return `سامانه در حال حاضر شلوغ است؛ لطفاً ${wait} دوباره تلاش کنید.`;
  }
  if(err.reason==='offline')return CHAT_CONNECTION_MESSAGE;
  if(err.reason==='unusable')return 'پاسخ قابل‌استفاده برنگشت';
  if(err.reason==='timeout')return 'زمان پاسخ‌دهی سرویس به پایان رسید. وضعیت ثبت پیام هنوز مشخص نیست.';
  if(err.reason==='conflict')return 'تعارض درخواست؛ این پیام ثبت موفق جدید نیست.';
  if(err.reason==='unknown')return 'نتیجهٔ شبکه نامعلوم است؛ ثبت پیام تأیید نشده است.';
  if(err.reason==='unavailable')return 'سامانه موقتاً در دسترس نیست. لطفاً کمی بعد دوباره تلاش کنید.';
  return 'درخواست تاریخچه معتبر نیست یا پاسخ سرور قابل تأیید نیست.';
}

export type LedgerDirection='income'|'expense';
export type LedgerSource='manual'|'tabular_import'|'sms_paste';
export type LedgerFields={
  direction:LedgerDirection; amount_toman:number|string; category:string;
  occurred_at:string; description:string; account:string|null;
};
export type LedgerItem=LedgerFields&{id:string;source:LedgerSource};
export type LedgerRow={row:number;record?:number;sheet?:string;transaction?:LedgerFields;
  error?:string;duplicate_in_input?:boolean;duplicate_in_ledger?:boolean};
export type LedgerPreview={preview_id:string;rows:LedgerRow[]};
export type LedgerMonth={month:string;income_toman:number;expense_toman:number;net_toman:number;count:number};
export type LedgerFilters={direction?:LedgerDirection;source?:LedgerSource;category?:string;limit?:number;offset?:number};
export type LedgerImport={kind:'tabular';file:File}|{kind:'sms';text:string};
type LedgerSelection={preview_id:string;selected:number[]};
type LedgerConfirmation={inserted:{row:number;transaction:LedgerItem}[];duplicate_rows:number[]};

export function selectableLedgerRows(rows:LedgerRow[]):number[]{
  return rows.filter(row=>row.transaction&&!row.error&&!row.duplicate_in_input&&!row.duplicate_in_ledger).map(row=>row.row);
}

async function ledgerRequest<T>(path:string,method:'GET'|'POST'|'PUT'|'DELETE',csrf?:string,body?:object,signal?:AbortSignal):Promise<T>{
  const multipart=body instanceof FormData;
  return await requestChatJson('/api/history/ledger'+path,{
    method,credentials:'same-origin',cache:'no-store',
    headers:{...(csrf?{'X-CSRF-Token':csrf}:{}),...(body&&!multipart?{'Content-Type':'application/json'}:{})},
    body:multipart?body:body?JSON.stringify(body):undefined,
  },method==='GET'?8_000:45_000,signal) as T;
}

function ledgerImportBody(input:LedgerImport,selection?:LedgerSelection){
  if(input.kind==='sms')return {text:input.text,...selection};
  const form=new FormData();
  form.set('file',input.file);
  if(selection)form.set('selection',JSON.stringify(selection));
  return form;
}

export const ledgerApi={
  list(filters:LedgerFilters,signal?:AbortSignal){
    const query=new URLSearchParams();
    for(const [key,value] of Object.entries(filters))if(value!==undefined&&value!=='')query.set(key,String(value));
    return ledgerRequest<{items:LedgerItem[]}>(query.size?'?'+query:'','GET',undefined,undefined,signal);
  },
  monthly(month:string,signal?:AbortSignal){
    return ledgerRequest<LedgerMonth>('/monthly?'+new URLSearchParams({month}),'GET',undefined,undefined,signal);
  },
  save(csrf:string,fields:LedgerFields,id?:string){
    return ledgerRequest<LedgerItem>(id?'/'+encodeURIComponent(id):'',id?'PUT':'POST',csrf,fields);
  },
  remove(csrf:string,id:string){
    return ledgerRequest<{deleted:boolean}>('/'+encodeURIComponent(id),'DELETE',csrf);
  },
  preview(csrf:string,input:LedgerImport){
    return ledgerRequest<LedgerPreview>('/'+input.kind+'/preview','POST',csrf,ledgerImportBody(input));
  },
  confirm(csrf:string,input:LedgerImport,selection:LedgerSelection){
    return ledgerRequest<LedgerConfirmation>('/'+input.kind+'/confirm','POST',csrf,ledgerImportBody(input,selection));
  },
};

export type EnrichmentKind='approved_answer'|'new_source';
export type EnrichmentCredit='direct_author'|'editorial_supervision';
export type EnrichmentStatus='draft'|'reviewed'|'approved'|'published';
export type EnrichmentQueueStatus='pending'|'handled'|'dismissed';
export type EnrichmentQueueItem={id:string;question:string;occurrences:number;status:EnrichmentQueueStatus};
export type EnrichmentFields={question:string;content:string;source_title:string;credit_role:EnrichmentCredit};
export type EnrichmentDraft=EnrichmentFields&{id:string;kind:EnrichmentKind;queue_id:string|null;status:EnrichmentStatus;revision:number};
export type EnrichmentGate='review'|'approve'|'publish'|'rollback';
export type QaBankEntry={id:string;question:string;answer:string;source_title:string;credit_role:EnrichmentCredit;revision:number};
export type QaBankPage={items:QaBankEntry[];limit:number;offset:number};

export const enrichmentCreditLabels:Record<EnrichmentCredit,string>={
  direct_author:'نویسندهٔ مستقیم',editorial_supervision:'سرپرستی ویراستاری',
};
export const enrichmentGateByStatus:Record<EnrichmentStatus,EnrichmentGate>={
  draft:'review',reviewed:'approve',approved:'publish',published:'rollback',
};
const enrichmentPath='enrichment';
export const enrichmentApi={
  async queue(signal?:AbortSignal){
    return await api(enrichmentPath+'/queue','GET',undefined,signal) as EnrichmentQueueItem[];
  },
  async drafts(signal?:AbortSignal){
    return await api(enrichmentPath+'/drafts','GET',undefined,signal) as EnrichmentDraft[];
  },
  async setQueueStatus(csrf:string,id:string,status:EnrichmentQueueStatus){
    return await api(enrichmentPath+'/queue/'+encodeURIComponent(id),'PATCH',{status},undefined,csrf) as EnrichmentQueueItem;
  },
  async create(csrf:string,fields:EnrichmentFields&{kind:EnrichmentKind;queue_id?:string}){
    return await api(enrichmentPath+'/drafts','POST',fields,undefined,csrf) as EnrichmentDraft;
  },
  async edit(csrf:string,id:string,fields:EnrichmentFields){
    return await api(enrichmentPath+'/drafts/'+encodeURIComponent(id),'PATCH',fields,undefined,csrf) as EnrichmentDraft;
  },
  async generate(csrf:string,question:string){
    return await api(enrichmentPath+'/generate','POST',{question},undefined,csrf) as {status:'draft';mode:'offline'|'generated';content:string};
  },
  async gate(csrf:string,id:string,operation:EnrichmentGate){
    return await api(enrichmentPath+'/drafts/'+encodeURIComponent(id)+'/'+operation,'POST',{},undefined,csrf) as EnrichmentDraft;
  },
  async exportPackage(id:string){
    return await api(enrichmentPath+'/drafts/'+encodeURIComponent(id)+'/export','GET') as EnrichmentDraft&{reindex:{document_id:string;revision:number;operation:'upsert'|'delete';document:unknown}};
  },
  async bank(q:string,limit:number,offset:number,signal?:AbortSignal){
    const query=new URLSearchParams({q,limit:String(limit),offset:String(offset)});
    return await api('qa-bank?'+query,'GET',undefined,signal) as QaBankPage;
  },
};

export const consultationFields={
  monthly_income_toman:'درآمد ماهانه',
  monthly_expenses_toman:'هزینهٔ ماهانه',
  monthly_installments_toman:'اقساط ماهانه',
  emergency_fund_toman:'صندوق اضطراری',
} as const;
export type ConsultationField=keyof typeof consultationFields;
export type ConsultationPackage={case_code:string;audio_available:boolean;audio_uploaded?:boolean;package:{
  question:string;concern:string;financial_status:Partial<Record<ConsultationField|'debt_to_income',number|null>>;
  assessments:{pack_code:string;version_code:string;result:Record<string,unknown>;submitted_at:string}[];
}};
export type ConsultationRequestResult={case_code:string}|{error:'profile_incomplete';missing_fields:ConsultationField[]};

import {consultationAudioTypes,CONSULTATION_MAX_AUDIO,type ConsultationAudioFormat} from './bounded-body.ts';

export function consultationAudioFormat(file:Pick<File,'name'|'size'>):ConsultationAudioFormat|null{
  const extension=file.name.split('.').at(-1)?.toLowerCase();
  return file.size>0&&file.size<=CONSULTATION_MAX_AUDIO&&extension&&Object.hasOwn(consultationAudioTypes,extension)
    ?extension as ConsultationAudioFormat:null;
}
export const consultationApi={
  async missingProfile(signal?:AbortSignal):Promise<ConsultationField[]>{
    const profile=await api('profile','GET',undefined,signal) as {snapshot:object|null};
    return profile.snapshot?[]:Object.keys(consultationFields) as ConsultationField[];
  },
  async create(csrf:string,payload:{key:string;question:string;concern:string}):Promise<ConsultationRequestResult>{
    const reply=await fetch('/api/history/reviews/consultation',{method:'POST',cache:'no-store',credentials:'same-origin',signal:AbortSignal.timeout(30_000),
      headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:JSON.stringify(payload)});
    const result=await reply.json().catch(()=>null);
    if(reply.status===409&&result?.error==='profile_incomplete'&&Array.isArray(result.missing_fields))
      return {error:'profile_incomplete',missing_fields:result.missing_fields.filter((field:unknown)=>typeof field==='string'&&Object.hasOwn(consultationFields,field))};
    if(!reply.ok)throw new HistoryFailure(reply.status,reply.status===409?'conflict':'invalid');
    return result;
  },
  async package(code:string,signal?:AbortSignal){
    return await api('reviews/'+encodeURIComponent(code)+'/package','GET',undefined,signal) as ConsultationPackage;
  },
  async upload(csrf:string,code:string,file:File){
    const kind=consultationAudioFormat(file);
    if(!kind)throw new HistoryFailure(422,'invalid');
    return await requestChatJson('/api/history/specialist/reviews/'+encodeURIComponent(code)+'/audio/'+kind,{
      method:'POST',cache:'no-store',credentials:'same-origin',
      headers:{'Content-Type':consultationAudioTypes[kind],'X-CSRF-Token':csrf},body:file,
    },60_000);
  },
  async publish(csrf:string,code:string){
    return await api('specialist/reviews/'+encodeURIComponent(code)+'/audio-publish','POST',{},undefined,csrf);
  },
  async audio(code:string,signal?:AbortSignal){
    const response=await fetch('/api/history/reviews/'+encodeURIComponent(code)+'/audio',{
      cache:'no-store',credentials:'same-origin',signal,
    });
    if(!response.ok)throw new HistoryFailure(response.status,'invalid');
    const blob=await response.blob();
    if(blob.size>CONSULTATION_MAX_AUDIO||!Object.values(consultationAudioTypes).some(type=>type===blob.type))
      throw new HistoryFailure(422,'invalid');
    return blob;
  },
};

export type HubStatus='draft'|'submitted'|'not_started';
export type HubPack={pack_code:string;title:string;description:string;category:string;level:number;
  estimated_minutes:number;priority:number;chat_key:string;completion_status:HubStatus;question_count:number};
export type AssessmentHubPage={items:HubPack[];categories:string[];recommended_pack:string|null;limit:number;offset:number;total:number};
export type ChatAssessmentState={pack_code:string;assessment_url:string;version_code:string;status:'draft'|'submitted';revision:number;
  next_question:{id:string;text:string;choices:Record<string,string>}|null;result:Record<string,unknown>|null};
export const assessmentHubApi={
  async list(filters:{category?:string;status?:HubStatus;limit?:number;offset?:number}={},signal?:AbortSignal){
    const query=new URLSearchParams(Object.entries(filters).filter(([,v])=>v!==undefined).map(([k,v])=>[k,String(v)]));
    return await api('assessments/hub'+(query.size?'?'+query:''),'GET',undefined,signal) as AssessmentHubPage;
  },
  async start(csrf:string,pack_code:string,fromChat=true){
    return await api(fromChat?'coach/assessments':'assessments/chat','POST',{pack_code,operation:'start'},undefined,csrf) as ChatAssessmentState;
  },
  async answer(csrf:string,state:ChatAssessmentState,answer:string){
    if(!state.next_question)throw new HistoryFailure(409,'conflict');
    return await api('coach/assessments','POST',{pack_code:state.pack_code,operation:'answer',version_code:state.version_code,
      revision:state.revision,question_id:state.next_question.id,answer},undefined,csrf) as ChatAssessmentState;
  },
  async link(csrf:string,pack_code:string){
    return await api('assessments/chat','POST',{pack_code,operation:'link'},undefined,csrf) as {pack_code:string;assessment_url:string};
  },
  async setCategory(csrf:string,metadata:Pick<HubPack,'pack_code'|'category'|'level'|'estimated_minutes'|'priority'|'chat_key'>){
    return await api('admin/assessment-categories','PUT',metadata,undefined,csrf);
  },
};

export type PlanCode='basic'|'education'|'consultation'|'professional'|'organization';
export type BillingPlan={code:PlanCode;title:string;tier:number;question_limit:number;token_limit:number;modules:string[];price_toman:number};
export type BillingUsage={plan:BillingPlan;period_start:string;period_end:string;questions:number;tokens:number;
  subscription:{plan_code:PlanCode;activated_at:string;expires_at:string;mode:'sandbox'|'gateway'}|null};
export type PaymentStatus='pending'|'verified'|'failed'|'cancelled';
export type PaymentOrder={id:string;request_key:string;plan_code:PlanCode;amount_toman:number;mode:'sandbox'|'gateway';
  status:PaymentStatus;authority:string|null;checkout_url:string|null;created_at:string;verified_at:string|null};
export type PlanUpdate=Partial<Pick<BillingPlan,'question_limit'|'token_limit'|'price_toman'|'modules'>>;

function validateBillingUsage(value:unknown):BillingUsage{
  const data=object(value),plan=object(data.plan);
  if(![data.questions,data.tokens,plan.question_limit,plan.token_limit].every(n=>typeof n==='number'&&Number.isSafeInteger(n)&&n>=0)||
    typeof plan.title!=='string'||typeof data.period_start!=='string'||typeof data.period_end!=='string')invalid();
  return data as unknown as BillingUsage;
}
export const billingApi={
  async plans(signal?:AbortSignal){return await api('billing/plans','GET',undefined,signal) as BillingPlan[];},
  async usage(signal?:AbortSignal){return validateBillingUsage(await api('billing/usage','GET',undefined,signal));},
  async orders(signal?:AbortSignal){return await api('billing/payments','GET',undefined,signal) as PaymentOrder[];},
  async start(csrf:string,plan_code:PlanCode,request_key:string){
    return await api('billing/payments','POST',{plan_code,request_key},undefined,csrf) as PaymentOrder;
  },
  async callback(csrf:string,order:Pick<PaymentOrder,'id'|'authority'>,outcome:'verified'|'failed'|'cancelled'='verified'){
    if(!order.authority)throw new HistoryFailure(422,'invalid');
    return await api('billing/payments/'+encodeURIComponent(order.id)+'/callback','POST',
      {authority:order.authority,outcome},undefined,csrf) as PaymentOrder;
  },
  async updatePlan(csrf:string,code:PlanCode,fields:PlanUpdate){
    return await api('admin/billing/plans/'+encodeURIComponent(code),'PATCH',fields,undefined,csrf) as BillingPlan;
  },
};

export type SupportStatus='open'|'in_progress'|'resolved';
export type SupportCategory='technical'|'billing'|'account'|'content'|'other';
export type SupportFields={subject:string;category:SupportCategory;message:string};
export type SupportTicket=SupportFields&{id:string;owner_id:string;status:SupportStatus;response:string|null;created_at:string;updated_at:string};
export type SupportReply={status:'in_progress'|'resolved';response:string};
export function supportBodyFits(payload:SupportFields|SupportReply):boolean{
  return new TextEncoder().encode(JSON.stringify(payload)).length<=8192;
}
export const supportApi={
  async list(admin=false,filters:{status?:SupportStatus;offset?:number}={},signal?:AbortSignal){
    const query=new URLSearchParams(Object.entries(filters).filter(([,v])=>v!==undefined).map(([k,v])=>[k,String(v)]));
    return await api((admin?'admin/':'')+'support/tickets'+(query.size?'?'+query:''),'GET',undefined,signal) as SupportTicket[];
  },
  async detail(id:string,signal?:AbortSignal){
    return await api('support/tickets/'+encodeURIComponent(id),'GET',undefined,signal) as SupportTicket;
  },
  async create(csrf:string,fields:SupportFields){
    if(!supportBodyFits(fields))throw new HistoryFailure(413,'invalid');
    return await api('support/tickets','POST',fields,undefined,csrf) as SupportTicket;
  },
  async edit(csrf:string,id:string,fields:SupportFields){
    if(!supportBodyFits(fields))throw new HistoryFailure(413,'invalid');
    return await api('support/tickets/'+encodeURIComponent(id),'PATCH',fields,undefined,csrf) as SupportTicket;
  },
  async respond(csrf:string,id:string,fields:SupportReply){
    if(!supportBodyFits(fields))throw new HistoryFailure(413,'invalid');
    return await api('admin/support/tickets/'+encodeURIComponent(id)+'/response','POST',fields,undefined,csrf) as SupportTicket;
  },
};
