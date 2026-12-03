"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  Bot,
  ChevronDown,
  Copy,
  FileText,
  LayoutDashboard,
  Library,
  Menu,
  MessageSquare,
  Moon,
  Plus,
  Send,
  Settings,
  Sun,
  ThumbsDown,
  ThumbsUp,
  Upload,
  Users,
  X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";

type DocumentItem = {
  id: string;
  name: string;
  mime_type: string;
  file_size: number;
  status: string;
  page_count: number;
};

type Citation = {
  document_id: string;
  document_name: string;
  chunk_id: string;
  page_number: number | null;
  excerpt: string;
  confidence: number;
};

type ChatMessage = {
  role: "user" | "assistant";
  content: string;
  id?: string;
  citations?: Citation[];
};

const API_URL = process.env.NEXT_PUBLIC_API_URL || "";

export default function Home() {
  const [token, setToken] = useState("");
  const [refreshToken, setRefreshToken] = useState("");
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [authError, setAuthError] = useState("");

  const [view, setView] = useState("Chat");
  const [dark, setDark] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [selectedDocuments, setSelectedDocuments] = useState<string[]>([]);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [documentError, setDocumentError] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const saved = localStorage.getItem("chatbot_token");
    const savedRefreshToken = localStorage.getItem("chatbot_refresh_token");
    if (saved) setToken(saved);
    if (savedRefreshToken) setRefreshToken(savedRefreshToken);
  }, []);

  const apiFetch = useCallback(async (url: string, options: RequestInit = {}) => {
    const headers = new Headers(options.headers);
    const currentToken = token || localStorage.getItem("chatbot_token") || "";
    if (currentToken) headers.set("Authorization", `Bearer ${currentToken}`);
    let response = await fetch(url, { ...options, headers });
    if (response.status !== 401) return response;

    const currentRefreshToken = refreshToken || localStorage.getItem("chatbot_refresh_token");
    if (!currentRefreshToken) return response;
    const refreshed = await fetch(`${API_URL}/api/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: currentRefreshToken }),
    });
    if (!refreshed.ok) {
      localStorage.removeItem("chatbot_token");
      localStorage.removeItem("chatbot_refresh_token");
      setToken("");
      setRefreshToken("");
      return response;
    }

    const session = await refreshed.json();
    localStorage.setItem("chatbot_token", session.access_token);
    localStorage.setItem("chatbot_refresh_token", session.refresh_token);
    setToken(session.access_token);
    setRefreshToken(session.refresh_token);
    headers.set("Authorization", `Bearer ${session.access_token}`);
    response = await fetch(url, { ...options, headers });
    return response;
  }, [token, refreshToken]);

  useEffect(() => {
    if (!token) return;
    apiFetch(`${API_URL}/api/documents`)
      .then(async (response) => {
        if (!response.ok) throw new Error("Could not load documents");
        setDocuments(await response.json());
      })
      .catch((error: unknown) => {
        setDocumentError(error instanceof Error ? error.message : "Could not load documents");
      });
  }, [token, apiFetch]);

  async function authenticate() {
    setAuthError("");
    try {
      const response = await fetch(`${API_URL}/api/auth/${mode}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(mode === "login"
          ? { email, password }
          : { email, password, full_name: fullName }),
      });
      const data = await response.json();
      if (!response.ok || !data.access_token) throw new Error(data.detail || "Authentication failed");
      localStorage.setItem("chatbot_token", data.access_token);
      localStorage.setItem("chatbot_refresh_token", data.refresh_token);
      setToken(data.access_token);
      setRefreshToken(data.refresh_token);
    } catch (error) {
      setAuthError(error instanceof Error ? error.message : "Authentication failed");
    }
  }

  async function loadDocuments() {
    const response = await apiFetch(`${API_URL}/api/documents`);
    if (!response.ok) throw new Error("Could not load documents");
    setDocuments(await response.json());
  }

  async function uploadFiles(files: FileList | null) {
    if (!files?.length) return;
    setUploading(true);
    setDocumentError("");
    try {
      for (const file of Array.from(files)) {
        const form = new FormData();
        form.append("file", file);
        const response = await apiFetch(`${API_URL}/api/documents/upload`, {
          method: "POST",
          body: form,
        });
        if (!response.ok) {
          const error = await response.json();
          throw new Error(error.detail || `Could not upload ${file.name}`);
        }
      }
      await loadDocuments();
    } catch (error) {
      setDocumentError(error instanceof Error ? error.message : "Document upload failed");
    } finally {
      setUploading(false);
    }
  }

  async function sendMessage() {
    const text = input.trim();
    if (!text || loading) return;
    setInput("");
    setMessages((current) => [...current, { role: "user", content: text }]);
    setLoading(true);
    try {
      const response = await apiFetch(`${API_URL}/api/chat/stream`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          message: text,
          conversation_id: conversationId,
          document_ids: selectedDocuments,
        }),
      });
      if (!response.ok || !response.body) {
        const error = await response.json().catch(() => ({}));
        throw new Error(error.detail || "Could not start a streaming answer");
      }
      setMessages((current) => [
        ...current,
        { role: "assistant", content: "", citations: [] },
      ]);
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split("\n\n");
        buffer = events.pop() || "";
        for (const eventBlock of events) {
          const eventLine = eventBlock.split("\n").find((line) => line.startsWith("event:"));
          const dataLine = eventBlock.split("\n").find((line) => line.startsWith("data:"));
          if (!eventLine || !dataLine) continue;
          const eventName = eventLine.replace("event:", "").trim();
          const data = JSON.parse(dataLine.replace("data:", "").trim());
          if (eventName === "start") {
            setConversationId(data.conversation_id);
          } else if (eventName === "citation") {
            setMessages((current) => {
              const updated = [...current];
              const last = updated.length - 1;
              if (last >= 0) {
                updated[last] = {
                  ...updated[last],
                  citations: [...(updated[last].citations || []), data as Citation],
                };
              }
              return updated;
            });
          } else if (eventName === "token") {
            setMessages((current) => {
              const updated = [...current];
              const last = updated.length - 1;
              if (last >= 0) {
                updated[last] = {
                  ...updated[last],
                  content: updated[last].content + data,
                };
              }
              return updated;
            });
          } else if (eventName === "done") {
            setConversationId(data.conversation_id);
            setMessages((current) => {
              const updated = [...current];
              const last = updated.length - 1;
              if (last >= 0) {
                updated[last] = {
                  ...updated[last],
                  id: data.message_id,
                };
              }
              return updated;
            });
          } else if (eventName === "error") {
            setMessages((current) => {
              const updated = [...current];
              const last = updated.length - 1;
              if (last >= 0) {
                updated[last] = {
                  ...updated[last],
                  content: updated[last].content
                    ? `${updated[last].content}\n\n${data.message}`
                    : data.message,
                };
              }
              return updated;
            });
          }
        }
      }
    } catch (error) {
      setMessages((current) => [
        ...current,
        { role: "assistant", content: error instanceof Error ? error.message : "Request failed" },
      ]);
    } finally {
      setLoading(false);
    }
  }

  async function submitFeedback(messageIndex: number, rating: "positive" | "negative") {
    const visibleMessage = messages[messageIndex];
    if (!visibleMessage || visibleMessage.role !== "assistant") return;
    if (!visibleMessage.id) return;
    await apiFetch(`${API_URL}/api/feedback`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        message_id: visibleMessage.id,
        rating,
      }),
    });
  }

  async function logout() {
    const currentToken = token || localStorage.getItem("chatbot_token") || "";
    try {
      if (currentToken) {
        const response = await fetch(`${API_URL}/api/auth/logout`, {
          method: "POST",
          headers: { Authorization: `Bearer ${currentToken}` },
        });
        if (!response.ok) setAuthError("Signed out locally, but the server session could not be revoked.");
      }
    } catch {
      setAuthError("Signed out locally, but the server session could not be revoked.");
    } finally {
      localStorage.removeItem("chatbot_token");
      localStorage.removeItem("chatbot_refresh_token");
      setToken("");
      setRefreshToken("");
    }
  }

  if (!token) {
    return (
      <main className={dark ? "dark" : ""}>
        <div className="min-h-screen bg-[#f5f7fb] flex items-center justify-center p-6 dark:bg-slate-950">
          <section className="w-full max-w-[430px] rounded-[28px] border border-slate-200/80 bg-white p-8 shadow-[0_24px_80px_rgba(15,23,42,.10)] dark:border-slate-800 dark:bg-slate-900">
            <div className="mb-8 flex items-center gap-3">
              <div className="grid size-11 place-items-center rounded-2xl bg-indigo-600 text-white">
                <Bot size={24} />
              </div>
              <div>
                <p className="font-bold text-slate-950 dark:text-white">DocuMind</p>
                <p className="text-xs text-slate-500">AI document assistant</p>
              </div>
            </div>
            <h1 className="text-2xl font-bold text-slate-950 dark:text-white">
              {mode === "login" ? "Welcome back" : "Create your account"}
            </h1>
            <p className="mt-2 text-sm text-slate-500">
              {mode === "login" ? "Sign in to continue to your workspace" : "Start exploring your documents with AI"}
            </p>
            <div className="mt-7 space-y-4">
              {mode === "register" && (
                <input className="auth-input" placeholder="Full name" value={fullName} onChange={(event) => setFullName(event.target.value)} />
              )}
              <input className="auth-input" type="email" placeholder="Email address" value={email} onChange={(event) => setEmail(event.target.value)} />
              <input className="auth-input" type="password" placeholder="Password" value={password} onChange={(event) => setPassword(event.target.value)} />
              {authError && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-600">{authError}</p>}
              <button className="w-full rounded-xl bg-indigo-600 py-3.5 text-sm font-semibold text-white shadow-lg shadow-indigo-200 transition hover:bg-indigo-700" onClick={authenticate}>
                {mode === "login" ? "Sign in" : "Create account"}
              </button>
            </div>
            <button className="mt-6 w-full text-sm text-slate-500" onClick={() => setMode(mode === "login" ? "register" : "login")}>
              {mode === "login" ? "New here? Create an account" : "Already have an account? Sign in"}
            </button>
          </section>
        </div>
      </main>
    );
  }

  const nav = [
    { name: "Dashboard", icon: LayoutDashboard },
    { name: "Documents", icon: Library },
    { name: "Chat", icon: MessageSquare },
    { name: "Conversations", icon: Users },
  ];

  return (
    <main className={dark ? "dark" : ""}>
      <div className="min-h-screen bg-[#f7f8fc] text-slate-900 dark:bg-slate-950 dark:text-slate-100">
        <aside className={`fixed inset-y-0 left-0 z-40 w-[244px] border-r border-slate-200/80 bg-white px-4 py-5 transition-transform dark:border-slate-800 dark:bg-slate-900 lg:translate-x-0 ${sidebarOpen ? "translate-x-0" : "-translate-x-full"}`}>
          <div className="flex items-center justify-between px-2">
            <div className="flex items-center gap-2.5">
              <div className="grid size-9 place-items-center rounded-xl bg-indigo-600 text-white"><Bot size={20} /></div>
              <span className="font-bold">DocuMind</span>
            </div>
            <button className="lg:hidden" onClick={() => setSidebarOpen(false)}><X size={18} /></button>
          </div>
          <nav className="mt-8 space-y-1">
            {nav.map((item) => (
              <button key={item.name} onClick={() => { setView(item.name); setSidebarOpen(false); }} className={`flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition ${view === item.name ? "bg-indigo-50 text-indigo-700 dark:bg-indigo-500/10 dark:text-indigo-300" : "text-slate-500 hover:bg-slate-50 dark:hover:bg-slate-800"}`}>
                <item.icon size={18} /> {item.name}
              </button>
            ))}
          </nav>
          <button className="mt-6 flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 py-3 text-sm font-semibold text-white" onClick={() => fileRef.current?.click()}>
            <Upload size={17} /> Upload documents
          </button>
          <input ref={fileRef} type="file" multiple accept=".pdf,.docx,.txt,.csv,.xlsx,.pptx" className="hidden" onChange={(event) => uploadFiles(event.target.files)} />
          <div className="absolute bottom-5 left-4 right-4 space-y-1">
            <button className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-slate-500" onClick={() => setView("Settings")}><Settings size={18} /> Settings</button>
            <button className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-slate-500" onClick={logout}>Sign out</button>
          </div>
        </aside>

        <div className="lg:pl-[244px]">
          <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-slate-200/80 bg-white/90 px-5 backdrop-blur dark:border-slate-800 dark:bg-slate-900/90 lg:px-8">
            <button className="lg:hidden" onClick={() => setSidebarOpen(true)}><Menu size={20} /></button>
            <h1 className="text-sm font-semibold">{view}</h1>
            <div className="flex items-center gap-2">
              <button className="grid size-9 place-items-center rounded-lg border border-slate-200 text-slate-500 dark:border-slate-700" onClick={() => setDark((value) => !value)}>
                {dark ? <Sun size={17} /> : <Moon size={17} />}
              </button>
              <button className="grid size-9 place-items-center rounded-full bg-indigo-100 text-xs font-bold text-indigo-700">JD</button>
            </div>
          </header>

          {(view === "Chat" || view === "Conversations") && (
            <div className="flex h-[calc(100vh-64px)]">
              <section className="mx-auto flex w-full max-w-[980px] flex-col px-4 py-5 lg:px-8">
                <div className="mb-4 flex items-center justify-between">
                  <button className="flex max-w-[260px] items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm shadow-sm dark:border-slate-700 dark:bg-slate-900" onClick={() => setView("Documents")}>
                    <FileText size={16} className="text-indigo-600" />
                    <span className="truncate">{selectedDocuments.length ? `${selectedDocuments.length} document(s) selected` : "All documents"}</span>
                    <ChevronDown size={14} />
                  </button>
                  <button className="flex items-center gap-2 rounded-lg px-3 py-2 text-sm text-slate-500" onClick={() => { setMessages([]); setConversationId(null); }}><Plus size={16} /> New chat</button>
                </div>
                <div className="flex-1 overflow-y-auto rounded-2xl border border-slate-200/80 bg-white px-5 py-6 shadow-sm dark:border-slate-800 dark:bg-slate-900 lg:px-10">
                  {messages.length === 0 ? (
                    <div className="mx-auto flex h-full max-w-xl flex-col items-center justify-center text-center">
                      <div className="grid size-14 place-items-center rounded-2xl bg-indigo-50 text-indigo-600 dark:bg-indigo-500/10"><Bot size={28} /></div>
                      <h2 className="mt-5 text-xl font-bold">What would you like to know?</h2>
                      <p className="mt-2 text-sm leading-6 text-slate-500">Ask questions, request summaries, or compare insights across your documents.</p>
                      <div className="mt-6 grid w-full gap-2 sm:grid-cols-2">
                        {["Summarize the key findings", "What are the most important risks?", "Compare the uploaded documents", "What information is missing?"].map((suggestion) => (
                          <button key={suggestion} className="rounded-xl border border-slate-200 px-4 py-3 text-left text-sm text-slate-600 hover:border-indigo-300 hover:text-indigo-700 dark:border-slate-700" onClick={() => setInput(suggestion)}>{suggestion}</button>
                        ))}
                      </div>
                    </div>
                  ) : (
                    <div className="space-y-6">
                      {messages.map((message, index) => (
                        <div key={index} className={`flex ${message.role === "user" ? "justify-end" : "justify-start"}`}>
                          <div className={`max-w-[82%] rounded-2xl px-4 py-3 text-sm leading-6 ${message.role === "user" ? "bg-indigo-600 text-white" : "border border-slate-200 bg-slate-50 text-slate-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200"}`}>
                            {message.role === "assistant" && <div className="mb-2 flex items-center gap-2 font-semibold text-slate-900 dark:text-white"><Bot size={16} className="text-indigo-600" /> DocuMind</div>}
                            <p className="whitespace-pre-wrap">{message.content}</p>
                            {message.citations?.length ? (
                              <div className="mt-4 space-y-2">
                                {message.citations.map((citation) => (
                                  <div key={citation.chunk_id} className="rounded-xl border border-slate-200 bg-white p-3 text-xs dark:border-slate-600 dark:bg-slate-900">
                                    <p className="font-semibold text-indigo-700 dark:text-indigo-300">{citation.document_name} · Page {citation.page_number ?? "—"}</p>
                                    <p className="mt-1 line-clamp-2 text-slate-500">{citation.excerpt}</p>
                                  </div>
                                ))}
                              </div>
                            ) : null}
                            {message.role === "assistant" && (
                              <div className="mt-3 flex items-center gap-3 text-slate-400">
                                <button title="Copy answer" onClick={() => navigator.clipboard.writeText(message.content)}><Copy size={14} /></button>
                                <button title="Good answer" onClick={() => submitFeedback(index, "positive")}><ThumbsUp size={14} /></button>
                                <button title="Poor answer" onClick={() => submitFeedback(index, "negative")}><ThumbsDown size={14} /></button>
                              </div>
                            )}
                          </div>
                        </div>
                      ))}
                      {loading && <p className="text-sm text-slate-400">DocuMind is thinking...</p>}
                    </div>
                  )}
                </div>
                <div className="mt-4 rounded-2xl border border-slate-200 bg-white p-2 shadow-sm dark:border-slate-700 dark:bg-slate-900">
                  <div className="flex items-end gap-2">
                    <textarea className="max-h-32 min-h-11 flex-1 resize-none bg-transparent px-3 py-2.5 text-sm outline-none" rows={1} placeholder="Ask about your documents..." value={input} onChange={(event) => setInput(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); sendMessage(); } }} />
                    <button className="grid size-10 place-items-center rounded-xl bg-indigo-600 text-white disabled:opacity-50" disabled={!input.trim() || loading} onClick={sendMessage}><Send size={17} /></button>
                  </div>
                </div>
              </section>
            </div>
          )}

          {view === "Documents" && (
            <section className="mx-auto max-w-[1180px] p-5 lg:p-8">
              <div className="mb-6 flex items-center justify-between">
                <div><h2 className="text-xl font-bold">Document library</h2><p className="mt-1 text-sm text-slate-500">{documents.length} documents</p></div>
                <button className="flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white" onClick={() => fileRef.current?.click()}><Plus size={17} /> Add document</button>
              </div>
              {documentError && <p className="mb-4 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-600">{documentError}</p>}
              <div onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); uploadFiles(event.dataTransfer.files); }} className="mb-6 rounded-2xl border-2 border-dashed border-slate-200 bg-white p-8 text-center text-sm text-slate-500 dark:border-slate-700 dark:bg-slate-900">
                {uploading ? "Uploading and processing..." : "Drag and drop PDF, DOCX, TXT, CSV, XLSX or PPTX files"}
              </div>
              <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                {documents.map((document) => (
                  <article key={document.id} className={`rounded-2xl border bg-white p-5 shadow-sm dark:bg-slate-900 ${selectedDocuments.includes(document.id) ? "border-indigo-400 ring-2 ring-indigo-100" : "border-slate-200 dark:border-slate-800"}`}>
                    <div className="flex items-start justify-between">
                      <div className="grid size-11 place-items-center rounded-xl bg-indigo-50 text-indigo-600 dark:bg-indigo-500/10"><FileText size={21} /></div>
                      <input type="checkbox" checked={selectedDocuments.includes(document.id)} onChange={(event) => setSelectedDocuments((current) => event.target.checked ? [...current, document.id] : current.filter((id) => id !== document.id))} />
                    </div>
                    <h3 className="mt-4 truncate font-semibold">{document.name}</h3>
                    <p className="mt-1 text-xs text-slate-500">{(document.file_size / 1024).toFixed(1)} KB · {document.page_count} pages</p>
                    <div className="mt-4 flex items-center gap-2 text-xs"><span className={`size-2 rounded-full ${document.status === "ready" ? "bg-emerald-500" : document.status === "failed" ? "bg-red-500" : "bg-amber-500"}`} /> <span className="capitalize">{document.status}</span></div>
                  </article>
                ))}
              </div>
            </section>
          )}

          {view === "Dashboard" && (
            <section className="mx-auto max-w-[1180px] p-5 lg:p-8">
              <h2 className="text-2xl font-bold">Good morning</h2>
              <p className="mt-1 text-sm text-slate-500">Your document intelligence workspace</p>
              <div className="mt-6 grid gap-4 sm:grid-cols-3">
                {([
                  ["Documents", documents.length, Library],
                  ["Ready", documents.filter((item) => item.status === "ready").length, FileText],
                  ["Conversations", conversationId ? 1 : 0, MessageSquare],
                ] as [string, number, LucideIcon][]).map(([label, count, Icon]) => (
                  <button key={label} className="rounded-2xl border border-slate-200 bg-white p-5 text-left shadow-sm dark:border-slate-800 dark:bg-slate-900" onClick={() => setView(label === "Documents" ? "Documents" : "Chat")}>
                    <div className="flex items-center justify-between"><span className="text-sm text-slate-500">{label}</span><span className="grid size-9 place-items-center rounded-xl bg-indigo-50 text-indigo-600"><Icon size={18} /></span></div>
                    <p className="mt-5 text-3xl font-bold">{count}</p>
                  </button>
                ))}
              </div>
            </section>
          )}

          {view === "Settings" && (
            <section className="mx-auto max-w-3xl p-5 lg:p-8">
              <h2 className="text-xl font-bold">Settings</h2>
              <div className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
                <label className="flex items-center justify-between"><span><strong className="block text-sm">Dark theme</strong><small className="text-slate-500">Use a dark interface</small></span><input type="checkbox" checked={dark} onChange={(event) => setDark(event.target.checked)} /></label>
              </div>
            </section>
          )}
        </div>
      </div>
    </main>
  );
}
