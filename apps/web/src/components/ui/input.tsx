import type { ComponentProps } from 'react';
import { cn } from '../../lib/utils';

export function Input({ className, ...props }: ComponentProps<'input'>) {
  return <input className={cn('min-h-11 w-full min-w-0 rounded-lg border border-border bg-surface px-3 text-foreground placeholder:text-muted focus-visible:outline-2 focus-visible:outline-primary disabled:opacity-50', className)} {...props}/>;
}
