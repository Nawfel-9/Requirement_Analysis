/** Client for the backend. Adds the login token of the user to each request. */
import type { SupabaseClient } from '@supabase/supabase-js';

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000';

type Options = {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  conversationId?: string | null;
  json?: unknown;
  form?: FormData;
};

type TestCaseChanges = {
  title?: string;
  steps?: string[];
  expected?: string;
  priority?: 'must' | 'should' | 'may' | 'unspecified';
};

export class ApiClient {
  constructor(private supabase: SupabaseClient) {}

  private async request(path: string, { method = 'GET', conversationId, json, form }: Options = {}) {
    const { data } = await this.supabase.auth.getSession();
    const headers: Record<string, string> = {
      Authorization: `Bearer ${data.session?.access_token ?? ''}`,
    };
    if (conversationId) headers['x-conversation-id'] = conversationId;
    if (json !== undefined) headers['Content-Type'] = 'application/json';

    const response = await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      body: form ?? (json === undefined ? undefined : JSON.stringify(json)),
    });
    if (response.status === 401) throw new Error('Authentication failed. Please log in again.');
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      const detail = typeof body?.detail === 'string' ? body.detail : null;
      throw new Error(detail ?? `The server answered with error ${response.status}.`);
    }
    return response;
  }

  private async json(path: string, options?: Options) {
    return (await this.request(path, options)).json();
  }

  // ----- Conversations -----

  listConversations() {
    return this.json('/conversations');
  }

  getConversation(id: string) {
    return this.json(`/conversations/${id}`);
  }

  updateConversationTitle(id: string, title: string) {
    return this.json(`/conversations/${id}/title?title=${encodeURIComponent(title)}`, { method: 'PATCH' });
  }

  deleteConversation(id: string) {
    return this.json(`/conversations/${id}`, { method: 'DELETE' });
  }

  // ----- Document and questions -----

  /** The import continues in the background: the conversation becomes ready when it is done. */
  ingestFile(file: File, conversationId?: string | null) {
    const form = new FormData();
    form.append('file', file);
    return this.json('/ingest', { method: 'POST', conversationId, form });
  }

  listRequirements(conversationId: string) {
    return this.json('/qa/requirements', { conversationId });
  }

  /** The events of the answer, as they arrive: citations, chunk, error, done. */
  async *askQuestion(conversationId: string, query: string, history: Array<{ role: string; content: string }>) {
    const response = await this.request('/qa', {
      method: 'POST',
      conversationId,
      json: { query, top_k: 5, history },
    });
    const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = '';
    while (true) {
      const { done, value } = await reader.read();
      if (done) return;
      const events = (buffer + value).split('\n\n');
      buffer = events.pop() ?? ''; // the last one may be incomplete
      for (const event of events) yield JSON.parse(event.slice('data: '.length));
    }
  }

  // ----- Test cases -----

  generateTests(conversationId: string) {
    return this.json('/generate-tests', { method: 'POST', conversationId, json: {} });
  }

  listTestCases(conversationId: string, status?: 'pending' | 'approved' | 'rejected') {
    return this.json(status ? `/tests?status=${status}` : '/tests', { conversationId });
  }

  createManualTestCase(conversationId: string, test: TestCaseChanges & { req_id: string }) {
    return this.json('/tests', { method: 'POST', conversationId, json: test });
  }

  updateTestCase(conversationId: string, id: string, changes: TestCaseChanges) {
    return this.json(`/tests/${id}`, { method: 'PUT', conversationId, json: changes });
  }

  regenerateTestCase(conversationId: string, id: string) {
    return this.json(`/tests/${id}/regenerate`, { method: 'POST', conversationId });
  }

  approveTestCase(conversationId: string, id: string) {
    return this.json(`/tests/${id}/approve`, { method: 'PUT', conversationId });
  }

  rejectTestCase(conversationId: string, id: string) {
    return this.json(`/tests/${id}/reject`, { method: 'PUT', conversationId });
  }

  deleteTestCase(conversationId: string, id: string) {
    return this.json(`/tests/${id}`, { method: 'DELETE', conversationId });
  }

  /** Saves the test cases as tests.csv on the computer of the user. */
  async downloadTests(conversationId: string) {
    const response = await this.request('/generate-tests/export/tests.csv', { conversationId });
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement('a');
    link.href = url;
    link.download = 'tests.csv';
    link.click();
    URL.revokeObjectURL(url);
  }
}

export function createApiClient(supabase: SupabaseClient) {
  return new ApiClient(supabase);
}
