import { useLayoutEffect, useRef, useState } from 'react';

export const READER_HEIGHT_KEY = 'rates.report-reader.extra-height';
export const MAX_READER_EXTRA_HEIGHT = 4000;

export function useReaderLayout() {
  const anchor = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 0, height: 420 });
  const [extraHeight, setExtraHeight] = useState(() => {
    try {
      const saved = Number(localStorage.getItem(READER_HEIGHT_KEY));
      return Number.isFinite(saved) &&
        saved >= 0 &&
        saved <= MAX_READER_EXTRA_HEIGHT
        ? saved
        : 0;
    } catch {
      return 0;
    }
  });
  const changeExtraHeight = (next: number) => {
    const value = Math.round(
      Math.max(0, Math.min(MAX_READER_EXTRA_HEIGHT, next)),
    );
    setExtraHeight(value);
    try {
      localStorage.setItem(READER_HEIGHT_KEY, String(value));
    } catch {
      /* Resizing remains available when browser storage is disabled. */
    }
  };

  useLayoutEffect(() => {
    const element = anchor.current;
    if (!element) return;
    let pending = 0;
    const measure = () => {
      const box = element.getBoundingClientRect();
      // A document coordinate keeps ordinary page scrolling from changing height.
      const top = Math.max(0, box.top + window.scrollY);
      const height = Math.max(
        420,
        (window.visualViewport?.height ?? innerHeight) - top - 20,
      );
      setSize((previous) =>
        previous.width === box.width && previous.height === height
          ? previous
          : { width: box.width, height },
      );
    };
    const schedule = () => {
      cancelAnimationFrame(pending);
      pending = requestAnimationFrame(measure);
    };
    const resize = new ResizeObserver(schedule);
    const mutation = new MutationObserver(() => {
      observe();
      schedule();
    });
    const observe = () => {
      resize.disconnect();
      mutation.disconnect();
      // Observe the surrounding chrome, including newly inserted alert banners.
      for (
        let node: Element | null = element;
        node && node !== document.body;
        node = node.parentElement
      ) {
        resize.observe(node);
        if (node.parentElement)
          mutation.observe(node.parentElement, { childList: true });
        for (
          let sibling = node.previousElementSibling;
          sibling;
          sibling = sibling.previousElementSibling
        )
          resize.observe(sibling);
      }
    };
    observe();
    measure();
    window.addEventListener('resize', schedule);
    window.visualViewport?.addEventListener('resize', schedule);
    return () => {
      cancelAnimationFrame(pending);
      resize.disconnect();
      mutation.disconnect();
      window.removeEventListener('resize', schedule);
      window.visualViewport?.removeEventListener('resize', schedule);
    };
  }, []);

  return { anchor, ...size, extraHeight, changeExtraHeight };
}
