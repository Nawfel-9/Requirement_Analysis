'use client';

import { useEffect, useState, FormEvent, ChangeEvent } from 'react';
import { createClient } from '@supabase/supabase-js';

// ---------- Types ----------
type Anchor = { kind: string; value: number };
type Citation = { rank: number; id?: string; snippet?: string; anchor?: Anchor | null; distance?: number; confidence?: number };
type ChatMessage = { id: number; role: 'user' | 'assistant'; content: string; citations?: Citation[] };
type ConversationMeta = { id: string; title: string; createdAt: number };

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000';

// Single lightweight supabase client (client-side)
const supabase = createClient(
  process.env.NEXT_PUBLIC_SUPABASE_URL!,
  process.env.NEXT_PUBLIC_SUPABASE_PUBLIC_KEY || process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!
);

// ---------- Helpers: conversations in localStorage ----------
function lsKey(sessionId: string) {
  return `reqrag:conversations:${sessionId}`;
}
function loadConversations(sessionId: string): ConversationMeta[] {
  try {
    const raw = localStorage.getItem(lsKey(sessionId));
    if (!raw) return [];
    const arr = JSON.parse(raw);
    return Array.isArray(arr) ? arr : [];
  } catch {
    return [];
  }
}
function saveConversations(sessionId: string, list: ConversationMeta[]) {
  localStorage.setItem(lsKey(sessionId), JSON.stringify(list));
}
function newConversationMeta(): ConversationMeta {
  const id = (typeof crypto !== 'undefined' && 'randomUUID' in crypto)
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  return { id, title: 'Conversation', createdAt: Date.now() };
}

