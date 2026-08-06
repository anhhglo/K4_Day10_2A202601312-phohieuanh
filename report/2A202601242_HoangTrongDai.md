# Member Role Report — Day 10: Data Pipeline & Data Observability

## 1. Thông tin cá nhân

| Thông tin | Nội dung |
| --- | --- |
| Họ và tên | Hoàng Trọng Đại |
| MSSV | 2A202601242 |
| Khóa/Lớp | K4 |
| Tên nhóm | Moon |
| Vai trò chính | Vai trò 3 — Observability owner (data quality checks, freshness monitoring, markdown reporting) |
| Repository | https://github.com/anhhglo/K4_Day10_2A202601312-phohieuanh |
| Ngày hoàn thành | 2026-08-06 |

## 2. Vai trò và phạm vi công việc

### Phần việc sở hữu

| Module/deliverable | File/hàm phụ trách | Input nhận vào | Output bàn giao | Trạng thái |
| --- | --- | --- | --- | --- |
| Data quality checks | `src/observability/quality.py` — `run_data_quality_checks`, `_collect_checks`, `_row_count_check`, `_paper_id_unique_check`, `_not_null_check`, `_summary_min_length_check`, `_freshness_check` | Cleaned DataFrame của từng phase + `Settings` | `data/quality/{baseline,corrupted,repaired}.json` — 8 check/phase | Hoàn thành |
| Freshness monitoring | `src/observability/quality.py` — `build_freshness_report`, `_published_bounds` | Cleaned DataFrame + `Settings` | `data/quality/freshness_report{,_corrupted,_repaired}.json` | Hoàn thành |
| Markdown reporting | `src/observability/reporting.py` — `generate_phase1_report`, `generate_corruption_report` + toàn bộ helper format (`_fmt_num`, `_fmt_int`, `_pass_fail`, `_format_delta`, `_md_table`) | Payload metrics/quality/freshness (dict) | `data/reports/phase1_report.md`, `data/reports/corruption_report.md` | Hoàn thành |
| Test cho tầng reporting | `tests/test_reporting.py` (24 test) | — | Khoá lại hành vi format số và tính "defensive" của module | Hoàn thành |

### Việc hỗ trợ ngoài phạm vi chính

| Hoạt động | Thành viên/module được hỗ trợ | Kết quả |
| --- | --- | --- |
| Kiểm chứng số liệu corruption | Vai trò 4 (`corruption.py`, `corruption_flow.py`) | Đối chiếu `passed_checks`/`failed_checks` giữa `baseline.json` và `corrupted.json` để xác nhận corruption tạo đúng 4 loại lỗi kỳ vọng, không nhiều/ít hơn |
| Kiểm chứng schema đầu vào | Vai trò 2 (`cleaning.py`) | Xác nhận `quality.py` đọc đúng các cột `paper_id`, `title`, `summary`, `summary_chars`, `age_days`, `text_for_embedding` mà cleaning sinh ra — không có cột nào bị đổi tên gây lệch check |

## 3. Kết quả theo vai trò

| Nhiệm vụ đã thực hiện | File/hàm/artifact liên quan | Kết quả bàn giao | Cách xác minh |
| --- | --- | --- | --- |
| 8 quality check với `observed` là số đo thật, không chỉ pass/fail | `_collect_checks`, `_make_check` | `baseline.json`: 8/8 PASS; `corrupted.json`: 4/8 PASS; `repaired.json`: 8/8 PASS | So 3 file trong `data/quality/` |
| Freshness giữ nguyên dấu âm cho `age_days` | `_freshness_check`, `build_freshness_report` | Baseline `is_fresh=true` dù `min_age_days=-679`; corrupted `is_fresh=false`, `stale_rows=9` sau `stale_dates` | `data/quality/freshness_report*.json` |
| Report Markdown không bao giờ crash dù thiếu dữ liệu | `_as_dict`, `_as_float`, `_fmt_num`, `_cell` trong `reporting.py` | Mọi field thiếu render thành `n/a`, không raise exception | `tests/test_reporting.py::test_generate_phase1_report_is_defensive_with_empty_payloads` và bản tương tự cho corruption report |
| Report so sánh 3 trạng thái tự tính delta + nhận xét | `_format_comparison_table`, `_corruption_observations` | `corruption_report.md` có bảng Δ corrupted/repaired − baseline và mục "Diễn giải" tự sinh từ số liệu | `data/reports/corruption_report.md` |

