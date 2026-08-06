# Trình bày dự án — Day 10: Data Pipeline & Data Observability

> Tài liệu tổng hợp toàn bộ dự án để trình bày báo cáo (thuyết trình/nộp). Mọi số liệu
> lấy trực tiếp từ artifact thật trong `data/` sau lần chạy gần nhất bằng LLM thật
> (`openai` / `gpt-4o-mini`), ngày 2026-08-06. Repository:
> https://github.com/anhhglo/K4_Day10_Data-Pipeline-Data-Observability

---

## 1. Bài toán và mục tiêu

Dự án mô phỏng một **data pipeline vận hành thật** cho hệ thống RAG (Retrieval-Augmented
Generation) trên corpus bài báo học thuật lấy từ Crossref. Mục tiêu không chỉ là làm ETL
chạy được, mà phải **chứng minh bằng số liệu** rằng:

1. Chất lượng dữ liệu đầu vào ảnh hưởng trực tiếp đến chất lượng câu trả lời của agent.
2. Pipeline có khả năng **phát hiện** lỗi dữ liệu (data quality + freshness checks) trước
   khi người dùng nhận câu trả lời sai.
3. Pipeline có khả năng **phục hồi** sau sự cố bằng cách dựng lại dữ liệu từ nguồn thô
   (raw), không phải vá tay kết quả.

Cách kiểm chứng: chạy cùng một bộ câu hỏi đánh giá (test set) trên **ba trạng thái dữ
liệu khác nhau** — sạch (baseline), bị làm hỏng có chủ đích (corrupted), và dựng lại từ
raw (repaired) — rồi so sánh metrics.

## 2. Kiến trúc hệ thống

### Tech stack

| Thành phần | Công nghệ |
| --- | --- |
| Nguồn dữ liệu | Crossref REST API (`https://api.crossref.org/works`) |
| Cleaning/modeling | Python, pandas |
| Embedding | `sentence-transformers/all-MiniLM-L6-v2` |
| Vector store | ChromaDB (`PersistentClient`, cosine similarity) |
| Agent/LLM | LangChain (`create_agent`) — hỗ trợ OpenAI, Gemini, Anthropic, OpenRouter, Ollama, custom endpoint |
| Evaluation | Token-F1 tự viết + LLM-as-judge (structured output) |
| Data quality | Bộ check tự viết (8 check), freshness monitoring |
| Test | pytest (94 test, offline, không gọi mạng/LLM thật) |
| UI demo | Streamlit |

### Sơ đồ luồng dữ liệu end-to-end

```text
Crossref REST API
    -> data/raw/crossref_response.json (payload gốc)
    -> data/raw/crossref_records.json (đã parse thành PaperRecord)
    -> cleaning + data modeling -> data/clean/papers_clean.{csv,json}
    -> embedding (MiniLM) + ChromaDB -> collection "papers-baseline"
    -> evaluation set (test_set.json) -> evaluate (retrieval + QA + LLM judge)
    -> data quality checks + freshness report
    -> markdown report (phase1_report.md)
    ----------------------------------------------------------------
    -> corrupt dữ liệu có chủ đích (6 thao tác, seed cố định)
    -> re-index (papers-corrupted) + re-evaluate trên CÙNG test set
    -> quality/freshness lại FAIL/stale
    -> repair: chạy lại cleaning từ raw records -> papers-repaired
    -> re-evaluate lần 3 trên CÙNG test set
    -> comparison report (corruption_report.md)
```

### Bản đồ module

| Thư mục | Trách nhiệm |
| --- | --- |
| `src/core/` | Cấu hình (`Settings`), đường dẫn artifact (`Paths`), utility dùng chung |
| `src/ingestion/` | Crossref fetch/parse, cleaning, corruption |
| `src/retrieval/` | Embedding, ChromaDB index, LLM provider abstraction, agent, QA rule-based |
| `src/evaluation/` | Sinh test set, tính metrics (token-F1, LLM judge, Ragas optional) |
| `src/observability/` | Data quality checks, freshness report, markdown reporting |
| `src/pipelines/` | Điều phối baseline flow (`phase1.py`) và corruption flow (`corruption_flow.py`) |
| `script/` | Entrypoint: `run_phase1.py`, `run_corruption_flow.py`, `demo_agent.py` |
| `tests/` | 94 test, offline, khoá lại contract giữa các module |
| `ui/` | Streamlit demo tương tác |

## 3. Nguồn dữ liệu và cleaning

