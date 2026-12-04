import {redirect} from 'next/navigation';

export default function SupportPage(){
  redirect('/history?support=1');
}
