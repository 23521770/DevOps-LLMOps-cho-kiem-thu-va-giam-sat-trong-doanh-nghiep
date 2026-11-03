"""Tách Điều/Khoản và cửa sổ token, giữ text gốc và offset Unicode."""
import json
import re
from dataclasses import dataclass, field


@dataclass
class LegalChunk:
    chunk_id: str
    doc_id: str
    so_ky_hieu: str
    title: str
    article_number: str
    article_title: str
    raw_text: str
    processed_text: str
    clause_number: str = None
    span_start: int = 0
    span_end: int = 0
    snapshot_id: str = ""
    section: str = "main"
    source_metadata: dict = field(default_factory=dict)


class LegalChunker:
    ARTICLE = re.compile(r"(?mi)^[ \t]*Điều[ \t]+(\d+[a-z]?)[.:][ \t]*([^\r\n]*)")
    CLAUSE = re.compile(r"(?m)^[ \t]*(\d+)\.[ \t]+")

    def __init__(self, use_pyvi=True, max_tokens=224, overlap_tokens=32,
                 preprocess=None, token_counter=None, snapshot_id=""):
        if not 0 <= overlap_tokens < max_tokens:
            raise ValueError("Overlap phải >=0 và nhỏ hơn ngân sách chunk.")
        if preprocess is None or token_counter is None:
            from .embeddings import EmbeddingManager
            mock = EmbeddingManager(use_mock=True, use_pyvi=use_pyvi, max_tokens=max_tokens)
            preprocess = preprocess or mock.preprocess
            token_counter = token_counter or mock.count_processed_tokens
        self.preprocess_vietnamese = preprocess
        self.token_counter = token_counter
        self.max_tokens = max_tokens
        self.overlap_tokens = overlap_tokens
        self.snapshot_id = snapshot_id

    def load_documents_from_corpus(self, corpus_path, limit=1):
        if limit < 0:
            raise ValueError("Giới hạn văn bản không được âm.")
        docs, ids = [], set()
        with open(corpus_path, encoding="utf-8") as stream:
            for line_no, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                doc = json.loads(line)
                for key in ("id", "title", "so_ky_hieu", "full_text"):
                    if not isinstance(doc.get(key), str) or not doc[key].strip():
                        raise ValueError(f"Corpus dòng {line_no}: thiếu/không hợp lệ {key}.")
                if doc["id"] in ids:
                    raise ValueError(f"Corpus trùng doc_id ở dòng {line_no}.")
                ids.add(doc["id"])
                docs.append(doc)
                if limit and len(docs) >= limit:
                    break
        return docs

    def _prepared(self, raw, header):
        return self.preprocess_vietnamese(f"[{header}]\n{raw}" if header else raw)

    def _count(self, raw, header):
        return self.token_counter(self._prepared(raw, header))

    def _windows(self, text, lo, hi, header):
        # Binary search đề xuất biên; validate chính input sau PyVi cho mỗi chunk.
        if self._count("", header) + self.overlap_tokens + 1 >= self.max_tokens:
            raise ValueError("Header quá dài so với ngân sách chunk và overlap.")
        start = lo
        while start < hi:
            # Đo một vùng nhỏ trước; không tokenize nửa văn bản dài ở mỗi probe.
            right = min(hi, start+2048)
            end = start
            while self._count(text[start:right], header) <= self.max_tokens:
                end = right
                if right == hi:
                    break
                right = min(hi, start+2*(right-start))
            left = end+1
            while left <= right:
                mid = (left+right)//2
                if self._count(text[start:mid], header) <= self.max_tokens:
                    end, left = mid, mid+1
                else:
                    right = mid-1
            if end == start:
                raise ValueError("Không thể tạo chunk trong ngân sách token.")
            if end < hi:
                boundaries = list(re.finditer(r"\s+", text[start:end]))
                if boundaries and end-(start+boundaries[-1].end()) < 80:
                    end = start+boundaries[-1].end()
            while end > start and self._count(text[start:end], header) > self.max_tokens:
                end -= 1
            if end <= start:
                raise ValueError("Không thể tạo chunk trong ngân sách token.")
            yield start, end
            if end == hi:
                break
            if not self.overlap_tokens:
                start = end
                continue
            left, right, next_start = start+1, end, end
            while left <= right:
                mid = (left+right)//2
                tail = self.preprocess_vietnamese(text[mid:end])
                if self.token_counter(tail, False) <= self.overlap_tokens:
                    next_start, right = mid, mid-1
                else:
                    left = mid+1
            boundary = re.search(r"\s+", text[next_start:end])
            if boundary and next_start > start+1:
                next_start += boundary.end()
            while next_start < end and self.token_counter(
                    self.preprocess_vietnamese(text[next_start:end]), False) > self.overlap_tokens:
                next_start += 1
            start = max(start+1, next_start)

    def split_document_by_articles(self, doc, article_limit=None):
        if article_limit is not None and article_limit < 0:
            raise ValueError("Giới hạn Điều không được âm.")
        text = doc["full_text"]
        matches = list(self.ARTICLE.finditer(text))
        ranges = []
        if not matches:
            ranges.append((0, len(text), None, "", "unstructured"))
        else:
            if matches[0].start():
                ranges.append((0, matches[0].start(), None, "", "preamble"))
            last_num, supplementary, primary_count = (0, ""), False, 0
            for i, match in enumerate(matches):
                number = match.group(1)
                parsed = re.match(r"(\d+)([a-z]?)", number, re.I)
                key = (int(parsed.group(1)), parsed.group(2).lower())
                if key <= last_num:
                    supplementary = True
                end = matches[i+1].start() if i+1 < len(matches) else len(text)
                if supplementary:
                    # Phụ chú giữ text nhưng không gán Điều của luật chính.
                    ranges.append((match.start(), end, None, match.group(0).strip(), "supplementary"))
                else:
                    if article_limit and primary_count >= article_limit:
                        break
                    ranges.append((match.start(), end, f"Điều {number}", match.group(0).strip(), "main"))
                    primary_count += 1
                    last_num = key
        chunks = []
        for lo, hi, article, header, section in ranges:
            clauses = list(self.CLAUSE.finditer(text, lo, hi)) if section == "main" else []
            segments = []
            if clauses:
                for i, clause in enumerate(clauses):
                    end = clauses[i+1].start() if i+1 < len(clauses) else hi
                    # Header thuộc chunk Khoản đầu; tránh chunk chỉ có tiêu đề
                    # chiếm một trong bốn vị trí context mà không có căn cứ.
                    segments.append((lo if i == 0 else clause.start(), end, clause.group(1)))
            else:
                segments = [(lo, hi, None)]
            for begin, finish, clause in segments:
                for start, end in self._windows(text, begin, finish, header):
                    raw = text[start:end]
                    if not raw.strip():
                        continue
                    chunks.append(LegalChunk(
                        chunk_id=f"{doc['id']}:{self.snapshot_id}:{start}:{end}",
                        doc_id=doc["id"], so_ky_hieu=doc["so_ky_hieu"], title=doc["title"],
                        article_number=article, article_title=header,
                        raw_text=raw, processed_text=self._prepared(raw, header),
                        clause_number=clause, span_start=start, span_end=end,
                        snapshot_id=self.snapshot_id, section=section,
                        source_metadata={key: doc.get(key) for key in (
                            "ngay_ban_hanh", "ngay_co_hieu_luc", "ngay_het_hieu_luc",
                            "tinh_trang_hieu_luc", "co_quan_ban_hanh", "loai_van_ban")}))
        return chunks
