import Link from 'next/link';
import IssueReport from './issue-report';

export default function SupportPage(){
  return <main dir="rtl" className="support-page">
    <Link href="/history">بازگشت به چت</Link>
    <h1>پشتیبانی</h1>
    <nav aria-label="بخش‌های پشتیبانی">
      <a href="#help">راهنما</a>
      <a href="#contact">راه‌های ارتباطی</a>
      <a href="#report">گزارش مشکل</a>
    </nav>
    <section id="help">
      <h2>راهنما</h2>
      <p>برای مشاهدهٔ نشست‌ها، مصرف روزانه و گفت‌وگوهای آرشیوشده، منوی حساب کاربری را باز کنید و «تنظیمات» را انتخاب کنید.</p>
      <p>اگر پاسخ خطا داشت، «تلاش مجدد» را زیر همان پاسخ بزنید.</p>
    </section>
    <section id="contact">
      <h2>راه‌های ارتباطی</h2>
      <p>شماره تماس و کانال پشتیبانی هنوز اعلام نشده‌اند.</p>
    </section>
    <section id="report">
      <h2>گزارش مشکل</h2>
      <p>توضیحات را برای ارسال به پشتیبانی آماده کنید. دریافت فایل، تیکت ثبت نمی‌کند.</p>
      <IssueReport/>
    </section>
  </main>;
}
