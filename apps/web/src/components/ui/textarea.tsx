import type {ComponentProps} from 'react';
import {cn} from '../../lib/utils';

export function Textarea({className,...props}:ComponentProps<'textarea'>){
  return <textarea className={cn('min-h-28 w-full rounded-lg border border-border bg-surface px-3 py-2 text-sm focus-visible:outline-2 focus-visible:outline-primary disabled:opacity-50',className)} {...props}/>;
}
