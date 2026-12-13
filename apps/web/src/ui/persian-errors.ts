const messages:Record<number,string>={
  400:'مقادیر فرم را بررسی و دوباره تلاش کنید.',
  401:'لطفاً دوباره وارد حساب کاربری شوید.',
  403:'دسترسی به این بخش تأیید نشد.',
  404:'این مورد دیگر در دسترس نیست. صفحه را تازه کنید.',
  409:'نسخهٔ ذخیره‌شده تغییر کرده است. صفحه را تازه کنید.',
  413:'حجم فایل یا داده بیش از حد مجاز است.',
  422:'مقادیر این فرم را بررسی و دوباره ذخیره کنید.',
  429:'درخواست‌ها زیاد است. کمی بعد دوباره تلاش کنید.',
};

export function persianError(error:unknown):string{
  if(error instanceof FormError)return error.message;
  const status=typeof error==='number'?error:
    error&&typeof error==='object'&&'status' in error&&typeof error.status==='number'?error.status:0;
  return messages[status]??'ارتباط با سامانه برقرار نشد. کمی بعد دوباره تلاش کنید.';
}

export class FormError extends Error {
  constructor(status:number){super(persianError(status));}
}
