import { useEffect } from "react";

const VERTICAL_HANDOFF_SELECTOR = '[data-scroll-handoff="vertical"]';
const PIXELS_PER_LINE = 16;

function normalizeWheelDelta(delta: number, deltaMode: number, pageSize: number): number {
  if (deltaMode === WheelEvent.DOM_DELTA_LINE) {
    return delta * PIXELS_PER_LINE;
  }
  if (deltaMode === WheelEvent.DOM_DELTA_PAGE) {
    return delta * pageSize;
  }
  return delta;
}

function canScrollVertically(element: Element, deltaY: number): boolean {
  const scrollableDistance = element.scrollHeight - element.clientHeight;
  if (scrollableDistance <= 1) {
    return false;
  }

  if (deltaY < 0) {
    return element.scrollTop > 0;
  }

  return element.scrollTop < scrollableDistance - 1;
}

function isPageScrollElement(element: Element): boolean {
  return element === document.body || element === document.documentElement || element === document.scrollingElement;
}

function isEligibleScrollContainer(element: Element): boolean {
  const overflowY = window.getComputedStyle(element).overflowY;
  return overflowY === "auto" || overflowY === "scroll" || overflowY === "overlay";
}

function findVerticalScrollHandoffTarget(source: HTMLElement, deltaY: number): Element | null {
  const pageScroller = document.scrollingElement || document.documentElement;
  let parent = source.parentElement;
  while (parent) {
    if (isPageScrollElement(parent)) {
      return canScrollVertically(pageScroller, deltaY) ? pageScroller : null;
    }

    if (isEligibleScrollContainer(parent) && canScrollVertically(parent, deltaY)) {
      return parent;
    }
    parent = parent.parentElement;
  }

  return canScrollVertically(pageScroller, deltaY) ? pageScroller : null;
}

function resolveVerticalScrollHandoff(element: HTMLElement, deltaY: number) {
  const maxScrollTop = Math.max(0, element.scrollHeight - element.clientHeight);
  if (maxScrollTop <= 1 || deltaY === 0) {
    return null;
  }

  const currentScrollTop = element.scrollTop;
  if (deltaY > 0) {
    const availableSourceDelta = Math.max(0, maxScrollTop - currentScrollTop);
    if (availableSourceDelta >= deltaY) {
      return null;
    }
    return {
      sourceDelta: availableSourceDelta,
      handoffDelta: deltaY - availableSourceDelta,
    };
  }

  const availableSourceDelta = Math.max(0, currentScrollTop);
  const requestedDelta = Math.abs(deltaY);
  if (availableSourceDelta >= requestedDelta) {
    return null;
  }
  return {
    sourceDelta: -availableSourceDelta,
    handoffDelta: deltaY + availableSourceDelta,
  };
}

export function useVerticalScrollHandoff(): void {
  useEffect(() => {
    if (typeof document === "undefined" || typeof window === "undefined") {
      return;
    }

    const onWheel = (event: WheelEvent) => {
      if (event.defaultPrevented || !(event.target instanceof Element)) {
        return;
      }

      const source = event.target.closest(VERTICAL_HANDOFF_SELECTOR);
      if (!(source instanceof HTMLElement)) {
        return;
      }

      const deltaY = normalizeWheelDelta(event.deltaY, event.deltaMode, source.clientHeight);
      const deltaX = normalizeWheelDelta(event.deltaX, event.deltaMode, source.clientWidth);
      if (Math.abs(deltaY) <= Math.abs(deltaX)) {
        return;
      }

      const handoff = resolveVerticalScrollHandoff(source, deltaY);
      if (!handoff || Math.abs(handoff.handoffDelta) <= 0.5) {
        return;
      }

      const handoffTarget = findVerticalScrollHandoffTarget(source, handoff.handoffDelta);
      if (!handoffTarget) {
        return;
      }

      event.preventDefault();
      source.scrollTop += handoff.sourceDelta;
      handoffTarget.scrollTop += handoff.handoffDelta;
    };

    document.addEventListener("wheel", onWheel, { passive: false });
    return () => document.removeEventListener("wheel", onWheel);
  }, []);
}