Output cụ thể dùng để chứng minh kết luận: `data/reports/corruption_report.md` mục "Data quality — corrupted vs repaired" liệt kê từng check với nhãn tự động ("Gãy khi corrupt → repair phục hồi" / "Ổn ở cả hai phase") — nhãn này được tính từ `success` của hai file JSON, không phải câu viết tay.

## 4. Giải thích phần kỹ thuật đã thực hiện

### Vấn đề cần giải quyết

Observability trong bài lab này phải trả lời được hai câu hỏi tách biệt: **"dữ liệu có đúng cấu trúc/nội dung không?"** (quality) và **"dữ liệu có còn mới không?"** (freshness) — rồi trình bày cả hai dưới dạng report mà bất kỳ ai (kể cả người không đọc code) cũng đọc hiểu và tự đối chiếu được với artifact JSON gốc.

### Cách triển khai

Ba quyết định thiết kế chính trong module này:

1. **Mọi check ghi `observed` là con số thật, không chỉ `true/false`.** Hàm `_make_check()` bắt buộc mọi lần gọi phải truyền `observed` (ví dụ số dòng vi phạm) và `expected` (điều kiện kỳ vọng dạng chuỗi). Lý do: một chữ `FAIL` trần trụi không cho biết mức độ hỏng nặng hay nhẹ — `summary_min_length` với `observed=7` trên tổng 49 dòng khác hẳn `observed=49`, dù cả hai đều FAIL như nhau.
2. **`age_days` không bao giờ bị `abs()` hoặc clamp.** Toàn bộ 58 bài trong dataset Crossref hiện tại có ngày xuất bản trong tương lai (`age_days` âm, từ -679 đến -116) vì nhà xuất bản gắn ngày issue sắp phát hành. `_freshness_check` chỉ đếm `age_days > threshold` là stale — nghĩa là giá trị âm (tương lai) luôn được tính là fresh. Nếu lấy `abs()` cho "gọn", check này sẽ báo sai toàn bộ dataset khoẻ mạnh là stale.
3. **`reporting.py` tuyệt đối không được crash.** Vì đây là bước cuối của pipeline, mọi truy cập dict trong `reporting.py` đều qua `_as_dict()`/`.get()` kèm giá trị mặc định, và mọi số liệu qua `_as_float()`/`_fmt_num()` xử lý được `None`, chuỗi không parse được, `NaN`, `inf`. Một report bị lỗi giữa chừng sẽ làm mất toàn bộ evidence của cả hai pipeline vừa chạy xong — rủi ro này lớn hơn nhiều so với chi phí viết defensive code.

### Input, output và contract

| Thành phần | Mô tả |
| --- | --- |
| Input | Cleaned DataFrame (từ `cleaning.py`) của baseline/corrupted/repaired; `Settings.freshness_threshold_days = 180` |
| Output | 6 file JSON quality/freshness trong `data/quality/`, 2 file Markdown trong `data/reports/` |
| Module phụ thuộc | Đọc đúng tên cột do `src/ingestion/cleaning.py` sinh ra (`paper_id`, `summary_chars`, `age_days`, `text_for_embedding`...) |
| Module sử dụng output | `pipelines/phase1.py` và `pipelines/corruption_flow.py` gọi `run_data_quality_checks`/`build_freshness_report` rồi truyền thẳng payload vào `generate_phase1_report`/`generate_corruption_report` |
| Điều kiện lỗi cần xử lý | Thiếu cột bắt buộc → `_missing_column_check` trả FAIL có lý do rõ ràng thay vì raise `KeyError`; payload rỗng truyền vào reporting → render `n/a`, không crash |

