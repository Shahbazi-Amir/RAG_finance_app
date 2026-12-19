import {BookOpen,BookOpenCheck,ChartNoAxesColumn,ClipboardList,CreditCard,Headphones,LibraryBig,ListTodo,
  MessageCircle,Sparkles,ShieldCheck,Stethoscope,UsersRound,Wallet,type LucideIcon} from 'lucide-react';

export type PanelFlags={learning:boolean;worksheets:boolean};
const enabled=(value:string|undefined)=>value!=='0'&&value!=='false';
export const panelFlags:Readonly<PanelFlags>={
  learning:enabled(process.env.NEXT_PUBLIC_PHASE4_LEARNING),
  worksheets:enabled(process.env.NEXT_PUBLIC_PHASE4_WORKSHEETS),
};

type Access='public'|'authenticated'|'admin'|'specialist'|'enrichment'|'hr';
type Surface='chat'|'panel'|'account'|'workspace';
type Slot={title:string;mobileTitle:string;icon:LucideIcon;surface:Surface;access:Access;primary?:boolean;flag?:keyof PanelFlags};

// Object order is the navigation order; the account and workspace destinations
// reuse their existing entry points rather than creating duplicate screens.
export const panelSlots={
  chat:{title:'دستیار هوشمند مالی',mobileTitle:'دستیار',icon:MessageCircle,surface:'chat',access:'public',primary:true},
  coach:{title:'مربی هوشمند',mobileTitle:'مربی',icon:Sparkles,surface:'panel',access:'public'},
  profile:{title:'داشبورد مالی من',mobileTitle:'داشبورد',icon:ChartNoAxesColumn,surface:'panel',access:'public',primary:true},
  ledger:{title:'دفتر ریزتراکنش',mobileTitle:'دفتر',icon:Wallet,surface:'panel',access:'authenticated'},
  assessment:{title:'آزمون‌ها و ارزیابی',mobileTitle:'آزمون',icon:ClipboardList,surface:'panel',access:'public',primary:true},
  actions:{title:'برنامه اقدام و کاربرگ‌ها',mobileTitle:'اقدام‌ها',icon:ListTodo,surface:'panel',access:'public',primary:true},
  learning:{title:'دوره‌های آموزشی',mobileTitle:'دوره‌ها',icon:BookOpen,surface:'panel',access:'public',flag:'learning'},
  'qa-bank':{title:'بانک سؤالات',mobileTitle:'سؤالات',icon:BookOpenCheck,surface:'panel',access:'authenticated'},
  billing:{title:'پلن و مصرف',mobileTitle:'پلن',icon:CreditCard,surface:'account',access:'authenticated'},
  support:{title:'پشتیبانی',mobileTitle:'پشتیبانی',icon:Headphones,surface:'account',access:'authenticated'},
  enrichment:{title:'غنی‌سازی دانش',mobileTitle:'غنی‌سازی',icon:LibraryBig,surface:'panel',access:'enrichment'},
  specialist:{title:'کارتابل متخصص',mobileTitle:'متخصص',icon:Stethoscope,surface:'workspace',access:'specialist'},
  admin:{title:'مدیریت و گزارش HR',mobileTitle:'مدیریت',icon:ShieldCheck,surface:'workspace',access:'admin'},
  hr:{title:'گزارش سازمانی HR',mobileTitle:'گزارش HR',icon:UsersRound,surface:'workspace',access:'hr'},
} as const satisfies Record<string,Slot>;

export type PanelKey=keyof typeof panelSlots;
export type PanelSection={ [K in PanelKey]:typeof panelSlots[K]['surface'] extends 'panel'?K:never }[PanelKey];
export type PagePanel='chat'|PanelSection;
export const panelKeys=Object.keys(panelSlots) as PanelKey[];
export const panelSections=panelKeys.filter((key):key is PanelSection=>panelSlots[key].surface==='panel');
export function isPagePanel(key:PanelKey):key is PagePanel{
  return panelSlots[key].surface==='chat'||panelSlots[key].surface==='panel';
}

export function panelTitle(key:PanelKey,flags:PanelFlags=panelFlags){
  return key==='actions'&&!flags.worksheets?'برنامه اقدام':panelSlots[key].title;
}

