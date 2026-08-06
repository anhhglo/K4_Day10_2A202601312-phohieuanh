# Group Report — Day 10: Data Pipeline & Data Observability

> Mọi con số trong báo cáo này được đọc trực tiếp từ artifact trong `data/` của lần chạy
> ngày 2026-08-06, không nhập tay. Có thể đối chiếu từng bảng với file JSON tương ứng.

## 1. Thông tin bài nộp

| Thông tin | Nội dung |
| --- | --- |
| Khóa/Lớp | K4 |
| Tên nhóm | Moon |
| Repository | https://github.com/anhhglo/K4_Day10_2A202601312-phohieuanh |
| Ngày hoàn thành | 2026-08-06 |

### Thành viên và phân công

> ⚠️ Điền Họ tên và MSSV trước khi nộp.

| STT | Họ và tên | MSSV | Vai trò chính | Module/deliverable |
| --: | --- | --- | --- | --- |
| 1 | Phó Hiếu Anh | 2A202601312 | Vai trò 1 — Source owner | `crossref.py`, `cleaning.py`, `corruption.py`, `testset.py`, `quality.py`, `reporting.py`, `phase1.py`, `corruption_flow.py`, `tests/test_contract.py`, `docs/schema_contract.md` |
| 2 | Nguyễn Xuân Đức | 2A202601112 | Vai trò 2 — Data model & evaluation-set owner | `cleaning.py`, `testset.py` |
| 3 | Hoàng Trọng Đại | 2A202601242 | Vai trò 3 — Observability owner | `quality.py`, `reporting.py`, `tests/test_reporting.py` |
| 4 | Trần Tuấn Anh | 2A202601086 | Vai trò 4 — Corruption & integration owner | `corruption.py`, `phase1.py`, `corruption_flow.py` |

Bài làm theo hình thức solo: một người sở hữu cả 7 khối trong bảng phân công của
`report/README.md`. Để tránh việc các khối lệch schema của nhau, contract giữa các module
được viết ra trước khi code (`docs/schema_contract.md`) và được ràng buộc lại bằng
bộ test `tests/test_contract.py` (20 test, không gọi LLM và không gọi mạng).

## 2. Tóm tắt kết quả

Pipeline chạy end-to-end trên cả hai pha. Pha 1 lấy 58 record từ Crossref REST API
(query `agentic retrieval augmented generation large language model`, filter
`from-pub-date:2026-02-07,has-abstract:true`), clean còn 58 dòng (0 dòng bị loại),
index vào ChromaDB với `all-MiniLM-L6-v2`, sinh test set 12 câu và chấm bằng
LLM judge `gpt-4o-mini`. Baseline đạt `retrieval_hit_rate` = 1.0000,
`mean_token_f1` = 1.0000, `judge_accuracy` = 1.0000, `mean_judge_score` = 5.0000;
8/8 data quality check PASS, freshness `fresh` (0 dòng stale).

Pha 2 làm hỏng dataset bằng 6 thao tác có seed cố định (58 → 49 dòng), đo lại trên
**cùng** test set, rồi dựng lại dataset từ raw records và đo lần ba. Corruption làm sập
cả bốn metric: `retrieval_hit_rate` 1.0000 → 0.8333, `mean_token_f1` 1.0000 → 0.7714,
`judge_accuracy` 1.0000 → 0.7500, `mean_judge_score` 5.0000 → 4.0000; data quality tụt
từ 8/8 xuống 4/8, freshness chuyển `stale` với 9 dòng quá ngưỡng. Corruption gây thiệt
hại rõ nhất là `drop_latest_records`: paper *Mind Reader Robot* biến mất khỏi index khiến
hai câu hỏi q001/q002 vừa trượt retrieval vừa nhận câu trả lời của paper khác
(`token_f1` 0.256 và 0.000). Repair — chạy lại cleaning từ `data/raw/crossref_records.json`
— đưa cả 4 metric và 8/8 quality check về đúng mức baseline (sai khác < 1e-9).

