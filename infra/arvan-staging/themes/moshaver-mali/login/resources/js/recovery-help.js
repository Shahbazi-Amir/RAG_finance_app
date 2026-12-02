document.addEventListener('DOMContentLoaded', () => {
  const form = document.getElementById('kc-form-login');
  if (!form) return;
  const persian = document.documentElement.lang.toLowerCase().startsWith('fa');
  const help = document.createElement('details');
  const label = document.createElement('summary');
  const message = document.createElement('p');
  help.className = 'password-recovery-help';
  label.textContent = persian ? 'فراموشی رمز عبور' : 'Forgot password';
  message.textContent = persian
    ? 'بازیابی رمز عبور از طریق ایمیل در مرحلهٔ بعدی فعال می‌شود. در حال حاضر برای بازیابی با پشتیبانی تماس بگیرید.'
    : 'Email recovery will be available later. Please contact support to recover your password.';
  help.append(label, message);
  form.after(help);
}, {once: true});