| Thuộc tính | Giá trị thực tế |
| --- | --- |
| Query | `agentic retrieval augmented generation large language model` |
| Filter | `from-pub-date:2026-02-07,has-abstract:true`, `sort=published`, `order=desc` |
| Số record yêu cầu | 60 (`MAX_RESULTS`) |
| Số record hợp lệ nhận được | **58** (sau khi Crossref trả về và parse) |
| Retry/backoff | Tối đa 5 lần cho HTTP 429/503, backoff `2^attempt` giây |
| Sau cleaning | **58 dòng** (0 dòng bị loại — dữ liệu Crossref đợt này sạch) |

**Quy tắc cleaning:** loại record thiếu `paper_id`/`title`/`summary`/`published`; loại
abstract < 80 ký tự; dedupe theo `paper_id`; chuẩn hoá whitespace + gỡ tag JATS; tính
`age_days = run_date - published` (giữ nguyên dấu âm vì nhiều bài Crossref gắn ngày issue
tương lai); dựng `text_for_embedding` gồm cả metadata (title/authors/published/categories)
lẫn abstract để câu hỏi về tác giả/ngày tháng vẫn retrieval được.

## 4. Embedding, vector store và agent

- **Embedding model:** `all-MiniLM-L6-v2` (normalize embeddings).
- **Vector store:** ChromaDB persistent tại `data/chroma/`, `hnsw.space=cosine`.
- **3 collection tách biệt**, không ghi đè nhau: `papers-baseline` (58 doc),
  `papers-corrupted` (49 doc), `papers-repaired` (58 doc).
- **Agent:** LangChain agent thật với 3 tool — `semantic_search_papers` (semantic search
  qua embedding), `lookup_paper` (exact lookup theo `paper_id`/title), và
  `list_papers_by_date` (sort trực tiếp theo trường `published`, không qua embedding —
  xem §14 để biết vì sao tool thứ ba này cần thiết). Agent phải gọi tool trước khi trả
  lời câu hỏi factual.
- **Multi-provider LLM:** `src/retrieval/llm.py` hỗ trợ OpenAI, Gemini, Anthropic,
  OpenRouter, Ollama, và custom OpenAI-compatible endpoint — đổi bằng biến môi trường
  `LLM_PROVIDER`/`LLM_MODEL`, không sửa code.

## 5. Evaluation setup

| Thành phần | Giá trị |
| --- | --- |
| Số câu hỏi | 12, sinh từ 6 paper đại diện (chọn trải đều bằng `numpy.linspace`, không lấy 6 dòng đầu) |
| Loại câu hỏi | `summary` (6), `authors` (3), `date` (3) — `categories` = 0 vì Crossref không trả `subject` cho corpus này |
| `ground_truth_doc_ids` | DOI của chính paper sinh ra câu hỏi |
| `retrieval_hit` | true khi DOI ground truth nằm trong top-4 kết quả retrieval |
| Chấm điểm | Token-F1 (tự viết) **+** LLM-as-judge (structured output: `score 1-5`, `correct: bool`) |
| LLM judge | `openai` / `gpt-4o-mini`, `temperature=0` |
| Test set dùng chung | **Một file duy nhất** `data/eval/test_set.json` cho cả 3 trạng thái — điều kiện bắt buộc để so sánh công bằng |

**Vì sao phải giữ nguyên test set giữa 3 lần chạy:** nếu sinh lại câu hỏi trên dữ liệu đã
hỏng, bộ câu hỏi sẽ tự động "né" những paper đã bị xoá và corruption sẽ trở nên vô hình
trên metrics. Giữ nguyên câu hỏi buộc pipeline phải trả lời về đúng những gì nó đã đánh mất.

## 6. Kết quả: Baseline (Pha 1)

| Metric | Giá trị |
| --- | --- |
| `retrieval_hit_rate` | **1.0000** (12/12) |
| `mean_token_f1` | **1.0000** |
| `judge_accuracy` | **1.0000** |
| `mean_judge_score` | **5.0000** / 5 |
| Data quality | **8/8 check PASS** |
| Freshness | **fresh** (0/58 dòng stale) |

Baseline đạt điểm tuyệt đối vì: (1) dữ liệu Crossref lần lấy này hoàn toàn hợp lệ, và (2)
câu hỏi được thiết kế bám sát chính trường dữ liệu tạo ra ground truth. Baseline sạch tuyệt
đối chính là **mốc chuẩn** để đo mức độ thiệt hại do corruption gây ra ở bước sau — không có
mốc sạch thì không thể tách bạch "lỗi do dữ liệu" và "lỗi do câu hỏi khó".