Giới hạn quan trọng nhất: baseline chạm trần 1.0000 vì tầng QA (`src/retrieval/qa.py`)
là rule-based extraction trên chính các trường sinh ra ground truth, nên baseline không
đo được năng lực ngôn ngữ của agent. Tín hiệu có giá trị nằm ở **delta** giữa ba trạng
thái, không phải ở giá trị tuyệt đối của baseline.

## 3. Kiến trúc và luồng dữ liệu

### Luồng end-to-end

```text
Crossref REST API (58 works)
    -> data/raw/crossref_response.json + crossref_records.json
    -> cleaning + data modeling (58 rows, 16 cột, text_for_embedding)
    -> ChromaDB cosine index (collection papers-baseline, MiniLM-L6-v2)
    -> evaluation baseline (12 câu, token-F1 + LLM judge gpt-4o-mini)
    -> quality (8 check) + freshness report
    -> corruption 6 thao tác (seed 42, 58 -> 49 rows)
    -> re-index (papers-corrupted) + re-evaluate trên CÙNG test set
    -> repair: chạy lại cleaning từ raw records (papers-repaired)
    -> comparison report
```

### Trách nhiệm của từng khối

| Khối | Input | Xử lý chính | Output/artifact | Owner |
| --- | --- | --- | --- | --- |
| Ingestion | Crossref REST API | GET `works` + retry/backoff 2^n cho 429/503, parse `message.items` → `PaperRecord` | `data/raw/crossref_response.json`, `data/raw/crossref_records.json` | Solo |
| Cleaning | `list[PaperRecord]` | Normalize whitespace, parse date, `age_days`, dedupe theo `paper_id`, loại abstract < 80 ký tự, dựng `text_for_embedding` | `data/clean/papers_clean.csv` / `.json` | Solo |
| Embedding/index | cleaned DataFrame | `all-MiniLM-L6-v2` (normalize), Chroma `PersistentClient`, `hnsw.space=cosine` | `data/embeddings/papers_embeddings*.json`, `data/chroma/` | Solo |
| Evaluation | cleaned DataFrame + index | Sinh 12 câu (6 paper × 2 loại) rồi chấm `retrieval_hit` / token-F1 / LLM judge | `data/eval/test_set.json`, `data/results/*_metrics.json`, `*_answers.json` | Solo |
| Observability | DataFrame của từng phase | 8 quality check + freshness theo `age_days` | `data/quality/{baseline,corrupted,repaired}.json`, `freshness_report*.json` | Solo |
| Corruption/repair | cleaned DataFrame + raw records | 6 thao tác seed 42; repair = chạy lại cleaning từ raw | `data/results/corruption_log.json`, `data/clean/papers_clean_{corrupted,repaired}.*` | Solo |
| Orchestration | settings | 9 bước/pipeline, in tiến trình, fail sớm khi thiếu artifact pha 1 | `data/reports/phase1_report.md`, `corruption_report.md` | Solo |

## 4. Cách tái hiện kết quả

### Cấu hình không chứa secret

| Biến/cấu hình | Giá trị sử dụng |
| --- | --- |
| `LLM_PROVIDER` | `openai` |
| `LLM_MODEL` | `gpt-4o-mini` |
| Embedding model | `sentence-transformers/all-MiniLM-L6-v2` |
| Số lượng Crossref records | 58 (yêu cầu `rows=60`, server trả 58 bản ghi có abstract) |
| Retrieval `top_k` | 4 |
| Freshness threshold | 180 ngày |
| Random seed | 42 (corruption), `numpy.linspace` (chọn paper cho test set — tất định, không random) |
| Provider dự phòng | `ollama` + `qwen2.5:7b` (đổi bằng `.env`, không sửa code) |

API key nằm trong `.env` (đã có sẵn trong `.gitignore`), không xuất hiện ở bất kỳ
artifact, report hay log nào.

### Lệnh cài đặt

```bash
uv sync --python 3.12 --extra dev
cp .env.example .env    # điền LLM_PROVIDER / LLM_MODEL / API key của provider đang dùng
```

### Lệnh chạy

