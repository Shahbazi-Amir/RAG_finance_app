'use client';

import {SupportPanel} from './support-panel';

export default function SupportContent({csrf}:{csrf?:string}){
  return csrf?<SupportPanel csrf={csrf}/>:<p>برای ثبت و پیگیری تیکت، وارد حساب کاربری شوید.</p>;
}
