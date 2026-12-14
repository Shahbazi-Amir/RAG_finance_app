'use client';

import type { ComponentProps } from 'react';
import { Progress as Primitive } from 'radix-ui';
import { cn } from '../../lib/utils';

export function Progress({ className, value = null, max = 100, ...props }: ComponentProps<typeof Primitive.Root>) {
  const limit = Number.isFinite(max) && max > 0 ? max : 100;
  const current = value === null || !Number.isFinite(value) ? null : Math.max(0, Math.min(value, limit));
  return <Primitive.Root className={cn('relative h-2 w-full overflow-hidden rounded-full bg-progress/15', className)}
    value={current} max={limit} {...props}>
    <Primitive.Indicator className="h-full rounded-full bg-progress transition-[width] motion-reduce:transition-none"
      style={{ width: `${100 * (current ?? 0) / limit}%` }}/>
  </Primitive.Root>;
}
