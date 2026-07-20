/** @vitest-environment jsdom */
import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import AssistantPage from "@/app/assistant/page";
import { createConversation, createMemoryDraft, getAiProviderStatus, getConversation, getConversationContextAudit, getConversations, getReviewTask, sendConversationMessage } from "@/lib/api";
import { showToast } from "@/components/ui/Toast";

vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(window.location.search) }));
vi.mock("next/link", () => ({ default: ({ children, href }: { children: React.ReactNode; href: string }) => <a href={href}>{children}</a> }));
vi.mock("@/components/layout/PageShell", () => ({ default: ({ title, children }: { title: string; children: React.ReactNode }) => <main><h1>{title}</h1>{children}</main> }));
vi.mock("@/components/ui/Toast", () => ({ showToast: vi.fn() }));
vi.mock("@/lib/api", () => ({
  createConversation: vi.fn(),
  createMemoryDraft: vi.fn(),
  getAiProviderStatus: vi.fn().mockResolvedValue({ available: true, status: "ready", model: "deepseek-v4-flash", provider: "deepseek", source: "platform", source_label: "平台 AI 配置", base_url_host: "tokendance.space/gateway/v1", stream_enabled: true, message: null }),
  getConversation: vi.fn(),
  getConversationContextAudit: vi.fn().mockResolvedValue({ items: [] }),
  getConversations: vi.fn().mockResolvedValue({ items: [{ id: 1, title: "复盘对话", symbol: "600519", stock_name: "贵州茅台", review_task_id: null, status: "active", last_message_at: null, updated_at: null }] }),
  getReviewTask: vi.fn(),
  sendConversationMessage: vi.fn(),
}));

beforeEach(() => {
  window.history.replaceState(null, "", "/assistant");
  vi.mocked(getAiProviderStatus).mockResolvedValue({ available: true, status: "ready", model: "deepseek-v4-flash", provider: "deepseek", source: "platform", source_label: "平台 AI 配置", base_url_host: "tokendance.space/gateway/v1", stream_enabled: true, message: null });
  vi.mocked(getConversations).mockResolvedValue({ items: [{ id: 1, title: "复盘对话", symbol: "600519", stock_name: "贵州茅台", review_task_id: null, status: "active", last_message_at: null, updated_at: null }] });
  vi.mocked(getConversationContextAudit).mockResolvedValue({ items: [] });
  vi.mocked(getConversation).mockResolvedValue({ id: 1, title: "复盘对话", symbol: "600519", stock_name: "贵州茅台", review_task_id: null, status: "active", messages: [] });
  vi.mocked(createConversation).mockResolvedValue({ id: 2, title: "贵州茅台 复盘", symbol: "600519", stock_name: "贵州茅台", review_task_id: 1, status: "active", last_message_at: null, updated_at: null });
});

afterEach(() => { cleanup(); vi.clearAllMocks(); });

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((resolvePromise, rejectPromise) => {
    resolve = resolvePromise;
    reject = rejectPromise;
  });
  return { promise, resolve, reject };
}

