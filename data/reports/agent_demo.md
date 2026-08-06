# Agent Demo — cung mot cau hoi tren ba trang thai du lieu

*Sinh tu dong luc 2026-08-06T08:37:17.527642+00:00 boi `script/demo_agent.py`.*

LLM: `openai` / `gpt-4o-mini` · Embedding: `sentence-transformers/all-MiniLM-L6-v2` · top_k = 4

Agent la LangChain agent that voi hai tool `semantic_search_papers` va `lookup_paper`, chay tren dung collection Chroma cua tung trang thai. Cau hoi giu nguyen giua ba lan chay, chi co du lieu ben duoi thay doi.

---

## q001 — What is the main focus of 'Mind Reader Robot: an Arduino-Based Game'?

**Ground truth:** This paper presents the design and implementation of the Mind Reader Robot, an interactive Arduino-based game developed to make binary number concepts fun and engaging.

### Baseline (du lieu sach)

> The main focus of the paper titled "Mind Reader Robot: an Arduino-Based Game" is the design and implementation of an interactive game that teaches binary number concepts in a fun and engaging way. The game utilizes four sliding switches as binary input bits, which correspond to a predefined list of food items displayed on an OLED screen. It incorporates core embedded systems concepts such as binary arithmetic, digital I/O, and the I2C protocol. The project was tested for accuracy and response latency and received positive feedback from students during demonstrations.

*Top-4 doc retrieval: `10.26634/javr.4.1.1477`, `10.26634/javr.4.1.11309`, `10.22363/2687-0088-48905`, `10.1061/jupddm.upeng-6494`*

### Corrupted (du lieu bi lam hong)

> I couldn't find any specific information about a paper titled "Mind Reader Robot: an Arduino-Based Game" in the indexed corpus. It seems that this particular topic is not covered in the available scholarly papers.

*Top-4 doc retrieval: `10.22363/2687-0088-48905`, `10.1061/jupddm.upeng-6494`, `10.64592/cpssg.2026.2`, `10.22363/2312-8143-2026-27-1-70-80`*

### Repaired (dung lai tu raw)

> The main focus of the paper titled "Mind Reader Robot: an Arduino-Based Game" is the design and implementation of an interactive game that teaches binary number concepts in a fun and engaging way. The game utilizes an Arduino platform and incorporates four sliding switches as binary input bits, which map combinations of 0s and 1s to a predefined list of food items displayed on an OLED screen. The project demonstrates key embedded systems concepts such as binary arithmetic, digital I/O, and I2C protocol, and it has been positively received by students during demonstrations and exhibitions.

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

## q003 — What is the main focus of 'Designing a Vocational Education Management Model in the Marginalized Areas of Tehran'?

**Ground truth:** The present study aimed to design a vocational education management model for the marginalized areas of Tehran by identifying its causal conditions, contextual factors, intervening conditions, strategies, and consequences.

### Baseline (du lieu sach)

> The main focus of the paper titled "Designing a Vocational Education Management Model in the Marginalized Areas of Tehran" is to develop a vocational education management model specifically tailored for marginalized areas in Tehran. The study identifies various factors influencing vocational education, including causal conditions like poverty and educational inequality, and proposes strategies to enhance vocational education as a means of social empowerment and educational equity. The research employs a qualitative methodology, involving interviews with experts and educational managers, to analyze the conditions and strategies necessary for improving vocational education in these communities. The findings suggest that effective vocational education management can lead to reduced dropout rates, increased motivation, and improved employability among students, ultimately fostering stronger connections between schools and local communities.

*Top-4 doc retrieval: `10.61838/jtesd.399`, `10.61838/kman.ijes.1520`, `10.15294/jvce.v11i2.45302`, `10.62523/aksarashofa.6`*

### Corrupted (du lieu bi lam hong)

> The main focus of the paper titled "Designing a Vocational Education Management Model in the Marginalized Areas of Tehran" is to develop a vocational education management model specifically tailored for marginalized areas in Tehran. The study identifies various factors influencing vocational education, including causal conditions (like poverty and educational inequality), contextual factors (such as human capital and management style), and intervening conditions (like educational policy quality). 

The research employs a qualitative methodology based on grounded theory and involves interviews with experts and educational managers. The findings suggest that the model comprises six major dimensions and emphasizes vocational education as a pathway to academic success and social empowerment. Key strategies proposed include social participation, human-centered management, and localized vocational training, aimed at improving educational equity and enhancing students' future opportunities.

*Top-4 doc retrieval: `10.61838/jtesd.399`, `10.35429/jet.2026.10.21.3.1.6`, `10.15294/jvce.v11i2.45302`, `10.15294/jvce.v11i2.45302`*

### Repaired (dung lai tu raw)

> The main focus of the paper titled "Designing a Vocational Education Management Model in the Marginalized Areas of Tehran" is to develop a vocational education management model specifically tailored for marginalized areas in Tehran. The study identifies various factors influencing vocational education, including causal conditions like poverty and educational inequality, and proposes strategies to enhance vocational education as a means of social empowerment and educational equity. The research employs qualitative methods, involving interviews with experts and educational managers, to analyze the conditions and strategies necessary for improving vocational education in these communities. The findings suggest that effective vocational education management can lead to reduced dropout rates, increased motivation, and improved employability among students, thereby strengthening social capital and trust within marginalized communities.

*Top-4 doc retrieval: `10.61838/jtesd.399`, `10.61838/kman.ijes.1520`, `10.15294/jvce.v11i2.45302`, `10.62523/aksarashofa.6`*

---

## q004 — When was 'Designing a Vocational Education Management Model in the Marginalized Areas of Tehran' published on the record?

**Ground truth:** 2027-01-01

### Baseline (du lieu sach)

> The paper titled "Designing a Vocational Education Management Model in the Marginalized Areas of Tehran" was published on January 1, 2027.

*Top-4 doc retrieval: `10.61838/jtesd.399`, `10.61838/kman.ijes.1520`, `10.15294/jvce.v11i2.45302`, `10.61838/jhrlp.268`*

### Corrupted (du lieu bi lam hong)

> The paper titled "Designing a Vocational Education Management Model in the Marginalized Areas of Tehran" was published on January 1, 2024.

*Top-4 doc retrieval: `10.61838/jtesd.399`, `10.15294/jvce.v11i2.45302`, `10.15294/jvce.v11i2.45302`, `10.62523/aksarashofa.6`*

### Repaired (dung lai tu raw)

> The paper titled "Designing a Vocational Education Management Model in the Marginalized Areas of Tehran" was published on January 1, 2027.

*Top-4 doc retrieval: `10.61838/jtesd.399`, `10.61838/kman.ijes.1520`, `10.15294/jvce.v11i2.45302`, `10.61838/jhrlp.268`*

---

## Doc ket qua nay the nao

Neu cau tra loi o cot corrupted lech khoi ground truth trong khi baseline va repaired van dung, thi do chinh la bang chung truc quan cho ket luan cua `data/reports/corruption_report.md`: chat luong du lieu chan tren chat luong cau tra loi, va repair tu nguon raw keo lai duoc chat luong do.
