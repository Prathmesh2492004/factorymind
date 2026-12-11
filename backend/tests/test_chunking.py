from pathlib import Path

from app.knowledge.chunking import MAX_CHARS, chunk_markdown, parse_front_matter

KNOWLEDGE = Path(__file__).resolve().parents[1] / "knowledge"

SAMPLE = """---
title: "Test Manual"
doc_type: manual
machine_type: pump
---

> disclaimer that should not be indexed

# Test Manual

## Failure Modes

### Bearing wear
Vibration rises with spikes.

### Cavitation
Crackling noise.

## Safety
Apply LOTO.
"""


def test_front_matter():
    doc = parse_front_matter(SAMPLE)
    assert doc.meta == {"title": "Test Manual", "doc_type": "manual", "machine_type": "pump"}
    assert "doc_type" not in doc.body


def test_chunks_follow_headings_with_breadcrumbs():
    chunks = chunk_markdown(parse_front_matter(SAMPLE).body)
    assert [c.heading for c in chunks] == ["Failure Modes > Bearing wear", "Failure Modes > Cavitation", "Safety"]
    assert chunks[0].content == "Vibration rises with spikes."
    assert all("disclaimer" not in c.content for c in chunks)


def test_unwrap_joins_prose_but_keeps_lists_and_tables():
    from app.knowledge.chunking import unwrap

    text = "Symptoms: steady rise\nwith higher current.\n\n- item one\n- item two\n| a | b |\n|---|---|"
    assert unwrap(text) == "Symptoms: steady rise with higher current.\n\n- item one\n- item two\n| a | b |\n|---|---|"
    labelled = "Symptoms: hot\nmotor.\nCorrective action: clean\nthe fins."
    assert unwrap(labelled) == "Symptoms: hot motor.\nCorrective action: clean the fins."


def test_long_sections_are_split():
    body = "# T\n\n## Long\n\n" + "\n\n".join(["word " * 60] * 10)
    chunks = chunk_markdown(body)
    assert len(chunks) > 1
    assert all(len(c.content) <= MAX_CHARS for c in chunks)
    assert all(c.heading == "Long" for c in chunks)


def test_all_knowledge_files_parse():
    files = sorted(KNOWLEDGE.glob("*.md"))
    assert len(files) >= 9
    for path in files:
        doc = parse_front_matter(path.read_text(encoding="utf-8"))
        assert doc.meta.get("title"), path.name
        assert doc.meta.get("doc_type") in {"manual", "guide", "incident"}, path.name
        assert chunk_markdown(doc.body), path.name
