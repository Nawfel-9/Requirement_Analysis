// makerkit-ui/apps/web/lib/api-client.ts
/**
 * Authenticated API client for Requirements Engineering backend.
 * Automatically injects JWT tokens from Supabase session.
 */

import { SupabaseClient } from '@supabase/supabase-js';

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000';

export class ApiClient {
    constructor(private supabase: SupabaseClient) { }

    /**
     * Get headers with JWT authentication.
     */
    private async getHeaders(conversationId?: string | null): Promise<Record<string, string>> {
        const headers: Record<string, string> = {};

        // Get JWT token from Supabase session
        try {
            const { data: { session } } = await this.supabase.auth.getSession();
            if (session?.access_token) {
                headers['Authorization'] = `Bearer ${session.access_token}`;
            } else {
                throw new Error('No active session. Please log in.');
            }
        } catch (error) {
            console.error('Failed to get session token:', error);
            throw error;
        }

        // Add conversation ID if provided
        if (conversationId) {
            headers['x-conversation-id'] = conversationId;
        }

        return headers;
    }

    /**
     * Ingest a PDF/DOCX file.
     */
    async ingestFile(file: File, conversationId?: string | null) {
        const formData = new FormData();
        formData.append('file', file);

        const headers = await this.getHeaders(conversationId);
        // FormData sets its own Content-Type boundary, so don't override

        const response = await fetch(`${API_BASE}/ingest`, {
            method: 'POST',
            headers: headers,
            body: formData,
        });

        if (!response.ok) {
            if (response.status === 401) {
                throw new Error('Authentication failed. Please log in again.');
            }
            if (response.status === 403) {
                throw new Error('Access denied to this conversation.');
            }
            const error = await response.text();
            throw new Error(`Ingestion failed: ${error}`);
        }

        return response.json();
    }

    /**
     * Build or rebuild embeddings index.
     */
    async buildIndex(conversationId: string, mode: 'rebuild' | 'append' = 'rebuild') {
        const headers = await this.getHeaders(conversationId);
        headers['Content-Type'] = 'application/json';

        const response = await fetch(`${API_BASE}/index`, {
            method: 'POST',
            headers: headers,
            body: JSON.stringify({ mode }),
        });

        if (!response.ok) {
            if (response.status === 401) {
                throw new Error('Authentication failed. Please log in again.');
            }
            const error = await response.text();
            throw new Error(`Index build failed: ${error}`);
        }

        return response.json();
    }

    /**
     * Ask a question using QA system.
     */
    async askQuestion(
        conversationId: string,
        query: string,
        options: {
            topK?: number;
            useLlm?: boolean;
            minConfidence?: number;
            history?: Array<{ role: string; content: string }>;
        } = {}
    ) {
        const headers = await this.getHeaders(conversationId);
        headers['Content-Type'] = 'application/json';

        const response = await fetch(`${API_BASE}/qa`, {
            method: 'POST',
            headers: headers,
            body: JSON.stringify({
                query,
                top_k: options.topK || 5,
                use_llm: options.useLlm !== false,
                min_confidence: options.minConfidence || 0.0,
                history: options.history || null,
            }),
        });

        if (!response.ok) {
            if (response.status === 401) {
                throw new Error('Authentication failed. Please log in again.');
            }
            const error = await response.text();
            throw new Error(`Question failed: ${error}`);
        }

        // Return async generator for SSE events
        const reader = response.body?.getReader();
        const decoder = new TextDecoder();

        if (!reader) throw new Error('No response body');

        return (async function* () {
            let buffer = '';
            while (true) {
                const { done, value } = await reader.read();
                if (done) break;

                buffer += decoder.decode(value, { stream: true });
                const lines = buffer.split('\n\n');

                // Keep the last incomplete chunk in buffer
                buffer = lines.pop() || '';

                for (const line of lines) {
                    if (line.startsWith('data: ')) {
                        try {
                            const data = JSON.parse(line.slice(6));
                            yield data;
                        } catch (e) {
                            console.warn('Failed to parse SSE line:', line);
                        }
                    }
                }
            }
        })();
    }

    /**
     * Generate test cases.
     */
    async generateTests(conversationId: string, maxPerReq: number = 1, useLlm: boolean = false) {
        const headers = await this.getHeaders(conversationId);
        headers['Content-Type'] = 'application/json';

        const response = await fetch(`${API_BASE}/generate-tests`, {
            method: 'POST',
            headers: headers,
            body: JSON.stringify({
                max_per_req: maxPerReq,
                use_llm: useLlm,
            }),
        });

        if (!response.ok) {
            if (response.status === 401) {
                throw new Error('Authentication failed. Please log in again.');
            }
            const error = await response.text();
            throw new Error(`Test generation failed: ${error}`);
        }

        return response.json();
    }

