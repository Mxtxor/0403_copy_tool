import argparse
import json
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.prompts import ChatPromptTemplate

from t2s.prompt import PROMPT_ENTRY, PROMPT_GLOSSARY, PROMPT_GUARDRAIL, PROMPT_ROUTER, PROMPT_SQL_GENERATE
from t2s.retriever import (
    SchemaIngestConfig,
    SchemaIngester,
    glossary_biz_retriever_tool,
    glossary_new_account_code_value_retriever_tool,
    glossary_new_account_term_retriever_tool,
    schema_retriever_tool,
)
from t2s.topic_decision_graph import _extract_glossary_json
from utils import load_aws

"""
python t2sql_raw/agent_ab_compare.py --limit 1
"""

DEFAULT_USER_TOPIC = "신규계정"
EXPECTED_GLOSSARY_KEYS = {"resolved", "ambiguous", "unresolved", "rewritten_query"}
EXPECTED_ROUTER_KEYS = {"decision", "reason"}

TOBE_COMPARE_SYSTEM_PROMPT = """
너는 Text-to-SQL 사전 분석을 수행하는 React agent다.

목표:
- 사용자 질문과 관련된 비즈니스 용어, 신규계정 표준용어, 신규계정 코드/값, 스키마를 tool로 확인한다.
- 필요한 경우 tool을 재호출해 근거를 보강한다.
- 최종적으로 glossary 판단과 router 판단만 JSON으로 정리한다.

tool 사용 규칙:
1. `glossary_biz_retriever_tool`
   - 비즈 용어 검색용이다.
   - 초기 glossary 탐색 시 가장 먼저 검토한다.
2. `glossary_new_account_term_retriever_tool`
   - 신규계정 표준용어 topic_nm, value 미존재 문서 검색용이다.
   - 초기 glossary 탐색 시 두 번째로 검토한다.
3. `glossary_new_account_code_value_retriever_tool`
   - 신규계정 코드/값 topic_nm, value 존재 문서 검색용이다.
   - 초기 glossary 탐색 시 세 번째로 검토한다.
4. `schema_retriever_tool`
   - 실제 테이블, 컬럼, 기간 필드, 집계 기준 확인용이다.

작업 절차:
- glossary 의미 파악이 필요하면 초기 탐색에서 1 -> 2 -> 3 tool 순서를 기본값으로 사용한다.
- 컬럼, 테이블, 날짜 필드, 집계 기준이 필요하면 `schema_retriever_tool`을 호출한다.
- unresolved 또는 ambiguous가 남아 있으면 필요한 tool을 추가 재호출해도 된다.
- 다만 동일한 query를 의미 없이 반복 호출하지 말고, 무엇을 보강하려는지 분명할 때만 재호출한다.
- 질문과 무관한 근거는 최종 답변에서 제외한다.

최종 답변 규칙:
- 반드시 아래 두 블록만 출력한다.
- 블록 밖의 추가 설명은 금지한다.

[glossary]
```json
{
  "resolved": [
    "검색 결과를 바탕으로 확정적으로 특정할 수 있는 테이블명, 컬럼명, 용어 등을 항목별로 나열"
  ],
  "ambiguous": [
    "여러 후보가 존재하거나 해석의 여지가 있어 단정 짓기 어려운 항목과 그 이유를 나열"
  ],
  "unresolved": [
    "검색 결과에서 전혀 근거를 찾지 못하였거나 완전히 미정인 항목을 나열"
  ],
  "rewritten_query": "사용자의 원래 질문을 검색 결과와 맥락을 반영하여 더 명확하게 재작성한 쿼리 문자열"
}
```

[router]
```json
{
  "decision": [
    "SQL", "CLARI", "NO" 셋 중하나 선택
  ],
  "reason": [
    "이유 출력"
  ]
}
```
"""


@dataclass
class EvalResult:
    glossary_json: Dict
    router_json: Dict
    note: str = ""
    sql: str = ""


