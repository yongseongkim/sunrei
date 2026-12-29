'use client';

import {
  useEffect,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
} from 'react';
import {
  beginVerticalDrag,
  finishVerticalDrag,
  resolveSheetModalDismissAfterDrag,
  SUPPRESS_CLICK_WINDOW_MS,
  updateVerticalDrag,
  type OverlayPlacement,
  type VerticalDragState,
} from '@/domain/layout';
import { cn } from '@/lib/utils';
import { Handle } from './Handle';

interface SheetModalProps {
  open: boolean;
  placement: OverlayPlacement;
  label: string;
  onClose: () => void;
  backdropClassName?: string;
  panelClassName?: string;
  children: React.ReactNode;
}

/**
 * 화면 폭에 따라 모바일은 전체 폭 하단 시트, Fold는 중앙 힌지를 피해 좌측 320px 하단 시트,
 * 데스크톱은 중앙 모달로 열리는 공통 다이얼로그 셸이다.
 * 시트 형태에서는 상단 핸들의 탭과 아래쪽 스와이프로 닫을 수 있다.
 */
export function SheetModal({
  open,
  placement,
  label,
  onClose,
  backdropClassName,
  panelClassName,
  children,
}: SheetModalProps) {
  const [dragY, setDragY] = useState(0);
  const dragRef = useRef<VerticalDragState | null>(null);
  const suppressClickUntilRef = useRef(0);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!open) {
      dragRef.current = null;
      setDragY(0);
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onCloseRef.current();
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [open]);

  if (!open) return null;
  const isSheet = placement !== 'center';
  const isDragging = dragY > 0;

  const releaseCapture = (event: ReactPointerEvent<HTMLElement>) => {
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
  };

  const onPointerDown = (event: ReactPointerEvent<HTMLElement>) => {
    if (event.button !== 0 && event.pointerType === 'mouse') return;
    event.currentTarget.setPointerCapture(event.pointerId);
    dragRef.current = beginVerticalDrag(
      event.pointerId,
      event.clientY,
      performance.now(),
      event.clientX,
    );
  };

  const onPointerMove = (event: ReactPointerEvent<HTMLElement>) => {
    const session = dragRef.current;
    if (!session || session.pointerId !== event.pointerId) return;
    const { state, deltaY } = updateVerticalDrag(
      session,
      event.clientY,
      performance.now(),
      event.clientX,
    );
    dragRef.current = state;
    if (state.moved) {
      setDragY(Math.max(0, deltaY));
    }
  };

  const onPointerUp = (event: ReactPointerEvent<HTMLElement>) => {
    const session = dragRef.current;
    if (!session || session.pointerId !== event.pointerId) return;
    releaseCapture(event);
    const now = performance.now();
    const result = finishVerticalDrag(
      session,
      event.clientY,
      now,
      event.clientX,
    );
    dragRef.current = null;
    setDragY(0);
    if (result.moved) {
      suppressClickUntilRef.current = now + SUPPRESS_CLICK_WINDOW_MS;
      if (
        resolveSheetModalDismissAfterDrag({
          deltaY: result.deltaY,
          velocityY: result.velocityY,
        })
      ) {
        onClose();
      }
    } else if (result.tapped) {
      suppressClickUntilRef.current = now + SUPPRESS_CLICK_WINDOW_MS;
      onClose();
    }
  };

  const onPointerCancel = (event: ReactPointerEvent<HTMLElement>) => {
    const session = dragRef.current;
    if (!session || session.pointerId !== event.pointerId) return;
    releaseCapture(event);
    dragRef.current = null;
    setDragY(0);
  };

  return (
    <div
      className={cn(
        'fixed inset-0 z-[60] flex',
        placement === 'bottom-full' && 'items-end justify-center bg-black/35',
        placement === 'bottom-left' && 'items-end justify-start bg-black/15 pl-3',
        placement === 'center' && 'items-center justify-center bg-black/35 p-4',
        backdropClassName,
      )}
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={label}
        onClick={(e) => e.stopPropagation()}
        style={
          isSheet && isDragging
            ? { transform: `translateY(${dragY}px)` }
            : undefined
        }
        className={cn(
          'overflow-hidden bg-card',
          isSheet && !isDragging && 'transition-transform duration-200 ease-out',
          placement === 'bottom-full' && 'w-full rounded-t-[18px]',
          placement === 'bottom-left' &&
            'w-[320px] max-w-[calc(100vw-24px)] rounded-t-[18px] border-x border-t border-line2 shadow-[0_-4px_24px_rgba(0,0,0,0.14)]',
          placement === 'center' &&
            'rounded-[18px] shadow-[0_16px_48px_rgba(0,0,0,0.2)]',
          panelClassName,
        )}
      >
        {isSheet && (
          <button
            type="button"
            aria-label={label}
            onClick={() => {
              if (performance.now() < suppressClickUntilRef.current) {
                suppressClickUntilRef.current = 0;
                return;
              }
              onClose();
            }}
            onPointerDown={onPointerDown}
            onPointerMove={onPointerMove}
            onPointerUp={onPointerUp}
            onPointerCancel={onPointerCancel}
            className="block w-full cursor-grab touch-none active:cursor-grabbing"
          >
            <Handle />
          </button>
        )}
        {children}
      </div>
    </div>
  );
}
