# Tổng kết thực nghiệm và triển khai Azure

Mốc tổng hợp: 17/12/2026. Đây là phụ lục báo cáo NT548 nhóm 5, dùng với [checklist nghiệm thu](../README.md). Các kết quả Bedrock là thực nghiệm lịch sử, không phải kết quả của image Ollama trên Azure.

## Kiến trúc đã chốt theo phạm vi tối giản

- GitHub (nhánh `feat/azure-deployment`) quản lý source/manifest. Jenkins (agent `ci-linux-1`) chạy kiểm tra; pipeline Azure GHCR khai báo secret scan, Quality Gate replay, preflight, build, Trivy và push khi bỏ chế độ PLAN_ONLY. Các image đã push GHCR và dev được Argo CD quản lý; chưa có log thành công toàn tuyến pipeline tự động cho phiên cuối.
- Azure: 1 control plane + 2 worker Ubuntu, Kubernetes/containerd. `rag-dev` chạy frontend, RAG API và Qdrant; restore Job Completed là thành công. Snapshot `ec48164d5b2508de0aad`: 405 tài liệu, 21.904 chunks. BKAI embedding 768 chiều. RAG API cấu hình Ollama/qwen3-fast:8b trên laptop qua Tailscale; pod đã truy cập /api/tags HTTP 200. Cần minh chứng riêng câu trả lời có citation và từ chối đúng từ frontend; không coi health check là generation.
- Worker-2 chạy evaluator ngoài Kubernetes với Python CPU, Qdrant Azure và Ollama laptop. Không cần cài model/runner thêm trên laptop hoặc bật AWS. Staging/production chỉ ở mức namespace, quota, RBAC, NetworkPolicy, release HOLD; không nhân bản RAG/Qdrant.
- Prometheus, Grafana, Node Exporter, Phoenix, Alertmanager và local webhook đã triển khai/kiểm thử theo log vận hành; không khẳng định MLflow chạy hoặc SLA/HA. Trace Phoenix trước đó có provider mock. Phí API Ollama local bằng 0 tại checkpoint; chi phí VM, điện, thời gian chưa tính.

## Thực nghiệm Bedrock đã khôi phục

Nguồn: commit `6ca23676b5f194725a575cff6925a08b586eca92`, [results](../../../llmops-model-eval-db-design/results/README.md). Bản dữ liệu chuẩn 230 ca = 50 Dev, 50 CI, 100 Holdout, 30 Behavior. File lịch sử có báo cáo 50 CI, 100 Holdout và 30 Behavior (180 ca theo ba split); chưa xác nhận kết quả đầy đủ 50 Dev. Hai judge dùng cùng tập CI; 5 mutant là tập con CI và composite 50 ghép 45 kết quả cũ + 5 mutant; không cộng báo cáo ghép thành câu mới. Không có chứng cứ 400 câu độc lập.

| Tập / judge | Scored / tổng | Faithfulness | Answer relevancy | Context precision | Context recall | USD ước tính ledger |
|---|---:|---:|---:|---:|---:|---:|
| CI, Haiku 4.5 | 41/50 | 0.8699 | 0.6661 | 0.7825 | 0.9431 | 1.43 |
| CI, Sonnet 4.5 | 41/50 | 0.9579 | 0.6433 | 0.7886 | 0.9390 | 4.21 |
| Holdout, Haiku 4.5 | 86/100 | 0.8811 | 0.6438 | 0.7749 | 0.9283 | 3.03 |

Các metric trong bảng chỉ tính trên ca SCORED; cả ba report tổng thể FAIL vì có ca answerable bị từ chối. Behavior 21/30 PASS theo rubric, 9/30 FAIL; không tính vào trung bình RAGAS. Chi phí là ước tính nội bộ từ report, không phải hóa đơn AWS. Sonnet là judge khác, chất lượng điểm không được coi là độ chính xác đã hiệu chuẩn bởi con người. Haiku giảm khoảng 66% chi phí judge trên CI-50.

![Bốn chỉ số RAGAS lịch sử](charts/ragas-bedrock.png)

![So sánh chi phí judge](charts/judge-cost.png)

## Kiểm thử Quality Gate

Report lịch sử `quality_gate/gate_verdict.json`: Faithfulness gate tính 0 cho ca answerable bị từ chối, baseline 0.7134, composite 0.6536, suy giảm 0.0598 vượt ngưỡng 0.05. Kết luận FAIL, exit 1; self-comparison PASS, report thiếu ca ERROR. Kiểm thử logic offline này không duyệt release; report gốc không gắn digest Azure.

