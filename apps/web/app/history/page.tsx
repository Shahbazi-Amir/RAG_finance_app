import {headers} from 'next/headers';
import {redirect} from 'next/navigation';
import {getActive,revokeAlias} from '../../src/auth/server/initial-store.ts';
import {productRequest} from '../../src/auth/server/product-session.ts';
import {stagingRequested} from '../../src/auth/server/private-staging.ts';
import {SESSION,cookie,csrf,secureBrowser} from '../../src/auth/server/initial-browser.ts';
import ProductChat from '../../src/ui/product-chat';
import './history.css';

export default async function HistoryPage(){
  const request=new Request('http://127.0.0.1',{headers:await headers()});
  const handle=cookie(request,SESSION);
  const staging=stagingRequested();
  const authenticated=staging||process.env.AUTH_CI_LOGIN_MODE==='true';
  let logoutCsrf:string|undefined;
  if(authenticated){
    if(!secureBrowser(request))return <p role="alert">ورود امن در دسترس نیست.</p>;
    const active=handle?await getActive(handle).catch(()=>undefined):null;
    if(active===undefined)return <p role="alert">تأیید نشست در دسترس نیست.</p>;
    if(!active||!handle)redirect(staging&&!handle?'/login':'/login?reason=session_expired');
    if(staging){
      const result=await productRequest('daily-quota',active);
      if(result.status===401&&result.sessionInvalid){
        await revokeAlias(handle);
        redirect('/login?reason=session_expired');
      }
      if(result.status!==200)return <p role="alert">تأیید نشست در دسترس نیست.</p>;
    }
    logoutCsrf=csrf(handle);
  }else if(handle&&secureBrowser(request)){
    // The isolated UI fixture renders independently of staged authentication.
    try{logoutCsrf=csrf(handle);}catch{/* Auth configuration is unavailable. */}
  }
  return <ProductChat logoutCsrf={logoutCsrf} recoverExpiredSession={staging}/>;
}
