'use client';

import type { ComponentProps } from 'react';
import { Dialog as Primitive } from 'radix-ui';
import { X } from 'lucide-react';
import { cn } from '../../lib/utils';
import { Button } from './button';

export const Dialog = Primitive.Root;
export const DialogTrigger = Primitive.Trigger;
export const DialogClose = Primitive.Close;

export function DialogContent({ className, children, ...props }: ComponentProps<typeof Primitive.Content>) {
  return <Primitive.Portal>
    <Primitive.Overlay className="fixed inset-0 z-60 bg-foreground/55"/>
    <Primitive.Content dir="rtl" className={cn('scrollbar-none fixed top-1/2 left-1/2 z-61 grid max-h-[85dvh] w-[min(calc(100%_-_2rem),32rem)] -translate-x-1/2 -translate-y-1/2 gap-3 overflow-y-auto overscroll-contain rounded-xl border border-border bg-surface p-4 text-foreground shadow-card', className)} {...props}>
      <Primitive.Close asChild><Button variant="ghost" size="icon" className="absolute end-2 top-2" aria-label="بستن"><X strokeWidth={1.85}/></Button></Primitive.Close>
      {children}
    </Primitive.Content>
  </Primitive.Portal>;
}

export function DialogTitle({ className, ...props }: ComponentProps<typeof Primitive.Title>) {
  return <Primitive.Title className={cn('pe-12 font-semibold', className)} {...props}/>;
}

export function DialogDescription({ className, ...props }: ComponentProps<typeof Primitive.Description>) {
  return <Primitive.Description className={cn('m-0 text-sm text-muted', className)} {...props}/>;
}
