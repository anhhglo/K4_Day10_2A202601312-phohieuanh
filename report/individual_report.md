# Member Role Report — Day 10: Data Pipeline & Data Observability

## 1. Thông tin cá nhân

> ⚠️ Điền Họ tên và MSSV trước khi nộp.

| Thông tin | Nội dung |
| --- | --- |
| Họ và tên | *(điền)* |
| MSSV | *(điền)* |
| Khóa/Lớp | K4 |
| Tên nhóm | Solo |
| Vai trò chính | Owner toàn bộ pipeline — ingestion, cleaning, evaluation, observability, corruption/repair, orchestration |
| Repository | https://github.com/anhhglo/K4_Day10_Data-Pipeline-Data-Observability |
| Ngày hoàn thành | 2026-08-06 |

## 2. Vai trò và phạm vi công việc

### Phần việc sở hữu

| Module/deliverable | File/hàm phụ trách | Input nhận vào | Output bàn giao | Trạng thái |
| --- | --- | --- | --- | --- |
| Raw ingestion | `src/ingestion/crossref.py` — `fetch_source_records`, `parse_crossref_payload`, `_request_with_retry` | Crossref REST API | `data/raw/crossref_response.json`, `crossref_records.json` (58 record) | Hoàn thành |
| Cleaning & data modeling | `src/ingestion/cleaning.py` — `build_clean_dataframe`, `build_embedding_text` | `list[PaperRecord]` | `data/clean/papers_clean.csv` / `.json`, 58 dòng × 16 cột | Hoàn thành |
| Evaluation set | `src/evaluation/testset.py` — `build_test_set`, `route_question_type` | cleaned DataFrame | `data/eval/test_set.json` (12 sample) | Hoàn thành |
| Quality & freshness | `src/observability/quality.py` — `run_data_quality_checks`, `build_freshness_report` | DataFrame của từng phase | `data/quality/{baseline,corrupted,repaired}.json`, `freshness_report*.json` | Hoàn thành |
| Reporting | `src/observability/reporting.py` — `generate_phase1_report`, `generate_corruption_report` | metrics/quality/freshness payload | `data/reports/phase1_report.md`, `corruption_report.md` | Hoàn thành |
| Corruption & repair | `src/ingestion/corruption.py` — `corrupt_clean_dataframe` | baseline DataFrame | `data/results/corruption_log.json`, `data/clean/papers_clean_corrupted.*` | Hoàn thành |
| Orchestration | `src/pipelines/phase1.py`, `src/pipelines/corruption_flow.py` | settings | Toàn bộ artifact 2 pha + 2 report | Hoàn thành |
| Contract & test | `docs/schema_contract.md`, `tests/test_contract.py` | — | 20 test xanh, không gọi mạng/LLM | Hoàn thành |

### Việc hỗ trợ ngoài phạm vi chính

| Hoạt động | Thành viên/module được hỗ trợ | Kết quả |
| --- | --- | --- |
| Dựng môi trường | Toàn bộ project | `.venv` Python 3.12 qua `uv sync --extra dev`; `.env` cấu hình provider chính OpenAI và dự phòng Ollama, đổi được mà không sửa code |
| Mở rộng nguồn dữ liệu | `crossref.py` + `config.py` | `max_results` đọc từ biến môi trường `MAX_RESULTS` (mặc định 60) thay vì hằng số 15 — dataset đi từ 13 lên 58 record |

## 3. Kết quả theo vai trò

