# Agent Demo — cung mot cau hoi tren ba trang thai du lieu

*Sinh tu dong luc 2026-08-06T09:34:47.732336+00:00 boi `script/demo_agent.py`.*

LLM: `openai` / `gpt-4o-mini` · Embedding: `sentence-transformers/all-MiniLM-L6-v2` · top_k = 4

Agent la LangChain agent that voi hai tool `semantic_search_papers` va `lookup_paper`, chay tren dung collection Chroma cua tung trang thai. Cau hoi giu nguyen giua ba lan chay, chi co du lieu ben duoi thay doi.

---

## q001 — What is the main focus of 'Mind Reader Robot: an Arduino-Based Game'?

**Ground truth:** This paper presents the design and implementation of the Mind Reader Robot, an interactive Arduino-based game developed to make binary number concepts fun and engaging.

### Baseline (du lieu sach)

> The main focus of the paper titled "Mind Reader Robot: an Arduino-Based Game" is the design and implementation of an interactive game that teaches binary number concepts in a fun and engaging way. The game utilizes four sliding switches as binary input bits, which correspond to combinations of 0s and 1s (values 1–15) mapped to a predefined list of 15 food items displayed on an SSD1306 OLED screen. It also includes a buzzer for audio confirmation. The project demonstrates key embedded systems concepts such as binary arithmetic, digital I/O, I2C protocol, and debounce handling, and has been positively received by undergraduate engineering and polytechnic students.

*Top-4 doc retrieval: `10.26634/javr.4.1.1477`, `10.26634/javr.4.1.11309`, `10.22363/2687-0088-48905`, `10.1061/jupddm.upeng-6494`*

### Corrupted (du lieu bi lam hong)

> I couldn't find any specific information about the paper titled "Mind Reader Robot: an Arduino-Based Game" in the indexed corpus. It seems that this paper is not included in the available scholarly papers.

*Top-4 doc retrieval: `10.22363/2687-0088-48905`, `10.1061/jupddm.upeng-6494`, `10.64592/cpssg.2026.2`, `10.22363/2312-8143-2026-27-1-70-80`*

### Repaired (dung lai tu raw)

> The main focus of the paper titled "Mind Reader Robot: an Arduino-Based Game" is the design and implementation of an interactive game that teaches binary number concepts in a fun and engaging way. The game utilizes four sliding switches as binary input bits, which correspond to combinations of 0s and 1s (values 1–15) mapped to a predefined list of 15 food items displayed on an SSD1306 OLED screen. It also includes a buzzer for audio confirmation. The project demonstrates key embedded systems concepts such as binary arithmetic, digital I/O, I2C protocol, and debounce handling, and has been positively received by undergraduate engineering and polytechnic students.

*Top-4 doc retrieval: `10.26634/javr.4.1.1477`, `10.26634/javr.4.1.11309`, `10.22363/2687-0088-48905`, `10.1061/jupddm.upeng-6494`*

---

## q002 — Who authored the paper 'Mind Reader Robot: an Arduino-Based Game'?

**Ground truth:** sritmkiran

### Baseline (du lieu sach)

> The paper titled "Mind Reader Robot: an Arduino-Based Game" was authored by sritmkiran.

*Top-4 doc retrieval: `10.26634/javr.4.1.1477`, `10.26634/javr.4.1.11309`, `10.26634/javr.4.1.1116`, `10.22363/2687-0088-48905`*

### Corrupted (du lieu bi lam hong)

> I couldn't find a paper titled "Mind Reader Robot: an Arduino-Based Game" in the indexed corpus.

*Top-4 doc retrieval: `10.22363/2687-0088-48905`, `10.64592/cpssg.2026.2`, `10.1061/jupddm.upeng-6494`, `10.22363/2312-8143-2026-27-1-70-80`*

### Repaired (dung lai tu raw)

> The paper titled "Mind Reader Robot: an Arduino-Based Game" was authored by sritmkiran.

*Top-4 doc retrieval: `10.26634/javr.4.1.1477`, `10.26634/javr.4.1.11309`, `10.26634/javr.4.1.1116`, `10.22363/2687-0088-48905`*

---

## Doc ket qua nay the nao

Neu cau tra loi o cot corrupted lech khoi ground truth trong khi baseline va repaired van dung, thi do chinh la bang chung truc quan cho ket luan cua `data/reports/corruption_report.md`: chat luong du lieu chan tren chat luong cau tra loi, va repair tu nguon raw keo lai duoc chat luong do.