### Cách xác minh

```bash
python -m pytest tests/test_reporting.py tests/test_contract.py -q
```

- **Kết quả mong đợi:** mọi check trên baseline sạch phải PASS; corrupted phải FAIL đúng 4 check tương ứng 4 loại corruption chạm tới quality (không chạm `row_count_minimum`, `paper_id_not_null`, `title_not_null`, `text_for_embedding_not_empty`); report không crash với input rỗng.
- **Kết quả thực tế:** `baseline.json` 8/8 PASS (`success_rate=1.0`); `corrupted.json` 4/8 PASS, `failed_checks = [paper_id_unique, summary_not_empty, summary_min_length, freshness_within_threshold]`; `repaired.json` trở lại 8/8 PASS. `tests/test_reporting.py` 24/24 pass, bao gồm 2 test truyền `{}` cho cả 4 tham số của `generate_phase1_report`/`generate_corruption_report` mà không có exception nào được ném ra.
- **Artifact/log:** `data/quality/*.json`, `data/reports/phase1_report.md`, `data/reports/corruption_report.md`.

## 5. Một quyết định kỹ thuật quan trọng

- **Bối cảnh:** cần quyết định freshness check nên xử lý `age_days` âm (ngày xuất bản tương lai) như thế nào.
- **Các phương án đã cân nhắc:**
  1. `abs(age_days)` trước khi so `> threshold`, coi "cách xa hiện tại theo cả hai chiều" là dấu hiệu bất thường.
  2. Giữ nguyên dấu, chỉ `age_days > threshold` (dương, tức đã cũ) mới là stale; giá trị âm (tương lai) luôn fresh.
- **Phương án đã chọn:** phương án 2.
- **Lý do:** freshness về bản chất đo "dữ liệu có bị lạc hậu không", không đo "khoảng cách tuyệt đối tới hiện tại". Một bài báo có ngày xuất bản trong tương lai (do đặc thù đăng ký DOI của Crossref) không hề "lạc hậu" — nó chỉ đang chờ đúng issue phát hành. Dùng `abs()` sẽ biến 100% dataset hiện tại (toàn bộ 58 bài đều có `age_days` âm) thành stale một cách sai lệch, làm mất khả năng phân biệt dataset thật sự cũ với dataset khoẻ mạnh.
- **Bằng chứng quyết định phù hợp:** `freshness_report.json` của baseline báo `is_fresh=true` với `min_age_days=-679` (giá trị âm "lớn" nhất); sau khi `stale_dates` lùi 9 bản ghi 3 năm, `freshness_report_corrupted.json` mới chuyển `stale_rows=9`, `status=stale` — đúng chỉ những bản ghi thật sự bị đẩy quá ngưỡng 180 ngày mới bị đánh dấu, không đánh nhầm 58 bản ghi lành mạnh còn lại.

## 6. Một lỗi hoặc blocker đã xử lý

- **Triệu chứng/lỗi nguyên văn:** khi truyền một DataFrame thiếu cột `summary_chars` (ví dụ do một bước cleaning phía trước lỗi và bỏ sót cột) vào `run_data_quality_checks`, phiên bản đầu tiên của `_summary_min_length_check` gọi thẳng `df["summary_chars"]` và ném `KeyError: 'summary_chars'`, làm sập toàn bộ pipeline ngay tại bước quality thay vì báo lỗi có ý nghĩa.
- **Cách tái hiện:** gọi `run_data_quality_checks(df.drop(columns=["summary_chars"]), settings, "debug")`.
- **Nguyên nhân gốc:** các hàm check viết trực tiếp `df[column]` thay vì kiểm tra `column in df.columns` trước, giả định ngầm rằng schema đầu vào luôn đúng.
- **Cách xử lý:** tách riêng `_missing_column_check()` — mọi hàm check (`_not_null_check`, `_paper_id_unique_check`, `_summary_min_length_check`, `_freshness_check`) đều kiểm tra cột tồn tại trước, nếu thiếu thì trả về một check FAIL có `details` nêu rõ "Thiếu cột '...' trong dataframe — không thể kiểm tra" thay vì để exception lan lên tận `pipelines/phase1.py`.
- **Cách xác minh sau khi sửa:** gọi lại với DataFrame thiếu cột → nhận về payload JSON hợp lệ với đúng 1 check FAIL có lý do rõ ràng, các check khác vẫn chạy bình thường; không có traceback nào xuất hiện.
- **Điều học được:** một module observability mà tự sập khi gặp dữ liệu bất thường thì mất hết giá trị — nhiệm vụ của nó chính là *phát hiện* bất thường, không phải *giả định không có* bất thường.