| Nhiệm vụ đã thực hiện | File/hàm/artifact liên quan | Kết quả bàn giao | Cách xác minh |
| --- | --- | --- | --- |
| Crawl và lưu raw artifact có truy vết | `fetch_source_records` | 58 record, kèm payload gốc chưa parse | `data/raw/crossref_response.json` còn nguyên `message.items` |
| Chuẩn hoá dữ liệu cho embedding | `build_clean_dataframe` | 58 dòng, 0 NaN, `text_for_embedding` 5 dòng | `pytest tests -q` → `test_clean_dataframe_has_no_missing_values` |
| Sinh test set tương thích `qa.py` | `build_test_set` | 12 câu, 3 loại, mỗi câu ánh xạ đúng nhánh trả lời | `test_question_keywords_route_to_the_right_answer_branch` |
| Bộ 8 quality check có `observed` là số thật | `run_data_quality_checks` | `baseline.json` success_rate 1.0000; `corrupted.json` 0.5000 | So `data/quality/baseline.json` với `corrupted.json` |
| 6 kịch bản corruption tất định | `corrupt_clean_dataframe` | 58 → 49 dòng, log có `paper_ids` cụ thể | `test_corruption_is_deterministic`, `test_corruption_does_not_mutate_input` |
| Hai pipeline 9 bước, in tiến trình | `phase1.py`, `corruption_flow.py` | 38 artifact trong `data/` | Chạy lại 2 lệnh trong §4 |

Output cụ thể do phần việc của tôi tạo ra và dùng để chứng minh kết luận:
`data/reports/corruption_report.md` — bảng ba trạng thái với delta tính tự động từ ba file
metrics, cộng mục "Bằng chứng artifact" liệt kê từng đường dẫn kèm trạng thái tồn tại. Toàn
bộ nhận xét trong report được sinh từ ngưỡng so sánh trên số liệu thật (`EXACT_TOL = 1e-9`
để kết luận "phục hồi tuyệt đối"), không có câu kết luận nào viết cứng.

## 4. Giải thích phần kỹ thuật đã thực hiện

### Vấn đề cần giải quyết

Chứng minh bằng số rằng chất lượng dữ liệu chi phối chất lượng câu trả lời của RAG agent,
và pipeline có thể phát hiện lẫn phục hồi sau sự cố dữ liệu. Yêu cầu khó không nằm ở chỗ
làm ETL chạy được, mà ở chỗ dựng một phép đo **hợp lệ**: nếu bộ câu hỏi hoặc bộ chấm điểm
thay đổi giữa các lần chạy thì mọi so sánh đều vô nghĩa.

### Cách triển khai

Ba quyết định trụ cột:

1. **Contract trước, code sau.** Tôi viết `docs/schema_contract.md` khoá chặt tên cột, tên
   key JSON, tên từng quality check và chữ ký hàm trước khi implement. Lý do: `index.py`
   đọc thẳng 9 cột của DataFrame để dựng metadata Chroma, còn `metrics.py` đọc 5 key của
   test set — chỉ cần lệch một tên là pipeline gãy ở giữa chừng sau khi đã tốn công embed.
2. **Test set phải tương thích ngược với `qa.py`.** Tầng trả lời có sẵn không gọi LLM: nó
   so keyword rồi trích metadata, và tìm tiêu đề bằng regex `'([^']+)'`. Tôi cài
   `route_question_type()` mô phỏng nguyên văn thang keyword đó và **vứt bỏ** câu hỏi nào
   bị định tuyến sai nhánh, thay vì tin rằng câu hỏi mình viết ra là đúng.
3. **Repair phải đi lại từ nguồn bất biến.** `corruption_flow.py` không sửa DataFrame hỏng;
   nó gọi lại `load_raw_records` → `build_clean_dataframe`, dựng collection Chroma thứ ba,
   rồi chấm lại bằng đúng file test set cũ. Đây là khác biệt giữa "khôi phục dữ liệu" và
   "che số liệu xấu".

Chi tiết đáng nói ở cleaning: `age_days` được giữ nguyên dấu âm. Toàn bộ 58 bài trong
dataset có ngày xuất bản nằm ở tương lai (-679 … -116 ngày) vì Crossref gắn ngày issue của
số báo sắp phát hành. Phản xạ đầu tiên là `abs()` cho "sạch", nhưng làm vậy sẽ khiến check
`freshness_within_threshold` báo stale cho cả dataset hoàn toàn khoẻ mạnh. Định nghĩa đúng
là: chỉ `age_days > threshold` mới stale.

