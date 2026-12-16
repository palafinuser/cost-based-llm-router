import "@testing-library/jest-dom/vitest";

// Recharts ResizeObserver polyfill for jsdom
class ResizeObserverMock {
  observe() {}
  unobserve() {}
  disconnect() {}
}

globalThis.ResizeObserver = ResizeObserverMock;
