'use client';

import { useEffect, useState, FormEvent, ChangeEvent, useRef } from 'react';
import { useSupabase } from '@kit/supabase/hooks/use-supabase';
import { createApiClient } from '~/lib/api-client';
import { TestCasesSection } from '~/components/test-cases/test-cases-section';

// ---------- Types ----------
type Anchor = { kind: string; value: number };
type Citation = { rank: number; id?: string; snippet?: string; anchor?: Anchor | null; distance?: number; confidence?: number };
type ChatMessage = { id: number; role: 'user' | 'assistant'; content: string; citations?: Citation[] };
type ConversationMeta = { id: string; title: string; createdAt: number; fileName?: string; ready?: boolean };

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000';

function generateConversationId() {
  return (typeof crypto !== 'undefined' && 'randomUUID' in crypto)
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function deriveTitleFromFile(name: string) {
  const trimmed = name.replace(/\.[^/.]+$/, '').trim();
  return trimmed.length ? trimmed : 'Conversation';
}

// ---------- Helpers: conversations ----------
function normalizeConversationMeta(raw: any): ConversationMeta {
  const id = typeof raw?.id === 'string' && raw.id ? raw.id : generateConversationId();
  const title = typeof raw?.title === 'string' && raw.title.trim().length ? raw.title.trim() : 'Conversation';
  const createdAt = typeof raw?.created_at === 'string' ? new Date(raw.created_at).getTime() :
    typeof raw?.createdAt === 'number' ? raw.createdAt : Date.now();
  const fileName = typeof raw?.fileName === 'string' && raw.fileName ? raw.fileName : undefined;
  const ready = typeof raw?.ready === 'boolean' ? raw.ready : true;
  return { id, title, createdAt, fileName, ready };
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
  const supabase = useSupabase();
  const api = createApiClient(supabase); // Initialize API client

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

  // Active view: 'chat' | 'tests'
  const [activeView, setActiveView] = useState<'chat' | 'tests'>('chat');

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

    // Immediately check session (fast path - reads from cookies)
    supabase.auth.getSession().then(({ data, error }) => {
      if (!alive) return;
      if (error) console.error('supabase session error', error);
      const session = data.session;
      setUserId(session?.user?.id ?? null);
      setUserEmail(session?.user?.email ?? null);
      setSessionLoading(false);
    });

    // Also listen for auth changes (signin/signout/refresh)
    const { data: authListener } = supabase.auth.onAuthStateChange((_evt, session) => {
      if (!alive) return;
      setUserId(session?.user?.id ?? null);
      setUserEmail(session?.user?.email ?? null);
      setSessionLoading(false);
    });

    return () => {
      alive = false;
      authListener?.subscription.unsubscribe();
    };
  }, []);

  // Load conversations from backend once we have a session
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

    // Load conversations from backend API
    async function loadConversationsFromBackend() {
      try {
        const conversations = await api.listConversations();
        const normalized = conversations.map(normalizeConversationMeta);
        setConvs(normalized);
        setConvId(normalized[0]?.id ?? null);
      } catch (e: any) {
        console.error('Failed to load conversations:', e);

        // If authentication failed, try signing out and let user sign in again
        if (e.message?.includes('Authentication failed')) {
          console.warn('Session expired or invalid, signing out...');
          await supabase.auth.signOut();
          setStatus('Session expired. Please sign in again.');
        } else {
          setStatus('Failed to load conversations. Please refresh.');
        }
        setConvs([]);
      }
    }

    loadConversationsFromBackend();
    setChatByConv({});
    resetUploadState();
    setConfirming(false);
    setStatus('');
    setExportStatus('');
    setRenaming(false);
  }, [userId, sessionLoading]);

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

    const confirmed = confirm(`Delete conversation "${currentConv?.title}"? This cannot be undone.`);
    if (!confirmed) return;

    // If conversation is not ready (no document uploaded), just remove it locally
    if (!currentConv?.ready) {
      const next = convs.filter(c => c.id !== convId);
      setConvs(next);
      setConvId(next[0]?.id ?? null);

      // Clear chat history for deleted conversation
      setChatByConv(prev => {
        const copy = { ...prev };
        delete copy[convId];
        return copy;
      });

      resetUploadState({ keepStatus: true });
      setStatus('Conversation removed.');
      return;
    }

    try {
      // Delete from backend API (only if conversation exists on backend)
      await api.deleteConversation(convId);
      setStatus('Conversation deleted successfully.');

      // Reload conversations from backend to stay in sync
      const conversations = await api.listConversations();
      const normalized = conversations.map(normalizeConversationMeta);
      setConvs(normalized);
      setConvId(normalized[0]?.id ?? null);

      // Clear chat history for deleted conversation
      setChatByConv(prev => {
        const copy = { ...prev };
        delete copy[convId];
        return copy;
      });
    } catch (e: any) {
      setStatus(`Failed to delete conversation: ${e.message}`);
      console.error('Delete error:', e);
      return;
    }

    resetUploadState({ keepStatus: true });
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

  async function submitRename(e: FormEvent) {
    e.preventDefault();
    if (!userId || !currentConv) return;
    const nextTitle = renameValue.trim();
    if (!nextTitle || nextTitle === currentConv.title) {
      setRenaming(false);
      return;
    }

    try {
      // Update title in backend
      await api.updateConversationTitle(currentConv.id, nextTitle);

      // Update local state
      const next = convs.map(c => c.id === currentConv.id ? { ...c, title: nextTitle } : c);
      setConvs(next);
      setRenaming(false);
    } catch (e: any) {
      setStatus(`Failed to rename: ${e.message}`);
      console.error('Rename error:', e);
    }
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
      // Create temporary local conversation (backend will create it during ingestion)
      const meta = buildConversationMetaFromFile(f.name);
      const next = [meta, ...convs];
      setConvs(next);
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

    // Optimistically update status to not ready
    setConvs(prev => prev.map(c => c.id === activeConvId ? { ...c, ready: false } : c));

    setConfirming(true);
    setStatus('Ingestion started...');
    setCanConfirm(false);

    try {
      // 1) Trigger Async Ingestion
      const j1 = await api.ingestFile(file, activeConvId);
      if (!j1) throw new Error('Ingest failed');

      // Get the actual conversation ID from backend response
      const targetId = j1.conversation_id || activeConvId;

      // Update local state if needed
      if (activeConvId !== targetId) {
        setConvId(targetId);
      }

      // 2) Poll for completion
      setStatus('Ingesting (this may take a minute for large files)...');

      const pollInterval = setInterval(async () => {
        try {
          const conv = await api.getConversation(targetId);
          if (conv && conv.ready) {
            clearInterval(pollInterval);
            setStatus('Ingestion complete. Generating tests...');

            // 3) Trigger Test Generation (use LLM for quality test steps)
            await api.generateTests(targetId, 1, true);

            // Final Refresh
            const conversations = await api.listConversations();
            const normalized = conversations.map(normalizeConversationMeta);
            setConvs(normalized);

            setChatByConv(prev => ({ ...prev, [targetId]: [] }));
            resetUploadState({ keepStatus: true });
            setStatus('Ready. You can now chat or view tests.');
            setConfirming(false);
          }
        } catch (e) {
          console.error('Polling error:', e);
          // Don't stop polling on transient errors
        }
      }, 2000); // Check every 2 seconds

      // Safety timeout: Stop polling after 5 minutes
      setTimeout(() => {
        clearInterval(pollInterval);
        if (confirming) { // If still confirming
          setConfirming(false);
          setStatus('Ingestion timed out or is still processing in background. Please refresh later.');
        }
      }, 300000);

    } catch (e: any) {
      setStatus(e.message || 'Ingestion failed to start.');
      setCanConfirm(true);
      setConfirming(false);
      // Revert ready status
      if (prevMeta?.ready) {
        setConvs(prev => prev.map(c => c.id === activeConvId ? { ...c, ready: true } : c));
      }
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
      // Create a specific ID for the assistant message
      const assistantMsgId = userMessageId + 1;

      // Initialize empty assistant message
      appendMessage(convId, { id: assistantMsgId, role: 'assistant', content: '', citations: [] });

      const stream = await api.askQuestion(convId, content, {
        topK: 5,
        minConfidence: 0.0,
        useLlm: true,
        history: historyPayload,
      });

      let currentAnswer = '';
      let currentCitations: Citation[] = [];

      for await (const event of stream) {
        if (event.type === 'chunk') {
          currentAnswer += event.token;

          // Update UI with accumulated text
          setChatByConv(prev => {
            const msgs = prev[convId] ?? [];
            return {
              ...prev,
              [convId]: msgs.map(m =>
                m.id === assistantMsgId
                  ? { ...m, content: currentAnswer }
                  : m
              )
            };
          });
        }
        else if (event.type === 'citations') {
          currentCitations = event.citations || [];

          // Update UI with citations
          setChatByConv(prev => {
            const msgs = prev[convId] ?? [];
            return {
              ...prev,
              [convId]: msgs.map(m =>
                m.id === assistantMsgId
                  ? { ...m, citations: currentCitations }
                  : m
              )
            };
          });
        }
        else if (event.type === 'error') {
          throw new Error(event.error);
        }
      }

    } catch (e: any) {
      if (e.message?.includes('Authentication failed')) {
        appendMessage(convId, { id: Date.now(), role: 'assistant', content: 'Session expired. Please log in again.' });
        await supabase.auth.signOut();
      } else {
        appendMessage(convId, { id: Date.now(), role: 'assistant', content: `Error: ${e.message || 'unknown'}` });
      }
    } finally {
      setChatLoading(false);
    }
  }

  // ---------- Export ----------
  async function onExportXlsx() {
    if (!ready || !userId || !convId) { setExportStatus('Please confirm a document.'); return; }
    try {
      setExportStatus('Downloading…');
      const b = await api.exportTestsCSV(convId);
      const url = URL.createObjectURL(b);
      const a = document.createElement('a');
      a.href = url; a.download = 'tests.csv'; a.click();
      URL.revokeObjectURL(url);
      setExportStatus('Export completed.');
    } catch (e: any) {
      setExportStatus(e.message || 'Export failed.');
    }
  }

  // ---------- UI ----------
  return (
    <div className="min-h-screen bg-gray-900">
      {/* Modern Header */}
      <header className="bg-gray-800 border-b border-gray-700 sticky top-0 z-50">
        <div className="max-w-7xl mx-auto px-6 py-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-4">
              <h1 className="text-2xl font-bold bg-gradient-to-r from-blue-400 to-blue-600 bg-clip-text text-transparent">Requirements Engineering</h1>
              {currentConv && (
                <div className="hidden md:flex items-center gap-2 px-3 py-1.5 bg-gray-700 rounded-lg">
                  <div className={`w-2 h-2 rounded-full ${ready ? 'bg-green-500' : 'bg-yellow-500 animate-pulse'}`}></div>
                  <span className="text-sm font-medium text-gray-300">{ready ? 'Ready' : 'Processing...'}</span>
                </div>
              )}
            </div>
            <div className="flex items-center gap-3">
              {sessionLoading ? (
                <div className="text-sm text-gray-400">Loading...</div>
              ) : hasSession ? (
                <div className="flex items-center gap-2 px-3 py-1.5 bg-gray-700 rounded-lg">
                  <div className="w-8 h-8 rounded-full bg-primary-600 flex items-center justify-center">
                    <span className="text-sm font-semibold text-white">
                      {userEmail?.charAt(0).toUpperCase()}
                    </span>
                  </div>
                  <span className="text-sm font-medium text-gray-300 hidden sm:block">{userEmail}</span>
                </div>
              ) : (
                <div className="text-sm text-gray-400">Not signed in</div>
              )}
            </div>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-6 py-8">
        <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
          {/* Conversation Sidebar */}
          <div className="lg:col-span-1">
            <div className="bg-gray-800 rounded-xl border border-gray-700 overflow-hidden">
              <div className="p-4 border-b bg-gradient-to-r from-primary-50 to-white">
                <h2 className="text-lg font-semibold text-gray-100">Conversations</h2>
              </div>

              <div className="p-4">
                <button
                  onClick={handleNewConversation}
                  disabled={!hasSession || confirming || sessionLoading}
                  className="w-full flex items-center justify-center gap-2 px-4 py-2.5 bg-primary-600 hover:bg-primary-700 text-white rounded-lg font-medium transition-colors disabled:opacity-50 disabled:cursor-not-allowed mb-4"
                >
                  <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
                  </svg>
                  New Conversation
                </button>

                {/* Conversation List */}
                <div className="space-y-2">
                  {convs.length === 0 ? (
                    <div className="text-center py-8 text-gray-400 text-sm">
                      No conversations yet
                    </div>
                  ) : (
                    convs.map(c => (
                      <div
                        key={c.id}
                        onClick={() => handleConversationSwitch(c.id)}
                        className={`p-3 rounded-lg cursor-pointer transition-all ${convId === c.id
                          ? 'bg-primary-900 border-l-4 border-primary-600'
                          : 'bg-gray-700 hover:bg-gray-100 border-l-4 border-transparent'
                          }`}
                      >
                        <div className="flex items-start justify-between">
                          <div className="flex-1 min-w-0">
                            <h3 className="font-medium text-sm text-gray-100 truncate">{c.title}</h3>
                            <p className="text-xs text-gray-400 mt-1">
                              {new Date(c.createdAt).toLocaleDateString()}
                            </p>
                          </div>
                          {convId === c.id && (
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                handleDeleteConversation();
                              }}
                              className="ml-2 text-red-600 hover:text-red-700 p-1"
                              title="Delete conversation"
                            >
                              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
                              </svg>
                            </button>
                          )}
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          </div>

          {/* Main Content Area */}
          <div className="lg:col-span-3 space-y-6">
            {/* Conversation Details Card */}
            {currentConv && (
              <div className="bg-gray-800 rounded-xl border border-gray-700 p-5">
                <div className="flex items-center justify-between">
                  <div className="flex-1">
                    {renaming ? (
                      <form onSubmit={submitRename} className="flex items-center gap-2">
                        <input
                          value={renameValue}
                          onChange={(e) => setRenameValue(e.target.value)}
                          className="flex-1 px-3 py-2 border border-gray-600 bg-gray-700 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                          placeholder="Conversation name"
                          autoFocus
                        />
                        <button
                          type="submit"
                          className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 font-medium"
                        >
                          Save
                        </button>
                        <button
                          type="button"
                          onClick={cancelRename}
                          className="px-4 py-2 border border-gray-600 bg-gray-700 rounded-lg hover:bg-gray-700"
                        >
                          Cancel
                        </button>
                      </form>
                    ) : (
                      <div className="flex items-center gap-3">
                        <h2 className="text-xl font-semibold text-gray-100">{currentConv.title}</h2>
                        <button
                          onClick={beginRename}
                          className="text-sm text-primary-600 hover:text-primary-300 font-medium"
                        >
                          Rename
                        </button>
                      </div>
                    )}
                    <div className="flex items-center gap-4 mt-2 text-sm text-gray-400">
                      <span>ID: {currentConv.id.slice(0, 8)}</span>
                      {currentFileName && <span>File: {currentFileName}</span>}
                    </div>
                  </div>
                </div>
              </div>
            )}

            {/* Document Upload Card */}
            <div className="bg-gray-800 rounded-xl border border-gray-700 p-6">
              <h3 className="text-lg font-semibold text-gray-100 mb-4">Upload Document</h3>

              {!hasSession ? (
                <div className="text-center py-8 text-gray-400">
                  Please sign in to upload documents
                </div>
              ) : (
                <div className="space-y-4">
                  {/* Drag & Drop Zone */}
                  <div className="border-2 border-dashed border-gray-600 rounded-xl p-8 text-center hover:border-primary-500 transition-colors">
                    <input
                      ref={fileInputRef}
                      type="file"
                      accept=".pdf,.docx"
                      onChange={onFileChange}
                      disabled={!hasSession || confirming || sessionLoading}
                      className="hidden"
                      id="file-upload"
                    />
                    <label htmlFor="file-upload" className="cursor-pointer">
                      <div className="flex flex-col items-center gap-3">
                        <div className="w-16 h-16 rounded-full bg-primary-900 flex items-center justify-center">
                          <svg className="w-8 h-8 text-primary-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12" />
                          </svg>
                        </div>
                        <div>
                          <p className="text-sm font-medium text-gray-300">
                            Click to upload or drag and drop
                          </p>
                          <p className="text-xs text-gray-400 mt-1">PDF or DOCX (MAX. 50MB)</p>
                        </div>
                        {file && (
                          <div className="mt-2 px-4 py-2 bg-primary-900 rounded-lg">
                            <p className="text-sm font-medium text-primary-300">{file.name}</p>
                          </div>
                        )}
                      </div>
                    </label>
                  </div>

                  {/* Confirm Button */}
                  {canConfirm && (
                    <button
                      onClick={onConfirm}
                      disabled={sessionLoading || !hasSession || !convId || !canConfirm || confirming}
                      className="w-full flex items-center justify-center gap-2 px-6 py-3 bg-primary-600 hover:bg-primary-700 text-white rounded-lg font-medium transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                    >
                      {confirming ? (
                        <>
                          <div className="spinner h-5 w-5"></div>
                          Processing...
                        </>
                      ) : (
                        <>
                          <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
                          </svg>
                          Confirm Upload
                        </>
                      )}
                    </button>
                  )}

                  {/* Status Message */}
                  {status && (
                    <div className={`p-4 rounded-lg ${status.includes('Ready') || status.includes('successfully')
                      ? 'bg-green-50 text-green-800'
                      : status.includes('Error') || status.includes('Failed')
                        ? 'bg-red-50 text-red-800'
                        : 'bg-blue-50 text-blue-800'
                      }`}>
                      <p className="text-sm font-medium">{status}</p>
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Chat */}
            {ready && (
              <section className="rounded-xl border overflow-hidden">
                {/* Tab selector */}
                <div className="flex border-b">
                  <button
                    onClick={() => setActiveView('chat')}
                    className={`flex-1 px-4 py-3 text-sm font-medium transition-colors ${activeView === 'chat'
                      ? 'bg-blue-50 text-blue-700 border-b-2 border-blue-600'
                      : 'bg-gray-700 text-gray-600 hover:bg-gray-100'
                      }`}
                  >
                    Chat
                  </button>
                  <button
                    onClick={() => setActiveView('tests')}
                    className={`flex-1 px-4 py-3 text-sm font-medium transition-colors ${activeView === 'tests'
                      ? 'bg-blue-50 text-blue-700 border-b-2 border-blue-600'
                      : 'bg-gray-700 text-gray-600 hover:bg-gray-100'
                      }`}
                  >
                    Test Cases
                  </button>
                </div>

                {/* Chat view */}
                {activeView === 'chat' && (
                  <div className="p-4 space-y-3">
                    <h2 className="text-sm font-semibold">Chat about your requirements</h2>
                    <div className="h-64 overflow-y-auto rounded border p-3 text-sm">
                      {activeMessages.length === 0 && (
                        <div className="text-xs text-muted-foreground">Ask a question about the requirements of this conversation.</div>
                      )}
                      {activeMessages.map(m => (
                        <div key={m.id} className={`mb-2 flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                          <div className={`max-w-[80%] rounded px-3 py-2 ${m.role === 'user' ? 'bg-primary text-black' : 'bg-secondary'}`}>
                            <div className="whitespace-pre-wrap">{m.content}</div>
                            {(m.citations ?? []).length > 0 && (
                              <div className="mt-1 flex flex-wrap gap-1">
                                {m.citations!.slice(0, 4).map(c => (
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
                  </div>
                )}

                {/* Test Cases view */}
                {activeView === 'tests' && (
                  <div className="h-[600px]">
                    <TestCasesSection conversationId={convId!} />
                  </div>
                )}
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
          </div>
        </div>
      </main>
    </div>
  );
}
