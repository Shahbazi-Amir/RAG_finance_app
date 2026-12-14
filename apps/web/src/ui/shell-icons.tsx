'use client';

import {useEffect,useState} from 'react';

import {
  ArrowLeft, ArrowRight, ArrowRightToLine, BookOpen, ChartNoAxesColumn, ClipboardList, Focus, Info,
  ListTodo, Maximize, Menu, MessageCircle, Plus, Send, UserRound, X,
} from 'lucide-react';
import { Progress } from '../components/ui/progress';

const icons = {
  info: Info, menu: Menu, close: X, collapse: ArrowRightToLine, plus: Plus, chat: MessageCircle,
  profile: ChartNoAxesColumn, assessment: ClipboardList, actions: ListTodo, learning: BookOpen,
  account: UserRound, fullscreen: Maximize, focus: Focus, back: ArrowRight, next: ArrowLeft, send: Send,
};

export function Icon({name}:{name:keyof typeof icons}){
  const Glyph=icons[name];
  return <Glyph className="shell-icon" aria-hidden="true" strokeWidth={1.85}/>;
}

export function useShellRail(){
  const [sidebarCollapsed,setSidebarCollapsed]=useState(false);
  const [focus,setFocus]=useState(false);
  useEffect(()=>{
    try{setSidebarCollapsed(localStorage.getItem('coach-rail-collapsed')==='yes');}catch{/* Storage is optional. */}
  },[]);
  function toggleRail(){
    const next=!sidebarCollapsed;
    setSidebarCollapsed(next);
    try{localStorage.setItem('coach-rail-collapsed',next?'yes':'no');}catch{/* Storage is optional. */}
  }
  return {sidebarCollapsed,toggleRail,focus,setFocus};
}

export const academyHref=(...parts:string[])=>'#academy'+(parts.length?'/'+parts.map(encodeURIComponent).join('/'):'');

export function ShellProgress({label,value,max=100}:{label:string;value:number;max?:number}){
  return <Progress aria-label={label} value={value} max={max}/>;
}