describe("AI复盘陪伴交互", () => {
  it("shows the active provider source without exposing a key", async () => {
    render(<AssistantPage />);
    expect(await screen.findByText("AI服务已连接 · deepseek-v4-flash")).toBeInTheDocument();
    expect(screen.getByText("平台 AI 配置 · tokendance.space/gateway/v1")).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("Bearer");
  });

  it("sends through the deterministic fallback when the provider is unavailable", async () => {
    vi.mocked(getAiProviderStatus).mockResolvedValue({ available: false, status: "not_configured", model: null, provider: null, source: null, source_label: null, base_url_host: null, stream_enabled: false, message: "模型未配置" });
    const fallbackConversation = {
      id: 1,
      title: "复盘对话",
      symbol: "600519",
      stock_name: "贵州茅台",
      review_task_id: null,
      status: "active",
      messages: [{
        id: 12,
        role: "assistant",
        content: "当前为事实与复盘提纲，未调用 AI 模型。",
        status: "fallback_completed",
        response_mode: "deterministic_fallback",
        fallback_reason: "not_configured",
        provider: null,
        model: null,
        prompt_version: "companion_v3",
        context_ids: { formal_score_id: 7 },
        tool_calls: ["formal_stock_context"],
        data_as_of: "2026-07-17",
        context_counts: { confirmed_memories: 2, reflections: 1, formal_scores: 1 },
        created_at: null,
      }],
    };
    vi.mocked(getConversation)
      .mockResolvedValueOnce({ ...fallbackConversation, messages: [] })
      .mockResolvedValue(fallbackConversation);
    vi.mocked(getConversationContextAudit).mockResolvedValue({ items: [{
      message_id: 12,
      response_mode: "deterministic_fallback",
      fallback_reason: "not_configured",
      provider: null,
      model: null,
      prompt_version: "companion_v3",
      context_ids: { formal_score_id: 7 },
      tool_calls: ["formal_stock_context"],
      data_as_of: "2026-07-17",
      context_counts: { confirmed_memories: 2, reflections: 1, formal_scores: 1 },
      truncated: false,
      request_id: "request-1",
    }] });
    vi.mocked(sendConversationMessage).mockResolvedValue({ message_id: 12, status: "fallback_completed", content: "当前为事实与复盘提纲，未调用 AI 模型。", reused: false, response_mode: "deterministic_fallback", fallback_reason: "not_configured", provider: null, model: null, prompt_version: "companion_v3", context_ids: { formal_score_id: 7 }, tool_calls: ["formal_stock_context"], data_as_of: "2026-07-17", context_summary: { confirmed_memories: 2, reflections: 1, formal_scores: 1 } });

    render(<AssistantPage />);

    const input = await screen.findByPlaceholderText("模型未配置时，仍可使用事实与复盘提纲梳理你的担忧和待验证问题…");
    expect(input).not.toBeDisabled();
    fireEvent.change(input, { target: { value: "帮我整理需要验证的问题" } });
    fireEvent.click(screen.getByRole("button", { name: "发送消息" }));

    await waitFor(() => expect(sendConversationMessage).toHaveBeenCalledWith(1, "帮我整理需要验证的问题", expect.any(String)));
    expect(await screen.findAllByText("事实与复盘提纲（未调用模型）")).toHaveLength(2);
    expect(screen.getByText("未配置模型，已使用本地受控事实整理")).toBeVisible();
    expect(screen.getAllByText("数据截至 2026-07-17").length).toBeGreaterThan(0);
    expect(screen.getAllByText("已引用：记忆 2 · 复盘 1 · 评分 1").length).toBeGreaterThan(0);

  });

  it("distinguishes discarded model output from an uncalled model", async () => {
    vi.mocked(getConversation).mockResolvedValue({
      id: 1,
      title: "复盘对话",
      symbol: "600519",
      stock_name: "贵州茅台",
      review_task_id: null,
      status: "active",
      messages: [{
        id: 13,
        role: "assistant",
        content: "本内容由本地规则整理，未采用模型输出。",
        status: "fallback_completed",
        response_mode: "deterministic_fallback",
        fallback_reason: "invalid_structure",
        provider: "deepseek",
        model: "deepseek-v4-flash",
        prompt_version: "companion_v3",
        context_ids: {},
        tool_calls: ["formal_stock_context"],
        data_as_of: "2026-07-17",
        context_counts: { confirmed_memories: 0, reflections: 0, formal_scores: 1 },
        created_at: null,
      }],
    });
    vi.mocked(getConversationContextAudit).mockResolvedValue({ items: [{
      message_id: 13,
      response_mode: "deterministic_fallback",
      fallback_reason: "invalid_structure",
      provider: "deepseek",
      model: "deepseek-v4-flash",
      prompt_version: "companion_v3",
      context_ids: {},
      tool_calls: ["formal_stock_context"],
      data_as_of: "2026-07-17",
      context_counts: { confirmed_memories: 0, reflections: 0, formal_scores: 1 },
      truncated: false,
      request_id: "request-2",
    }] });

    render(<AssistantPage />);

    expect(await screen.findByText("模型输出不符合陪伴结构，已使用本地受控事实整理")).toBeVisible();
    expect(screen.getAllByText("事实与复盘提纲（模型输出未采用）")).toHaveLength(2);
    expect(screen.getByText("deterministic fallback · invalid_structure")).toBeVisible();
    expect(screen.queryByText("事实与复盘提纲（未调用模型）")).not.toBeInTheDocument();
  });

  it("uses neutral labels when a historical deterministic fallback has no reason record", async () => {
    vi.mocked(getConversation).mockResolvedValue({
      id: 1,
      title: "历史复盘对话",
      symbol: "600519",
      stock_name: "贵州茅台",
      review_task_id: null,
      status: "active",
      messages: [{
        id: 14,
        role: "assistant",
        content: "历史事实与复盘提纲。",
        status: "fallback_completed",
        response_mode: "deterministic_fallback",
        provider: null,
        model: null,
        prompt_version: "companion_v3",
        context_ids: {},
        tool_calls: ["formal_stock_context"],
        data_as_of: "2026-07-17",
        context_counts: { confirmed_memories: 0, reflections: 0, formal_scores: 1 },
        created_at: null,
      }],
    });
    vi.mocked(getConversationContextAudit).mockResolvedValue({ items: [{
      message_id: 14,
      response_mode: "deterministic_fallback",
      provider: null,
      model: null,
      prompt_version: "companion_v3",
      context_ids: {},
      tool_calls: ["formal_stock_context"],
      data_as_of: "2026-07-17",
      context_counts: { confirmed_memories: 0, reflections: 0, formal_scores: 1 },
      truncated: false,
      request_id: "request-3",
    }] });

    render(<AssistantPage />);

    expect(await screen.findAllByText("历史事实提纲（调用状态未记录）")).toHaveLength(2);
    expect(screen.getByText("降级原因未记录")).toBeVisible();
    expect(screen.getByText("deterministic fallback · 降级原因未记录")).toBeVisible();
    expect(screen.queryByText("事实与复盘提纲（模型调用未完成或输出未采用）")).not.toBeInTheDocument();
  });

  it("only pre-fills the textarea when a companion starter is selected", async () => {
    render(<AssistantPage />);
    const starter = await screen.findByRole("button", { name: "帮我整理我现在最担心的是什么" });
    const input = screen.getByPlaceholderText("说说你对某只股票的判断、担忧或变化…");
    fireEvent.click(starter);
    expect(input).toHaveValue("帮我整理我现在最担心的是什么");
    expect(sendConversationMessage).not.toHaveBeenCalled();
  });

  it("keeps the newest conversation data when an older load resolves later", async () => {
    const firstConversation = deferred<Awaited<ReturnType<typeof getConversation>>>();
    const secondConversation = deferred<Awaited<ReturnType<typeof getConversation>>>();
    const firstAudit = deferred<Awaited<ReturnType<typeof getConversationContextAudit>>>();
    const secondAudit = deferred<Awaited<ReturnType<typeof getConversationContextAudit>>>();
    vi.mocked(getConversations).mockResolvedValue({ items: [
      { id: 1, title: "旧对话", symbol: null, stock_name: null, review_task_id: null, status: "active", last_message_at: null, updated_at: null },
      { id: 2, title: "新对话", symbol: null, stock_name: null, review_task_id: null, status: "active", last_message_at: null, updated_at: null },
    ] });
    vi.mocked(getConversation).mockImplementation((id) => id === 1 ? firstConversation.promise : secondConversation.promise);
    vi.mocked(getConversationContextAudit).mockImplementation((id) => id === 1 ? firstAudit.promise : secondAudit.promise);

    render(<AssistantPage />);
    await waitFor(() => expect(getConversation).toHaveBeenCalledWith(1));
    fireEvent.click(screen.getByRole("button", { name: /新对话/ }));
    await waitFor(() => expect(getConversation).toHaveBeenCalledWith(2));

    secondConversation.resolve({ id: 2, title: "新对话", symbol: null, stock_name: null, review_task_id: null, status: "active", messages: [{ id: 22, role: "assistant", content: "新会话回复", status: "completed", response_mode: "model", created_at: null }] });
    secondAudit.resolve({ items: [] });
    expect(await screen.findByText("新会话回复")).toBeVisible();

    firstConversation.resolve({ id: 1, title: "旧对话", symbol: null, stock_name: null, review_task_id: null, status: "active", messages: [{ id: 11, role: "assistant", content: "旧会话回复", status: "completed", response_mode: "model", created_at: null }] });
    firstAudit.resolve({ items: [] });
    await act(async () => { await Promise.resolve(); });

    expect(screen.getByText("新会话回复")).toBeVisible();
    expect(screen.queryByText("旧会话回复")).not.toBeInTheDocument();
  });

  it("does not report a stale conversation-load failure after unmount", async () => {
    const conversation = deferred<Awaited<ReturnType<typeof getConversation>>>();
    const audit = deferred<Awaited<ReturnType<typeof getConversationContextAudit>>>();
    vi.mocked(getConversation).mockReturnValue(conversation.promise);
    vi.mocked(getConversationContextAudit).mockReturnValue(audit.promise);
    const { unmount } = render(<AssistantPage />);
    await waitFor(() => expect(getConversation).toHaveBeenCalledWith(1));

    unmount();
    await act(async () => {
      conversation.reject(new Error("已卸载的加载失败"));
      audit.resolve({ items: [] });
      await Promise.resolve();
    });

    expect(showToast).not.toHaveBeenCalled();
  });

  it("marks assistant history without response metadata as an unrecorded source", async () => {
    vi.mocked(getConversation).mockResolvedValue({
      id: 1,
      title: "复盘对话",
      symbol: "600519",
      stock_name: "贵州茅台",
      review_task_id: null,
      status: "active",
      messages: [{ id: 31, role: "assistant", content: "历史回复", status: "completed", created_at: null }],
    });
    vi.mocked(getConversationContextAudit).mockResolvedValue({ items: [{
      message_id: 31,
      response_mode: null,
      fallback_reason: null,
      provider: null,
      model: null,
      prompt_version: null,
      context_ids: {},
      tool_calls: [],
      data_as_of: null,
      context_counts: {},
      truncated: false,
      request_id: null,
    }] });

    render(<AssistantPage />);

    expect(await screen.findAllByText("来源未记录/历史回复")).toHaveLength(2);
    expect(screen.queryByText("AI 陪伴")).not.toBeInTheDocument();
  });

  it("locks a first send synchronously and reuses one idempotency key for the user action", async () => {
    const created = deferred<Awaited<ReturnType<typeof createConversation>>>();
    const sent = deferred<Awaited<ReturnType<typeof sendConversationMessage>>>();
    vi.mocked(getConversations).mockResolvedValue({ items: [] });
    vi.mocked(createConversation).mockReturnValue(created.promise);
    vi.mocked(sendConversationMessage).mockReturnValue(sent.promise);

    render(<AssistantPage />);
    const input = await screen.findByPlaceholderText("说说你对某只股票的判断、担忧或变化…");
    fireEvent.change(input, { target: { value: "首次发送需要核验的问题" } });
    const button = screen.getByRole("button", { name: "发送消息" });
    fireEvent.click(button);
    fireEvent.click(button);

    expect(createConversation).toHaveBeenCalledTimes(1);
    created.resolve({ id: 9, title: "首次发送需要核验的问题", symbol: null, stock_name: null, review_task_id: null, status: "active" });
    await waitFor(() => expect(sendConversationMessage).toHaveBeenCalledTimes(1));
    const idempotencyKey = vi.mocked(sendConversationMessage).mock.calls[0][2];
    expect(idempotencyKey).toEqual(expect.any(String));
    expect(idempotencyKey).not.toBe("");

    sent.resolve({ message_id: 99, status: "completed", content: "回复", reused: false, response_mode: "model", fallback_reason: null, provider: "deepseek", model: "deepseek-chat", prompt_version: "companion_v3", context_ids: {}, tool_calls: [], data_as_of: null, context_summary: {} });
    await waitFor(() => expect(sendConversationMessage).toHaveBeenCalledTimes(1));
    fireEvent.change(input, { target: { value: "下一次发送" } });
    await waitFor(() => expect(button).not.toBeDisabled());
  });

  it("reconciles failed sends and preserves the question for retry", async () => {
    vi.mocked(sendConversationMessage).mockRejectedValue(new Error("AI 服务响应超时"));
    render(<AssistantPage />);
    const input = await screen.findByPlaceholderText("说说你对某只股票的判断、担忧或变化…");
    fireEvent.change(input, { target: { value: "我需要核验收入增长假设" } });
    fireEvent.click(screen.getByRole("button", { name: "发送消息" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("本次回复未生成");
    expect(input).toHaveValue("我需要核验收入增长假设");
    await waitFor(() => expect(getConversation).toHaveBeenCalledTimes(2));
  });

  it("shows an explicit pending reply and locks conversation switching while sending", async () => {
    vi.mocked(sendConversationMessage).mockImplementation(() => new Promise(() => undefined));
    render(<AssistantPage />);
    const input = await screen.findByPlaceholderText("说说你对某只股票的判断、担忧或变化…");
    fireEvent.change(input, { target: { value: "请帮我整理待验证事项" } });
    fireEvent.click(screen.getByRole("button", { name: "发送消息" }));

    expect(await screen.findByText("AI 正在整理受控上下文并生成回复…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "新建对话" })).toBeDisabled();
    expect(screen.getByRole("button", { name: /复盘对话/ })).toBeDisabled();
  });

  it("keeps the stock and review task when starting a new review conversation", async () => {
    window.history.replaceState(null, "", "/assistant?mode=review&review_task_id=1&symbol=600519");
    vi.mocked(getReviewTask).mockResolvedValue({ id: 1, symbol: "600519", stock_name: "贵州茅台", task_type: "user_requested", trigger_reason: "主动复盘", status: "pending", due_at: null, started_at: null, completed_at: null, source_memory_id: 1, source_reflection_id: null, result_reflection_id: null, ai_suggested: false, current_facts: { data_as_of: "2026-07-15" }, source_memory: null, created_at: null, updated_at: null });
    render(<AssistantPage />);
    fireEvent.click(await screen.findByRole("button", { name: "新建对话" }));
    await waitFor(() => expect(createConversation).toHaveBeenCalledWith(expect.objectContaining({ symbol: "600519", stock_name: "贵州茅台", review_task_id: 1 })));
  });

  it("keeps stock context when saving a conversation message as a memory draft", async () => {
    vi.mocked(getConversation).mockResolvedValue({
      id: 1,
      title: "贵州茅台 复盘",
      symbol: "600519",
      stock_name: "贵州茅台",
      review_task_id: null,
      status: "active",
      messages: [{ id: 11, role: "user", content: "周末模拟复盘记录", status: "completed", created_at: null }],
    });
    render(<AssistantPage />);

    fireEvent.click(await screen.findByRole("button", { name: "保存为记忆草稿" }));

    await waitFor(() => expect(createMemoryDraft).toHaveBeenCalledWith("quick", {
      original_text: "周末模拟复盘记录",
      symbol: "600519",
      stock_name: "贵州茅台",
      conversation_id: 1,
      occurred_on: new Date().toISOString().slice(0, 10),
      request_ai_draft: false,
    }));
  });
});
