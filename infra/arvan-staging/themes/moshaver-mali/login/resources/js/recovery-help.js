document.addEventListener('DOMContentLoaded', () => {
  const reset = document.getElementById('kc-reset-password-form');
  const email = reset?.querySelector('input[name="username"]');
  if (email) {
    email.type = 'email';
    email.required = true;
    email.maxLength = 254;
    email.autocomplete = 'email';
  }
  const form = document.getElementById('kc-form-login');
  if (!form) return;
  const nativeReset = [...form.querySelectorAll('a[href]')].some((link) => {
    try {
      const url = new URL(link.href, window.location.href);
      return url.origin === window.location.origin &&
        url.pathname.endsWith('/login-actions/reset-credentials');
    } catch {
      return false;
    }
  });
  if (nativeReset) return;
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