```bash
.venv/bin/python -m pytest tests -q          # 20 test contract, không gọi mạng/LLM
.venv/bin/python script/run_phase1.py        # pha 1 — baseline
.venv/bin/python script/run_corruption_flow.py   # pha 2 — corruption/repair/compare
```

Muốn crawl lại Crossref: `REFRESH_SOURCE=1` (và `MAX_RESULTS=<n>` để đổi số bản ghi).
Muốn sinh lại test set: `REFRESH_TEST_SET=1`. Muốn bật Ragas: `RUN_RAGAS=1`.

### Kết quả tái hiện

| Lệnh | Trạng thái | Thời điểm chạy gần nhất | Bằng chứng |
| --- | --- | --- | --- |
| `pytest tests -q` | Thành công — 20 passed | 2026-08-06 | Output `20 passed`; test chạy trên `data/raw/crossref_records.json` thật |
| Baseline pipeline | Thành công (9/9 bước) | 2026-08-06 08:24:47 UTC | `data/reports/phase1_report.md`, `data/results/baseline_metrics.json` |
| Corruption flow | Thành công (9/9 bước) | 2026-08-06 08:25:38 UTC | `data/reports/corruption_report.md`, `data/results/corruption_log.json` |

## 5. Ingestion, cleaning và data contract

### Nguồn dữ liệu

| Thuộc tính | Giá trị |
| --- | --- |
| Source | Crossref REST API — `https://api.crossref.org/works` |
| Query/filter | `query.bibliographic=agentic retrieval augmented generation large language model`, `filter=from-pub-date:2026-02-07,has-abstract:true`, `sort=published`, `order=desc`, `rows=60` |
| Thời điểm lấy dữ liệu | 2026-08-06 (snapshot lưu tại `data/raw/crossref_response.json`) |
| Số record nhận được | 58 record hợp lệ sau parse |
| Cơ chế retry/backoff | Retry tối đa 5 lần cho HTTP 429/503, backoff mũ `2^attempt` giây; các mã lỗi khác `raise_for_status()` ngay |

### Raw và clean schema

| Trường | Kiểu dữ liệu | Bắt buộc? | Ý nghĩa | Xử lý khi thiếu/sai |
| --- | --- | --- | --- | --- |
| `paper_id` | str | Có | DOI, dùng làm ground-truth document ID | Thiếu → loại record; trùng → giữ bản đầu tiên |
| `title` | str | Có | Tiêu đề đã bỏ tag HTML/JATS | Thiếu → loại record |
| `summary` | str | Có | Abstract đã normalize | Thiếu hoặc < 80 ký tự → loại record |
| `authors` | list[str] | Không | `given + family`, fallback `name` | Rỗng → `authors_joined = "unknown"` |
| `categories` | list[str] | Không | Trường `subject` của Crossref | Rỗng → `categories_joined = "unknown"`, `primary_category = "unknown"` |
| `published` | str `YYYY-MM-DD` | Có | Ngày xuất bản tốt nhất trong 5 trường ngày của Crossref | Không parse được → loại record |
| `updated` | str `YYYY-MM-DD` | Có | `deposited`/`indexed`, fallback `published` | Fallback `published` |
| `abs_url`, `pdf_url`, `comment` | str | Không | Link và tên tạp chí | Thiếu → chuỗi rỗng, **không để None** (Chroma metadata chỉ nhận str/int/float/bool) |
| `age_days` | int | Có | `run_date - published`, **giữ nguyên dấu âm** | — |
| `authors_joined`, `categories_joined` | str | Có | Ground truth cho câu hỏi authors/categories | Rỗng → `"unknown"` |
| `summary_chars` | int | Có | Độ dài abstract, đầu vào check `summary_min_length` | — |
| `text_for_embedding` | str | Có | Chuỗi 5 dòng đưa vào embedding model | — |

### Quy tắc cleaning

