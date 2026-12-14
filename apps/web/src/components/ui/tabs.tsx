'use client';

import type { ComponentProps } from 'react';
import { Tabs as Primitive } from 'radix-ui';
import { cn } from '../../lib/utils';

export function Tabs(props: ComponentProps<typeof Primitive.Root>) {
  return <Primitive.Root dir="rtl" {...props}/>;
}

export function TabsList({ className, ...props }: ComponentProps<typeof Primitive.List>) {
  return <Primitive.List className={cn('inline-flex max-w-full flex-wrap gap-1 rounded-lg bg-canvas p-1', className)} {...props}/>;
}

export function TabsTrigger({ className, ...props }: ComponentProps<typeof Primitive.Trigger>) {
  return <Primitive.Trigger className={cn('min-h-11 rounded-md px-3 text-sm text-muted focus-visible:outline-primary data-[state=active]:bg-surface data-[state=active]:text-primary data-[state=active]:shadow-card', className)} {...props}/>;
}

export function TabsContent({ className, ...props }: ComponentProps<typeof Primitive.Content>) {
  return <Primitive.Content className={cn('mt-2 focus-visible:outline-primary', className)} {...props}/>;
}
