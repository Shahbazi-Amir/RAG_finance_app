import type { ComponentProps } from 'react';
import { Slot } from 'radix-ui';
import { cva, type VariantProps } from 'class-variance-authority';
import { cn } from '../../lib/utils';

export const buttonVariants = cva(
  'inline-flex min-h-11 items-center justify-center gap-2 rounded-lg px-3 text-sm font-medium no-underline transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:pointer-events-none disabled:opacity-50 [&_svg]:size-[18px] [&_svg]:shrink-0',
  {
    variants: {
      variant: {
        default: 'border-0 bg-primary text-white hover:bg-primary/90',
        outline: 'border border-border bg-surface text-primary hover:bg-primary-soft',
        ghost: 'border-0 bg-transparent text-foreground hover:bg-primary-soft hover:text-primary',
        link: 'border-0 bg-transparent text-primary hover:underline',
      },
      size: {
        default: '',
        icon: 'size-11 shrink-0 p-0',
      },
    },
    defaultVariants: { variant: 'default', size: 'default' },
  },
);

export function Button({ className, variant, size, asChild, type, ...props }:
  ComponentProps<'button'> & VariantProps<typeof buttonVariants> & { asChild?: boolean }) {
  const Component = asChild ? Slot.Root : 'button';
  return <Component {...(!asChild && { type: type ?? 'button' })} className={cn(buttonVariants({ variant, size }), className)} {...props}/>;
}
