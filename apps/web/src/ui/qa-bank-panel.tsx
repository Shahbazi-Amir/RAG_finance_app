'use client';

import {panelStyles} from './panel-slots';

import {useEffect,useState} from 'react';
import {Search} from 'lucide-react';
import {Button} from '../components/ui/button';
import {Input} from '../components/ui/input';
import {Badge} from '../components/ui/badge';
import {Card,CardContent,CardHeader,CardTitle} from '../components/ui/card';
import {enrichmentApi,enrichmentCreditLabels,type QaBankEntry} from '../history/client';
import {persianError} from './persian-errors';

const pageSize=20;

export function QaBankEntryCard({item}:{item:QaBankEntry}){
  return <Card>
    <CardHeader><CardTitle className="min-w-0 wrap-anywhere">{item.question}</CardTitle></CardHeader>
    <CardContent className={panelStyles.cardContent}>
      <p className="min-w-0 whitespace-pre-wrap wrap-anywhere leading-7">{item.answer}</p>
      <div className="flex min-w-0 flex-wrap items-center gap-2 text-sm"><span className="min-w-0 wrap-anywhere">{item.source_title}</span>
        <Badge variant="outline">{enrichmentCreditLabels[item.credit_role]}</Badge></div>
    </CardContent>
  </Card>;
}

export function QaBankPanel(){
  const [search,setSearch]=useState('');
  const [query,setQuery]=useState('');
  const [offset,setOffset]=useState(0);
  const [items,setItems]=useState<QaBankEntry[]>([]);
  const [loading,setLoading]=useState(true);
  const [error,setError]=useState('');
  const [refresh,setRefresh]=useState(0);
  const [hasNext,setHasNext]=useState(false);

  useEffect(()=>{
    const controller=new AbortController();
    setLoading(true);setError('');setItems([]);
    void enrichmentApi.bank(query,pageSize+1,offset,controller.signal).then(result=>{
      if(!controller.signal.aborted){setItems(result.items.slice(0,pageSize));setHasNext(result.items.length>pageSize);}
    }).catch(cause=>{if(!controller.signal.aborted)setError(persianError(cause));})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[query,offset,refresh]);

  return <div dir="rtl" className={panelStyles.root}>
    <h2 className={panelStyles.title}>بانک سؤالات</h2>
    <form className="flex min-w-0 flex-wrap items-end gap-2" onSubmit={event=>{
      event.preventDefault();setQuery(search.trim());setOffset(0);setRefresh(value=>value+1);
    }}>
      <label className="grid min-w-0 flex-1 gap-1">جست‌وجوی پرسش و پاسخ
        <Input type="search" maxLength={200} value={search} onChange={event=>setSearch(event.target.value)} placeholder="مثلاً بودجه‌بندی"/>
      </label>
      <Button type="submit"><Search/>جست‌وجو</Button>
    </form>
    {loading?<p role="status">در حال بارگیری بانک سؤالات…</p>:error?<div role="alert" className="grid gap-2">
      <p>{error}</p><Button variant="outline" onClick={()=>setRefresh(value=>value+1)}>تلاش مجدد</Button>
    </div>:<>
      {!items.length&&<p>پرسش منتشرشده‌ای یافت نشد.</p>}
      {items.map(item=><QaBankEntryCard key={item.id} item={item}/>)}
      <nav aria-label="صفحه‌بندی بانک سؤالات" className={panelStyles.header}>
        <Button variant="outline" disabled={!offset} onClick={()=>setOffset(value=>Math.max(0,value-pageSize))}>صفحهٔ قبل</Button>
        <span>صفحهٔ {(offset/pageSize+1).toLocaleString('fa-IR')}</span>
        <Button variant="outline" disabled={!hasNext||offset+pageSize>100000} onClick={()=>setOffset(value=>value+pageSize)}>صفحهٔ بعد</Button>
      </nav>
    </>}
  </div>;
}
