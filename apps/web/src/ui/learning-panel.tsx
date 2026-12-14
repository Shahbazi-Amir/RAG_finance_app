'use client';

import {useEffect,useId,useLayoutEffect,useRef,useState,type FormEvent} from 'react';
import {api} from '../history/client';
import {BidiText} from './answer-markdown';
import {sendOnEnter} from './chat-controls';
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
import {BookOpen,CalendarClock,ClipboardList,GraduationCap,Grid2X2,Layers,List,MessageCircle,Minimize,Play,Sparkles,TrendingUp,UserRound} from 'lucide-react';

export type LearningLink={section:'assessment'|'actions';code:string};
export type CourseProgress={code:string;title:string;progress:number};
type Certificate={code:string;issued_at:string;score:number;recipient:string};
type Lesson={code:string;title:string;summary:string;example:string;video_url:string|null;minutes:number;completed:boolean};
type Quiz={code:string;score:number|null;questions:{text:string;choices:string[]}[]};
type Chapter={code:string;title:string;lessons:Lesson[];quiz:Quiz};
type Course=CourseProgress&{description:string;instructor:string;minutes:number;chapters:Chapter[];pretest:Quiz;
  video_url:string|null;eligible:boolean;completed:number;total:number;assessment_completed:boolean;certificate:Certificate|null};
type Reference={course:string;course_title:string;chapter:string;chapter_title:string;chapter_number:number;
  lesson:string;lesson_title:string;lesson_number:number;tip:string};
type TutorReply={reply:string;reference?:Reference;proposal?:{snapshot:number;amounts:Record<string,string>}};

type TutorTurn=TutorReply&{question:string;saved?:boolean;dismissed?:boolean};

const fa=new Intl.NumberFormat('fa-IR');
const date=new Intl.DateTimeFormat('fa-IR',{dateStyle:'long',timeZone:'Asia/Tehran'});
const prompts=['چطور بدهی‌هامو کم کنم؟','چطور مدیریت پول کنم؟','چطور از پولم درست استفاده کنم؟','چطور صندوق اضطراری بسازم؟'];
const amounts:Record<string,string>={monthly_income:'درآمد ماهانه',monthly_expenses:'هزینهٔ ماهانه',
  monthly_installments:'اقساط ماهانه',emergency_fund:'صندوق اضطراری'};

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
  return <Card className="mx-auto w-full max-w-80 rounded-2xl p-1.5 shadow-md sm:max-w-[34rem]">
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

