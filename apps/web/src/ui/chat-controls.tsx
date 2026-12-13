'use client';
import {useEffect,useLayoutEffect,useRef,useState,type KeyboardEvent as ReactKeyboardEvent,type ReactNode} from 'react';
import {createPortal} from 'react-dom';

export function sendOnEnter(event:ReactKeyboardEvent<HTMLTextAreaElement>){
  if(event.key!=='Enter'||event.shiftKey||event.nativeEvent.isComposing||event.keyCode===229)return;
  event.preventDefault();
  if(!event.currentTarget.disabled&&event.currentTarget.value.trim())event.currentTarget.form?.requestSubmit();
}

export function CopyMessage({text}:{text:string}){
  const [copied,setCopied]=useState(false);
  const timer=useRef<number|undefined>(undefined);
  useEffect(()=>()=>window.clearTimeout(timer.current),[]);
  return <button type="button" className="message-copy" aria-label={copied?'پیام کپی شد':'کپی پیام'}
    onClick={async ()=>{
      try{
        await navigator.clipboard.writeText(text);
        setCopied(true);
        window.clearTimeout(timer.current);
        timer.current=window.setTimeout(()=>setCopied(false),1500);
      }catch{setCopied(false);}
    }}><svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      {copied?<path d="m5 12 4 4L19 6"/>:<>
        <rect x="8" y="8" width="12" height="12" rx="2"/>
        <path d="M16 5V4H6a2 2 0 0 0-2 2v10h1"/>
      </>}
    </svg></button>;
}

export function ChatMenu({trigger,label,onClose,children}:{
  trigger:HTMLButtonElement;label:string;onClose:()=>void;children:ReactNode;
}){
  const panel=useRef<HTMLDivElement>(null);
  useLayoutEffect(()=>{
    const menu=panel.current;
    if(!menu)return;
    const rect=trigger.getBoundingClientRect();
    const row=trigger.parentElement?.getBoundingClientRect()??rect;
    const {width,height}=menu.getBoundingClientRect();
    const inset=8,gap=6;
    const viewportWidth=document.documentElement.clientWidth;
    const viewportHeight=document.documentElement.clientHeight;
    const side=rect.left-gap-width;
    if(side>=inset){
      menu.style.left=side+'px';
      menu.style.top=Math.max(inset,Math.min(rect.top,viewportHeight-height-inset))+'px';
      menu.style.maxHeight=(viewportHeight-2*inset)+'px';
    }else{
      const below=viewportHeight-row.bottom-gap-inset;
      const above=row.top-gap-inset;
      const openBelow=below>=height||below>=above;
      menu.style.left=Math.max(inset,Math.min(rect.right-width,viewportWidth-width-inset))+'px';
      menu.style.maxHeight=Math.max(0,openBelow?below:above)+'px';
      if(openBelow)menu.style.top=(row.bottom+gap)+'px';
      else menu.style.bottom=(viewportHeight-row.top+gap)+'px';
    }
    menu.querySelector<HTMLButtonElement>('button:not(:disabled)')?.focus({preventScroll:true});
    const outside=(event:PointerEvent)=>{
      if(event.target instanceof Node&&!menu.contains(event.target)&&!trigger.contains(event.target))onClose();
    };
    const scroll=(event:Event)=>{
      if(!(event.target instanceof Node&&menu.contains(event.target)))onClose();
    };
    const escape=(event:KeyboardEvent)=>{
      if(event.key!=='Escape')return;
      event.preventDefault();
      trigger.focus({preventScroll:true});
      onClose();
    };
    document.addEventListener('pointerdown',outside,true);
    document.addEventListener('keydown',escape);
    window.addEventListener('scroll',scroll,true);
    window.addEventListener('resize',onClose);
    return ()=>{
      document.removeEventListener('pointerdown',outside,true);
      document.removeEventListener('keydown',escape);
      window.removeEventListener('scroll',scroll,true);
      window.removeEventListener('resize',onClose);
    };
  },[trigger,onClose]);
  return createPortal(<div ref={panel} className="account-menu folder-menu" dir="rtl" role="menu"
    aria-label={label}
    onBlur={event=>{
      if(!event.currentTarget.contains(event.relatedTarget)&&event.relatedTarget!==trigger)onClose();
    }}>
    {children}
  </div>,document.body);
}

export function FolderMenu({anchor,onClose,onAction,canCreate}:{
  anchor:{folder:{name:string};trigger:HTMLButtonElement};onClose:()=>void;
  onAction:(action:'new'|'rename'|'delete')=>void;canCreate:boolean;
}){
  return <ChatMenu trigger={anchor.trigger} label={'گزینه‌های پوشهٔ '+anchor.folder.name} onClose={onClose}>
    <button type="button" role="menuitem" disabled={!canCreate} onClick={()=>onAction('new')}>
      گفت‌وگوی جدید
    </button>
    <button type="button" role="menuitem" onClick={()=>onAction('rename')}>تغییر نام پوشه</button>
    <button type="button" role="menuitem" className="folder-delete" onClick={()=>onAction('delete')}>حذف پوشه</button>
  </ChatMenu>;
}
