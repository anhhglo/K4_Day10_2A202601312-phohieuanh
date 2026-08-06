# Phase 1 — Baseline Pipeline Report

*Sinh tự động lúc 2026-08-06 09:29:43 UTC bởi `src/observability/reporting.py`.*

Report này chụp lại trạng thái baseline của pipeline: dữ liệu vào từ đâu, chất lượng dữ liệu sau cleaning ra sao, và pipeline RAG trả lời tốt đến mức nào. Mọi con số bên dưới đọc trực tiếp từ artifact JSON của lần chạy, không nhập tay.

---

## 1. Nguồn dữ liệu

| Trường | Giá trị | Ý nghĩa |
| --- | --- | --- |
| source_api | Crossref REST API | API được gọi để lấy dữ liệu thô. |
| query | agentic retrieval augmented generation large language model | Truy vấn tìm kiếm gửi lên source API. |
| filter | from-pub-date:2026-02-07,has-abstract:true | Bộ lọc phía server (ngày xuất bản, có abstract...). |
| raw_records | 58 | Số record thô nhận về trước khi clean. |
| clean_rows | 58 | Số dòng còn lại sau cleaning. |
| dropped_rows | 0 | Số dòng bị loại (thiếu field / abstract quá ngắn / trùng lặp). |
| collection | papers-baseline | Tên collection vector store của baseline. |
| embedding_model | sentence-transformers/all-MiniLM-L6-v2 | Model sinh embedding cho retrieval. |
| llm_provider | openai | Provider LLM dùng cho QA và judge. |
| llm_model | gpt-4o-mini | Model LLM cụ thể. |
| test_set_size | 12 | Số sample trong test set đánh giá. |

> Source summary được sinh lúc `2026-08-06T09:29:43.293195+00:00`.

## 2. Evaluation metrics

| Chỉ số | Giá trị | Thang đo | Diễn giải |
| --- | --- | --- | --- |
| `samples` | 12 | count | Số câu hỏi trong test set được chấm điểm. |
| `retrieval_hit_rate` | 1.0000 | 0 → 1 | Tỉ lệ câu hỏi mà top-k retrieval lấy đúng tài liệu ground truth. |
| `mean_token_f1` | 1.0000 | 0 → 1 | Độ trùng khớp giữa câu trả lời và ground truth, tính F1 trên tập token. |
| `judge_accuracy` | 1.0000 | 0 → 1 | Tỉ lệ câu trả lời được LLM judge chấm là đúng về bản chất. |
| `mean_judge_score` | 5.0000 | 1 → 5 | Điểm trung bình LLM judge chấm cho từng câu trả lời. |

### 2.1 Trạng thái Ragas

**Ragas: SKIPPED** — Set RUN_RAGAS=1 to enable the slower Ragas pass.

## 3. Data quality checks

| Trường | Giá trị |
| --- | --- |
| report_name | baseline |
| generated_at | 2026-08-06T09:29:43.289196+00:00 |
| total_rows | 58 |
| passed_checks | 8 |
| failed_checks | không có |
| success_rate | 1.0000 |
| success | PASS |

| Check | Kết quả | Observed | Expected | Chi tiết |
| --- | --- | --- | --- | --- |
| `row_count_minimum` | PASS | 58 | >= 10 | Dataset co 58 row (nguong toi thieu 10). |
| `paper_id_not_null` | PASS | 0 | 0 row co 'paper_id' rong/NaN | 0/58 row co 'paper_id' rong hoac NaN. |
| `paper_id_unique` | PASS | 0 | 0 paper_id trung lap | 0 row co paper_id da xuat hien truoc do (tren tong 58 row). |
| `title_not_null` | PASS | 0 | 0 row co 'title' rong/NaN | 0/58 row co 'title' rong hoac NaN. |
| `summary_not_empty` | PASS | 0 | 0 row co 'summary' rong/NaN | 0/58 row co 'summary' rong hoac NaN. |
| `summary_min_length` | PASS | 0 | moi summary_chars >= 80 | 0/58 row co abstract ngan hon 80 ky tu; ngan nhat = 528. |
| `text_for_embedding_not_empty` | PASS | 0 | 0 row co 'text_for_embedding' rong/NaN | 0/58 row co 'text_for_embedding' rong hoac NaN. |
| `freshness_within_threshold` | PASS | 0 | 0 row co age_days > 180 | 0/58 row cu hon 180 ngay; age_days lon nhat = -116. age_days am = ngay xuat ban tuong lai, van tinh la fresh. |

## 4. Freshness

| Trường | Giá trị | Ý nghĩa |
| --- | --- | --- |
| latest_published | 2028-06-15 | Ngày xuất bản mới nhất trong dataset. |
| oldest_published | 2026-11-30 | Ngày xuất bản cũ nhất trong dataset. |
| max_age_days | -116 | Tuổi lớn nhất (ngày) so với thời điểm chạy. |
| min_age_days | -679 | Tuổi nhỏ nhất; ÂM = ngày xuất bản nằm ở tương lai. |
| median_age_days | -146 | Tuổi trung vị của dataset. |
| stale_rows | 0 | Số dòng có `age_days` vượt ngưỡng. |
| stale_ratio | 0.0000 | Tỉ lệ dòng stale trên tổng số dòng. |
| freshness_threshold_days | 180 | Ngưỡng tuổi tối đa cho phép (ngày). |
| total_rows | 58 | Tổng số dòng được đo. |
| is_fresh | PASS | `true` khi không còn dòng nào stale. |
| status | fresh | Nhãn trạng thái cuối cùng: `fresh` / `stale`. |

> **Đọc `age_days` cho đúng:** `age_days = run_date - published`. Giá trị **âm** nghĩa là ngày xuất bản nằm ở **tương lai** so với thời điểm chạy pipeline — đây là đặc thù metadata Crossref (nhiều bài được gắn ngày issue của số báo sắp phát hành), không phải lỗi tính toán. Ta không `abs()` và không clamp giá trị này; dòng có `age_days` âm vẫn được tính là **fresh**, vì chỉ `age_days > threshold` mới bị coi là stale.

## 5. Nhận xét

- Cleaning loại 0/58 record (0.0%) — tỉ lệ này ở mức chấp nhận được với một nguồn metadata công khai.
- Test set có 12 sample; mỗi câu chiếm 8.3% trong mọi tỉ lệ bên trên.
- `retrieval_hit_rate` = 1.0000 — tầng retrieval gần như không còn là điểm nghẽn.
- `mean_token_f1` = 1.0000 — câu trả lời bám sát từ vựng của ground truth.
- `judge_accuracy` (1.0000) bám sát `retrieval_hit_rate` (1.0000) — chất lượng đầu ra đang bị chi phối trực tiếp bởi chất lượng retrieval.
- Ragas bị bỏ qua trong lần chạy này, nên chưa có góc nhìn faithfulness / context precision.
- Toàn bộ data quality check PASS trên 58 dòng — dataset đủ điều kiện làm baseline.
- Freshness: không dòng nào vượt ngưỡng 180 ngày (status = `fresh`).
- `min_age_days` = -679 (âm) — dataset chứa bài có ngày xuất bản ở tương lai. Đây là đặc thù metadata Crossref, không phải bug; ta giữ nguyên giá trị âm để check freshness vẫn đúng hướng.