## 7. Corruption: 6 kịch bản có chủ đích

Áp dụng có seed cố định (tái hiện được), input 58 dòng → output 49 dòng:

| # | Thao tác | Số dòng bị tác động | Mô tả | Tín hiệu quality bị phá |
| --: | --- | --: | --- | --- |
| 1 | `drop_latest_records` | 12 | Xoá ~20% bài mới nhất (theo `published`) | `latest_published` lùi 17 tháng |
| 2 | `blank_summary` | 7 | Set `summary = ""` | `summary_not_empty` FAIL |
| 3 | `inject_noise` | 6 | Chèn token rác (`###ERR###`, ký tự điều khiển) vào abstract | Nhiễu vector embedding |
| 4 | `truncate_title` | 7 | Cắt `title` còn 12 ký tự | Phá exact-title lookup |
| 5 | `stale_dates` | 9 | Lùi `published` 3 năm, cập nhật `age_days` | `freshness_within_threshold` FAIL |
| 6 | `duplicate_rows` | 3 | Nhân bản dòng, giữ nguyên `paper_id` | `paper_id_unique` FAIL |

Toàn bộ log chi tiết (kèm **DOI cụ thể** của từng dòng bị tác động) nằm ở
`data/results/corruption_log.json` — mọi kết luận bên dưới truy vết được về đúng bản ghi.

## 8. Kết quả: So sánh Baseline / Corrupted / Repaired

| Metric | Baseline | Corrupted | Repaired | Δ do corruption |
| --- | --: | --: | --: | --: |
| `retrieval_hit_rate` | 1.0000 | **0.8333** | 1.0000 | −16.67% |
| `mean_token_f1` | 1.0000 | **0.7714** | 1.0000 | −22.86% |
| `judge_accuracy` | 1.0000 | **0.7500** | 1.0000 | −25.00% |
| `mean_judge_score` | 5.00 | **4.00** | 5.00 | −20.00% |
| Data quality | 8/8 PASS | **4/8 PASS** | 8/8 PASS | 4 check gãy |
| Freshness | fresh (0 stale) | **stale (9 stale)** | fresh (0 stale) | +9 dòng |

**Repair phục hồi tuyệt đối** — cả 4 metric trùng khớp baseline trong sai số < 1e-9, vì
`corruption_flow.py` không sửa DataFrame đã hỏng: nó gọi lại `load_raw_records()` từ
`data/raw/crossref_records.json` (artifact bất biến) rồi chạy lại đúng hàm cleaning của
Pha 1, dựng collection Chroma thứ ba, và chấm lại bằng đúng test set cũ. Đây là **repair
thật** (dựng lại từ nguồn), không phải "làm đẹp số liệu".

## 9. Case study trực quan: "Mind Reader Robot"

Bài *"Mind Reader Robot: an Arduino-Based Game"* (DOI `10.26634/javr.4.1.1477`) nằm trong
12 bản ghi bị `drop_latest_records` xoá khỏi index. Hỏi cùng một câu trên cả 3 trạng thái
bằng agent LLM thật (`script/demo_agent.py`):

| Trạng thái | Câu trả lời của agent |
| --- | --- |
| **Baseline** | *"The main focus of the paper... is the design and implementation of an interactive game that teaches binary number concepts... The game utilizes four sliding switches as binary input bits..."* — đúng, đầy đủ |
| **Corrupted** | *"I couldn't find any specific information about the paper titled 'Mind Reader Robot: an Arduino-Based Game' in the indexed corpus. It seems that this paper is not included in the available scholarly papers."* — **không tìm thấy** |
| **Repaired** | Giống hệt Baseline — đúng, đầy đủ |

Đây là bằng chứng bằng mắt thường khớp hoàn toàn với con số (`retrieval_hit_rate` corrupted
giảm đúng 2/12 câu — cả hai câu hỏi về đúng bài này). Dữ liệu bị xoá không khiến agent bịa
câu trả lời sai lệch, mà khiến nó **thành thật báo không tìm thấy** — hành vi đúng, nhưng chỉ
đúng vì tài liệu thực sự đã biến mất khỏi index, không phải vì agent "thông minh".

## 10. Case study thứ hai: phát hiện và vá lỗ hổng "câu hỏi mới nhất" khi demo UI

