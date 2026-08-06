# Schema & Module Contract — Day 10 Data Pipeline

Tài liệu này là **hợp đồng bắt buộc** giữa các module. Mọi owner phải tuân thủ đúng
tên cột, tên key và chữ ký hàm bên dưới. Không đổi chữ ký hàm đã có trong starter.

Toàn bộ đường dẫn artifact lấy từ `settings.paths` (`src/core/config.py`) — **không hard-code path**.

---

## 1. Cleaned DataFrame — output của `build_clean_dataframe()`

`src/ingestion/cleaning.py`

```python
def build_clean_dataframe(records: list[PaperRecord], run_date: datetime) -> pd.DataFrame
```

Cột **bắt buộc** (thứ tự này cũng là thứ tự cột khi ghi CSV):

| Cột                  | Kiểu     | Ghi chú |
| -------------------- | -------- | ------- |
| `paper_id`           | `str`    | DOI, đã strip + lower-case hoá khi so khớp. Unique. |
| `title`              | `str`    | Đã normalize whitespace, không rỗng. |
| `summary`            | `str`    | Abstract đã bỏ tag/whitespace thừa, không rỗng. |
| `authors`            | `list[str]` | Có thể rỗng. |
| `categories`         | `list[str]` | Có thể rỗng (Crossref thường thiếu `subject`). |
| `primary_category`   | `str`    | `categories[0]` hoặc `"unknown"`. |
| `published`          | `str`    | `YYYY-MM-DD`. **Không bao giờ rỗng/None** (row thiếu date bị loại). |
| `updated`            | `str`    | `YYYY-MM-DD`, fallback = `published`. |
| `abs_url`            | `str`    | Có thể rỗng `""` nhưng **không None**. |
| `pdf_url`            | `str`    | Có thể rỗng `""` nhưng **không None**. |
| `comment`            | `str`    | Container title (journal). Có thể `""`. |
| `age_days`           | `int`    | `(run_date.date() - published_date).days`. **Có thể ÂM** vì dataset Crossref hiện tại chứa ngày xuất bản tương lai (2027–2028) — không được `abs()`, không được clamp. |
| `authors_joined`     | `str`    | `", ".join(authors)`; rỗng → `"unknown"`. |
| `categories_joined`  | `str`    | `", ".join(categories)`; rỗng → `"unknown"`. |
| `summary_chars`      | `int`    | `len(summary)`. |
| `text_for_embedding` | `str`    | Xem mục 1.1. |

### 1.1 `text_for_embedding`

Format cố định (dùng lại y hệt trong corruption khi rebuild):

```text
Title: {title}
Authors: {authors_joined}
Published: {published}
Categories: {categories_joined}
Summary: {summary}
```

Hàm dựng chuỗi này phải là một helper **public, tái sử dụng được**:

```python
def build_embedding_text(row: dict | pd.Series) -> str
```

đặt trong `src/ingestion/cleaning.py` và được `corruption.py` import lại.

### 1.2 Quy tắc cleaning

1. Bỏ record thiếu `paper_id` / `title` / `summary` / `published`.
2. Normalize whitespace mọi trường text.
3. Bỏ record có `summary_chars < 80` (abstract quá ngắn, không đủ tín hiệu embed).
4. Drop duplicate theo `paper_id` (giữ bản đầu tiên).
5. Sort giảm dần theo `published`, rồi `paper_id`; `reset_index(drop=True)`.
6. **Không có NaN/None trong DataFrame** — Chroma metadata chỉ nhận `str/int/float/bool`.

### 1.3 Ghi/đọc cleaned data

- CSV: `write_csv(df, settings.paths.clean_csv)` — cột list bị stringify, **chỉ để người đọc**.
- JSON: `write_json(settings.paths.clean_json, df.to_dict(orient="records"))` — **đây là nguồn đọc lại chính thức**, giữ nguyên list.
- Đọc lại: `pd.DataFrame(read_json(path))`.

---

## 2. Evaluation test set — `src/evaluation/testset.py`