Ở corruption, `text_for_embedding` được **rebuild sau cùng** cho toàn bộ dòng bằng chính
hàm `build_embedding_text` mà cleaning dùng. Nếu không rebuild, phần abstract bị bôi đen
hay tiêu đề bị cắt vẫn nằm nguyên trong chuỗi embedding cũ và corruption sẽ không chạm được
tới vector — tức là thí nghiệm sẽ cho kết quả "không có tác động" một cách giả tạo.

### Input, output và contract

| Thành phần | Mô tả |
| --- | --- |
| Input | Crossref `works` payload; `Settings`/`Paths` từ `load_settings()` |
| Output | 38 artifact trong `data/` (raw, clean ×3 trạng thái, embeddings ×3, eval, results ×8, quality ×6, reports ×2) |
| Module phụ thuộc | `src/retrieval/index.py` (schema metadata), `src/retrieval/qa.py` (thang keyword), `src/evaluation/metrics.py` (schema test set), `src/core/config.py` (mọi đường dẫn) |
| Module sử dụng output | `metrics.py` đọc test set; `reporting.py` đọc quality/freshness/metrics; `corruption_flow.py` đọc `papers_clean.json` và `baseline_metrics.json` |
| Điều kiện lỗi cần xử lý | Crossref 429/503 → retry backoff 2^n; thiếu artifact pha 1 → `RuntimeError` liệt kê từng file thiếu; LLM judge lỗi → fallback heuristic theo token-F1; agent demo lỗi → ghi `{"error": ...}` chứ không làm sập pipeline |

### Cách xác minh

```bash
.venv/bin/python -m pytest tests -q
.venv/bin/python script/run_phase1.py
.venv/bin/python script/run_corruption_flow.py
```

- **Kết quả mong đợi:** test xanh; baseline sinh đủ artifact và đạt hit rate cao; corruption
  làm giảm metric; repair đưa metric về lại baseline.
- **Kết quả thực tế:** `20 passed in 4.56s`. Baseline 9/9 bước, `retrieval_hit_rate` =
  `mean_token_f1` = `judge_accuracy` = 1.0000, `mean_judge_score` = 5.0000, quality 8/8,
  freshness `fresh`. Corrupted: 0.8333 / 0.7714 / 0.7500 / 4.0000, quality 4/8, freshness
  `stale` (9 dòng). Repaired: trùng baseline trên cả 4 metric và 8/8 check.
- **Artifact/log:** `data/reports/phase1_report.md`, `data/reports/corruption_report.md`,
  `data/results/*.json`, `data/quality/*.json`. Không file nào chứa secret.

## 5. Một quyết định kỹ thuật quan trọng

- **Bối cảnh:** cần chọn cách sinh bộ câu hỏi đánh giá sao cho điểm số phản ánh chất lượng
  dữ liệu chứ không phản ánh cách đặt câu hỏi.
- **Các phương án đã cân nhắc:**
  1. Viết câu hỏi theo văn phong tự nhiên, để LLM tự trả lời và chấm.
  2. Viết câu hỏi theo khuôn keyword mà `qa.py` nhận diện, ground truth lấy đúng trường
     metadata tương ứng, thêm một bộ kiểm tra định tuyến để tự loại câu hỏi lệch nhánh.
- **Phương án đã chọn:** phương án 2.
- **Lý do:** `qa.py` thuộc phần code có sẵn không được sửa. Với phương án 1, mọi câu hỏi về
  tác giả và ngày tháng sẽ rơi vào nhánh mặc định `first_sentence(summary)`, `token_f1` tụt
  gần 0 ngay ở baseline — và khi baseline đã nhiễu thì delta của pha 2 không còn ý nghĩa
  thống kê. Phương án 2 đẩy baseline lên trần sạch, đổi lại phải chấp nhận rằng baseline
  không đo được năng lực sinh ngôn ngữ. Với mục tiêu của bài lab — đo *ảnh hưởng của dữ
  liệu* — đánh đổi này là đúng hướng.