Khi tự test giao diện Streamlit, câu hỏi tự do *"bài báo mới nhất đã xuất bản"* cho kết quả
sai trên cả 3 trạng thái (kể cả baseline sạch 100%):

| | Trước khi sửa | Sau khi sửa |
| --- | --- | --- |
| Câu trả lời agent | *"...'A scientometric study of retrieval-augmented generation research...', xuất bản 1/1/2027"* | *"'Mind Reader Robot: an Arduino-Based Game', xuất bản 15/6/2028"* |
| Đúng/sai | **Sai** — bài thật mới nhất (theo `published`) là `2028-06-15`, không phải `2027-01-01` | **Đúng**, khớp `freshness_report.json: latest_published = 2028-06-15` |

**Chẩn đoán:** agent trước đó chỉ có 2 tool — `semantic_search_papers` (tìm theo *độ liên
quan nội dung*) và `lookup_paper` (tra chính xác theo id/title). Không tool nào sort được
theo trường `published`. Câu hỏi "mới nhất" là câu hỏi **aggregate/sort trên metadata có cấu
trúc**, về bản chất khác với câu hỏi "nội dung nào giống câu hỏi nhất" — vector embedding
không mã hoá khái niệm so sánh ngày tháng, nên agent chọn nhầm bài "liên quan chủ đề nhất"
(khớp từ khoá RAG) rồi tưởng nhầm là "mới nhất". Baseline sạch 100% vẫn sai giống hệt
corrupted — bằng chứng đây **không phải do thiếu dữ liệu**, mà là giới hạn kiến trúc.

**Cách vá:** thêm tool thứ ba `list_papers_by_date(n, newest_first)` trong
`src/retrieval/agent.py` — truy vấn trực tiếp `index.documents` theo trường `published`,
không đi qua embedding. Cập nhật `system_prompt` yêu cầu agent bắt buộc dùng tool này cho
câu hỏi dạng mới nhất/cũ nhất/số lượng theo ngày. Thêm 3 test hồi quy trong `test_agent.py`
khoá lại hành vi sort đúng thứ tự và đúng số lượng `n`. Xác minh lại bằng đúng câu hỏi gây
lỗi ban đầu → agent trả lời đúng bài, đúng ngày.

## 11. Data quality & Observability

8 quality check, mỗi check ghi **`observed` là số dòng vi phạm thật** (không chỉ true/false),
nên so sánh được mức độ hỏng giữa các phase chứ không chỉ trạng thái hỏng:

`row_count_minimum`, `paper_id_not_null`, `paper_id_unique`, `title_not_null`,
`summary_not_empty`, `summary_min_length`, `text_for_embedding_not_empty`,
`freshness_within_threshold`.

**Freshness** đo riêng theo chiều thời gian (`age_days`), độc lập với quality: một dataset
có thể pass hết quality check mà vẫn "cũ", và ngược lại. Trong thí nghiệm này,
`stale_dates` chỉ chạm freshness còn `blank_summary` chỉ chạm quality — hai tín hiệu bắt
hai lớp sự cố khác nhau.

## 12. Kiểm thử tự động — 97 test, không gọi mạng/LLM thật

| File | Số test | Phạm vi |
| --- | --: | --- |
| `test_contract.py` | 20 | Cleaning schema, test set generation, quality/freshness, corruption |
| `test_crossref.py` | ~15 | Parse payload, retry/backoff, edge case (JATS markup, thiếu field) |
| `test_evaluation.py` | ~20 | Token-F1, LLM judge fallback, `evaluate_pipeline` end-to-end |
| `test_retrieval.py` | ~18 | ChromaDB index, semantic search, exact lookup, QA routing |
| `test_reporting.py` | 24 | Markdown report — helper format số, defensive với payload rỗng/thiếu key |
| `test_agent.py` | 12 | LangChain agent: đăng ký đúng 3 tool, tool trả đúng dữ liệu (kể cả sort theo ngày), `run_agent_question` |

Toàn bộ chạy offline (dùng snapshot raw đã lưu, mock LLM khi cần) nên tái hiện được bất kỳ
lúc nào mà không tốn API call hay phụ thuộc mạng.

```bash
python -m pytest tests/ -q
# 97 passed
```

## 13. Giao diện demo (Streamlit MVP)

`ui/app.py` — web UI tương tác cho phép:

1. **Dashboard** so sánh metrics + quality + freshness của 3 trạng thái cạnh nhau, đọc
   trực tiếp từ artifact JSON (không tính toán lại).
