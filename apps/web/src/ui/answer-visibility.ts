/** Product rendering gate: technical retrieval is never a real Answer.
 * LIVE_VERIFIED provenance alone is insufficient for displaying factual
 * claims if the cited source/locator remains unverified or synthetic.
 * This is consumer defense-in-depth, not a substitute for server Claim checks.
 */
import type {Answer,Source} from '../mock/transport';
import {verifiedSourceLocatorLabel} from './source-locator.ts';

export const NO_ANSWER_MESSAGE =
  'این دستیار فقط به پرسش‌های سواد مالی و بر پایهٔ منابع متقن پاسخ می‌دهد. '+
  'برای این پرسش در منابع فعلی پاسخ مستندی پیدا نشد؛ می‌توانید پرسش مشخص‌تری در حوزهٔ سواد مالی بپرسید.';

function trustedCitationSource(source:Source):boolean{
  return verifiedSourceLocatorLabel(source)!==null;
}
export function isVerifiedLiveAnswer(answer:Answer|null):answer is Answer {
  if(answer===null||answer.provenance.origin!=='LIVE_VERIFIED'||
     answer.provenance.rag_binding.status!=='verified'||
     answer.provenance.rag_binding.adapter_verified!==true)return false;
  // A no-answer, clarification or refusal may be a verified, citable-free
  // outcome. A factual answer or partial claim needs claim-level evidence.
  if(answer.outcome!=='answer'&&answer.outcome!=='partial')return true;
  if(!answer.claims.length||!answer.citations.length)return false;
  const citations=new Map(answer.citations.map(c=>[c.citation_id,c]));
  if(citations.size!==answer.citations.length)return false;
  return answer.claims.every(claim=>
    claim.citation_ids.length>0&&claim.citation_ids.every(id=>{
      const cite=citations.get(id);
      return cite!==undefined&&cite.claim_ids.includes(claim.claim_id)&&
        trustedCitationSource(cite.source);
    }));
}
export function productOutcomeLabel(answer:Answer):string {
  switch(answer.outcome){
    case 'answer':return '';
    case 'no_answer':return NO_ANSWER_MESSAGE;
    case 'partial':return 'پاسخ ناقص است.';
    case 'clarification':return 'برای پاسخ دقیق‌تر پرسش را روشن‌تر کنید.';
    case 'refusal':return 'پاسخ‌گویی به این پرسش ممکن نیست.';
    case 'error':return 'پاسخ با خطای فنی مواجه شده است.';
    default:return 'نتیجهٔ پاسخ نامعلوم است.';
  }
}

export function liveTechnicalFailureLabel(failure:unknown):string{
  if(failure==='NO_USABLE_RESPONSE')return 'پاسخ قابل‌استفاده برنگشت';
  if(failure==='TIMEOUT')return 'زمان پاسخ‌دهی سرویس به پایان رسید. دوباره تلاش کنید.';
  if(failure==='PROVIDER_UNAVAILABLE')return 'سرویس پاسخ‌دهی موقتاً در دسترس نیست.';
  if(failure==='TECHNICAL_ERROR')return 'پاسخ‌دهی با خطای موقت مواجه شد؛ لطفاً دوباره تلاش کنید.';
  return 'پاسخ در دسترس نیست.';
}
