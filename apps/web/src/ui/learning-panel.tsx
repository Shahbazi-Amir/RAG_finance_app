'use client';

import {useEffect,useId,useLayoutEffect,useRef,useState,type FormEvent} from 'react';
import {api} from '../history/client';
import {BidiText} from './answer-markdown';
import {persianError} from './persian-errors';
import {ModalActions,UnifiedModal} from './unified-modal';
import {Icon,academyHref} from './shell-icons';
import {Button} from '../components/ui/button';
import {Card,CardContent} from '../components/ui/card';
import {Progress} from '../components/ui/progress';
import {Badge} from '../components/ui/badge';
import {Input} from '../components/ui/input';
import {Accordion,AccordionItem,AccordionTrigger,AccordionContent} from '../components/ui/accordion';
import {cn} from '../lib/utils';
import {BookOpen,CalendarClock,ClipboardList,GraduationCap,Grid2X2,Layers,List,MessageCircle,Minimize,Play,TrendingUp,UserRound} from 'lucide-react';

export type LearningLink={section:'assessment'|'actions';code:string};
export type CourseProgress={code:string;title:string;progress:number};
type Certificate={code:string;issued_at:string;score:number;recipient:string};
type Lesson={code:string;title:string;summary:string;example:string;video_url:string|null;minutes:number;completed:boolean};
type Quiz={code:string;score:number|null;questions:{text:string;choices:string[]}[]};
type Chapter={code:string;title:string;lessons:Lesson[];quiz:Quiz};
type Course=CourseProgress&{description:string;instructor:string;minutes:number;chapters:Chapter[];pretest:Quiz;
  video_url:string|null;eligible:boolean;completed:number;total:number;assessment_completed:boolean;certificate:Certificate|null};
const answerStyles=[['standard','معمولی'],['concise','کوتاه'],['step_by_step','گام‌به‌گام']] as const;
type Preferences={answer_style:typeof answerStyles[number][0];profile_enabled:boolean;documents_enabled:boolean};
type LearningPreferences={preferences:Preferences;path:{
  course:string;chapter:string;lesson:string;title:string;reason:string;exercise:string;
}|null};
const fa=new Intl.NumberFormat('fa-IR');
const date=new Intl.DateTimeFormat('fa-IR',{dateStyle:'long',timeZone:'Asia/Tehran'});