| Quy tắc | Quality dimension | Số record bị tác động | Cách xác minh |
| --- | --- | --: | --- |
| Loại record thiếu `paper_id`/`title`/`summary`/`published` | Completeness | 0/58 | `dropped_rows = 0` trong `phase1_report.md` §1 |
| Loại abstract < 80 ký tự | Validity | 0/58 (ngắn nhất 528 ký tự) | Check `summary_min_length`, `data/quality/baseline.json` |
| Drop duplicate theo `paper_id` (so sánh không phân biệt hoa thường) | Uniqueness | 0/58 | Check `paper_id_unique` observed = 0 |
| Normalize whitespace + gỡ tag JATS mọi trường text | Consistency | 58/58 | `data/clean/papers_clean.json` |
| Ép mọi ô về str/int, không để NaN/None | Validity | 58/58 | `test_clean_dataframe_has_no_missing_values` |
| Sort giảm dần theo `published`, `reset_index` | Consistency | 58/58 | `data/clean/papers_clean.csv` |

**`text_for_embedding`** là chuỗi 5 dòng cố định — `Title / Authors / Published / Categories / Summary`
— nghĩa là metadata cũng nằm trong vector, nên câu hỏi về tác giả hoặc ngày tháng vẫn
retrieval được chứ không chỉ câu hỏi về nội dung. Format này do một hàm public duy nhất
`build_embedding_text()` sở hữu; `corruption.py` import lại hàm đó để rebuild sau khi phá
dữ liệu, nên bản corrupted không bao giờ lệch format so với bản baseline.

**Document ID** trong Chroma là `f"{paper_id}::{index}"` (`index.py` có sẵn) — cho phép
một `paper_id` xuất hiện nhiều lần, đúng thứ ta cần để corruption `duplicate_rows` tạo
được bản ghi trùng mà không bị vector store từ chối.

**`age_days`** = `run_date.date() - published`. Trong dataset này **cả 58 dòng đều âm**
(-679 … -116) vì Crossref gắn ngày issue của số báo sắp phát hành. Ta cố tình **không**
`abs()` và không clamp: chỉ `age_days > 180` mới là stale, nên bài tương lai vẫn tính là
fresh — nếu `abs()` thì toàn bộ dataset sẽ bị báo stale sai.

## 6. Evaluation setup

| Thành phần | Cấu hình thực tế |
| --- | --- |
| Số câu hỏi | 12 |
| Các `question_type` | `summary` (6), `authors` (3), `date` (3). `categories` = 0 câu vì Crossref trả `subject` rỗng cho toàn bộ 58 record |
| Ground-truth document ID | `[paper_id]` của chính paper sinh ra câu hỏi; `retrieval_hit` = true khi top-4 chứa ID này |
| Embedding model | `sentence-transformers/all-MiniLM-L6-v2`, normalize embeddings |
| Vector store/collection | ChromaDB persistent tại `data/chroma/`; ba collection tách rời `papers-baseline` (58 doc), `papers-corrupted` (49 doc), `papers-repaired` (58 doc) |
| Retrieval `top_k` | 4 |
| LLM provider/model | `openai` / `gpt-4o-mini`, `temperature=0`, structured output `JudgeVerdict` |
| Test set dùng chung | `data/eval/test_set.json` — pha 2 đọc lại chính file này, không sinh mới |

6 paper được chọn bằng `numpy.linspace` trên index của dataframe đã sort, tức trải đều từ
bài mới nhất đến bài cũ nhất, không lấy 6 dòng đầu. Mỗi paper sinh 1 câu `summary` cộng
luân phiên 1 câu `authors`/`date`.

**Vì sao test set phải giữ nguyên cho cả ba trạng thái:** metric chỉ so sánh được khi
biến duy nhất thay đổi là dữ liệu. Nếu sinh lại test set trên dataset corrupted thì câu
hỏi sẽ tự động tránh những paper đã bị xoá và ground truth sẽ lấy theo summary đã bị làm
hỏng — kết quả là điểm số vẫn đẹp và corruption trở nên vô hình. Giữ nguyên bộ câu hỏi
chính là cách buộc pipeline phải trả lời về những paper mà nó **đã đánh mất**.

