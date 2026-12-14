import {BidiText} from './answer-markdown';
import {Icon} from './shell-icons';
import {Card} from '../components/ui/card';
import {Button} from '../components/ui/button';

const guides={
  assessment:['پاسخ‌هایتان را بر اساس رفتار معمول خود انتخاب کنید تا اولویت‌های یادگیری روشن شوند.','اگر هر ۳۰ روز مخارج را مرور می‌کنید، گزینه‌ای را انتخاب کنید که همین عادت را توصیف می‌کند.'],
  finance:['درآمد و هزینهٔ ماه را جدا از اقساط وارد کنید تا جریان نقد دوباره‌شماری نشود.','با ۲۰ میلیون تومان درآمد و ۱۲ میلیون تومان هزینه، قبل از اقساط ۸ میلیون تومان می‌ماند.'],
  purchase:['مبلغ خرید و جایگزین‌های آن را وارد کنید تا هزینه‌فرصت را مقایسه کنید.','برای خرید ۳ میلیون تومان، بررسی کنید آیا تعمیر وسیلهٔ فعلی با ۵۰۰ هزار تومان نیازتان را برطرف می‌کند.'],
  worksheet:['هدف و اقدام عملی را بنویسید تا بتوانید پیشرفت را مرور کنید.','هدف ۶ میلیون تومان را با سه واریز ۲ میلیون تومان پیگیری کنید.'],
} as const;

const configuredVideos:Partial<Record<keyof typeof guides,string>>={
  assessment:process.env.NEXT_PUBLIC_ASSESSMENT_GUIDE_VIDEO,
  finance:process.env.NEXT_PUBLIC_FINANCE_GUIDE_VIDEO,
  purchase:process.env.NEXT_PUBLIC_PURCHASE_GUIDE_VIDEO,
  worksheet:process.env.NEXT_PUBLIC_WORKSHEET_GUIDE_VIDEO,
};

export function SectionGuideCard({section,videoUrl}:{section:keyof typeof guides;videoUrl?:string}){
  let video:URL|undefined;
  try{
    const candidate=videoUrl??configuredVideos[section];
    if(candidate){
      const url=new URL(candidate);
      if(url.protocol==='https:'&&['aparat.com','www.aparat.com'].includes(url.hostname)&&!url.username&&!url.password)video=url;
    }
  }catch{/* No published video. */}
  return <Card asChild className="section-guide mb-3 rounded-xl border-blue-100 bg-blue-50/55 px-3 text-sm shadow-none">
    <details>
      <summary className="min-h-11 cursor-pointer content-center font-semibold text-primary"><Icon name="info"/> راهنمای تکمیل این بخش</summary>
      <div className="grid gap-2 pb-3">
        <p className="m-0">{guides[section][0]}</p>
        <p className="m-0"><strong>مثال</strong> · <BidiText text={guides[section][1]}/></p>
        {video?<Button asChild variant="outline" className="justify-self-start"><a className="section-guide-video" href={video.href} target="_blank" rel="noreferrer">تماشای راهنما در آپارات</a></Button>:
          <p className="section-guide-video m-0 text-muted">ویدیوی راهنمای این بخش به‌زودی بارگذاری می‌شود.</p>}
      </div>
    </details>
  </Card>;
}
