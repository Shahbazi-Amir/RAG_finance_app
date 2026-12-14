'use client';

import type { ComponentProps } from 'react';
import { Tooltip as Primitive } from 'radix-ui';
import { cn } from '../../lib/utils';

export const TooltipProvider = Primitive.Provider;
export const Tooltip = Primitive.Root;
export const TooltipTrigger = Primitive.Trigger;

export function TooltipContent({ className, sideOffset = 6, ...props }: ComponentProps<typeof Primitive.Content>) {
  return <Primitive.Portal>
    <Primitive.Content dir="rtl" sideOffset={sideOffset} className={cn('z-70 max-w-64 rounded-md bg-foreground px-3 py-1.5 text-sm text-white shadow-card', className)} {...props}/>
  </Primitive.Portal>;
}