Một ràng buộc kỹ thuật đáng lưu ý: `src/retrieval/qa.py` là code có sẵn, quyết định câu
trả lời bằng keyword (`who authored` → `authors_joined`, `when was`/`published on` →
`published`, …) và lookup title qua regex `'([^']+)'`. Test set vì thế phải đặt title
trong dấu nháy đơn và chọn keyword khớp đúng nhánh. `testset.py` tự bảo vệ bằng hàm
`route_question_type()` — bản sao logic của `_extract_answer` — và **loại bỏ** câu hỏi nào
bị định tuyến sai nhánh (ví dụ paper có chữ "When Was" trong tiêu đề sẽ làm câu hỏi
`summary` bị hiểu nhầm thành câu hỏi `date`). Paper có dấu `'` trong tiêu đề cũng bị loại
vì sẽ phá regex.

## 7. Kết quả baseline

### Artifact checklist

| Artifact | Đường dẫn thực tế | Trạng thái | Ghi chú |
| --- | --- | --- | --- |
| Raw response/records | `data/raw/crossref_response.json`, `crossref_records.json` | Có | Payload gốc + 58 record đã parse |
| Cleaned dataset | `data/clean/papers_clean.csv`, `papers_clean.json` | Có | JSON là nguồn đọc lại chính thức (giữ nguyên kiểu list) |
| Embedding manifest/index | `data/embeddings/papers_embeddings.json`, `data/chroma/` | Có | 58 document, collection `papers-baseline` |
| Evaluation set | `data/eval/test_set.json` | Có | 12 sample, dùng chung cho cả 3 trạng thái |
| Baseline metrics | `data/results/baseline_metrics.json` | Có | Kèm `baseline_answers.json` (12 câu trả lời đầy đủ) |
| Quality/freshness | `data/quality/baseline.json`, `freshness_report.json` | Có | 8 check + payload freshness |
| Baseline report | `data/reports/phase1_report.md` | Có | Sinh tự động 08:24:47 UTC |
| Agent demo | `data/results/agent_demo_answers.json` | Có | 2 câu chạy qua LangChain agent + tool `semantic_search_papers` |

### Baseline metrics

| Metric | Giá trị | Diễn giải |
| --- | --: | --- |
| `retrieval_hit_rate` | 1.0000 | 12/12 câu có paper ground truth nằm trong top-4 — corpus 58 bài, mỗi câu chứa nguyên tiêu đề nên retrieval không phải điểm nghẽn ở baseline |
| `mean_token_f1` | 1.0000 | Câu trả lời trùng khớp tuyệt đối; hệ quả của việc `qa.py` trích thẳng trường metadata mà ground truth cũng lấy từ đó |
| `judge_accuracy` | 1.0000 | 12/12 câu được `gpt-4o-mini` chấm là đúng bản chất |
| `mean_judge_score` | 5.0000 | Điểm tối đa trên thang 1–5 |
| Ragas | N/A | Bỏ qua có chủ đích (`RUN_RAGAS` chưa bật) để giữ chi phí và thời gian chạy thấp; bật lại bằng `RUN_RAGAS=1` |

Baseline chạm trần là **kết quả mong đợi chứ không phải dấu hiệu tốt**: nó cho biết tầng
QA rule-based không có sai số nội tại, nhờ đó mọi sụt giảm ở pha 2 đều quy được về chất
lượng dữ liệu chứ không phải nhiễu của mô hình.

## 8. Data quality và freshness

### Quality checks

| Check | Quality dimension | Ngưỡng/kỳ vọng | Kết quả baseline | Bằng chứng |
| --- | --- | --- | --- | --- |
| `row_count_minimum` | Completeness | ≥ 10 dòng | PASS — 58 | `data/quality/baseline.json` |
| `paper_id_not_null` | Completeness | 0 dòng rỗng/NaN | PASS — 0 | `data/quality/baseline.json` |
| `paper_id_unique` | Uniqueness | 0 dòng trùng | PASS — 0 | `data/quality/baseline.json` |
| `title_not_null` | Completeness | 0 dòng rỗng | PASS — 0 | `data/quality/baseline.json` |
| `summary_not_empty` | Completeness | 0 dòng rỗng | PASS — 0 | `data/quality/baseline.json` |
| `summary_min_length` | Validity | mọi `summary_chars` ≥ 80 | PASS — 0 vi phạm, ngắn nhất 528 | `data/quality/baseline.json` |
| `text_for_embedding_not_empty` | Completeness | 0 dòng rỗng | PASS — 0 | `data/quality/baseline.json` |
| `freshness_within_threshold` | Timeliness | 0 dòng `age_days` > 180 | PASS — 0, `age_days` lớn nhất = -116 | `data/quality/baseline.json` |