function LearningPreferencesCard({csrf}:{csrf:string}){
  const [data,setData]=useState<LearningPreferences|null>(null);
  const [draft,setDraft]=useState<Preferences|null>(null);
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const [saved,setSaved]=useState(false);
  const dialog=useRef<HTMLDialogElement>(null);
  const formId=useId();
  useEffect(()=>{
    const controller=new AbortController();
    void api('learning/preferences','GET',undefined,controller.signal)
      .then(result=>{if(!controller.signal.aborted)setData(result as LearningPreferences);})
      .catch(cause=>{if(!controller.signal.aborted)setError(persianError(cause));});
    return ()=>controller.abort();
  },[]);
  if(!data)return error?<p role="alert">{error}</p>:null;
  const path=data.path;
  return <Card className="p-4">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="m-0 font-semibold">مسیر پیشنهادی یادگیری</h3>
      <Button variant="outline" className="min-h-11" onClick={()=>{
        setError('');setSaved(false);setDraft({...data.preferences});dialog.current?.showModal();
      }}>ویرایش ترجیحات مربی</Button>
    </div>
    {path?<div className="mt-2 grid gap-2">
      <p className="m-0">{path.title} · {path.reason}</p>
      <p className="m-0">{path.exercise}</p>
      <div className="flex flex-wrap gap-2">
        <Button asChild variant="outline" className="min-h-11"><a href={academyHref(path.course,path.chapter,path.lesson)}>باز کردن درس</a></Button>
        <Button asChild variant="ghost" className="min-h-11"><a href={academyHref(path.course,path.chapter,'quiz')}>تمرین فصل</a></Button>
      </div>
    </div>:<p className="m-0">درس پیشنهادی دیگری در این مسیر ندارید.</p>}
    {saved&&<p role="status">ترجیحات ذخیره شد.</p>}
    <UnifiedModal ref={dialog} title="ترجیحات مربی">
      {draft&&<form id={formId} className="grid gap-3" onSubmit={async event=>{
        event.preventDefault();if(busy)return;
        setBusy(true);setError('');
        try{
          setData(await api('learning/preferences','POST',draft,undefined,csrf) as LearningPreferences);
          setSaved(true);dialog.current?.close();
        }catch(cause){setError(persianError(cause));}finally{setBusy(false);}
      }}>
        <div className="grid gap-1">
          <span>سبک پاسخ</span>
          <div className="flex flex-wrap gap-2" role="group" aria-label="سبک پاسخ">
            {answerStyles.map(([style,label])=><Button key={style} type="button" className="min-h-11 min-w-11"
              variant={draft.answer_style===style?'default':'outline'} aria-pressed={draft.answer_style===style}
              onClick={()=>setDraft({...draft,answer_style:style})}>{label}</Button>)}
          </div>
        </div>
        <Button type="button" className="min-h-11 justify-between whitespace-normal" variant="outline"
          aria-pressed={draft.profile_enabled} onClick={()=>setDraft({...draft,profile_enabled:!draft.profile_enabled})}>
          استفاده از پروندهٔ مالی در پاسخ <span aria-hidden="true">{draft.profile_enabled?'روشن':'خاموش'}</span>
        </Button>
        <Button type="button" className="min-h-11 justify-between whitespace-normal" variant="outline"
          aria-pressed={draft.documents_enabled} onClick={()=>setDraft({...draft,documents_enabled:!draft.documents_enabled})}>
          استفاده از سند تأییدشده برای گفتگو <span aria-hidden="true">{draft.documents_enabled?'روشن':'خاموش'}</span>
        </Button>
        {error&&<p role="alert">{error}</p>}
        <ModalActions><Button form={formId} disabled={busy} type="submit" className="min-h-11">ذخیرهٔ ترجیحات</Button></ModalActions>
      </form>}
    </UnifiedModal>
  </Card>;
}

