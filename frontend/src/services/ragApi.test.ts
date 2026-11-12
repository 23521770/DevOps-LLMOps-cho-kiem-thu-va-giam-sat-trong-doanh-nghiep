import { afterEach, describe, expect, it, vi } from 'vitest';

import { askQuestion, checkReadyHealth, getRuntimeVersion } from './ragApi';
import type { AskResponse, RuntimeVersion } from '../types/chat';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('RAG API contract', () => {
  it('accepts the DEMO_MOCK status returned by the local runtime', async () => {
    const payload: AskResponse = {
      request_id: 'request-1',
      question: 'Phạm vi điều chỉnh là gì?',
      answer: 'Mock retrieval result',
      status: 'DEMO_MOCK',
      error: null,
      retrieved_contexts: [],
      sources: [],
      citations: [],
      snapshot_id: 'snapshot-1',
      prompt_version: 'prompt-v1',
      embedding_mode: 'mock',
      model_version: 'mock',
      retriever_version: 'retriever-v1',
      latency_ms: 10,
    };
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => payload });
    vi.stubGlobal('fetch', fetchMock);

    await expect(askQuestion(payload.question)).resolves.toEqual(payload);
    expect(fetchMock).toHaveBeenCalledWith('/api/ask', expect.objectContaining({ method: 'POST' }));
  });

  it('surfaces the backend error detail instead of returning a false success', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: false,
      status: 503,
      json: async () => ({ detail: 'RAG chưa sẵn sàng' }),
    }));

    await expect(askQuestion('test')).rejects.toThrow('RAG chưa sẵn sàng');
  });

  it('reads version and readiness endpoints', async () => {
    const version: RuntimeVersion = {
      service: 'rag-api',
      environment: 'dev',
      release_id: 'release-1',
      snapshot_id: 'snapshot-1',
      collection: 'collection-1',
      model_version: 'mock',
      prompt_version: 'prompt-v1',
      retriever_version: 'retriever-v1',
    };
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => version })
      .mockResolvedValueOnce({ ok: true });
    vi.stubGlobal('fetch', fetchMock);

    await expect(getRuntimeVersion()).resolves.toEqual(version);
    await expect(checkReadyHealth()).resolves.toBe(true);
  });
});
