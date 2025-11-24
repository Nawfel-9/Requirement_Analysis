'use client';

import { useEffect, useState, FormEvent, ChangeEvent, useRef } from 'react';
import { createClient } from '@supabase/supabase-js';

// ---------- Types ----------
type Anchor = { kind: string; value: number };
type Citation = { rank: number; id?: string; snippet?: string; anchor?: Anchor | null; distance?: number; confidence?: number };
type ChatMessage = { id: number; role: 'user' | 'assistant'; content: string; citations?: Citation[] };
type ConversationMeta = { id: string; title: string; createdAt: number; fileName?: string; ready?: boolean };

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000';

// Single lightweight supabase client (client-side)
const supabase = createClient(
  process.env.NEXT_PUBLIC_SUPABASE_URL!,
  process.env.NEXT_PUBLIC_SUPABASE_PUBLIC_KEY || process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!
);

function generateConversationId() {
  return (typeof crypto !== 'undefined' && 'randomUUID' in crypto)
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function deriveTitleFromFile(name: string) {
  const trimmed = name.replace(/\.[^/.]+$/, '').trim();
  return trimmed.length ? trimmed : 'Conversation';
}

// ---------- Helpers: conversations in localStorage ----------
function lsKey(sessionId: string) {
  return `reqrag:conversations:${sessionId}`;
}
function normalizeConversationMeta(raw: any): ConversationMeta {
  const id = typeof raw?.id === 'string' && raw.id ? raw.id : generateConversationId();
  const title = typeof raw?.title === 'string' && raw.title.trim().length ? raw.title.trim() : 'Conversation';
  const createdAt = typeof raw?.createdAt === 'number' ? raw.createdAt : Date.now();
  const fileName = typeof raw?.fileName === 'string' && raw.fileName ? raw.fileName : undefined;
  const ready = typeof raw?.ready === 'boolean' ? raw.ready : true;
  return { id, title, createdAt, fileName, ready };
}

function loadConversations(sessionId: string): ConversationMeta[] {
  try {
    const raw = localStorage.getItem(lsKey(sessionId));
    if (!raw) return [];
    const arr = JSON.parse(raw);
    return Array.isArray(arr) ? arr.map(normalizeConversationMeta) : [];
  } catch {
    return [];
  }
}
function saveConversations(sessionId: string, list: ConversationMeta[]) {
  localStorage.setItem(lsKey(sessionId), JSON.stringify(list));
}
function buildConversationMetaFromFile(fileName: string): ConversationMeta {
  return {
    id: generateConversationId(),
    title: deriveTitleFromFile(fileName),
    createdAt: Date.now(),
    fileName,
    ready: false,
  };
}

// ---------- Component ----------
export default function HomePage() {
  // Session/user
  const [userId, setUserId] = useState<string | null>(null);
  const [userEmail, setUserEmail] = useState<string | null>(null);
  const [sessionLoading, setSessionLoading] = useState(true);
  const hasSession = !!userId;

  // Conversations
  const [convs, setConvs] = useState<ConversationMeta[]>([]);
  const [convId, setConvId] = useState<string | null>(null);
  const currentConv = convs.find(c => c.id === convId) ?? null;
  const ready = !!currentConv?.ready;

  // Upload / Confirm
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [canConfirm, setCanConfirm] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [status, setStatus] = useState('');
  const [creatingNewConv, setCreatingNewConv] = useState(false);

  // Chat
  const [chatByConv, setChatByConv] = useState<Record<string, ChatMessage[]>>({});
  const activeMessages = convId ? chatByConv[convId] ?? [] : [];
  const [chatInput, setChatInput] = useState('');
  const [chatLoading, setChatLoading] = useState(false);
  const [renaming, setRenaming] = useState(false);
  const [renameValue, setRenameValue] = useState('');

  // Tests/export status
  const [exportStatus, setExportStatus] = useState('');
  const currentFileName = file?.name || currentConv?.fileName || '';

  const resetUploadState = ({ keepStatus = false }: { keepStatus?: boolean } = {}) => {
    setFile(null);
    setCanConfirm(false);
    setCreatingNewConv(false);
    if (fileInputRef.current) fileInputRef.current.value = '';
    if (!keepStatus) setStatus('');
  };

  const appendMessage = (conversationId: string, message: ChatMessage) => {
    setChatByConv(prev => {
      const existing = prev[conversationId] ?? [];
      return { ...prev, [conversationId]: [...existing, message] };
    });
  };

  // ---------- Session bootstrap ----------
  useEffect(() => {
    let alive = true;

    async function hydrate() {
      try {
        const { data, error } = await supabase.auth.getSession();
        if (!alive) return;
        if (error) console.error('supabase session error', error);
        setUserId(data.session?.user?.id ?? null);
        setUserEmail(data.session?.user?.email ?? null);
      } finally {
        if (alive) setSessionLoading(false);
      }
    }

    // also react to auth changes (refresh/signin/signout)
    const { data: authListener } = supabase.auth.onAuthStateChange((_evt, session) => {
      if (!alive) return;
      setUserId(session?.user?.id ?? null);
      setUserEmail(session?.user?.email ?? null);
      setSessionLoading(false);
    });

    setSessionLoading(true);
    hydrate();
    return () => {
      alive = false;
      authListener?.subscription.unsubscribe();
    };
  }, []);

  // Load conversations once we have a session
  useEffect(() => {
    if (sessionLoading) return;

    if (!userId) {
      setConvs([]);
      setConvId(null);
      setChatByConv({});
      resetUploadState();
      setConfirming(false);
      setStatus('');
      setExportStatus('');
      setRenaming(false);
      setChatInput('');
      setChatLoading(false);
      return;
    }

    const list = loadConversations(userId);
    setConvs(list);
    setConvId(list[0]?.id ?? null);
    setChatByConv({});
    resetUploadState();
    setConfirming(false);
    setStatus('');
    setExportStatus('');
    setRenaming(false);
  }, [userId, sessionLoading]);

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
    resetUploadState({ keepStatus: true });
    setStatus('Select a .pdf or .docx file to start a new conversation.');
    setCreatingNewConv(true);
    if (fileInputRef.current) {
      fileInputRef.current.click();
    }
  }

  async function handleDeleteConversation() {
    if (!userId || !convId) return;

    // Optimistic UI: remove locally first
    const next = convs.filter(c => c.id !== convId);
    const fallback = next[0]?.id || null;
    setConvs(next);
    saveConversations(userId, next);
    setConvId(fallback);
    setChatByConv(prev => {
      const copy = { ...prev };
      delete copy[convId];
      return copy;
    });

    resetUploadState({ keepStatus: true });
    setStatus('Conversation deleted on client side.');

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

  function handleConversationSwitch(nextId: string | null) {
    setConvId(nextId);
    resetUploadState();
    setRenaming(false);
    setRenameValue('');
  }

  function beginRename() {
    if (!currentConv) return;
    setRenameValue(currentConv.title);
    setRenaming(true);
  }

  function cancelRename() {
    setRenaming(false);
    setRenameValue('');
  }

  function submitRename(e: FormEvent) {
    e.preventDefault();
    if (!userId || !currentConv) return;
    const nextTitle = renameValue.trim();
    if (!nextTitle || nextTitle === currentConv.title) {
      setRenaming(false);
      return;
    }
    const next = convs.map(c => c.id === currentConv.id ? { ...c, title: nextTitle } : c);
    setConvs(next);
    saveConversations(userId, next);
    setRenaming(false);
  }

  // ---------- Upload/Confirm ----------
  function onFileChange(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0] ?? null;
    setFile(null);
    setCanConfirm(false);

    if (!f) {
      if (creatingNewConv) setStatus('File selection canceled.');
      setCreatingNewConv(false);
      return;
    }

    if (!/\.pdf$|\.docx$/i.test(f.name)) {
      setStatus('Please choose a .pdf or .docx file.');
      e.target.value = '';
      setCreatingNewConv(false);
      return;
    }

    let targetConvId = convId;

    if ((creatingNewConv || !targetConvId) && userId) {
      const meta = buildConversationMetaFromFile(f.name);
      const next = [meta, ...convs];
      setConvs(next);
      saveConversations(userId, next);
      targetConvId = meta.id;
      setConvId(meta.id);
      setStatus('File selected for new conversation. Click Confirm to ingest.');
    } else if (!targetConvId) {
      setStatus('Select or create a conversation first.');
      setCreatingNewConv(false);
      return;
    } else {
      setStatus('File selected. Click Confirm to update this conversation.');
    }

    setFile(f);
    setCanConfirm(true);
    setCreatingNewConv(false);
  }

  async function onConfirm() {
    if (!userId || !convId || !file || !canConfirm) return;

    const activeConvId = convId;
    const fileName = file.name;
    const prevMeta = convs.find(c => c.id === activeConvId) || null;
    if (prevMeta?.ready) {
      setConvs(prev => {
        const next = prev.map(c => c.id === activeConvId ? { ...c, ready: false } : c);
        saveConversations(userId, next);
        return next;
      });
    }

    setConfirming(true);
    setStatus('Ingestion in progress…');
    setCanConfirm(false);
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

      setConvs(prev => {
        const next = prev.map(c => c.id === activeConvId
          ? { ...c, ready: true, fileName, title: !c.title || c.title === 'Conversation' ? deriveTitleFromFile(fileName) : c.title }
          : c);
        saveConversations(userId, next);
        return next;
      });
      setChatByConv(prev => ({ ...prev, [activeConvId]: [] }));
      resetUploadState({ keepStatus: true });
      setStatus(`Ready. ${j1.total_reqs ?? '?'} requirements ingested, index & tests updated.`);
    } catch (e: any) {
      setStatus(e.message || 'Pipeline ingestion/index/tests failed.');
      setCanConfirm(true);
      if (prevMeta?.ready) {
        setConvs(prev => {
          const next = prev.map(c => c.id === activeConvId ? { ...c, ready: true, fileName: prevMeta.fileName, title: prevMeta.title } : c);
          saveConversations(userId, next);
          return next;
        });
      }
    } finally {
      setConfirming(false);
    }
  }

  // ---------- Chat ----------
  async function onSend(e: FormEvent) {
    e.preventDefault();
    if (!ready || !chatInput.trim() || chatLoading || !convId) return;

    const content = chatInput.trim();
    setChatInput('');
    const userMessageId = Date.now();

    const historyPayload = [...activeMessages, { role: 'user' as const, content }]
      .slice(-12)
      .map(m => ({ role: m.role, content: m.content }));

    appendMessage(convId, { id: userMessageId, role: 'user', content });
    setChatLoading(true);

    try {
      const r = await fetch(`${API_BASE}/qa`, {
        method: 'POST',
        headers: withHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({
          query: content,
          top_k: 5,
          min_confidence: 0.0,
          use_llm: true,
          history: historyPayload,
        }),
      });
      const j = await r.json();
      if (!r.ok || j.error) throw new Error(j.error || `HTTP ${r.status}`);

      const ans = (j.answer?.trim?.() || '(No answer / unreliable context.)') as string;
      const cites: Citation[] = j.citations || [];
      appendMessage(convId, { id: userMessageId + 1, role: 'assistant', content: ans, citations: cites });
    } catch (e: any) {
      appendMessage(convId, { id: userMessageId + 1, role: 'assistant', content: `Error: ${e.message || 'unknown'}` });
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
          {sessionLoading ? 'Loading session…' : (hasSession ? <>Signed in as <b>{userEmail}</b></> : 'Not signed in')}
        </div>
      </header>

      {/* Conversations bar */}
      <section className="rounded-xl border p-4 space-y-3">
        <div className="flex items-center gap-2">
          <button
            onClick={handleNewConversation}
            disabled={!hasSession || confirming || sessionLoading}
            className="rounded bg-primary px-3 py-2 text-black text-xs disabled:opacity-50"
          >
            New conversation
          </button>

          <select
            className="rounded border px-2 py-2 text-xs"
            value={convId ?? ''}
            onChange={(e) => handleConversationSwitch(e.target.value || null)}
            disabled={sessionLoading || !hasSession || convs.length === 0}
          >
            {convs.map(c => (
              <option key={c.id} value={c.id}>
                {c.title} • {new Date(c.createdAt).toLocaleString()}
              </option>
            ))}
          </select>

          <button
            onClick={handleDeleteConversation}
            disabled={sessionLoading || !hasSession || !convId}
            className="rounded bg-red-600 px-3 py-2 text-white text-xs disabled:opacity-50"
            title="Delete this conversation"
          >
            Delete conversation
          </button>
        </div>
        {renaming && currentConv ? (
          <form onSubmit={submitRename} className="flex flex-wrap items-center gap-2 text-xs">
            <input
              value={renameValue}
              onChange={(e) => setRenameValue(e.target.value)}
              className="flex-1 rounded border px-2 py-1"
              placeholder="Conversation name"
              autoFocus
            />
            <button type="submit" className="rounded bg-emerald-600 px-3 py-1 text-white">Save</button>
            <button type="button" onClick={cancelRename} className="rounded border px-3 py-1">Cancel</button>
          </form>
        ) : (
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            {currentConv ? (
              <>
                <span className="font-semibold text-black dark:text-white">{currentConv.title}</span>
                <button className="underline" onClick={beginRename}>Rename</button>
              </>
            ) : (
              <span>No conversation selected</span>
            )}
          </div>
        )}
        <div className="flex flex-wrap gap-3 text-[11px] text-muted-foreground">
          {currentConv ? (
            <>
              <span>ID: <b>{currentConv.id.slice(0, 8)}</b></span>
              {currentFileName && <span>File: <b>{currentFileName}</b></span>}
              <span>Status: <b>{ready ? 'Ready' : 'Waiting for upload'}</b></span>
            </>
          ) : (
            <span>No conversation</span>
          )}
        </div>
      </section>

      {/* Upload + Confirm */}
      <section className="rounded-xl border p-4 space-y-3">
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-sm">
            {sessionLoading ? 'Loading session…' : (hasSession ? '' : 'Please sign in to upload documents.')}
          </span>
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.docx"
            onChange={onFileChange}
            disabled={!hasSession || confirming || sessionLoading}
          />
          <button
            onClick={onConfirm}
            disabled={sessionLoading || !hasSession || !convId || !canConfirm || confirming}
            className="rounded bg-primary px-3 py-2 text-black text-sm disabled:opacity-50"
          >
            {confirming ? 'Processing…' : 'Confirm'}
          </button>
          <span className="text-xs text-muted-foreground">{currentFileName ? `Document: ${currentFileName}` : 'No document selected'}</span>
        </div>
        <div className="text-[11px] text-muted-foreground">{status}</div>
      </section>

      {/* Chat */}
      {ready && (
        <section className="rounded-xl border p-4 space-y-3">
          <h2 className="text-sm font-semibold">Chat about your requirements</h2>
          <div className="h-64 overflow-y-auto rounded border p-3 text-sm">
            {activeMessages.length === 0 && (
              <div className="text-xs text-muted-foreground">You are talking to Ollama with requirements expert persona</div>
            )}
            {activeMessages.map(m => (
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