function CourseVideo({source,title}:{source:string|null;title:string}){
  const frame=useRef<HTMLDivElement>(null);
  const media=useRef<HTMLVideoElement>(null);
  const [started,setStarted]=useState(false);
  const [error,setError]=useState('');
  let url:URL|undefined;
  try{if(source){const candidate=new URL(source);if(candidate.protocol==='https:'&&!candidate.username&&!candidate.password)url=candidate;}}
  catch{/* An unpublished video has a placeholder. */}
  const aparat=url&&['aparat.com','www.aparat.com'].includes(url.host);
  const id=aparat&&url?/^\/v\/([a-z0-9]+)\/?$/i.exec(url.pathname)?.[1]??/\/videohash\/([a-z0-9]+)/i.exec(url.pathname)?.[1]:undefined;
  const [fullscreen,setFullscreen]=useState(false);
  useEffect(()=>{
    const sync=()=>setFullscreen(document.fullscreenElement===frame.current);
    document.addEventListener('fullscreenchange',sync);
    return ()=>document.removeEventListener('fullscreenchange',sync);
  },[]);
  async function toggleFullscreen(){
    const player=frame.current;
    if(!player)return;
    try{
      if(document.fullscreenElement===player)await document.exitFullscreen();
      else await player.requestFullscreen();
      setFullscreen(document.fullscreenElement===player);
      setError('');
    }catch{setError('باز کردن تمام‌صفحه در این مرورگر ممکن نشد.');}
  }
  const direct=Boolean(url&&!aparat);
  const playable=Boolean(id)||direct;
  function play(){
    setStarted(true);
    if(media.current)void media.current.play().catch(()=>{
      setError('ویدیو پخش نشد. از کنترل پخش ویدیو دوباره تلاش کنید.');
    });
  }
  return <Card className="mx-auto w-full max-w-72 rounded-2xl p-1.5 shadow-md sm:max-w-[34rem]">
    <div className="course-video relative grid aspect-video min-w-0 overflow-hidden rounded-xl bg-gradient-to-br from-slate-900 via-slate-800 to-blue-950 text-white fullscreen:h-full fullscreen:place-items-center fullscreen:rounded-none" ref={frame}>
      {id&&started&&<iframe title={title} src={'https://www.aparat.com/video/video/embed/videohash/'+id+'/vt/frame'}
        className="aspect-video h-full max-h-dvh w-full border-0"
        referrerPolicy="no-referrer" allow="fullscreen" allowFullScreen/>}
      {direct&&<video ref={media} controls={started} preload="metadata" src={url?.href} aria-label={title} playsInline
        className={cn('aspect-video h-full max-h-dvh w-full object-contain',!started&&'invisible')}/>}
      {!started&&<div className="absolute inset-0 grid place-content-center justify-items-center gap-1 px-9 pb-3 text-center sm:gap-2">
        <Button size="icon" variant="outline" aria-label="پخش ویدیو" disabled={!playable} onClick={play}
          className="size-12 rounded-full border-white/35 bg-white/15 text-white backdrop-blur-sm hover:bg-white/25 disabled:opacity-70 sm:size-14">
          <Play className="fill-current" strokeWidth={1.85} aria-hidden="true"/>
        </Button>
        <p className="m-0 text-sm font-semibold text-white sm:text-base">{title}</p>
        {!playable&&<p className="m-0 text-xs text-blue-100">ویدیو هنوز منتشر نشده است.</p>}
      </div>}
      <Button variant="outline" size="icon" className={cn('absolute end-2 bottom-2 border-white/35 bg-slate-950/45 text-white hover:bg-slate-950/75',direct&&started&&'bottom-14')}
        aria-label="تمام‌صفحه" aria-pressed={fullscreen} title={fullscreen?'خروج از تمام‌صفحه':'تمام‌صفحه'}
        onClick={()=>void toggleFullscreen()}>
        {fullscreen?<Minimize strokeWidth={1.85} aria-hidden="true"/>:<Icon name="fullscreen"/>}
      </Button>
    </div>
    {url&&id&&started&&<Button asChild variant="link"><a href={url.href} target="_blank" rel="noreferrer">تماشا در آپارات</a></Button>}
    {error&&<p role="alert">{error}</p>}
  </Card>;
}

function QuizPage({quiz,course,chapter,mutate}:{quiz:Quiz;course:Course;chapter?:Chapter;
  mutate:(payload:unknown)=>Promise<number>}){
  const id=useId();
  const [answers,setAnswers]=useState<Record<number,number>>({});
  const [score,setScore]=useState<number|null>(quiz.score);
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  async function submit(event:FormEvent){
    event.preventDefault();
    if(busy||quiz.questions.length!==Object.keys(answers).length)return;
    setBusy(true);setError('');
    try{setScore(await mutate({course:course.code,item:quiz.code,answers:quiz.questions.map((_,index)=>answers[index])}));}
    catch(cause){setError(persianError(cause));}
    finally{setBusy(false);}
  }
  const next=chapter&&course.chapters[course.chapters.indexOf(chapter)+1];
  return <section className="academy-quiz-page">
    <h2>{chapter?'آزمون فصل '+chapter.title:'پیش‌آزمون '+course.title}</h2>
    <p>{chapter?'حداقل ۶۷٪ برای قبولی لازم است.':'پیش‌آزمون میزان آمادگی اولیه را نشان می‌دهد.'}</p>
    <form className="grid gap-3" onSubmit={submit}>
      {quiz.questions.map((question,index)=><Card className="learning-question p-3" key={question.text} role="group" aria-labelledby={id+'-'+index}>
        <h3 id={id+'-'+index}><BidiText text={question.text}/></h3>
        {question.choices.map((choice,i)=><label className="flex min-h-11 cursor-pointer items-center gap-2" key={choice}>
          <input type="radio" name={id+'-'+index} checked={answers[index]===i} disabled={busy}
            onChange={()=>setAnswers(previous=>({...previous,[index]:i}))}/><BidiText text={choice}/>
        </label>)}
      </Card>)}
      <Button type="submit" className="justify-self-start" disabled={busy||Object.keys(answers).length!==quiz.questions.length}>ثبت نتیجهٔ آزمون</Button>
    </form>
    {error&&<p role="alert">{error}</p>}
    {score!==null&&<p role="status">امتیاز <bdi dir="ltr">{fa.format(score)}٪</bdi>{chapter?(score>=67?' · قبول شدید':' · دوباره تلاش کنید'):' · ثبت شد'}</p>}
    {next&&score!==null&&score>=67&&<Button asChild variant="link"><a href={academyHref(course.code,next.code,next.lessons[0].code)}>ورود به فصل بعد</a></Button>}
  </section>;
}