- **Bằng chứng quyết định phù hợp:** baseline 12/12 hit, `token_f1` = 1.0000; sang phase
  corrupted, sụt giảm quy được về đúng từng bản ghi bị hỏng (q001/q002 ← `drop_latest_records`,
  q004 ← `stale_dates`), không có câu nào sai vì lý do "câu hỏi khó".

## 6. Một lỗi hoặc blocker đã xử lý

- **Triệu chứng/lỗi nguyên văn:** sau lần chạy `pytest` đầu tiên, `ls data/quality/` xuất
  hiện ba file lạ: `unittest.json`, `unittest_broken.json`, `unittest_corrupted.json` — lẫn
  vào cùng thư mục với `baseline.json` là artifact thật dùng để chấm điểm.
- **Lệnh hoặc bước tái hiện:** `.venv/bin/python -m pytest tests -q && ls data/quality/`
- **Nguyên nhân gốc:** `run_data_quality_checks` ghi kết quả ra
  `settings.paths.quality_dir / f"{report_name}.json"` — đúng theo contract. Test lại truyền
  thẳng `load_settings()` thật vào, nên `quality_dir` trỏ vào `data/quality/` của repo. Không
  phải lỗi của hàm; lỗi ở chỗ test dùng settings production.
- **Cách xử lý:** fixture `settings` trong `tests/test_contract.py` dùng
  `dataclasses.replace` để clone `Settings`/`Paths` với `quality_dir` trỏ vào `tmp_path_factory`.
  Sửa ở phía test, không nới lỏng hợp đồng của module.
- **Cách xác minh sau khi sửa:** `rm -f data/quality/unittest*.json && pytest tests -q && ls data/quality/`
  → `20 passed`, thư mục chỉ còn `gx/`. Sau khi chạy đủ 2 pipeline, `data/quality/` chứa đúng
  6 file artifact thật, không lẫn file test.
- **Điều học được:** test chạm vào I/O phải tự cô lập đường dẫn ghi. Một bộ test làm bẩn thư
  mục artifact còn nguy hiểm hơn là không có test, vì nó tạo ra file trông giống bằng chứng
  nhưng không đến từ lần chạy pipeline nào.

## 7. Hiểu biết về luồng end-to-end

1. **Crossref → vector index:** `fetch_source_records` gọi `GET /works` với query, filter
   `has-abstract:true` và retry backoff, lưu payload thô rồi parse thành `PaperRecord`.
   `build_clean_dataframe` chuẩn hoá text, parse ngày, tính `age_days`, dedupe theo DOI, loại
   abstract quá ngắn, và ghép `text_for_embedding` gồm cả metadata lẫn abstract.
   `LocalEmbeddingIndex.build` mã hoá chuỗi đó bằng `all-MiniLM-L6-v2` (normalize) và nạp
   vào ChromaDB với `hnsw.space = cosine`, id dạng `{paper_id}::{index}`.
2. **Test set và ground-truth doc ID:** mỗi sample mang theo `ground_truth_doc_ids` là DOI của
   paper sinh ra nó. `evaluate_pipeline` gọi `answer_question` (top-4), đánh dấu
   `retrieval_hit` khi DOI đó nằm trong danh sách trả về — đây là chỉ số đo **tầng tìm kiếm**.
   `token_f1` và LLM judge so nội dung câu trả lời với `ground_truth` — đo **tầng trả lời**.
   Tách hai tầng cho phép phân biệt "không tìm thấy tài liệu" với "tìm đúng tài liệu nhưng
   tài liệu đã hỏng".
