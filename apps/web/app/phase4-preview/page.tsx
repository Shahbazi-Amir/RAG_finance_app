import {notFound} from 'next/navigation';
import Preview from './preview';
import '../history/history.css';

export const dynamic='force-dynamic';
export const metadata={referrer:'same-origin'} as const;

export default function Page(){
  if(process.env.DEPLOY_MODE!=='ip_test')notFound();
  return <Preview/>;
}