function Certification({course,csrf,accountName,reload}:{course:Course;csrf:string;accountName?:string;reload:()=>void}){
  const dialog=useRef<HTMLDialogElement>(null);
  const id=useId();
  const [name,setName]=useState(accountName??'');
  const [certificate,setCertificate]=useState(course.certificate);
  const [code,setCode]=useState('');
  const [result,setResult]=useState('');
  const [busy,setBusy]=useState(false);
  async function issue(event:FormEvent){
    event.preventDefault();if(busy)return;
    setBusy(true);setResult('');
    try{setCertificate(await api('learning/certificate','POST',{course:course.code,name},undefined,csrf) as Certificate);reload();}
    catch(cause){setResult(persianError(cause));}
    finally{setBusy(false);}
  }
  return <Card className="learning-certification p-4">
    <h3>مسیر و وضعیت گواهینامهٔ این دوره</h3>
    <p>{fa.format(course.completed)} از {fa.format(course.total)} درس و آزمون الزامی تکمیل شده است. پیش‌آزمون باید ثبت شود و آزمون‌های فصل نمرهٔ قبولی داشته باشند.</p>
    {course.code==='financial'&&<p>{course.assessment_completed?'ارزیابی اصلی ثبت شده است.':'برای صدور، یک ارزیابی اصلی هم لازم است.'}</p>}
    <Button variant="outline" disabled={!course.eligible&&!certificate} onClick={()=>{setResult('');dialog.current?.showModal();}}>
      {certificate?'مشاهدهٔ گواهینامه':'دریافت گواهینامه'}
    </Button>
    <form className="learning-verify mt-3 grid gap-2" onSubmit={async event=>{
      event.preventDefault();if(busy)return;setBusy(true);
      try{const proof=await api('learning/verify','POST',{code},undefined,csrf) as Certificate;
        setResult('گواهینامه معتبر است. امتیاز '+fa.format(proof.score)+'، تاریخ '+date.format(new Date(proof.issued_at)));}
      catch(cause){setResult(persianError(cause));}finally{setBusy(false);}
    }}>
      <label>کد استعلام گواهینامه<Input dir="ltr" maxLength={36} value={code} onChange={event=>setCode(event.target.value)}/></label>
      <Button type="submit" variant="outline" disabled={busy||!code.trim()}>استعلام</Button>
    </form>
    {result&&<p role="status">{result}</p>}
    <UnifiedModal ref={dialog} title={'گواهینامهٔ '+course.title}>
      {certificate?<article className="learning-print-certificate">
        <h3>گواهینامهٔ {course.title}</h3><p>دارنده: {certificate.recipient}</p>
        <p>تاریخ صدور: {date.format(new Date(certificate.issued_at))} · امتیاز: {fa.format(certificate.score)}</p>
        <p>کد استعلام: <bdi dir="ltr">{certificate.code}</bdi></p>
        <ModalActions><button type="button" onClick={()=>window.print()}>چاپ / ذخیره PDF</button></ModalActions>
      </article>:<form id={id} className="coach-form" onSubmit={issue}>
        <label>نام روی گواهینامه<Input required minLength={2} maxLength={100} value={name} onChange={event=>setName(event.target.value)}/></label>
        {result&&<p role="alert">{result}</p>}
        <ModalActions><button type="submit" disabled={busy} form={id}>صدور گواهینامه</button></ModalActions>
      </form>}
    </UnifiedModal>
  </Card>;
}

