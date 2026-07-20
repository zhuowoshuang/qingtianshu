/**
 * Vitest 全局 setup：仅组件测试需要 jest-dom matchers。
 * 纯函数测试（node 环境）不引用本文件。
 */
import "@testing-library/jest-dom/vitest";