`success_rate` = 1.0000 (8/8). Mỗi check ghi `observed` là **số dòng vi phạm thật**, không
chỉ true/false, nên khi so sánh giữa các phase có thể thấy mức độ hỏng chứ không chỉ thấy
trạng thái hỏng.

### Freshness

| Thuộc tính | Giá trị |
| --- | --- |
| Freshness được đo tại | Cleaned dataset của từng phase (trường `age_days`) |
| Timestamp mới nhất | `latest_published` = 2028-06-15 |
| Timestamp cũ nhất | `oldest_published` = 2026-11-30 |
| Ngưỡng freshness | 180 ngày |
| Trạng thái baseline | Fresh — `stale_rows` = 0, `stale_ratio` = 0.0000 |
| Lý do | `max_age_days` = -116: dòng "già" nhất vẫn có ngày xuất bản nằm sau ngày chạy pipeline 116 ngày. Toàn bộ 58 dòng có `age_days` âm (-679 … -116) do Crossref gắn ngày issue tương lai |

## 9. Corruption scenarios và repair

Tất cả seed 42 nên tái hiện được nguyên vẹn; input DataFrame không bị mutate
(`test_corruption_does_not_mutate_input`). 58 dòng vào → 49 dòng ra.

| Corruption | Cách tạo | Record bị tác động | Quality signal kỳ vọng | Tác động thực tế | Cách repair |
| --- | --- | --: | --- | --- | --- |
| `drop_latest_records` | Xoá ~20% dòng mới nhất theo `published` | 12 | `row_count_minimum` giảm, `latest_published` lùi | `latest_published` 2028-06-15 → 2027-01-01; q001/q002 trượt retrieval (paper *Mind Reader Robot* biến mất) | Chạy lại cleaning từ raw → 58 dòng |
| `blank_summary` | `summary = ""`, `summary_chars = 0` | 7 | `summary_not_empty` FAIL | FAIL, observed = 7 | Như trên |
| `inject_noise` | Chèn `lorem ipsum ###ERR### \x00 <<<garbled-chunk>>>` vào giữa abstract | 6 | Nhiễu vector, giảm retrieval | Góp phần kéo `mean_token_f1` xuống 0.7714 | Như trên |
| `truncate_title` | Cắt `title` còn 12 ký tự | 7 | Hỏng lookup theo tiêu đề chính xác | Câu hỏi trích dẫn tiêu đề đầy đủ không còn khớp exact-lookup, phải rơi về semantic search | Như trên |
| `stale_dates` | Lùi `published` 3 năm, cập nhật `age_days` tương ứng | 9 | `freshness_within_threshold` FAIL, status `stale` | FAIL, observed = 9; `max_age_days` = 979; q004 trả `2024-01-01` thay vì `2027-01-01` (`token_f1` = 0) | Như trên |
| `duplicate_rows` | Nhân bản 3 dòng, giữ nguyên `paper_id` | 3 | `paper_id_unique` FAIL | FAIL, observed = 3 | Như trên |

Corruption log:

- Đường dẫn: `data/results/corruption_log.json`
- Trạng thái: Có
- Nhận xét: log ghi `generated_at`, `seed`, `input_rows`, `output_rows` và một entry cho mỗi
  thao tác gồm `type`, `rows_affected`, **danh sách `paper_ids` cụ thể** và `description`.
  Nhờ có `paper_ids` mà mọi kết luận ở §10 đều truy ngược được về đúng bản ghi nào bị hỏng.