```python
def build_test_set(df: pd.DataFrame, output_path) -> list[dict[str, Any]]
```

Mỗi phần tử:

```json
{
  "id": "q001",
  "question_type": "summary | authors | date | categories",
  "question": "...",
  "ground_truth": "...",
  "ground_truth_doc_ids": ["10.xxxx/yyy"]
}
```

### 2.1 RÀNG BUỘC CỨNG — phải khớp `src/retrieval/qa.py`

`qa.py` là code có sẵn, **không được sửa**. Nó quyết định câu trả lời bằng keyword
matching trên câu hỏi (`_extract_answer`) và bằng regex `'([^']+)'` để lookup title.
Vì vậy câu hỏi phải được sinh theo đúng khuôn:

| question_type | Câu hỏi PHẢI chứa | `ground_truth` lấy từ |
| ------------- | ----------------- | --------------------- |
| `authors`     | `who authored` hoặc `list the authors` | `row["authors_joined"]` |
| `date`        | `when was` hoặc `publication date` hoặc `published on` | `row["published"]` |
| `categories`  | `what categories` | `row["categories_joined"]` |
| `summary`     | **không được chứa** bất kỳ cụm nào ở trên | `first_sentence(row["summary"])` (dùng `core.utils.first_sentence`) |

Thứ tự kiểm tra trong `_extract_answer` là authors → date → categories → summary,
nên một câu hỏi chỉ được chứa **đúng một** nhóm keyword.

Title phải nằm trong **dấu nháy đơn** để `qa.py` lookup exact được:

```text
Who authored the paper 'REAL TITLE HERE'?
When was 'REAL TITLE HERE' published on the record?
What is the main focus of 'REAL TITLE HERE'?
```

- Loại bỏ paper có `'` (apostrophe) trong title — sẽ phá regex.
- `ground_truth_doc_ids = [row["paper_id"]]`.

### 2.2 Quy tắc sinh

1. Raise `ValueError` nếu `len(df) < 5`.
2. Chọn tối đa 6 paper đại diện (trải đều dataset: dùng `numpy.linspace` trên index, không lấy 6 dòng đầu).
3. Với mỗi paper sinh 2 câu: `summary` + luân phiên `authors` / `date`.
4. Chỉ sinh `categories` khi `categories_joined != "unknown"` (dataset hiện tại không có subject → thực tế sẽ bỏ qua).
5. Kết quả >= 10 sample; `id` đánh số `q001`, `q002`, …
6. Ghi bằng `write_json(output_path, test_set)`; return list.

---

## 3. Data quality & freshness — `src/observability/quality.py`

```python
def run_data_quality_checks(df: pd.DataFrame, settings: Settings, report_name: str) -> dict[str, Any]
def build_freshness_report(df: pd.DataFrame, settings: Settings, report_path) -> dict[str, Any]
```

### 3.1 `run_data_quality_checks` → ghi `settings.paths.quality_dir / f"{report_name}.json"`

Payload trả về **và** ghi ra file:

```json
{
  "report_name": "baseline",
  "generated_at": "<iso utc>",
  "total_rows": 42,
  "checks": [
    {"check": "row_count_minimum", "success": true, "observed": 42, "expected": ">= 10", "details": "..."}
  ],
  "passed_checks": 7,
  "failed_checks": ["summary_min_length"],
  "success_rate": 0.857,
  "success": false
}
```

Bộ check tối thiểu (đúng các `check` key này, các phase khác so sánh theo tên):

| `check` | Điều kiện success |
| ------- | ----------------- |
| `row_count_minimum`      | `total_rows >= 10` |
| `paper_id_not_null`      | không có `paper_id` rỗng/NaN |
| `paper_id_unique`        | `df["paper_id"].duplicated().sum() == 0` |
| `title_not_null`         | không có `title` rỗng |
| `summary_not_empty`      | không có `summary` rỗng |
| `summary_min_length`     | mọi `summary_chars >= 80` |
| `text_for_embedding_not_empty` | không có `text_for_embedding` rỗng |
| `freshness_within_threshold`   | không có row `age_days > settings.freshness_threshold_days` |