3. **Quality khác freshness:** quality check là ràng buộc **cấu trúc và nội dung** tại một
   thời điểm — có null không, có trùng khoá không, abstract có đủ dài không. Freshness là
   chiều **thời gian** — dữ liệu mới nhất cách hiện tại bao xa, bao nhiêu dòng vượt ngưỡng
   180 ngày. Một dataset có thể pass sạch mọi quality check mà vẫn vô dụng vì toàn bộ nội
   dung đã cũ ba năm; ngược lại, dữ liệu rất mới vẫn có thể trùng khoá và rỗng abstract.
   Trong bài này, `stale_dates` chỉ chạm freshness còn `blank_summary` chỉ chạm quality —
   hai tín hiệu bắt hai loại sự cố khác nhau.
4. **Vì sao dùng chung test set:** để biến duy nhất thay đổi giữa ba lần chạy là dữ liệu.
   Nếu sinh lại test set trên bản corrupted, bộ câu hỏi sẽ tự tránh 12 paper đã bị xoá và
   lấy ground truth từ chính abstract đã bị bôi đen — điểm số vẫn cao và corruption trở nên
   vô hình. Giữ nguyên câu hỏi chính là cách bắt hệ thống trả lời về những gì nó đã đánh mất.
5. **Repair thành công dựa trên gì:** `repaired_metrics.json` trùng `baseline_metrics.json`
   trong sai số 1e-9 trên cả 4 metric; `data/quality/repaired.json` có `success = true`,
   8/8 check PASS; `freshness_report_repaired.json` trả `status = fresh`, `stale_rows = 0`,
   `latest_published` về lại 2028-06-15; và `papers_clean_repaired.json` có đủ 58 dòng thay
   vì 49 dòng của bản corrupted.

## 8. Phân tích kết quả

### Metrics chính

| Metric/signal | Baseline | Corrupted | Repaired | Nhận xét của cá nhân |
| --- | --: | --: | --: | --- |
| `retrieval_hit_rate` | 1.0000 | 0.8333 | 1.0000 | Mất đúng 2/12 câu — cả hai đều hỏi về paper bị `drop_latest_records` xoá khỏi index |
| `mean_token_f1` | 1.0000 | 0.7714 | 1.0000 | Sụt sâu hơn hit rate (-0.2286 so với -0.1667): có câu retrieval trúng nhưng nội dung đã hỏng |
| `judge_accuracy` | 1.0000 | 0.7500 | 1.0000 | 3/12 câu bị judge chấm sai bản chất — nhiều hơn số câu trượt retrieval |
| `mean_judge_score` | 5.0000 | 4.0000 | 5.0000 | 3 câu bị chấm 1/5 kéo trung bình xuống đúng 1 điểm |
| Quality checks | 8/8 PASS | 4/8 PASS | 8/8 PASS | Gãy `paper_id_unique`, `summary_not_empty`, `summary_min_length`, `freshness_within_threshold` |
| Freshness status | fresh (0) | stale (9) | fresh (0) | `latest_published` 2028-06-15 → 2027-01-01 → 2028-06-15 |

### Kết luận từ số liệu

1. `drop_latest_records` xoá 12 bản ghi mới nhất (có DOI của *Mind Reader Robot: an
   Arduino-Based Game* trong `corruption_log.json`) → collection còn 49 document,
   `latest_published` lùi 17 tháng → q001 và q002 `retrieval_hit = false`, `token_f1` 0.256
   và 0.000, judge chấm 1/5 cho cả hai.
2. Repair chạy lại cleaning từ `data/raw/crossref_records.json` → 58 dòng, 8/8 quality check
   PASS, `stale_rows` về 0 → cả 4 metric trùng baseline trong sai số 1e-9. Phục hồi tuyệt
   đối, đúng như kỳ vọng của một repair đi từ nguồn bất biến chứ không vá tay.

**Corruption nào ảnh hưởng rõ nhất:** `drop_latest_records`. Nó là loại duy nhất tấn công
đồng thời cả hai tầng — làm bản ghi biến mất khỏi vector store (tầng retrieval) và do đó ép
agent trả lời bằng paper khác (tầng nội dung). Các loại còn lại chỉ chạm một tầng:
`blank_summary`/`inject_noise` làm hỏng nội dung nhưng bản ghi vẫn được tìm thấy;
`stale_dates` chỉ làm sai trường ngày. Đây cũng là loại sự cố nguy hiểm nhất ngoài thực tế,
vì một job ingestion fail âm thầm sẽ không để lại lỗi nào trong log ứng dụng — chỉ có
freshness monitoring bắt được qua `latest_published` bị đứng yên.

