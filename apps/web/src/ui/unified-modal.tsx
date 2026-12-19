'use client';

import {createContext,useCallback,useContext,useId,useState,type ReactNode,type Ref} from 'react';
import {createPortal} from 'react-dom';
import ModalShell from './modal-shell';
import {Button} from '../components/ui/button';
import {Minimize2} from 'lucide-react';

const Footer=createContext<HTMLDivElement|null>(null);

export function ModalActions({children,target}:{children:ReactNode;target?:HTMLElement|null}){
  const inherited=useContext(Footer);
  return target||inherited?createPortal(children,(target||inherited)!):null;
}

export function UnifiedModal({title,children,ref,footerRef,onClose}:{
  title:string;children:ReactNode;ref:Ref<HTMLDialogElement>;footerRef?:(node:HTMLDivElement|null)=>void;onClose?:()=>void;
}){
  const heading=useId();
  const [footer,setFooter]=useState<HTMLDivElement|null>(null);
  const bindFooter=useCallback((node:HTMLDivElement|null)=>{setFooter(node);footerRef?.(node);},[footerRef]);
  return <ModalShell ref={ref} onClose={onClose} className="unified-modal" aria-labelledby={heading} aria-label={title}
    onInvalidCapture={event=>{
      const field=event.target;
      if(field instanceof HTMLInputElement||field instanceof HTMLSelectElement||field instanceof HTMLTextAreaElement){
        field.setCustomValidity(field.validity.valueMissing?'این فیلد را تکمیل کنید.':'مقدار این فیلد را بررسی کنید.');
      }
    }}
    onInputCapture={event=>{
      const field=event.target;
      if(field instanceof HTMLInputElement||field instanceof HTMLSelectElement||field instanceof HTMLTextAreaElement)field.setCustomValidity('');
    }}>
    <header className="unified-modal-header flex-wrap gap-2">
      <h2 id={heading}>{title}</h2>
      <form method="dialog"><Button type="submit" variant="outline" className="min-h-11 whitespace-normal">
        <Minimize2 size={16} strokeWidth={1.85} aria-hidden="true"/> خروج از حالت تمرکز
      </Button></form>
    </header>
    <div className="unified-modal-body"><Footer.Provider value={footer}>{children}</Footer.Provider></div>
    <footer className="unified-modal-footer" ref={bindFooter}/>
  </ModalShell>;
}