`success = all(check["success"])`. Mỗi check phải ghi `observed` là **con số thật**
(số row vi phạm hoặc giá trị đo được), không phải chỉ true/false.

### 3.2 `build_freshness_report` → ghi vào `report_path`

```json
{
  "generated_at": "<iso utc>",
  "total_rows": 42,
  "latest_published": "2028-06-15",
  "oldest_published": "2026-03-01",
  "max_age_days": 120,
  "min_age_days": -680,
  "median_age_days": -30,
  "freshness_threshold_days": 180,
  "stale_rows": 3,
  "stale_ratio": 0.071,
  "is_fresh": true,
  "status": "fresh"
}
```

- `stale_rows` = số row `age_days > freshness_threshold_days`.
- `is_fresh = stale_rows == 0`; `status = "fresh" if is_fresh else "stale"`.
- Ghi chú rõ trong docstring rằng `age_days` âm = ngày xuất bản tương lai (metadata Crossref),
  vẫn được tính là fresh.

---

## 4. Corruption — `src/ingestion/corruption.py`

```python
def corrupt_clean_dataframe(df: pd.DataFrame, output_log_path) -> pd.DataFrame
```

Phải **deterministic** (`random.Random(42)` / `numpy.random.default_rng(42)`), không sửa `df` gốc (`df.copy()`).

Sáu thao tác bắt buộc, mỗi thao tác ghi một entry vào log:

| `type` | Mô tả |
| ------ | ----- |
| `drop_latest_records`  | Xoá ~20% row mới nhất theo `published` (tối thiểu 2 row) → mô phỏng ingestion job fail. |
| `blank_summary`        | Set `summary=""`, `summary_chars=0` cho ~15% row còn lại. |
| `inject_noise`         | Chèn token rác (`"lorem ipsum ###ERR### \x00 ..."`) vào giữa `summary` của ~15% row. |
| `truncate_title`       | Cắt `title` còn 12 ký tự đầu cho ~15% row. |
| `stale_dates`          | Trừ 3 năm khỏi `published` của ~20% row, cập nhật lại `age_days` cho khớp. |
| `duplicate_rows`       | Nhân bản 3 row (giữ nguyên `paper_id` → phá check `paper_id_unique`). |

Sau tất cả: **rebuild `text_for_embedding`** cho toàn bộ row bằng `build_embedding_text()`
import từ `cleaning.py`, cập nhật `summary_chars`, rồi `reset_index(drop=True)`.

Log ghi bằng `write_json(output_log_path, payload)`:

```json
{
  "generated_at": "<iso utc>",
  "seed": 42,
  "input_rows": 42,
  "output_rows": 37,
  "operations": [
    {"type": "drop_latest_records", "rows_affected": 5, "paper_ids": ["..."], "description": "..."}
  ]
}
```

---

## 5. Reporting — `src/observability/reporting.py`

```python
def generate_phase1_report(report_path, source_summary, metrics, quality, freshness) -> None
def generate_corruption_report(report_path, baseline_metrics, corrupted_metrics, repaired_metrics,
                               corrupted_quality, repaired_quality,
                               corrupted_freshness, repaired_freshness) -> None
```

- Ghi markdown bằng `core.utils.write_text`. Không print, không return.
- Phải **defensive**: dùng `.get(...)` với default, không crash khi thiếu key.
- `source_summary` (do `phase1.py` truyền vào) có shape:

```python
{"source_api": str, "query": str, "filter": str, "raw_records": int,
 "clean_rows": int, "dropped_rows": int, "collection": str,
 "embedding_model": str, "llm_provider": str, "llm_model": str,
 "test_set_size": int, "generated_at": str}
```

- `metrics` = summary dict từ `evaluate_pipeline` (`samples`, `retrieval_hit_rate`,
  `mean_token_f1`, `judge_accuracy`, `mean_judge_score`, `ragas`).