    /**
     * Export tests as CSV.
     */
    async exportTestsCSV(conversationId: string): Promise<Blob> {
        const headers = await this.getHeaders(conversationId);

        const response = await fetch(`${API_BASE}/generate-tests/export/tests.csv`, {
            method: 'GET',
            headers: headers,
        });

        if (!response.ok) {
            if (response.status === 401) {
                throw new Error('Authentication failed. Please log in again.');
            }
            const error = await response.text();
            throw new Error(`Export failed: ${error}`);
        }

        return response.blob();
    }

    /**
     * Get test coverage report.
     */
    async getTestCoverage(conversationId: string) {
        const headers = await this.getHeaders(conversationId);

        const response = await fetch(`${API_BASE}/generate-tests/coverage`, {
            method: 'GET',
            headers: headers,
        });

        if (!response.ok) {
            if (response.status === 401) {
                throw new Error('Authentication failed. Please log in again.');
            }
            const error = await response.text();
            throw new Error(`Coverage report failed: ${error}`);
        }

        return response.json();
    }

    /**
     * Get a single conversation by ID.
     */
    async getConversation(conversationId: string) {
        const headers = await this.getHeaders(conversationId);

        const response = await fetch(`${API_BASE}/conversations/${conversationId}`, {
            method: 'GET',
            headers: headers,
        });

        if (!response.ok) {
            if (response.status === 401) {
                throw new Error('Authentication failed. Please log in again.');
            }
            if (response.status === 404) {
                return null;
            }
            const error = await response.text();
            throw new Error(`Failed to get conversation: ${error}`);
        }

        return response.json();
    }

    /**
     * List all conversations for the current user.
     */
    async listConversations() {
        const headers = await this.getHeaders(null);

        const response = await fetch(`${API_BASE}/conversations`, {
            method: 'GET',
            headers: headers,
        });

        if (!response.ok) {
            if (response.status === 401) {
                throw new Error('Authentication failed. Please log in again.');
            }
            const error = await response.text();
            throw new Error(`Failed to list conversations: ${error}`);
        }

        return response.json();
    }

    /**
     * Update conversation title.
     */
    async updateConversationTitle(conversationId: string, title: string) {
        const headers = await this.getHeaders(null);
        headers['Content-Type'] = 'application/json';

        const response = await fetch(`${API_BASE}/conversations/${conversationId}/title?title=${encodeURIComponent(title)}`, {
            method: 'PATCH',
            headers: headers,
        });

        if (!response.ok) {
            if (response.status === 401) {
                throw new Error('Authentication failed. Please log in again.');
            }
            if (response.status === 403) {
                throw new Error('You do not have permission to update this conversation.');
            }
            if (response.status === 404) {
                throw new Error('Conversation not found.');
            }
            const error = await response.text();
            throw new Error(`Update failed: ${error}`);
        }

        return response.json();
    }

    /**
     * Delete a conversation and all related data.
     */
    async deleteConversation(conversationId: string) {
        const headers = await this.getHeaders(null);

        const response = await fetch(`${API_BASE}/conversations/${conversationId}`, {
            method: 'DELETE',
            headers: headers,
        });

        if (!response.ok) {
            if (response.status === 401) {
                throw new Error('Authentication failed. Please log in again.');
            }
            if (response.status === 403) {
                throw new Error('You do not have permission to delete this conversation.');
            }
            if (response.status === 404) {
                throw new Error('Conversation not found.');
            }
            const error = await response.text();
            throw new Error(`Delete failed: ${error}`);
        }

        return response.json();
    }

    /**
     * Check API health.
     */
    async healthCheck() {
        const response = await fetch(`${API_BASE}/health`, {
            method: 'GET',
        });

        if (!response.ok) {
            throw new Error('API health check failed');
        }

        return response.json();
    }

    /**
     * List all requirements for a conversation.
     */
    async listRequirements(conversationId: string) {
        const headers = await this.getHeaders(conversationId);

        const response = await fetch(`${API_BASE}/qa/requirements`, {
            method: 'GET',
            headers: headers,
        });

        if (!response.ok) {
            if (response.status === 401) {
                throw new Error('Authentication failed. Please log in again.');
            }
            if (response.status === 404) {
                // No requirements found, return empty array
                return [];
            }
            const error = await response.text();
            throw new Error(`Failed to fetch requirements: ${error}`);
        }

        return response.json();
    }

