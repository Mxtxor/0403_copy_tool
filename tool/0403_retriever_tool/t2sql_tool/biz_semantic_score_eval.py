import argparse
import re
from pathlib import Path

from t2s.retriever import SchemaIngestConfig, SchemaIngester

"""
python t2sql_raw/biz_semantic_score_eval.py --limit 1
"""


def read_questions(path: Path) -> list[str]:
    questions: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        stripped = re.sub(r"^\d+\.\s*", "", stripped)
        questions.append(stripped)
    return questions


def build_biz_filter() -> dict:
    topic_filter = {
        "bool": {
            "should": [
                {"term": {"metadata.topic_nm.keyword": "비즈"}},
                {"match_phrase": {"metadata.topic_nm": "비즈"}},
                {"term": {"topic_nm.keyword": "비즈"}},
                {"match_phrase": {"topic_nm": "비즈"}},
            ],
            "minimum_should_match": 1,
        }
    }
    return {"bool": {"filter": [topic_filter]}}


def extract_biz_name(metadata: dict, page_content: str) -> str:
    for key in ("word_lgcl_nm", "prdt_grp_cd_nm"):
        value = metadata.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()

    fallback = (page_content or "").strip().replace("\n", " ")
    if not fallback:
        return "(이름 없음)"
    return fallback[:80]


def format_score(score) -> str:
    try:
        return f"{float(score):.6f}"
    except Exception:
        return str(score)


def search_biz_semantic(client: SchemaIngester, query: str, top_k: int) -> list[dict]:
    filter_query = build_biz_filter()
    results = client.glossary_client.similarity_search_with_score(
        query,
        k=top_k,
        search_type="painless_scripting",
        space_type="cosineSimilarity",
        pre_filter=filter_query,
    )

    rows: list[dict] = []
    for index, (doc, raw_score) in enumerate(results, start=1):
        normalized_doc, normalized_score = client.normalize_doc((doc, raw_score))
        rows.append(
            {
                "index": index,
                "name": extract_biz_name(normalized_doc.metadata, normalized_doc.page_content),
                "score": normalized_score,
            }
        )
    return rows


def write_report(output_path: Path, questions: list[str], all_rows: list[list[dict]]) -> None:
    lines: list[str] = ["# biz semantic score report", ""]

    for idx, question in enumerate(questions, start=1):
        lines.append(f"## Q{idx}")
        lines.append(f"- question: {question}")
        lines.append("")

        rows = all_rows[idx - 1]
        if not rows:
            lines.append("- no biz semantic results")
        else:
            for row in rows:
                lines.append(f"{row['index']}. name: {row['name']}")
                lines.append(f"   score: {format_score(row['score'])}")

        lines.append("")
        lines.append("---")
        lines.append("")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="비즈 semantic score 평가 스크립트")
    parser.add_argument(
        "--question-file",
        default="question/q.txt",
        help="질문 txt 파일 경로",
    )
    parser.add_argument(
        "--output-file",
        default="question/biz_semantic_score_report.txt",
        help="결과 txt 저장 경로",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=50,
        help="질문별로 저장할 상위 semantic 결과 개수",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="상위 n개 질문만 실행 (0이면 전체)",
    )
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[1]
    question_path = (root / args.question_file).resolve()
    output_path = (root / args.output_file).resolve()

    questions = read_questions(question_path)
    if args.limit > 0:
        questions = questions[: args.limit]

    client = SchemaIngester(SchemaIngestConfig())
    all_rows = [search_biz_semantic(client, question, args.top_k) for question in questions]

    write_report(output_path, questions, all_rows)
    print(f"done: {output_path}")


if __name__ == "__main__":
    main()