- Report so sánh phải có **bảng 3 cột baseline / corrupted / repaired** cho 4 metric chính,
  cột `Δ corrupted vs baseline` và `Δ repaired vs baseline`, cộng bảng quality/freshness,
  và một mục "Kết luận" diễn giải bằng số thật (được suy ra từ tham số, không hard-code).

---

## 6. Pipelines

### 6.1 `src/pipelines/phase1.py::main()`

1. `settings = load_settings()`.
2. Raw: nếu `settings.refresh_source` hoặc chưa có `paths.raw_records_json` → `fetch_source_records(settings)`; ngược lại `load_raw_records(paths.raw_records_json)`.
3. `df = build_clean_dataframe(records, run_date=now_utc())` → ghi CSV + JSON.
4. `index = LocalEmbeddingIndex.build(df, settings, settings.paths.embeddings_json)`.
5. Test set: nếu `settings.refresh_test_set` hoặc chưa có file → `build_test_set(df, paths.eval_testset)`; ngược lại `read_json`.
6. `evaluate_pipeline(settings, index, paths.eval_testset, paths.baseline_metrics, paths.baseline_answers)`.
7. `run_data_quality_checks(df, settings, "baseline")` + `build_freshness_report(df, settings, paths.freshness_report)`.
8. `generate_phase1_report(...)`.
9. Demo agent: chạy `build_agent` + `run_agent_question` trên 2 câu hỏi lấy từ test set,
   ghi `paths.demo_answers`. **Bọc trong try/except** — LLM lỗi không được làm hỏng pipeline;
   khi lỗi thì ghi `{"error": ...}` vào demo_answers.
10. In tóm tắt metrics ra stdout.

### 6.2 `src/pipelines/corruption_flow.py::main()`

1. Load settings; **fail sớm với thông báo rõ ràng** nếu thiếu `paths.clean_json` hoặc `paths.baseline_metrics`
   (`RuntimeError("Chạy script/run_phase1.py trước ...")`).
2. `baseline_df = pd.DataFrame(read_json(paths.clean_json))`; `baseline_metrics = read_json(paths.baseline_metrics)`.
3. `corrupted_df = corrupt_clean_dataframe(baseline_df, paths.corruption_log)` → ghi `corrupted_clean_csv` + `corrupted_clean_json`.
4. Build index vào `paths.corrupted_embeddings_json` (collection riêng) → `evaluate_pipeline` với
   **cùng** `paths.eval_testset` → `corrupted_metrics` + `corrupted_answers`.
5. `run_data_quality_checks(corrupted_df, settings, "corrupted")` + freshness ghi vào
   `settings.paths.quality_dir / "freshness_report_corrupted.json"`.
6. Repair: **đọc lại từ raw** (`load_raw_records`) rồi `build_clean_dataframe` lần nữa —
   không được vá tay corrupted_df. Ghi `repaired_clean_csv` / `repaired_clean_json`.
7. Build index repaired → evaluate → `repaired_metrics` + `repaired_answers`;
   quality `"repaired"` + freshness `freshness_report_repaired.json`.
8. `generate_corruption_report(...)` → `paths.comparison_report`.
9. In bảng so sánh ra stdout.

---

## 7. Môi trường chạy

- venv: `.venv` (Python 3.12), tạo bằng `uv sync --python 3.12`.
- LLM chính: `.env` đặt `LLM_PROVIDER=openai`, `LLM_MODEL=gpt-4o-mini`, `OPENAI_API_KEY=<key>`.
- LLM dự phòng khi hết quota/offline: `LLM_PROVIDER=ollama`, `LLM_MODEL=qwen2.5:7b`,
  `OLLAMA_BASE_URL=http://localhost:11434` (máy đã có sẵn model). Không cần sửa code, chỉ đổi `.env`.
- **Không bao giờ** commit `.env` hay ghi API key vào report/artifact (`.env` đã nằm trong `.gitignore`).
- Chạy: `.venv/bin/python script/run_phase1.py` rồi `.venv/bin/python script/run_corruption_flow.py`.
- Import dùng dạng tuyệt đối theo package trong `src/` (`from core.config import ...`), không dùng relative import xuyên package.