**Kết quả khác với kỳ vọng ban đầu:** tôi nghĩ `retrieval_hit_rate` sẽ là chỉ số tụt mạnh
nhất, nhưng thực tế `judge_accuracy` giảm nhiều hơn (-0.2500 so với -0.1667). Giả thuyết:
có câu retrieval vẫn trúng paper đúng nhưng dữ liệu bên trong đã bị làm hỏng. Cách kiểm tra:
lọc `data/results/corrupted_answers.json` theo `retrieval_hit == true and token_f1 < 0.99` —
tìm thấy q004, câu hỏi ngày xuất bản của paper bị `stale_dates` lùi 3 năm, trả về
`2024-01-01` thay vì `2027-01-01`. Bài học rút ra: **hit rate cao không đủ để kết luận
pipeline khoẻ** — retrieval đúng vẫn có thể phục vụ nội dung sai, và chỉ có data quality
check mới bắt được lớp sự cố này.

## 9. Điều học được và hướng cải thiện

### Ba điều quan trọng nhất

1. **Data pipeline:** artifact raw bất biến chính là chiến lược khôi phục. Vì
   `data/raw/crossref_records.json` được giữ nguyên vẹn, repair chỉ là chạy lại đúng con
   đường cũ — không cần logic sửa lỗi riêng, và không có nguy cơ "sửa" thành che.
2. **Data quality/observability:** một check chỉ có ích khi nó ghi lại **số đo**, không chỉ
   trạng thái pass/fail. `summary_min_length observed = 7` cho biết mức độ hỏng và cho phép
   so sánh giữa các phase; một chữ `FAIL` trần trụi thì không.
3. **Ảnh hưởng của dữ liệu tới RAG agent:** chất lượng câu trả lời bị chặn trên bởi chất
   lượng dữ liệu. Không có prompt hay model nào cứu được câu hỏi về một paper đã bị xoá khỏi
   index — agent chỉ có thể trả lời tự tin bằng paper sai, và đó mới là hành vi đáng sợ.

### Nếu có thêm thời gian

Thêm một nhánh QA thứ hai chạy song song bằng LLM agent thật (`build_agent` với hai tool
`semantic_search_papers` và `lookup_paper`) rồi ghi cả hai cột metric cạnh nhau trong
comparison report. Hiện tại `qa.py` là rule-based nên baseline chạm trần 1.0000 và không thể
biết agent thật chịu đựng dữ liệu hỏng tốt đến đâu — cụ thể, agent có thể nhận ra abstract
bị nhiễu `###ERR###` và nói "không đủ dữ liệu" thay vì trả lời bừa. Cách đo cải thiện: so
`judge_accuracy` của hai nhánh trên cùng bản corrupted; nếu nhánh agent giảm ít hơn nhánh
rule-based, chứng tỏ agent có khả năng tự phòng vệ trước dữ liệu bẩn, và con số chênh lệch
đó chính là giá trị mà tầng LLM mang lại.

## 10. Cam kết của thành viên

- [x] Nội dung báo cáo phản ánh đúng phần việc và mức hiểu của tôi.
- [x] Tôi có thể giải thích luồng end-to-end, không chỉ module mình phụ trách.
- [x] Mọi kết luận về kết quả đều có artifact hoặc metric để đối chiếu.
- [x] Tôi không ghi "đã chạy thành công" cho phần chưa được kiểm chứng.
- [x] Báo cáo không chứa `.env`, API key, token hoặc secret.
- [x] Báo cáo này không phải bản sao nguyên văn của báo cáo nhóm.

**Họ và tên:** *(điền)*
**Ngày xác nhận:** 2026-08-06