def _read_questions(path: Path) -> List[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    questions: List[str] = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        stripped = re.sub(r"^\d+\.\s*", "", stripped)
        questions.append(stripped)

    return questions


def _empty_glossary_json() -> Dict:
    return {
        "resolved": [],
        "ambiguous": [],
        "unresolved": [],
        "rewritten_query": "",
    }


def _router_json(decision: str, reason: str) -> Dict:
    return {
        "decision": [decision],
        "reason": [reason],
    }


def _append_note(note: str, extra: str) -> str:
    if not extra:
        return note
    if not note:
        return extra
    return f"{note} / {extra}"


def _to_text(content) -> str:
    if isinstance(content, str):
        return content

    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(item.get("text", ""))
            else:
                parts.append(str(item))
        return "\n".join(parts).strip()

    try:
        return json.dumps(content, ensure_ascii=False, indent=2)
    except TypeError:
        return str(content)


def _validate_glossary_json(data: Dict) -> bool:
    return isinstance(data, dict) and set(data.keys()) == EXPECTED_GLOSSARY_KEYS


def _validate_router_json(data: Dict) -> bool:
    return isinstance(data, dict) and set(data.keys()) == EXPECTED_ROUTER_KEYS


def _extract_fenced_json(text: str) -> Dict | None:
    fenced_match = re.search(r"```json\s*(.*?)\s*```", text, re.DOTALL)
    if not fenced_match:
        return None

    try:
        return json.loads(fenced_match.group(1))
    except json.JSONDecodeError:
        return None


def _extract_labeled_json(text: str, label: str) -> Dict | None:
    pattern = rf"\[{re.escape(label)}\]\s*```json\s*(.*?)\s*```"
    match = re.search(pattern, text, re.DOTALL | re.IGNORECASE)
    if not match:
        return None

    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError:
        return None


def _router_decision_value(router_json: Dict) -> str:
    decision = router_json.get("decision")
    if isinstance(decision, list):
        return str(decision[0]).strip() if decision else ""
    return str(decision).strip()


def _invoke_prompt(llm, template: str, **kwargs) -> str:
    chain = ChatPromptTemplate.from_template(template) | llm
    response = chain.invoke(kwargs)
    return _to_text(response.content).strip()


def _build_tobe_agent(llm):
    return create_agent(
        model=llm,
        tools=[
            glossary_biz_retriever_tool,
            glossary_new_account_term_retriever_tool,
            glossary_new_account_code_value_retriever_tool,
            schema_retriever_tool,
        ],
        system_prompt=TOBE_COMPARE_SYSTEM_PROMPT,
    )


def _maybe_generate_sql(llm, question: str, glossary_refine: str, router_json: Dict) -> str:
    if _router_decision_value(router_json) != "SQL":
        return ""

    client = SchemaIngester(SchemaIngestConfig())
    relevant_schema = client.relevant_topic(question)
    relevant_fewshot = client.relevant_fewshot(question)
    return _invoke_prompt(
        llm,
        PROMPT_SQL_GENERATE,
        messages=question,
        glossary_refine=glossary_refine,
        relevant_messages=relevant_schema,
        relevant_fewshot=relevant_fewshot,
    )


def _get_final_ai_text(messages) -> str:
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and not (getattr(msg, "tool_calls", None) or []):
            return _to_text(msg.content).strip()
    return ""


def run_as_is(question: str, llm) -> EvalResult:
    client = SchemaIngester(SchemaIngestConfig())

    guardrail_response = _invoke_prompt(llm, PROMPT_GUARDRAIL, messages=question)
    if guardrail_response.strip().upper() != "YES":
        return EvalResult(
            glossary_json=_empty_glossary_json(),
            router_json=_router_json("NO", "guardrail returned NO"),
        )

    relevant_topic = client.relevant_topic(question)
    topic_response = _invoke_prompt(
        llm,
        PROMPT_ENTRY,
        messages=question,
        relevant_documents=relevant_topic,
    ).strip()

    if topic_response != DEFAULT_USER_TOPIC:
        return EvalResult(
            glossary_json=_empty_glossary_json(),
            router_json=_router_json("NO", "topic mismatch"),
            note="topic mismatch로 glossary 단계 미진입",
        )

    glossary_ctx = client.relevant_glossary(question)
    glossary_raw = _invoke_prompt(
        llm,
        PROMPT_GLOSSARY,
        messages=question,
        glossary_description=glossary_ctx,
    )

    note = ""
    glossary_json = _extract_glossary_json(glossary_raw)
    if not _validate_glossary_json(glossary_json):
        glossary_json = _empty_glossary_json()
        note = _append_note(note, "AS-IS glossary strict json parsing failed")

    router_raw = _invoke_prompt(
        llm,
        PROMPT_ROUTER,
        question=question,
        rag_result=glossary_raw,
        user_feedback="",
    )
    router_json = _extract_fenced_json(router_raw)
    if not _validate_router_json(router_json):
        router_json = _router_json("CLARI", "strict json parsing failed")
        note = _append_note(note, "AS-IS router strict json parsing failed")

    if _router_decision_value(router_json) == "CLARI":
        note = _append_note(note, "CLARI에서 중단")

    generated_sql = _maybe_generate_sql(llm, question, glossary_raw, router_json)

    return EvalResult(
        glossary_json=glossary_json,
        router_json=router_json,
        note=note,
        sql=generated_sql,
    )


def run_to_be(question: str, llm, react_agent) -> EvalResult:
    response = react_agent.invoke(
        {
            "messages": [
                HumanMessage(content=question),
            ]
        },
        config={
            "configurable": {
                "thread_id": f"agent_ab_compare_{uuid.uuid4().hex[:8]}"
            }
        },
    )

    final_text = _get_final_ai_text(response.get("messages", []))
    note = ""

    glossary_json = _extract_labeled_json(final_text, "glossary")
    if not _validate_glossary_json(glossary_json):
        glossary_json = _empty_glossary_json()
        note = _append_note(note, "TO-BE glossary strict json parsing failed")

    router_json = _extract_labeled_json(final_text, "router")
    if not _validate_router_json(router_json):
        router_json = _router_json("CLARI", "strict json parsing failed")
        note = _append_note(note, "TO-BE router strict json parsing failed")

    generated_sql = _maybe_generate_sql(
        llm,
        question,
        json.dumps(glossary_json, ensure_ascii=False, indent=2),
        router_json,
    )

    return EvalResult(
        glossary_json=glossary_json,
        router_json=router_json,
        note=note,
        sql=generated_sql,
    )


def write_report(output_path: Path, questions: List[str], as_is: List[EvalResult], to_be: List[EvalResult]):
    lines: List[str] = []
    lines.append("# agent.py vs agent copy.py 비교 결과")
    lines.append("")

    for idx, question in enumerate(questions, start=1):
        lines.append(f"## Q{idx}")
        lines.append(f"- question: {question}")
        lines.append("")
        lines.append("### AS-IS")
        if as_is[idx - 1].note:
            lines.append(f"- note: {as_is[idx - 1].note}")
        lines.append("[glossary]")
        lines.append("```json")
        lines.append(json.dumps(as_is[idx - 1].glossary_json, ensure_ascii=False, indent=2))
        lines.append("```")
        lines.append("[router]")
        lines.append("```json")
        lines.append(json.dumps(as_is[idx - 1].router_json, ensure_ascii=False, indent=2))
        lines.append("```")
        if as_is[idx - 1].sql:
            lines.append("[sql]")
            lines.append("```sql")
            lines.append(as_is[idx - 1].sql)
            lines.append("```")
        lines.append("")
        lines.append("### TO-BE")
        if to_be[idx - 1].note:
            lines.append(f"- note: {to_be[idx - 1].note}")
        lines.append("[glossary]")
        lines.append("```json")
        lines.append(json.dumps(to_be[idx - 1].glossary_json, ensure_ascii=False, indent=2))
        lines.append("```")
        lines.append("[router]")
        lines.append("```json")
        lines.append(json.dumps(to_be[idx - 1].router_json, ensure_ascii=False, indent=2))
        lines.append("```")
        if to_be[idx - 1].sql:
            lines.append("[sql]")
            lines.append("```sql")
            lines.append(to_be[idx - 1].sql)
            lines.append("```")
        lines.append("\n---\n")

    output_path.write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="agent.py vs agent copy.py 자동 비교 실행")
    parser.add_argument(
        "--question-file",
        default="question/q.txt",
        help="질문 txt 파일 경로",
    )
    parser.add_argument(
        "--output-file",
        default="question/agent_as_is_vs_to_be_compare.txt",
        help="비교 결과 txt 저장 경로",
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

    questions = _read_questions(question_path)
    if args.limit > 0:
        questions = questions[: args.limit]

    llm = load_aws()
    react_agent = _build_tobe_agent(llm)

    as_is_results: List[EvalResult] = []
    to_be_results: List[EvalResult] = []

    for question in questions:
        as_is_results.append(run_as_is(question, llm))
        to_be_results.append(run_to_be(question, llm, react_agent))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    write_report(output_path, questions, as_is_results, to_be_results)
    print(f"done: {output_path}")


if __name__ == "__main__":
    main()
