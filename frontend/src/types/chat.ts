export interface Citation {
  chunk_id: string;
  doc_id: string;
  snapshot_id: string;
  title: string;
  document_number?: string;
  article_number?: string;
  clause_number?: string | number;
  span?: { start: number; end: number };
  raw_text?: string;
  source_metadata?: Record<string, unknown>;
}

export interface SourceItem {
  chunk_id: string;
  doc_id: string;
  snapshot_id: string;
  title: string;
  document_number?: string;
  article_number?: string;
  clause_number?: string | number;
  span?: { start: number; end: number };
  raw_text?: string;
  source_metadata?: Record<string, unknown>;
  score?: number;
}

export interface ContextPayload {
  chunk_id: string;
  doc_id: string;
  snapshot_id: string;
  title: string;
  document_number?: string;
  article_number?: string;
  article_title?: string;
  clause_number?: string | number;
  section?: string;
  span?: { start: number; end: number };
  text?: string;
  text_raw?: string;
  source_metadata?: Record<string, unknown>;
  so_ky_hieu?: string;
}

export interface RetrievedContext {
  id?: string;
  score: number;
  rank: number;
  payload: ContextPayload;
}

export interface TokenUsage {
  input: number;
  output: number;
}

export interface AskResponse {
  request_id: string;
  question: string;
  answer: string | null;
  status: 'ANSWERED' | 'INSUFFICIENT_EVIDENCE' | 'DEMO_MOCK' | 'ERROR';
  error?: {
    code: string;
    message: string;
    stage: string;
  } | null;
  retrieved_contexts: RetrievedContext[];
  sources: SourceItem[];
  citations: Citation[];
  snapshot_id: string;
  prompt_version: string;
  embedding_mode: string;
  model_version: string;
  retriever_version: string;
  latency_ms: number;
  token_usage?: TokenUsage | null;
  trace_id?: string;
}

export interface ChatMessage {
  id: string;
  sender: 'user' | 'assistant';
  content: string;
  timestamp: string;
  userId: string;
  userFullName: string;
  department: string;
  responseMeta?: AskResponse;
  feedback?: 'like' | 'dislike' | null;
  feedbackNote?: string;
}

export interface ChatSession {
  id: string;
  title: string;
  createdAt: string;
  userId: string;
  messages: ChatMessage[];
}

export interface RuntimeVersion {
  service: string;
  environment: string;
  release_id: string;
  snapshot_id: string | null;
  collection: string | null;
  model_version: string | null;
  prompt_version: string;
  retriever_version: string;
}