![Regression và runtime contract local](charts/quality-gate-runtime.png)

## Đánh đổi chất lượng và tài nguyên

Thực nghiệm lịch sử trên 5 ca chung, không suy rộng ra 405 tài liệu. Độ trễ là trung bình, không phải p95.

| Cấu hình | Faithfulness | Mean latency (s) | Mean input tokens |
|---|---:|---:|---:|
| K=4 grounded | 0.9778 | 5.2264 | 3175.6 |
| K=2 grounded | 1.0000 | 5.2187 | 2001.8 |
| K=4 mutant | 0.3806 | 5.5371 | 2927.6 |

K=2 giảm 36.96% input tokens trên 5 ca mà faithfulness quan sát không giảm; chưa đủ mẫu để chọn mặc định sản xuất. Mutant làm faithfulness giảm mạnh, chứng minh giá trị của gate. Không giả lập chi phí Azure từ tokens Bedrock.

![Trade-off retriever và prompt](charts/retriever-prompt-tradeoff.png)

## Azure Ollama 40 ca

Run `20261217-075909`: 19 ca từ Vietnamese-Legal-QA-RAG và 21 từ ViBidLQA_v1, gồm 27 answerable, 13 unanswerable. Theo output người vận hành: 37/40 contract PASS (92.5%), 3 FAIL; runtime 27 ANSWERED, 11 INSUFFICIENT_EVIDENCE, 2 ERROR. Đây là tỷ lệ contract, không phải độ chính xác pháp lý hay RAGAS.

| ID | Kết quả | Lỗi |
|---|---|---|
| QA-008 | ANSWERED, contract false | Không khớp contract; không có runtime error |
| QA-015 | ERROR | OLLAMA_ERROR |
| QA-032 | ERROR | INVALID_CITATION |

RAGAS đang có các checkpoint QA-001, QA-022, QA-023 và QA-024 ReadTimeout đã được báo. Không tính trung bình toàn tập từ các checkpoint. `summary.json` ghi số liệu quan sát, phân biệt với artifact gốc. Gate local có 3 lỗi contract nên kết quả mong đợi FAIL nếu report hợp lệ; gate thực tế chưa có file xác minh, và `release_eligible=false`. Không tạo file gate giả để Jenkins PASS.

### Lưu kết quả thật sau khi worker kết thúc

Trên WSL, tải 3 file về từ worker-2 bằng key đang có (không ghi đè file trong Git nếu chưa review). Không copy private key, credentials hoặc venv.

```bash
DATA="$HOME/.local/share/nt548/evaluation/final-evidence"
mkdir -p "$DATA"
REMOTE=ubuntu@100.96.148.70
scp -i ~/.ssh/nt548-azure "$REMOTE:nt548-evaluation/data/dataset.jsonl" "$DATA/"
scp -i ~/.ssh/nt548-azure "$REMOTE:nt548-evaluation/data/runs/20261217-075909/collect.json" "$DATA/"
scp -i ~/.ssh/nt548-azure "$REMOTE:nt548-evaluation/data/runs/20261217-075909/score-diagnostic.json" "$DATA/"
python3 docs/evidence/evaluation/summarize_ollama.py \
 "$DATA/dataset.jsonl" "$DATA/collect.json" "$DATA/score-diagnostic.json" \
 --out docs/evidence/evaluation/local-quality-gate.json
python3 ci/check-local-runtime-gate.py docs/evidence/evaluation/local-quality-gate.json
```

Script chỉ nhận đầy đủ 40 runtime + 27 score ca terminal, cùng dataset manifest, không mock; không chạy lại model. Nếu thiếu report hoặc dữ liệu sai, dừng với exit 2, không ghi gate fake. Trước khi commit, rà file JSON để loại credential/thông tin nhạy cảm. Sau khi có kết quả thật, chạy Jenkins local gate để lưu verdict; FAIL là minh chứng gate hoạt động đúng, không phải lý do ép PASS. Pipeline chỉ replay file đã có, chưa chứng minh tự chạy toàn bộ evaluator trong Jenkins.

### Tái tạo biểu đồ

```bash
python3 docs/evidence/evaluation/plot_experiments.py
```

Cần matplotlib/numpy trong môi trường phân tích có sẵn. Script đọc summary, không gọi model/Cloud. Summary chứa path và Git blob SHA các file lịch sử phục vụ đối soát. Giữ lại raw report Bedrock đúng byte; không sửa lịch sử. 
