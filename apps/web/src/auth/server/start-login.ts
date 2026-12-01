import {randomUUID} from 'node:crypto';
import {stagingRequested,stagingProfile} from './private-staging.ts';
import {bootstrap} from './initial-bootstrap.ts';
import {digest,saveInit,fresh} from './initial-store.ts';

export async function beginLogin(initiator:string):Promise<URL>{
  const attemptId=randomUUID(),bffAttemptId=randomUUID();
  const initiatorHash=digest(initiator);
  const reply=await bootstrap('start',{
    attempt_id:attemptId,initiator_sha256:initiatorHash,
    bff_attempt_id:bffAttemptId,start_key:fresh()
  });
  if(reply.status!==201||reply.data.attempt_id!==attemptId||
     typeof reply.data.state!=='string'||typeof reply.data.authorize_url!=='string')
    throw new Error('Login unavailable');
  const url=new URL(reply.data.authorize_url);
  const expected=stagingRequested()?stagingProfile().idp_authorization_origin:
    process.env.AUTH_CI_IDP_AUTHORIZATION_ORIGIN??'';
  if(url.origin!==expected||!url.pathname.endsWith('/protocol/openid-connect/auth')||
     url.searchParams.get('state')!==reply.data.state||
     url.searchParams.get('code_challenge_method')!=='S256'||
     (stagingRequested()&&(
       url.searchParams.getAll('redirect_uri').length!==1||
       url.searchParams.get('redirect_uri')!=='https://ragfinance.ir/api/auth/callback')))
    throw new Error('Login unavailable');
  await saveInit({attemptId,bffAttemptId,initiatorHash,
    stateHash:digest(reply.data.state),created:Date.now(),status:'INITIATED'});
  return url;
}
