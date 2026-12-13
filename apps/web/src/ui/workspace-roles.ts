export const workspaceTitles={
  specialist:'کارتابل متخصص',
  admin:'مدیریت سامانه',
  hr:'گزارش سازمانی منابع انسانی',
} as const;

export type WorkspaceRole=keyof typeof workspaceTitles;