export function CourseAssessmentCatalog(){
  const [courses,setCourses]=useState<Course[]>([]);
  const [error,setError]=useState('');
  const [loading,setLoading]=useState(true);
  useEffect(()=>{
    const controller=new AbortController();
    void api('learning/courses','GET',undefined,controller.signal)
      .then(result=>setCourses((result as {courses:Course[]}).courses))
      .catch(cause=>{if(!controller.signal.aborted)setError(persianError(cause));})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[]);
  if(loading)return <p role="status">در حال بارگیری آزمون‌های دوره‌ها…</p>;
  if(error)return <p role="alert">{error}</p>;
  if(!courses.length)return <p>آزمون دوره‌ای در دسترس نیست.</p>;
  return <div className="grid gap-3 md:grid-cols-2" aria-label="آزمون‌های دوره‌ها">
    {courses.map(course=>{
      const exams=[
        {title:'پیش‌آزمون',pretest:true,score:course.pretest.score,href:academyHref(course.code,'pretest')},
        ...course.chapters.map(chapter=>({title:chapter.title,pretest:false,score:chapter.quiz.score,href:academyHref(course.code,chapter.code,'quiz')})),
      ];
      return <Card asChild key={course.code} className="rounded-2xl p-4">
        <article>
          <h3 className="m-0 flex items-center gap-2 font-semibold"><GraduationCap className="text-primary" size={20} strokeWidth={1.85} aria-hidden="true"/> {course.title}</h3>
          <ul className="m-0 mt-2 list-none divide-y divide-border p-0">
            {exams.map(exam=><li key={exam.href}>
              <Button asChild variant="ghost" className="w-full justify-between px-1 text-start">
                <a href={exam.href}>
                  <span>{exam.title}</span>
                  <Badge variant={exam.score===null?'outline':exam.pretest||exam.score>=67?'success':'reference'} className="shrink-0 rounded-full">
                    {exam.score===null?'در انتظار':<>
                      {exam.pretest?'ثبت‌شده':exam.score>=67?'تکمیل‌شده':'نیاز به تکرار'} · <bdi dir="ltr">{fa.format(exam.score)}٪</bdi>
                    </>}
                  </Badge>
                </a>
              </Button>
            </li>)}
          </ul>
        </article>
      </Card>;
    })}
  </div>;
}

export function LearningPanel({csrf,accountName}:{csrf:string;accountName?:string;onLink?:(link:LearningLink)=>void}){
  const marker=useRef<HTMLDivElement>(null);
  const [route,setRoute]=useState('');
  const [data,setData]=useState<Course[]>([]);
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const [linear,setLinear]=useState(true);

  function reload(signal?:AbortSignal){
    void api('learning/courses','GET',undefined,signal).then(response=>{
      if(!signal?.aborted)setData((response as {courses:Course[]}).courses);
    }).catch(cause=>{if(!signal?.aborted)setError(persianError(cause));});
  }
  useEffect(()=>{
    const controller=new AbortController();
    const update=()=>setRoute(location.hash);
    update();window.addEventListener('hashchange',update);
    reload(controller.signal);
    return ()=>{controller.abort();window.removeEventListener('hashchange',update);};
  },[]);
  useLayoutEffect(()=>{const scroller=marker.current?.closest('.coach-scroll');if(scroller)scroller.scrollTop=0;},[route]);
  const [,courseCode,chapterCode,item]=route.split('/');
  const course=data.find(value=>value.code===courseCode);
  const chapter=course?.chapters.find(value=>value.code===chapterCode);
  const lesson=chapter?.lessons.find(value=>value.code===item);
  const quiz=chapterCode==='pretest'?course?.pretest:item==='quiz'?chapter?.quiz:undefined;
  async function mutate(payload:unknown){
    const response=await api('learning/activity','POST',payload,undefined,csrf) as {courses:Course[];score:number};
    setData(response.courses);
    window.dispatchEvent(new Event('coach-context-updated'));
    return response.score;
  }
  if(error&&!data.length)return <p role="alert">{error}</p>;
  if(!data.length)return <p role="status">در حال بارگیری دوره‌ها…</p>;
  if(!course)return <p>دوره پیدا نشد. <a href={academyHref('financial')}>دورهٔ سواد مالی</a></p>;
  const breadcrumb=<header className="grid gap-2">
    <nav className="flex flex-wrap items-center gap-2 text-sm text-muted" aria-label="مسیر صفحه">
      <span>دوره‌های آموزشی</span><span aria-hidden="true">/</span><span>{course.title}</span>
      {chapter&&<><span aria-hidden="true">/</span><span>{chapter.title}</span></>}
    </nav>
    <div className="academy-buttons flex flex-wrap gap-2">
      <Button asChild variant="outline"><a href="#coach"><Icon name="back"/> بازگشت به چت مربی هوشمند</a></Button>
      {chapterCode&&<Button asChild variant="ghost"><a href={academyHref(course.code)}>بازگشت به دوره</a></Button>}
    </div>
  </header>;
  if(quiz)return <div ref={marker} className="academy-page grid gap-3">{breadcrumb}<QuizPage key={route} course={course} chapter={chapter} quiz={quiz} mutate={mutate}/></div>;
  if(lesson&&chapter){
    const list=course.chapters.flatMap(value=>value.lessons.map(entry=>({chapter:value.code,lesson:entry.code})));
    const index=list.findIndex(value=>value.chapter===chapter.code&&value.lesson===lesson.code);
    const previous=list[index-1],next=list[index+1];
    return <div ref={marker} className="academy-page academy-lesson grid gap-3">
      {breadcrumb}<h2>{lesson.title}</h2><p>{fa.format(lesson.minutes)} دقیقه</p>
      <CourseVideo key={lesson.code} title="ویدیوی درس" source={lesson.video_url}/>
      <Card className="p-4"><h3>خلاصهٔ درس</h3><p>{lesson.summary}</p><h3>مثال عملی</h3><p className="mb-0"><BidiText text={lesson.example}/></p></Card>
      {error&&<p role="alert">{error}</p>}
      <div className="academy-buttons flex flex-wrap gap-2">
        <Button disabled={busy||lesson.completed} onClick={()=>void (async()=>{
          setBusy(true);setError('');
          try{await mutate({course:course.code,item:'lesson-'+lesson.code});}catch(cause){setError(persianError(cause));}
          finally{setBusy(false);}
        })()}>{lesson.completed?'درس تکمیل شد':'ثبت تکمیل درس'}</Button>
        <Button asChild variant="outline"><a href={'#coach/'+[course.code,chapter.code,lesson.code].join('/')}>پرسش از مربی هوشمند دربارهٔ این درس</a></Button>
      </div>
      <nav className="academy-buttons flex flex-wrap gap-2" aria-label="درس‌های مجاور">
        {previous&&<Button asChild variant="outline"><a href={academyHref(course.code,previous.chapter,previous.lesson)}>درس قبلی</a></Button>}
        {next&&<Button asChild variant="outline"><a href={academyHref(course.code,next.chapter,next.lesson)}>درس بعدی</a></Button>}
        {chapter.lessons.at(-1)?.code===lesson.code&&<Button asChild variant="outline"><a href={academyHref(course.code,chapter.code,'quiz')}>ورود به آزمون فصل</a></Button>}
      </nav>
    </div>;
  }
  if(chapterCode&&(!chapter||item))return <p>درس یا آزمون پیدا نشد. <a href={academyHref(course.code)}>بازگشت به دوره</a></p>;
  return <div ref={marker} className="academy-page academy-course grid gap-2 sm:gap-3">
    {breadcrumb}
    <Card>
      <CardContent className="grid gap-2.5 p-3 sm:p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="m-0! flex items-center gap-2 font-bold"><GraduationCap className="shrink-0 text-primary" aria-hidden="true" strokeWidth={1.85}/> {course.title}</h2>
          <Button asChild variant="outline" className="rounded-xl"><a href={'#coach/'+course.code}><MessageCircle strokeWidth={1.85} aria-hidden="true"/> پرسش از مربی دربارهٔ این دوره</a></Button>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {([
            [Layers,fa.format(course.chapters.length)+' فصل'],
            [BookOpen,fa.format(course.chapters.reduce((sum,part)=>sum+part.lessons.length,0))+' درس'],
            [ClipboardList,fa.format(course.chapters.length+1)+' آزمون'],
            [CalendarClock,fa.format(course.minutes)+' دقیقه'],
            [UserRound,'مدرس: '+course.instructor],
          ] as const).map(([Glyph,label])=><Badge variant="outline" key={label} className="min-h-7 rounded-full bg-canvas">
              <Glyph size={14} strokeWidth={1.85} aria-hidden="true" className="text-primary"/> {label}
            </Badge>)}
          <Badge variant="success" className="min-h-7 rounded-full bg-emerald-50 text-emerald-800">
            <TrendingUp aria-hidden="true" size={14} strokeWidth={1.85}/> پیشرفت <bdi dir="ltr">{fa.format(course.progress)}٪</bdi>
          </Badge>
        </div>
        <Progress aria-label="پیشرفت دوره" value={course.progress} className="h-1.5"/>
        <p className="m-0 text-sm text-muted">{course.description}</p>
      </CardContent>
    </Card>
    <CourseVideo key={course.code} title={'ویدیوی معرفی '+course.title} source={course.video_url}/>
    <Card className="p-3 sm:p-4">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-1.5">
        <h3 className="m-0 flex items-center gap-1.5 text-sm font-semibold sm:text-base"><Layers aria-hidden="true" size={18} strokeWidth={1.85} className="text-primary"/> سرفصل‌های دوره</h3>
        <div className="academy-display flex flex-wrap items-center gap-1" role="group" aria-label="نمای درس‌ها">
          <Button variant={linear?'default':'outline'} aria-pressed={linear} title="نمای خطی" className="px-2.5"
            onClick={()=>setLinear(true)}><List aria-hidden="true" strokeWidth={1.85}/><span className="sr-only sm:not-sr-only">نمای خطی</span></Button>
          <Button variant={!linear?'default':'outline'} aria-pressed={!linear} title="نمای مربعی" className="px-2.5"
            onClick={()=>setLinear(false)}><Grid2X2 aria-hidden="true" strokeWidth={1.85}/><span className="sr-only sm:not-sr-only">نمای مربعی</span></Button>
          <Button asChild variant="ghost" className="px-2 text-xs sm:text-sm"><a href={academyHref(course.code,'pretest')}><span><span className="sr-only sm:not-sr-only">ورود به </span>پیش‌آزمون</span></a></Button>
        </div>
      </div>
      <Accordion key={course.code+'/'+(chapter?.code??'')} type="multiple" defaultValue={chapter?[chapter.code]:[]}>
        {course.chapters.map((part,index)=><AccordionItem className="academy-chapter" key={part.code} value={part.code}>
          <AccordionTrigger>فصل {fa.format(index+1)} · {part.title}</AccordionTrigger>
          <AccordionContent className={cn('academy-lessons grid gap-2',!linear&&'square sm:grid-cols-[repeat(auto-fit,minmax(min(100%,180px),1fr))]')}>
            {part.lessons.map(entry=><Button asChild key={entry.code} variant="outline" className="flex-wrap justify-start text-start">
              <a href={academyHref(course.code,part.code,entry.code)}>
                <Icon name="learning"/> {entry.title} <small className="ms-auto text-muted">{entry.completed?'تکمیل‌شده':fa.format(entry.minutes)+' دقیقه'}</small>
              </a>
            </Button>)}
            <Button asChild variant="outline" className="justify-start"><a href={academyHref(course.code,part.code,'quiz')}>
              <Icon name="assessment"/> آزمون فصل
              {part.quiz.score!==null&&<bdi dir="ltr">{fa.format(part.quiz.score)}٪</bdi>}
            </a></Button>
          </AccordionContent>
        </AccordionItem>)}
      </Accordion>
    </Card>
    {course.code==='financial'&&!chapterCode&&<LearningPreferencesCard csrf={csrf}/>}
    <Certification key={'certificate-'+course.code} course={course} csrf={csrf} accountName={accountName} reload={reload}/>
  </div>;
}