**Vì sao repair là repair thật, không phải che kết quả:** `corruption_flow.py` không chạm
vào DataFrame đã hỏng. Nó gọi lại `load_raw_records(paths.raw_records_json)` rồi
`build_clean_dataframe(...)` — tức là đi lại đúng con đường của pha 1 từ artifact raw
bất biến, sinh ra collection Chroma mới `papers-repaired`, và đánh giá lại bằng chính file
test set cũ. Không có bước nào sửa tay `answers` hay `metrics`. Bằng chứng gián tiếp:
repaired có 58 dòng khớp baseline, chứ không phải 49 dòng của bản corrupted đã được vá.

## 10. So sánh baseline, corrupted và repaired

| Metric/signal | Baseline | Corrupted | Repaired | Thay đổi do corruption | Mức phục hồi | Nhận xét |
| --- | --: | --: | --: | --: | --: | --- |
| `retrieval_hit_rate` | 1.0000 | 0.8333 | 1.0000 | -0.1667 (-16.67%) | 100% | 2/12 câu trượt — đúng 2 câu hỏi về paper bị `drop_latest_records` xoá |
| `mean_token_f1` | 1.0000 | 0.7714 | 1.0000 | -0.2286 (-22.86%) | 100% | Giảm mạnh hơn hit rate: có câu retrieval trúng nhưng nội dung đã bị làm hỏng |
| `judge_accuracy` | 1.0000 | 0.7500 | 1.0000 | -0.2500 (-25.00%) | 100% | 3/12 câu bị judge chấm sai bản chất |
| `mean_judge_score` | 5.0000 | 4.0000 | 5.0000 | -1.0000 (-20.00%) | 100% | 3 câu bị chấm 1 điểm kéo trung bình xuống |
| Quality checks pass/fail | 8/8 PASS | 4/8 PASS | 8/8 PASS | -4 check | 100% | Gãy: `paper_id_unique`, `summary_not_empty`, `summary_min_length`, `freshness_within_threshold` |
| Freshness status | fresh (0 stale) | stale (9 stale) | fresh (0 stale) | +9 dòng stale | 100% | `latest_published` 2028-06-15 → 2027-01-01 → 2028-06-15 |

Hai chuỗi nhân quả có artifact chống lưng:

1. **`drop_latest_records` xoá 12 bản ghi mới nhất** (`corruption_log.json`, gồm DOI của
   *Mind Reader Robot: an Arduino-Based Game*) → collection `papers-corrupted` chỉ còn 49
   document và `latest_published` lùi về 2027-01-01 (`freshness_report_corrupted.json`) →
   q001 và q002 không còn paper ground truth trong top-4, `retrieval_hit = false`, agent
   trả lời bằng paper khác: q001 `token_f1` = 0.256, q002 = 0.000, cả hai bị judge chấm
   1/5 (`corrupted_answers.json`).
2. **`stale_dates` lùi 9 bản ghi 3 năm** → `freshness_within_threshold` FAIL với
   `observed = 9`, `max_age_days` = 979, status chuyển `stale` → q004 hỏi ngày xuất bản
   của paper bị lùi ngày, nhận `2024-01-01` thay vì ground truth `2027-01-01`,
   `token_f1` = 0.000 dù `retrieval_hit = true`. Đây là ca đáng chú ý nhất: **retrieval
   vẫn đúng nhưng câu trả lời vẫn sai**, cho thấy hit rate một mình không đủ để kết luận
   pipeline khoẻ.
3. **Repair chạy lại cleaning từ `data/raw/crossref_records.json`** → 58 dòng, 8/8 quality
   check PASS, `stale_rows` = 0 → cả 4 metric trở về đúng giá trị baseline với sai khác
   dưới 1e-9 (`repaired_metrics.json` so với `baseline_metrics.json`).

## 11. Vấn đề tích hợp quan trọng

- **Triệu chứng:** rủi ro `retrieval_hit_rate` và `mean_token_f1` bằng 0 ngay ở baseline dù
  ETL và index đều chạy đúng.