    // ==================== TEST CASE MANAGEMENT ====================

    /**
     * List all test cases for a conversation.
     */
    async listTestCases(conversationId: string, status?: 'pending' | 'approved' | 'rejected') {
        const headers = await this.getHeaders(conversationId);
        const params = new URLSearchParams();
        if (status) params.append('status', status);

        const response = await fetch(`${API_BASE}/tests?${params}`, {
            method: 'GET',
            headers: headers,
        });

        if (!response.ok) {
            throw new Error(`Failed to list test cases: ${await response.text()}`);
        }

        return response.json();
    }

    /**
     * Get a specific test case by UUID.
     */
    async getTestCase(conversationId: string, testUuid: string) {
        const headers = await this.getHeaders(conversationId);

        const response = await fetch(`${API_BASE}/tests/${testUuid}`, {
            method: 'GET',
            headers: headers,
        });

        if (!response.ok) {
            throw new Error(`Failed to get test case: ${await response.text()}`);
        }

        return response.json();
    }

    /**
     * Update a test case.
     */
    async updateTestCase(conversationId: string, testUuid: string, updates: {
        title?: string;
        steps?: string[];
        expected?: string;
        priority?: 'must' | 'should' | 'may' | 'unspecified';
    }) {
        const headers = await this.getHeaders(conversationId);
        headers['Content-Type'] = 'application/json';

        const response = await fetch(`${API_BASE}/tests/${testUuid}`, {
            method: 'PUT',
            headers: headers,
            body: JSON.stringify(updates),
        });

        if (!response.ok) {
            throw new Error(`Failed to update test case: ${await response.text()}`);
        }

        return response.json();
    }

    /**
     * Regenerate a single test case using LLM.
     */
    async regenerateTestCase(conversationId: string, testUuid: string) {
        const headers = await this.getHeaders(conversationId);

        const response = await fetch(`${API_BASE}/tests/${testUuid}/regenerate`, {
            method: 'POST',
            headers: headers,
        });

        if (!response.ok) {
            throw new Error(`Failed to regenerate test case: ${await response.text()}`);
        }

        return response.json();
    }

    /**
     * Create a manual test case.
     */
    async createManualTestCase(conversationId: string, testData: {
        req_id: string;
        title: string;
        steps: string[];
        expected: string;
        priority?: 'must' | 'should' | 'may' | 'unspecified';
    }) {
        const headers = await this.getHeaders(conversationId);
        headers['Content-Type'] = 'application/json';

        const response = await fetch(`${API_BASE}/tests`, {
            method: 'POST',
            headers: headers,
            body: JSON.stringify(testData),
        });

        if (!response.ok) {
            throw new Error(`Failed to create test case: ${await response.text()}`);
        }

        return response.json();
    }

    /**
     * Approve a test case.
     */
    async approveTestCase(conversationId: string, testUuid: string) {
        const headers = await this.getHeaders(conversationId);

        const response = await fetch(`${API_BASE}/tests/${testUuid}/approve`, {
            method: 'PUT',
            headers: headers,
        });

        if (!response.ok) {
            throw new Error(`Failed to approve test case: ${await response.text()}`);
        }

        return response.json();
    }

    /**
     * Reject a test case.
     */
    async rejectTestCase(conversationId: string, testUuid: string) {
        const headers = await this.getHeaders(conversationId);

        const response = await fetch(`${API_BASE}/tests/${testUuid}/reject`, {
            method: 'PUT',
            headers: headers,
        });

        if (!response.ok) {
            throw new Error(`Failed to reject test case: ${await response.text()}`);
        }

        return response.json();
    }

    /**
     * Delete a test case.
     */
    async deleteTestCase(conversationId: string, testUuid: string) {
        const headers = await this.getHeaders(conversationId);

        const response = await fetch(`${API_BASE}/tests/${testUuid}`, {
            method: 'DELETE',
            headers: headers,
        });

        if (!response.ok) {
            throw new Error(`Failed to delete test case: ${await response.text()}`);
        }

        return response.json();
    }
}

/**
 * Create an API client instance.
 */
export function createApiClient(supabase: SupabaseClient): ApiClient {
    return new ApiClient(supabase);
}
