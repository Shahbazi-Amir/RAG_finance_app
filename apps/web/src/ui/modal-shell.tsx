'use client';

import type {ComponentPropsWithRef, MouseEvent} from 'react';

function closeOnBackdrop(event:MouseEvent<HTMLDialogElement>){
  if(event.target!==event.currentTarget)return;
  const {left,right,top,bottom}=event.currentTarget.getBoundingClientRect();
  if(event.clientX<left||event.clientX>=right||event.clientY<top||event.clientY>=bottom)
    event.currentTarget.close();
}

export default function ModalShell({className='',...props}:ComponentPropsWithRef<'dialog'>){
  // Native modal cancel handles Escape and restores focus to the opener.
  return <dialog {...props} dir="rtl" className={`active-sessions modal-shell ${className}`}
    onClick={closeOnBackdrop}/>;
}