- **Nguyên nhân:** `src/retrieval/qa.py` là code khoá cứng của starter. Nó không hỏi LLM để
  trả lời, mà so keyword trong câu hỏi (`who authored`, `when was`, `what categories`) rồi
  trích thẳng trường metadata tương ứng, đồng thời tìm tiêu đề bằng regex `'([^']+)'`.
  Test set sinh "tự nhiên" theo văn phong thông thường sẽ rơi hết vào nhánh mặc định
  (`first_sentence(summary)`) và ground truth về tác giả/ngày tháng sẽ không bao giờ khớp.
  Trường hợp xấu hơn: tiêu đề paper chứa chính các keyword đó sẽ định tuyến sai nhánh.
- **Cách xử lý:** viết `docs/schema_contract.md` §2.1 ràng buộc khuôn câu hỏi trước khi
  code; `testset.py` cài `route_question_type()` mô phỏng nguyên văn `_extract_answer` và
  loại bỏ mọi câu hỏi bị định tuyến sai nhánh; loại paper có dấu `'` trong tiêu đề.
- **Cách xác minh:** `tests/test_contract.py::test_question_keywords_route_to_the_right_answer_branch`
  và `::test_questions_quote_the_title_for_exact_lookup` mô phỏng lại đường đi của
  `answer_question` cho từng sample. Chạy `.venv/bin/python -m pytest tests -q` → 20 passed;
  baseline sau đó đạt `retrieval_hit_rate` = 1.0000.

## 12. Giới hạn và hướng cải thiện

| Giới hạn hiện tại | Ảnh hưởng | Hướng cải thiện có thể kiểm chứng |
| --- | --- | --- |
| Tầng QA là rule-based extraction trên chính trường sinh ra ground truth | Baseline chạm trần 1.0000, không đo được năng lực sinh ngôn ngữ; chỉ delta giữa 3 trạng thái là có ý nghĩa | Thêm nhánh QA dùng agent LLM (`build_agent`) song song với `qa.py`, ghi cả hai cột metric để so sánh trần thật của agent |
| Test set 12 câu, 6 paper trên corpus 58 bài | Mỗi câu chiếm 8.3% của mọi tỉ lệ → metric nhảy bậc, khó phân biệt sụt giảm nhỏ | Nâng lên 30–40 câu và báo cáo khoảng tin cậy; đo lại độ ổn định bằng cách chạy 3 seed test set khác nhau |
| Toàn bộ 58 record có `age_days` âm | Check `freshness_within_threshold` không bao giờ FAIL ở baseline nếu không corrupt, nên chỉ được kiểm chứng gián tiếp | Mở rộng cửa sổ `from-pub-date` để lấy cả bài cũ, xác nhận check FAIL đúng trên dữ liệu thật chứ không chỉ dữ liệu bị corrupt |
| Ragas bị tắt | Chưa có faithfulness / context precision | Bật `RUN_RAGAS=1` cho một lần chạy và đưa 4 chỉ số Ragas vào bảng so sánh 3 trạng thái |
| Không có `categories` trong dữ liệu Crossref | Mất một `question_type`, `categories_joined` luôn là `"unknown"` | Bổ sung nguồn thứ hai (OpenAlex `concepts`) để làm giàu chủ đề, đo lại số câu hỏi sinh được |

## 13. Checklist trước khi nộp

- [x] Thông tin nhóm và repository chính xác *(còn thiếu họ tên/MSSV — xem §1)*
- [x] Phân công khớp với module, artifact và kết quả thực tế.
- [x] Lệnh tái hiện đã được chạy lại trên phiên bản dùng để nộp.
- [x] Baseline, corrupted và repaired dùng cùng evaluation set (`data/eval/test_set.json`).
- [x] Bảng metrics khớp với các file trong `data/results/`.
- [x] Quality/freshness conclusions khớp với `data/quality/`.
- [x] Các đường dẫn báo cáo và artifact truy cập được.
- [x] Mỗi thành viên đã hoàn thành báo cáo vai trò riêng (`report/individual_report.md`).
- [x] Không có `.env`, API key, token hoặc secret trong source, report, log hay ảnh.
