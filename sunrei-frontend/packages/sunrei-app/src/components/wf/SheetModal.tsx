'use client';

import { cn } from '@/lib/utils';
import { Handle } from './Handle';

interface SheetModalProps {
  open: boolean;
  isMobile: boolean;
  label: string;
  onClose: () => void;
  backdropClassName?: string;
  panelClassName?: string;
  children: React.ReactNode;
}

/** 모바일에서는 하단 시트, 데스크톱에서는 중앙 모달로 열리는 공통 다이얼로그 셸. */
export function SheetModal({
  open,
  isMobile,
  label,
  onClose,
  backdropClassName,
  panelClassName,
  children,
}: SheetModalProps) {
  if (!open) return null;
  return (
    <div
      className={cn(
        'fixed inset-0 z-[60] flex justify-center bg-black/35',
        isMobile ? 'items-end' : 'items-center p-4',
        backdropClassName,
      )}
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={label}
        onClick={(e) => e.stopPropagation()}
        className={cn(
          'bg-card overflow-hidden',
          isMobile
            ? 'w-full rounded-t-[18px]'
            : 'rounded-[18px] shadow-[0_16px_48px_rgba(0,0,0,0.2)]',
          panelClassName,
        )}
      >
        {isMobile && <Handle />}
        {children}
      </div>
    </div>
  );
}
