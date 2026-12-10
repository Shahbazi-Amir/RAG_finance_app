import {notFound} from 'next/navigation';
import Preview from './preview';
import '../history/history.css';

export const dynamic='force-dynamic';

export default function Page(){
  if(process.env.DEPLOY_MODE!=='ip_test')notFound();
  return <Preview/>;
}