## 7. Hiểu biết về luồng end-to-end

1. **Vị trí của observability trong pipeline:** `quality.py` và `reporting.py` là hai bước gần cuối, chạy sau khi `cleaning.py` (hoặc `corruption.py`) đã tạo ra DataFrame và sau khi `evaluate_pipeline` đã có metrics — chúng không tạo dữ liệu mới, chỉ **đo và trình bày** dữ liệu đã có.
2. **Vì sao quality và freshness phải tách biệt:** một dataset có thể pass toàn bộ 8 quality check (đủ cột, không trùng khoá, abstract đủ dài) mà vẫn hoàn toàn "vô dụng" vì nội dung đã cũ 3 năm — đây chính là trường hợp `stale_dates` trong kịch bản corruption: nó không chạm tới bất kỳ quality check nào về completeness/uniqueness, chỉ chạm đúng một mình `freshness_within_threshold`. Ngược lại `blank_summary` chỉ chạm quality, không chạm freshness. Gộp hai khái niệm vào một check duy nhất sẽ làm mất khả năng chẩn đoán chính xác loại sự cố.
3. **Vì sao dùng tên check cố định làm khoá so sánh:** `reporting.py::_format_quality_comparison` so hai quality report bằng cách map theo `check["check"]` (tên chuỗi) chứ không theo vị trí trong list. Nếu `_collect_checks()` đổi thứ tự hoặc đổi tên một check giữa các lần chạy, toàn bộ bảng so sánh corrupted/repaired trong `corruption_report.md` sẽ đọc sai — đây là lý do tên 8 check trong `quality.py` được coi là một phần của "hợp đồng" giữa các module, không được đổi tuỳ tiện.
4. **Cách report chứng minh repair thành công:** `generate_corruption_report` không tự viết câu "repair thành công" — nó tính `EXACT_TOL = 1e-9` rồi so từng metric baseline vs repaired; chỉ khi tất cả nằm trong sai số đó mới in ra "Repair phục hồi TUYỆT ĐỐI". Với quality, nó liệt kê chính xác check nào "Gãy khi corrupt → repair phục hồi" dựa theo `success` thật của hai file JSON. Nói cách khác, mọi câu kết luận trong report đều suy ra được ngược lại từ đúng những con số trong `data/quality/` và `data/results/`.

## 8. Phân tích kết quả

### Metrics chính (phần quality/freshness)

| Tín hiệu | Baseline | Corrupted | Repaired | Nhận xét của cá nhân |
| --- | --: | --: | --: | --- |
| Quality checks pass | 8/8 | 4/8 | 8/8 | Gãy đúng 4 check chạm bởi `duplicate_rows`, `blank_summary`, và gián tiếp `summary_min_length` |
| `freshness_within_threshold` | PASS (0 stale) | FAIL (9 stale) | PASS (0 stale) | Tăng/giảm khớp chính xác với thao tác `stale_dates` (9 bản ghi bị lùi 3 năm) |
| `stale_ratio` | 0.000 | 0.184 | 0.000 | 18.4% dataset corrupted bị đẩy quá ngưỡng 180 ngày — đủ lớn để một hệ thống freshness-monitoring thật sẽ cảnh báo |

### Kết luận từ số liệu