2. **Hỏi đáp trực tiếp:** chọn câu hỏi (từ test set hoặc tự nhập), chọn trạng thái muốn so
   sánh, bật/tắt dùng agent LLM thật hay câu trả lời rule-based nhanh, xem kết quả + tài
   liệu truy xuất theo cột — tái hiện đúng hiệu ứng của case study "Mind Reader Robot"
   nhưng tương tác được cho bất kỳ câu hỏi/paper nào trong corpus.

```bash
.venv/Scripts/python.exe -m streamlit run ui/app.py
```

## 14. Cách chạy / tái hiện toàn bộ

```bash
# 1. Cài đặt
uv sync --extra dev          # hoặc: pip install -e ".[dev]"
cp .env.example .env         # điền LLM_PROVIDER/LLM_MODEL + API key

# 2. Kiểm thử offline (không cần key)
python -m pytest tests/ -q

# 3. Baseline
python script/run_phase1.py

# 4. Corruption + repair + comparison
python script/run_corruption_flow.py

# 5. Demo agent thật trên 3 trạng thái
python script/demo_agent.py --limit 2

# 6. UI tương tác
python -m streamlit run ui/app.py
```

## 15. Giới hạn và hướng cải thiện

| Giới hạn | Ảnh hưởng | Hướng cải thiện |
| --- | --- | --- |
| Tầng QA đo bằng cả rule-based (`qa.py`) lẫn agent LLM thật — baseline rule-based luôn chạm trần 1.0000 | Baseline không đo được năng lực ngôn ngữ; giá trị nằm ở **delta** giữa 3 trạng thái | Ghi song song 2 cột metric (rule-based vs agent) trong comparison report để so sánh độ "chịu đựng" dữ liệu hỏng |
| Test set 12 câu / 58 paper | Mỗi câu chiếm 8.3% mọi tỉ lệ — metric nhảy bậc | Mở rộng lên 30-40 câu, đo thêm khoảng tin cậy |
| 100% record có `age_days` âm | Freshness check chỉ được kiểm chứng FAIL qua corruption, chưa qua dữ liệu thật cũ | Mở rộng cửa sổ ngày lấy dữ liệu để có cả bài thật sự cũ |
| Ragas tắt mặc định | Chưa có faithfulness/context precision | Bật `RUN_RAGAS=1` cho một lần chạy đầy đủ |
| Crossref không trả `subject` cho corpus này | Mất hẳn `question_type = categories` | Bổ sung nguồn thứ hai (OpenAlex `concepts`) làm giàu chủ đề |
| UI hiển thị "Top tài liệu truy xuất" bằng lệnh `index.search()` riêng, có thể không trùng query nội bộ mà agent thật sự dùng | Đôi khi danh sách hiển thị không khớp 100% nguồn agent trích dẫn | Cho agent trả kèm log các tool call đã thực hiện, hiển thị đúng câu query/tool đã dùng |

*(Mục "agent không sort được theo ngày" đã được vá — xem §10.)*

## 16. Kết luận

- Pipeline chạy **end-to-end thật** với LLM thật (OpenAI `gpt-4o-mini`), không dùng
  fallback heuristic ở bất kỳ bước nào của lần chạy cuối cùng.
- Corruption làm giảm **cả 4 metric đánh giá lẫn 4/8 quality check lẫn freshness status**
  một cách nhất quán, có thể truy vết từng con số về đúng bản ghi DOI cụ thể gây ra nó.
- Repair từ raw source phục hồi **tuyệt đối** (sai số < 1e-9) — chứng minh kiến trúc
  "artifact raw bất biến + rebuild lại toàn bộ" là chiến lược khôi phục đúng, khác về bản
  chất với việc vá tay dữ liệu/metrics.
- Quá trình demo UI tự phát hiện thêm một lỗ hổng thật (agent trả lời sai câu hỏi "mới
  nhất") và đã được vá + viết test hồi quy ngay trong buổi làm việc — minh chứng cho một
  vòng lặp quan sát → chẩn đoán → sửa → xác minh hoàn chỉnh, không chỉ dừng ở "chạy được".
- 97 test tự động + UI demo tương tác là hai lớp bằng chứng bổ sung, không thay thế số
  liệu chính nhưng giúp bất kỳ ai (giảng viên, thành viên nhóm khác) tự kiểm chứng lại kết
  luận mà không cần đọc code.
