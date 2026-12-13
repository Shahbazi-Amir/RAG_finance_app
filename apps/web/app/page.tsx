import {redirect} from 'next/navigation';
import HistoryPage from './history/page';

export const dynamic='force-dynamic';

export default function Page(props:Parameters<typeof HistoryPage>[0]){
  if(process.env.DEPLOY_MODE==='ip_test')redirect('/phase4-preview');
  return <HistoryPage {...props}/>;
}
