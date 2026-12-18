/**
 * Application-level bounded POST reader, aligned with apps/api/history_api.py:
 * MAX_JSON_BYTES=8192. No assertion about buffers in Next/Node/proxies.
 * Stops reading after the first overflow chunk and never sends it upstream.
 */
export const HISTORY_MAX_JSON_BYTES=8192;
export type BoundedBody =
  | {ok:true;bytes:Uint8Array}
  | {ok:false;status:413|415|422};

export const DOCUMENT_MAX_MULTIPART=10*1024*1024+32*1024;
export const LEDGER_MAX_MULTIPART=DOCUMENT_MAX_MULTIPART+32_000;
export const LEDGER_MAX_SMS_JSON=450_000;
export const CONSULTATION_MAX_AUDIO=10*1024*1024;
export const consultationAudioTypes={mp3:'audio/mpeg',m4a:'audio/mp4',ogg:'audio/ogg',wav:'audio/wav'} as const;
export type ConsultationAudioFormat=keyof typeof consultationAudioTypes;
export async function boundedAudioBody(request:Request,kind:ConsultationAudioFormat):Promise<BoundedBody>{
  const bounded=await boundedBody(request,CONSULTATION_MAX_AUDIO,value=>value===consultationAudioTypes[kind]);
  return bounded.ok&&!bounded.bytes.length?{ok:false,status:422}:bounded;
}
export const validMultipart=(value:string)=>/^multipart\/form-data\s*;\s*boundary=(?:"[A-Za-z0-9._+-]{1,70}"|[A-Za-z0-9._+-]{1,70})$/i.test(value);

export function boundedJsonBody(request:Request,maxBytes=HISTORY_MAX_JSON_BYTES):Promise<BoundedBody>{
  return boundedBody(request,maxBytes,value=>value.split(';')[0].trim().toLowerCase()==='application/json');
}

export function boundedMultipartBody(request:Request,maxBytes=DOCUMENT_MAX_MULTIPART):Promise<BoundedBody>{
  return boundedBody(request,maxBytes,validMultipart);
}

async function boundedBody(request:Request,maxBytes:number,matches:(value:string)=>boolean):Promise<BoundedBody>{
  const declared=request.headers.get('content-length');
  // Like the API, Content-Length is only an early rejection hint.
  if(declared!==null&&(!/^[0-9]+$/.test(declared)||Number(declared)>maxBytes))
    return {ok:false,status:413};
  if(!matches(request.headers.get('content-type')??''))
    return {ok:false,status:415};
  if(!request.body)return {ok:false,status:422};
  const reader=request.body.getReader();
  const chunks:Uint8Array[]=[];
  let count=0;
  try{
    while(true){
      const {done,value}=await reader.read();
      if(done)break;
      const chunk=value;
      if(count+chunk.byteLength>maxBytes){
        // Don't collect the overflowing chunk or request any more chunks.
        void reader.cancel().catch(()=>undefined);
        return {ok:false,status:413};
      }
      count+=chunk.byteLength;
      chunks.push(chunk);
    }
  }catch{
    void reader.cancel().catch(()=>undefined);
    return {ok:false,status:422}; // aborted/truncated upload, no forwarding
  }finally{
    reader.releaseLock();
  }
  if(declared!==null&&Number(declared)!==count)return {ok:false,status:422};
  const bytes=new Uint8Array(count);
  let offset=0;
  for(const part of chunks){bytes.set(part,offset);offset+=part.byteLength;}
  return {ok:true,bytes};
}

/** A Next request may expose a readable stream even when the POST has no bytes. */
export async function hasEmptyBody(request:Request):Promise<boolean>{
  const declared=request.headers.get('content-length');
  if(declared!==null&&declared!=='0')return false;
  if(!request.body)return true;
  const reader=request.body.getReader();
  try{
    while(true){
      const {done,value}=await reader.read();
      if(done)return true;
      if(value.byteLength){
        void reader.cancel().catch(()=>undefined);
        return false;
      }
    }
  }catch{return false;}
  finally{reader.releaseLock();}
}
