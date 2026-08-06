# Corruption vs Repair — Comparison Report

*Sinh tự động lúc 2026-08-06 08:25:38 UTC bởi `src/observability/reporting.py`.*

Thí nghiệm: lấy dataset baseline, cố tình làm hỏng theo 6 thao tác (`drop_latest_records`, `blank_summary`, `inject_noise`, `truncate_title`, `stale_dates`, `duplicate_rows`), đo lại metric và data quality, rồi **dựng lại dataset từ raw records** và đo lần ba. Cùng một test set được dùng cho cả ba lần, nên mọi chênh lệch đều quy về chất lượng dữ liệu.

---

## 1. Evaluation metrics — baseline / corrupted / repaired

| Metric | Baseline | Corrupted | Repaired | Δ corrupted − baseline | Δ repaired − baseline |
| --- | --- | --- | --- | --- | --- |
| `samples` | 12 | 12 | 12 | +0 (+0.00%) | +0 (+0.00%) |
| `retrieval_hit_rate` | 1.0000 | 0.8333 | 1.0000 | -0.1667 (-16.67%) | +0.0000 (+0.00%) |
| `mean_token_f1` | 1.0000 | 0.7714 | 1.0000 | -0.2286 (-22.86%) | +0.0000 (+0.00%) |
| `judge_accuracy` | 1.0000 | 0.7500 | 1.0000 | -0.2500 (-25.00%) | +0.0000 (+0.00%) |
| `mean_judge_score` | 5.0000 | 4.0000 | 5.0000 | -1.0000 (-20.00%) | +0.0000 (+0.00%) |

> Delta tính theo công thức `giá_trị − baseline`, kèm % thay đổi tương đối khi baseline khác 0. Dấu `+` là tăng so với baseline, dấu `−` là giảm.

## 2. Data quality — corrupted vs repaired

| Check | Corrupted | Observed (corrupted) | Repaired | Observed (repaired) | Nhận xét |
| --- | --- | --- | --- | --- | --- |
| `row_count_minimum` | PASS | 49 | PASS | 58 | Ổn ở cả hai phase |
| `paper_id_not_null` | PASS | 0 | PASS | 0 | Ổn ở cả hai phase |
| `paper_id_unique` | FAIL | 3 | PASS | 0 | Gãy khi corrupt → repair phục hồi |
| `title_not_null` | PASS | 0 | PASS | 0 | Ổn ở cả hai phase |
| `summary_not_empty` | FAIL | 7 | PASS | 0 | Gãy khi corrupt → repair phục hồi |
| `summary_min_length` | FAIL | 7 | PASS | 0 | Gãy khi corrupt → repair phục hồi |
| `text_for_embedding_not_empty` | PASS | 0 | PASS | 0 | Ổn ở cả hai phase |
| `freshness_within_threshold` | FAIL | 9 | PASS | 0 | Gãy khi corrupt → repair phục hồi |

| Tổng quan | Corrupted | Repaired |
| --- | --- | --- |
| total_rows | 49 | 58 |
| passed_checks | 4 | 8 |
| success_rate | 0.5000 | 1.0000 |
| success | FAIL | PASS |

## 3. Freshness — corrupted vs repaired

| Trường | Corrupted | Repaired |
| --- | --- | --- |
| `total_rows` | 49 | 58 |
| `latest_published` | 2027-01-01 | 2028-06-15 |
| `oldest_published` | 2023-12-01 | 2026-11-30 |
| `max_age_days` | 979 | -116 |
| `min_age_days` | -148 | -679 |
| `stale_rows` | 9 | 0 |
| `stale_ratio` | 0.1840 | 0.0000 |
| `freshness_threshold_days` | 180 | 180 |
| `is_fresh` | FAIL | PASS |
| `status` | stale | fresh |

## 4. Diễn giải

- Cả ba lần chạy đều chấm đúng 12 sample trên cùng một test set — mọi chênh lệch bên dưới là do dữ liệu, không phải do đổi bộ câu hỏi.
- **Corruption CÓ làm giảm chất lượng:** 4/4 metric so sánh được đi xuống — `retrieval_hit_rate` 1.0000 → 0.8333 (-0.1667), `mean_token_f1` 1.0000 → 0.7714 (-0.2286), `judge_accuracy` 1.0000 → 0.7500 (-0.2500), `mean_judge_score` 5.0000 → 4.0000 (-1.0000).
- Metric chịu thiệt nặng nhất là `mean_judge_score`: 5.0000 → 4.0000, tức -1.0000 (-20.00%).
- **Repair phục hồi TUYỆT ĐỐI:** cả 4/4 metric so sánh được đều trùng baseline trong sai số 1e-09. Đúng như kỳ vọng, vì repair dựng lại dataset từ raw records chứ không vá tay lên bản corrupted.
- Data quality: corruption làm gãy 4/8 check — `paper_id_unique`, `summary_not_empty`, `summary_min_length`, `freshness_within_threshold`.
- Repair kéo lại được TẤT CẢ 4 check bị gãy — dataset dựng lại từ raw trùng khớp baseline về mặt data quality.
- Freshness: corrupted có 9 dòng stale so với 0 ở repaired (+9) — đúng với thao tác `stale_dates` (lùi ngày xuất bản 3 năm).
- `latest_published` lệch giữa hai phase: corrupted `2027-01-01` vs repaired `2028-06-15` — dấu vân tay của `drop_latest_records`, tức dataset corrupted đã mất phần dữ liệu mới nhất.

## 5. Bằng chứng artifact

| Artifact | Đường dẫn | Trạng thái |
| --- | --- | --- |
| Dataset baseline (nguồn đọc lại chính thức) | `data/clean/papers_clean.json` | có |
| Dataset corrupted | `data/clean/papers_clean_corrupted.json` | có |
| Dataset repaired | `data/clean/papers_clean_repaired.json` | có |
| Log các thao tác corruption | `data/results/corruption_log.json` | có |
| Test set dùng chung cho cả 3 phase | `data/eval/test_set.json` | có |
| Metrics baseline | `data/results/baseline_metrics.json` | có |
| Metrics corrupted | `data/results/corrupted_metrics.json` | có |
| Metrics repaired | `data/results/repaired_metrics.json` | có |
| Answers baseline | `data/results/baseline_answers.json` | có |
| Answers corrupted | `data/results/corrupted_answers.json` | có |
| Answers repaired | `data/results/repaired_answers.json` | có |
| Data quality — corrupted | `data/quality/corrupted.json` | có |
| Data quality — repaired | `data/quality/repaired.json` | có |
| Freshness — corrupted | `data/quality/freshness_report_corrupted.json` | có |
| Freshness — repaired | `data/quality/freshness_report_repaired.json` | có |
| Report baseline | `data/reports/phase1_report.md` | có |
| Report so sánh (chính là file này) | `data/reports/corruption_report.md` | đang ghi |