// ---------- Component ----------
export default function HomePage() {
  // Session/user
  const [userId, setUserId] = useState<string | null>(null);
  const [userEmail, setUserEmail] = useState<string | null>(null);
  const hasSession = !!userId;

  // Conversations
  const [convs, setConvs] = useState<ConversationMeta[]>([]);
  const [convId, setConvId] = useState<string | null>(null);

  // Upload / Confirm
  const [file, setFile] = useState<File | null>(null);
  const [fileLabel, setFileLabel] = useState('');
  const [canConfirm, setCanConfirm] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [status, setStatus] = useState('');
  const [ready, setReady] = useState(false);

  // Chat
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);
  const [chatInput, setChatInput] = useState('');
  const [chatLoading, setChatLoading] = useState(false);

  // Tests/export status
  const [exportStatus, setExportStatus] = useState('');

  // ---------- Session bootstrap ----------
  useEffect(() => {
    let alive = true;

    async function hydrate() {
      const { data } = await supabase.auth.getUser();
      if (!alive) return;
      setUserId(data.user?.id ?? null);
      setUserEmail(data.user?.email ?? null);
    }

    // also react to auth changes (refresh/signin/signout)
    const sub = supabase.auth.onAuthStateChange((_evt, session) => {
      setUserId(session?.user?.id ?? null);
      setUserEmail(session?.user?.email ?? null);
    });

    hydrate();
    return () => {
      alive = false;
      sub.data.subscription.unsubscribe();
    };
  }, []);

  // Load or create first conversation once we have a session
  useEffect(() => {
    if (!userId) return;
    const list = loadConversations(userId);
    if (list.length === 0) {
      const meta = newConversationMeta();
      const next = [meta];
      setConvs(next);
      setConvId(meta.id);
      saveConversations(userId, next);
    } else {
      setConvs(list);
      setConvId(list[0]?.id ?? null);
    }
    // reset UI state on session switch
    setFile(null);
    setFileLabel('');
    setCanConfirm(false);
    setConfirming(false);
    setStatus('');
    setReady(false);
    setChatMessages([]);
  }, [userId]);

  // ---------- Header helpers ----------
  const withHeaders = (headers: HeadersInit = {}) => {
    const h: HeadersInit = { ...headers };
    if (userId) (h as any)['X-Session-Id'] = userId;
    if (convId) (h as any)['X-Conversation-Id'] = convId;
    return h;
  };

  // ---------- Conversation actions ----------
  function handleNewConversation() {
    if (!userId) return;
    const meta = newConversationMeta();
    const next = [meta, ...convs];
    setConvs(next);
    setConvId(meta.id);
    saveConversations(userId, next);
    // clear current UI state for fresh convo
    setReady(false);
    setChatMessages([]);
    setStatus('New conversation created. Upload a file and confirm.');
  }

  async function handleDeleteConversation() {
    if (!userId || !convId) return;

    // Optimistic UI: remove locally first
    const next = convs.filter(c => c.id !== convId);
    const fallback = next[0]?.id || null;
    setConvs(next);
    setConvId(fallback);
    saveConversations(userId, next);

    // Clear UI state
    setReady(false);
    setChatMessages([]);
    setStatus('Conversation deleted on client side.');
    setFile(null); setFileLabel(''); setCanConfirm(false);

    // Optional backend cleanup (if you add an endpoint)
    // We ignore errors if it doesn't exist yet.
    try {
      await fetch(`${API_BASE}/session/conversation`, {
        method: 'DELETE',
        headers: withHeaders(),
      });
    } catch {
      // no-op; backend deletion is optional
    }
  }

  // ---------- Upload/Confirm ----------
  function onFileChange(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0] ?? null;
    setReady(false);
    setStatus('');
    setCanConfirm(false);
    setFile(null);
    setFileLabel('');
    if (!f) return;
    if (!/\.pdf$|\.docx$/i.test(f.name)) {
      setStatus('Please choose a .pdf or .docx file.');
      e.target.value = '';
      return;
    }
    setFile(f);
    setFileLabel(f.name);
    setCanConfirm(true);
    setStatus('File selected. Click Confirm.');
  }

  async function onConfirm() {
    if (!userId || !convId || !file || !canConfirm) return;

    setConfirming(true);
    setReady(false);
    setChatMessages([]);
    setStatus('Ingestion in progress…');
    try {
      // 1) ingest
      const fd = new FormData();
      fd.append('file', file);
      const r1 = await fetch(`${API_BASE}/ingest`, {
        method: 'POST',
        body: fd,
        headers: withHeaders(), // must NOT set Content-Type manually with FormData
      });
      const j1 = await r1.json().catch(() => ({}));
      if (!r1.ok || j1.error) throw new Error(j1.error || `Ingest failed (${r1.status})`);

      // 2) index
      setStatus('Indexing…');
      const r2 = await fetch(`${API_BASE}/index`, {
        method: 'POST',
        headers: withHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ mode: 'rebuild', dedupe_by: 'id' }),
      });
      const j2 = await r2.json().catch(() => ({}));
      if (!r2.ok || j2.error) throw new Error(j2.error || `Index failed (${r2.status})`);

      // 3) tests
      setStatus('Generating tests…');
      const r3 = await fetch(`${API_BASE}/generate-tests`, {
        method: 'POST',
        headers: withHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ max_per_req: 1, use_llm: false }),
      });
      const j3 = await r3.json().catch(() => ({}));
      if (!r3.ok || j3.error) throw new Error(j3.error || `Generate-tests failed (${r3.status})`);

      setStatus(`Ready. ${j1.total_reqs ?? '?'} requirements ingested, index & tests updated.`);
      setReady(true);
      setCanConfirm(false);
    } catch (e: any) {
      setStatus(e.message || 'Pipeline ingestion/index/tests failed.');
      setReady(false);
    } finally {
      setConfirming(false);
    }
  }

  // ---------- Chat ----------
  async function onSend(e: FormEvent) {
    e.preventDefault();
    if (!ready || !chatInput.trim() || chatLoading) return;

    const content = chatInput.trim();
    setChatInput('');
    setChatMessages(prev => [...prev, { id: Date.now(), role: 'user', content }]);
    setChatLoading(true);

    try {
      const r = await fetch(`${API_BASE}/qa`, {
        method: 'POST',
        headers: withHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ query: content, top_k: 5, min_confidence: 0.0, use_llm: true }),
      });
      const j = await r.json();
      if (!r.ok || j.error) throw new Error(j.error || `HTTP ${r.status}`);

      const ans = (j.answer?.trim?.() || '(No answer / unreliable context.)') as string;
      const cites: Citation[] = j.citations || [];
      setChatMessages(prev => [...prev, { id: Date.now() + 1, role: 'assistant', content: ans, citations: cites }]);
    } catch (e: any) {
      setChatMessages(prev => [...prev, { id: Date.now() + 1, role: 'assistant', content: `Error: ${e.message || 'unknown'}` }]);
    } finally {
      setChatLoading(false);
    }
  }

  // ---------- Export ----------
  async function onExportXlsx() {
    if (!ready || !userId || !convId) { setExportStatus('Please confirm a document.'); return; }
    try {
      setExportStatus('Downloading…');
      const r = await fetch(`${API_BASE}/generate-tests/export/trace.xlsx`, {
        headers: withHeaders(),
      });
      if (!r.ok) throw new Error(`Export failed (${r.status})`);
      const b = await r.blob();
      const url = URL.createObjectURL(b);
      const a = document.createElement('a');
      a.href = url; a.download = 'traceability.xlsx'; a.click();
      URL.revokeObjectURL(url);
      setExportStatus('Export completed.');
    } catch (e: any) {
      setExportStatus(e.message || 'Export failed.');
    }
  }

  // ---------- UI ----------
  return (
    <main className="mx-auto max-w-4xl space-y-6 p-4">
      <header className="flex items-center justify-between">
        <h1 className="text-xl font-semibold">Requirement Analysis</h1>
        <div className="text-xs text-muted-foreground">
          {hasSession ? <>Signed in as <b>{userEmail}</b></> : 'Loading session…'}
        </div>
      </header>

      {/* Conversations bar */}
      <section className="rounded-xl border p-4 space-y-3">
        <div className="flex items-center gap-2">
          <button
            onClick={handleNewConversation}
            disabled={!hasSession}
            className="rounded bg-primary px-3 py-2 text-black text-xs disabled:opacity-50"
          >
            New conversation
          </button>

          <select
            className="rounded border px-2 py-2 text-xs"
            value={convId ?? ''}
            onChange={(e) => setConvId(e.target.value || null)}
            disabled={!hasSession || convs.length === 0}
          >
            {convs.map(c => (
              <option key={c.id} value={c.id}>
                {c.title} • {new Date(c.createdAt).toLocaleString()}
              </option>
            ))}
          </select>

          <button
            onClick={handleDeleteConversation}
            disabled={!hasSession || !convId || convs.length <= 1}
            className="rounded bg-red-600 px-3 py-2 text-white text-xs disabled:opacity-50"
            title={convs.length <= 1 ? 'Keep at least one conversation' : 'Delete this conversation'}
          >
            Delete conversation
          </button>
        </div>
        <div className="text-[11px] text-muted-foreground">
          {hasSession && convId ? <>Conversation: <b>{convId.slice(0,8)}</b></> : 'No conversation'}
        </div>
      </section>

      {/* Upload + Confirm */}
      <section className="rounded-xl border p-4 space-y-3">
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-sm">{hasSession ? '' : 'Loading session…'}</span>
          <input type="file" accept=".pdf,.docx" onChange={onFileChange} disabled={!hasSession || confirming}/>
          <button
            onClick={onConfirm}
            disabled={!hasSession || !convId || !canConfirm || confirming}
            className="rounded bg-primary px-3 py-2 text-black text-sm disabled:opacity-50"
          >
            {confirming ? 'Processing…' : 'Confirm'}
          </button>
          <span className="text-xs text-muted-foreground">{fileLabel}</span>
        </div>
        <div className="text-[11px] text-muted-foreground">{status}</div>
      </section>

      {/* Chat */}
      {ready && (
        <section className="rounded-xl border p-4 space-y-3">
          <h2 className="text-sm font-semibold">Chat about your requirements</h2>
          <div className="h-64 overflow-y-auto rounded border p-3 text-sm">
            {chatMessages.length === 0 && (
              <div className="text-xs text-muted-foreground">You are talking to Ollama with requirements expert persona</div>
            )}
            {chatMessages.map(m => (
              <div key={m.id} className={`mb-2 flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                <div className={`max-w-[80%] rounded px-3 py-2 ${m.role === 'user' ? 'bg-primary text-black' : 'bg-secondary'}`}>
                  <div className="whitespace-pre-wrap">{m.content}</div>
                  {(m.citations ?? []).length > 0 && (
                    <div className="mt-1 flex flex-wrap gap-1">
                      {m.citations!.slice(0,4).map(c => (
                        <span key={`${c.rank}-${c.id}`} className="inline-flex items-center rounded-full border px-2 text-[10px]">
                          {c.id || 'REQ'} • {(c.confidence ?? 0).toFixed(2)}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>

          <form onSubmit={onSend} className="flex gap-2">
            <input
              className="flex-1 rounded border px-3 py-2 text-sm"
              placeholder="Ask a question…"
              value={chatInput}
              onChange={(e) => setChatInput(e.target.value)}
              disabled={chatLoading}
            />
            <button type="submit" className="rounded bg-sky-600 px-3 py-2 text-white text-sm disabled:opacity-50" disabled={chatLoading}>
              {chatLoading ? '…' : 'Send'}
            </button>
          </form>
        </section>
      )}

      {/* Export */}
      {ready && (
        <section className="rounded-xl border p-4 space-y-2">
          <h2 className="text-sm font-semibold">Exports</h2>
          <div className="flex items-center gap-3">
            <button onClick={onExportXlsx} className="rounded bg-emerald-600 px-3 py-2 text-white text-sm">
              Export Trace (.xlsx)
            </button>
            <span className="text-xs text-muted-foreground">{exportStatus}</span>
          </div>
        </section>
      )}
    </main>
  );
}