1. 4 check FAIL ở corrupted (`paper_id_unique`, `summary_not_empty`, `summary_min_length`, `freshness_within_threshold`) tương ứng đúng 1-1 với 4/6 loại corruption có chạm tới quality (`duplicate_rows`, `blank_summary` chạm cả `summary_not_empty` lẫn `summary_min_length`, `stale_dates`). Hai loại corruption còn lại (`drop_latest_records`, `inject_noise`, `truncate_title`) **không** làm FAIL bất kỳ quality check nào trong bộ 8 check hiện tại — đây là giới hạn thật của bộ check, không phải lỗi đo.
2. Repair đưa cả `success_rate` và `stale_ratio` về đúng baseline (1.000 và 0.000) — khớp với việc repair dựng lại dữ liệu từ raw records chứ không sửa lại dataset corrupted.

**Kết quả khác với kỳ vọng ban đầu:** tôi từng cho rằng `inject_noise` (chèn ký tự rác vào abstract) sẽ làm `summary_min_length` hoặc một check nào đó FAIL, nhưng thực tế bộ 8 check hiện tại **không phát hiện được** loại lỗi này — vì noise được *thêm vào* abstract nên `summary_chars` không hề giảm xuống dưới ngưỡng, thậm chí còn tăng. Kiểm tra `data/quality/corrupted.json`: `summary_min_length` FAIL chỉ vì `blank_summary` (7 dòng rỗng), không phải vì `inject_noise`. Đây là bằng chứng cụ thể cho một khoảng trống trong bộ check hiện tại (xem mục 9).

## 9. Điều học được và hướng cải thiện

### Ba điều quan trọng nhất

1. **Data quality:** một check chỉ hữu ích khi ghi lại *mức độ* vi phạm (`observed`), không chỉ trạng thái đạt/không đạt — nếu không, hai lần chạy đều "FAIL" như nhau dù mức độ hỏng khác hẳn nhau.
2. **Freshness ≠ quality:** đây là hai trục đo độc lập, cùng cần thiết nhưng không thay thế được nhau. Một bộ quality check hoàn hảo vẫn có thể bỏ lọt dữ liệu đã lỗi thời, và ngược lại.
3. **Reporting là lớp bằng chứng cuối cùng, phải chịu được dữ liệu bẩn nhất:** report chạy sau tất cả các bước khác, nên chính module này phải là module *ít giả định nhất* trong toàn bộ pipeline — nếu quality/evaluation có lỗi ở đâu đó, report vẫn phải in ra được đúng những gì nó nhận, kèm `n/a` ở chỗ thiếu, thay vì im lặng crash và xoá sạch bằng chứng của cả buổi chạy.

### Nếu có thêm thời gian

Bổ sung 1-2 check mới để bắt được `inject_noise` — ví dụ đo tỉ lệ ký tự không phải chữ/số/khoảng trắng trong `summary` (`non_alnum_ratio`), hoặc kiểm tra `text_for_embedding` không chứa ký tự điều khiển (`\x00`, chuỗi lặp bất thường như `###ERR###`). Cách đo cải thiện: chạy lại `run_data_quality_checks` trên đúng bản `papers_clean_corrupted.json` hiện có và xác nhận check mới chuyển sang FAIL đúng cho 6 bản ghi bị `inject_noise` (đã biết paper_id cụ thể từ `corruption_log.json`), trong khi baseline/repaired vẫn PASS.

## 10. Cam kết của thành viên

- [x] Nội dung báo cáo phản ánh đúng phần việc và mức hiểu của tôi về `quality.py`/`reporting.py`.
- [x] Tôi có thể giải thích luồng end-to-end, không chỉ module mình phụ trách.
- [x] Mọi kết luận về kết quả đều có artifact hoặc metric để đối chiếu (`data/quality/`, `data/reports/`).
- [x] Tôi không ghi "đã chạy thành công" cho phần chưa được kiểm chứng.
- [x] Báo cáo không chứa `.env`, API key, token hoặc secret.
- [x] Báo cáo này không phải bản sao nguyên văn của báo cáo thành viên khác trong nhóm.

**Họ và tên:** Hoàng Trọng Đại
**Ngày xác nhận:** 2026-08-06
