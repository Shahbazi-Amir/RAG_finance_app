'use client';

import type { ComponentProps } from 'react';
import { Accordion as Primitive } from 'radix-ui';
import { ChevronDown } from 'lucide-react';
import { cn } from '../../lib/utils';

export function Accordion(props: ComponentProps<typeof Primitive.Root>) {
  return <Primitive.Root dir="rtl" {...props}/>;
}

export function AccordionItem({ className, ...props }: ComponentProps<typeof Primitive.Item>) {
  return <Primitive.Item className={cn('border-b border-border last:border-b-0', className)} {...props}/>;
}

export function AccordionTrigger({ className, children, ...props }: ComponentProps<typeof Primitive.Trigger>) {
  return <Primitive.Header className="m-0">
    <Primitive.Trigger className={cn('flex min-h-11 w-full items-center justify-between gap-2 rounded-md border-0 bg-transparent p-2 text-start font-semibold text-foreground focus-visible:outline-primary [&[data-state=open]>svg]:rotate-180', className)} {...props}>
      {children}<ChevronDown aria-hidden="true" className="size-[18px] shrink-0 text-muted transition-transform" strokeWidth={1.85}/>
    </Primitive.Trigger>
  </Primitive.Header>;
}

export function AccordionContent({ className, ...props }: ComponentProps<typeof Primitive.Content>) {
  return <Primitive.Content className={cn('pb-2 [&[hidden]]:hidden', className)} {...props}/>;
}