export function panelEnabled(key:PanelKey,flags:PanelFlags=panelFlags){
  const slot:Slot=panelSlots[key];
  return !slot.flag||flags[slot.flag];
}

export type PanelAccess={authenticated:boolean;admin?:boolean;specialist?:boolean;hr?:boolean};
export function availablePanels(access:PanelAccess,flags:PanelFlags=panelFlags):PanelKey[]{
  return panelKeys.filter(key=>{
    if(!panelEnabled(key,flags))return false;
    switch(panelSlots[key].access){
      case 'public':return true;
      case 'authenticated':return access.authenticated;
      case 'admin':return access.authenticated&&access.admin===true;
      case 'specialist':return access.authenticated&&access.specialist===true;
      case 'enrichment':return access.authenticated&&(access.admin===true||access.specialist===true);
      case 'hr':return access.authenticated&&access.hr===true&&!access.admin;
    }
  });
}

export function navigationPanels(available:readonly PanelKey[],mobile=false,flags:PanelFlags=panelFlags):PanelKey[]{
  return panelKeys.filter(key=>available.includes(key)&&panelEnabled(key,flags)&&
    (mobile?(panelSlots[key] as Slot).primary===true:panelSlots[key].surface!=='account'&&key!=='chat'&&key!=='qa-bank'));
}

export const featuredAssessments=[
  {key:'quick',title:'سنجش سریع ۹۰ثانیه‌ای'},
  {key:'memar_wheel_24',title:'آزمون سلامت مالی (۲۴ سؤال)'},
  {key:'memar_risk_allocation',title:'آزمون ریسک‌پذیری سرمایه‌گذاری'},
] as const;
export type FeaturedAssessment=typeof featuredAssessments[number]['key'];

export const panelParents:Partial<Record<PanelKey,PanelKey>>={ledger:'profile'};
export function panelChildren(key:PanelKey,available:readonly PanelKey[]){
  return navigationPanels(available).filter(child=>panelParents[child]===key);
}

// The role workspace uses the same icons and labels for shared panel destinations.
const workspaceSlots={
  workspace:{title:'',icon:ShieldCheck},
  enrichment:{title:panelSlots.enrichment.title,icon:panelSlots.enrichment.icon},
  consultation:{title:'کارتابل مشاوره',icon:panelSlots.specialist.icon},
  'qa-bank':{title:panelSlots['qa-bank'].title,icon:panelSlots['qa-bank'].icon},
  billing:{title:'مدیریت پلن‌ها',icon:panelSlots.billing.icon},
  support:{title:'تیکت‌های پشتیبانی',icon:panelSlots.support.icon},
} as const;
export type WorkspacePanelKey=keyof typeof workspaceSlots;
export function workspacePanels(role:'admin'|'specialist'|'hr',access:PanelAccess){
  if(!availablePanels(access).includes(role)&&!(role==='hr'&&access.authenticated&&access.hr))return [];
  const admin=role==='admin'&&access.admin;
  const keys:WorkspacePanelKey[]=['workspace','qa-bank'];
  if(admin)keys.push('billing','support');
  if(access.admin||access.specialist)keys.push('enrichment');
  if(admin)keys.push('consultation');
  return keys.map(key=>({key,...workspaceSlots[key],icon:key==='workspace'?panelSlots[role].icon:workspaceSlots[key].icon}));
}

export const panelStyles={
  root:'grid min-w-0 w-full max-w-full gap-4 wrap-anywhere',
  header:'flex min-w-0 flex-wrap items-center justify-between gap-2',
  title:'text-lg font-semibold leading-snug',
  grid:'grid min-w-0 gap-3 sm:grid-cols-2',
  cardContent:'grid min-w-0 gap-3',
  actions:'flex min-w-0 flex-wrap items-center gap-2',
  select:'min-h-11 w-full min-w-0 rounded-lg border border-border bg-surface px-3 text-sm focus-visible:outline-2 focus-visible:outline-primary',
  navButton:'min-h-11 w-full justify-start gap-2 px-2.5 border border-transparent text-start transition-none aria-[current=page]:border-blue-200/75 aria-[current=page]:bg-blue-50/90 aria-[current=page]:font-semibold aria-[current=page]:text-blue-700',
} as const;