function CourseChat({csrf,topic,prompt,messages,setMessages,connected,setConnected}:{
  csrf:string;topic?:string[];prompt?:string;messages:TutorTurn[];
  setMessages:React.Dispatch<React.SetStateAction<TutorTurn[]>>;connected:boolean;setConnected:(value:boolean)=>void;
}){
  const [text,setText]=useState(prompt??'');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const log=useRef<HTMLDivElement>(null);
  useLayoutEffect(()=>{
    const scroller=log.current?.closest('.coach-scroll');
    if(scroller)scroller.scrollTop=messages.length?scroller.scrollHeight:0;
  },[messages.length]);
  async function send(question:string){
    if(!question.trim()||busy)return;
    setBusy(true);setError('');setText('');
    try{
      const answer=await api('learning/coach','POST',{question,connected,lesson:topic},undefined,csrf) as TutorReply;
      setMessages(previous=>[...previous,{...answer,question}]);
    }catch(cause){setText(question);setError(persianError(cause));}
    finally{setBusy(false);}
  }
  async function confirm(index:number){
    const message=messages[index];
    if(!message.proposal||busy)return;
    setBusy(true);setError('');
    try{
      await api('learning/coach','POST',{question:message.question,connected:true,confirm:message.proposal.snapshot},undefined,csrf);
      setMessages(previous=>previous.map((item,i)=>index===i?{...item,saved:true}:item));
      window.dispatchEvent(new Event('coach-context-updated'));
    }catch(cause){setError(persianError(cause));}
    finally{setBusy(false);}
  }
  return <div className="academy-chat flex min-w-0 flex-1 flex-col">
      <div ref={log} className="academy-message-pane flex-1" role="log" aria-label="چت مربی هوشمند">
        <div className="history-messages">
          {messages.length===0&&<div className="chat-welcome mx-auto max-w-2xl px-1">
            <div className="mx-auto mb-4 grid size-15 place-items-center rounded-2xl border border-blue-100 bg-gradient-to-br from-blue-50 to-indigo-100 text-primary shadow-sm">
              <Sparkles aria-hidden="true" size={27} strokeWidth={1.85}/>
            </div>
            <h2 className="font-bold">مربی هوشمند</h2>
            <p className="mx-auto mb-5 max-w-sm text-sm text-muted">پرسش مالی‌تان را بپرسید و برای تمرین بیشتر به درس مرتبط بروید.</p>
            <div className="mx-auto grid max-w-xl gap-2 sm:grid-cols-2">{prompts.map(question=><Button variant="outline" key={question}
              className="group min-h-12 justify-between whitespace-normal rounded-xl px-3 text-start leading-snug text-foreground shadow-sm hover:border-blue-200 hover:text-primary hover:shadow-md motion-safe:transition"
              disabled={busy} onClick={()=>void send(question)}>
              <span>{question}</span><span className="text-primary motion-safe:transition-transform motion-safe:group-hover:-translate-x-0.5"><Icon name="next"/></span>
            </Button>)}</div>
          </div>}
          {messages.map((message,index)=><div className="message-set" key={index}>
            <article className="history-user"><BidiText text={message.question}/></article>
            <article className="history-answer">
              <p><BidiText text={message.reply}/></p>
              {message.reference&&<Card className="lesson-reference mt-3 border-reference/30 bg-reference-soft p-3">
                <strong className="flex items-center gap-2"><span className="text-reference"><Icon name="learning"/></span> {message.reference.course_title} · فصل {fa.format(message.reference.chapter_number)}: {message.reference.chapter_title} · درس {fa.format(message.reference.lesson_number)}</strong>
                <p>{message.reference.lesson_title} · {message.reference.tip}</p>
                <Button asChild variant="link"><a href={academyHref(message.reference.course,message.reference.chapter,message.reference.lesson)}>
                  ورود به این درس <Icon name="next"/></a></Button>
              </Card>}
              {message.proposal&&!message.dismissed&&(message.saved?<p className="profile-proposal-saved">مبلغ در پروندهٔ مالی ثبت شد.</p>:
                <div className="profile-proposal">
                  {Object.entries(message.proposal.amounts).map(([field,value])=><span key={field}>{amounts[field]} · <BidiText text={value+' تومان'}/></span>)}
                  <Button disabled={busy} onClick={()=>void confirm(index)}>تأیید و ثبت</Button>
                  <Button variant="outline" disabled={busy} onClick={()=>
                    setMessages(previous=>previous.map((item,i)=>index===i?{...item,dismissed:true}:item))}>انصراف</Button>
                </div>)}
            </article>
          </div>)}
          {busy&&<p role="status">در حال بررسی پرسش…</p>}
          {error&&<p role="alert">{error}</p>}
        </div>
      </div>
      <form className="academy-compose sticky bottom-0 z-10 mt-auto bg-gradient-to-t from-canvas via-canvas to-transparent px-3 pb-[max(.75rem,env(safe-area-inset-bottom))] pt-2 sm:px-6"
        onSubmit={event=>{event.preventDefault();void send(text);}}>
        <Card className="mx-auto grid max-w-[52rem] rounded-2xl border-slate-200 bg-white px-3 pb-2 shadow-md focus-within:ring-2 focus-within:ring-primary/25">
          <label className="flex min-h-11 w-fit cursor-pointer items-center gap-2 text-sm text-muted">
            <span className="relative inline-flex">
              <input type="checkbox" role="switch" className="peer sr-only" checked={connected}
                onChange={event=>setConnected(event.target.checked)}/>
              <span aria-hidden="true" className="relative h-6 w-11 rounded-full bg-muted/40 after:absolute after:start-0.5 after:top-0.5 after:size-5 after:rounded-full after:bg-white after:content-[''] peer-checked:bg-primary peer-checked:after:start-[1.375rem] peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-primary"/>
            </span>
            متصل به پروندهٔ مالی من
          </label>
          <div className="flex min-w-0 items-end gap-2 border-t border-border/70 pt-1.5">
            <textarea className="min-w-0 flex-1 resize-none rounded-md border-0 bg-transparent p-2 text-foreground placeholder:text-muted focus-visible:outline-none"
              aria-label="پرسش از مربی هوشمند" placeholder="پرسش خود را بنویسید…" value={text} rows={2}
              onChange={event=>setText(event.target.value)} onKeyDown={sendOnEnter} maxLength={2000}/>
            <Button type="submit" className="rounded-xl px-4" disabled={busy||!text.trim()}><Icon name="send"/> ارسال</Button>
          </div>
        </Card>
      </form>
  </div>;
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
  const [messages,setMessages]=useState<TutorTurn[]>([]);
  const [connected,setConnected]=useState(true);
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
  if(!course&&courseCode&&courseCode!=='coach')return <p>دوره پیدا نشد. <a href={academyHref()}>بازگشت به مربی هوشمند</a></p>;
  if(!course){
    const topic=courseCode==='coach'?route.split('/').slice(2,5):undefined;
    const topicCourse=data.find(value=>value.code===topic?.[0]);
    const topicLesson=topicCourse?.chapters.find(value=>value.code===topic?.[1])?.lessons.find(value=>value.code===topic?.[2]);
    const prompt=topicLesson?'دربارهٔ درس «'+topicLesson.title+'» راهنمایی کن.':topicCourse?'برای شروع دورهٔ «'+topicCourse.title+'» راهنمایی کن.':undefined;
    return <CourseChat key={route} csrf={csrf} topic={topic?.length===3?topic:undefined} prompt={prompt}
      messages={messages} setMessages={setMessages} connected={connected} setConnected={setConnected}/>;
  }
  const breadcrumb=<header className="grid gap-2">
    <nav className="flex flex-wrap items-center gap-2 text-sm text-muted" aria-label="مسیر صفحه">
      <span>مربی هوشمند</span><span aria-hidden="true">/</span><span>{course.title}</span>
      {chapter&&<><span aria-hidden="true">/</span><span>{chapter.title}</span></>}
    </nav>
    <div className="academy-buttons flex flex-wrap gap-2">
      <Button asChild variant="outline"><a href={academyHref()}><Icon name="back"/> بازگشت به چت مربی هوشمند</a></Button>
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
        <Button asChild variant="outline"><a href={academyHref('coach',course.code,chapter.code,lesson.code)}>پرسش از مربی هوشمند دربارهٔ این درس</a></Button>
      </div>
      <nav className="academy-buttons flex flex-wrap gap-2" aria-label="درس‌های مجاور">
        {previous&&<Button asChild variant="outline"><a href={academyHref(course.code,previous.chapter,previous.lesson)}>درس قبلی</a></Button>}
        {next&&<Button asChild variant="outline"><a href={academyHref(course.code,next.chapter,next.lesson)}>درس بعدی</a></Button>}
        {chapter.lessons.at(-1)?.code===lesson.code&&<Button asChild variant="outline"><a href={academyHref(course.code,chapter.code,'quiz')}>ورود به آزمون فصل</a></Button>}
      </nav>
    </div>;
  }
  if(chapterCode&&(!chapter||item))return <p>درس یا آزمون پیدا نشد. <a href={academyHref(course.code)}>بازگشت به دوره</a></p>;
  return <div ref={marker} className="academy-page academy-course grid gap-3">
    {breadcrumb}
    <Card>
      <CardContent className="grid gap-2.5 p-3 sm:p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="m-0! flex items-center gap-2 font-bold"><GraduationCap className="shrink-0 text-primary" aria-hidden="true" strokeWidth={1.85}/> {course.title}</h2>
          <Button asChild variant="outline" className="rounded-xl"><a href={academyHref('coach',course.code)}><MessageCircle strokeWidth={1.85} aria-hidden="true"/> پرسش از مربی دربارهٔ این دوره</a></Button>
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
    <Certification key={'certificate-'+course.code} course={course} csrf={csrf} accountName={accountName} reload={reload}/>
  </div>;
}
