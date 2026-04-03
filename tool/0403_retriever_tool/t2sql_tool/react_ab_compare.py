import argparse
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnablePassthrough
from operator import itemgetter

from t2s.prompt import PROMPT_GLOSSARY, PROMPT_ROUTER, PROMPT_SQL_GENERATE
from t2s.retriever import (
    SchemaIngestConfig,
    SchemaIngester,
    glossary_retriever_tool,
    schema_retriever_tool,
)
from t2s.topic_decision_graph import _extract_glossary_json
from utils import load_aws


@dataclass
class EvalResult:
    glossary_json: Dict
    router_json: Dict
    glossary_raw: str
    sql: str = ""
    tool_calls_total: int = 0
    glossary_tool_calls: int = 0
    schema_tool_calls: int = 0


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


def _parse_router_json(text: str) -> Dict:
    clean_text = text
    fenced_match = re.search(r"```json\s*(.*?)\s*```", text, re.DOTALL)
    if fenced_match:
        clean_text = fenced_match.group(1)
    else:
        clean_text = text.replace("```json", "").replace("```", "").strip()

    try:
        parsed = json.loads(clean_text)
        if isinstance(parsed.get("decision"), list):
            parsed["decision"] = parsed["decision"][0] if parsed["decision"] else "CLARI"
        if isinstance(parsed.get("reason"), list):
            parsed["reason"] = parsed["reason"][0] if parsed["reason"] else ""
        return parsed
    except Exception:
        return {"decision": "CLARI", "reason": "router json parsing failed"}


def _with_alias_keys(glossary_json: Dict) -> Dict:
    copied = dict(glossary_json)

    # canonical key로 정규화 (중복 alias 키 제거)
    if "rewrite_query" in copied and "rewritten_query" not in copied:
        copied["rewritten_query"] = copied["rewrite_query"]
    if "ambigous" in copied and "ambiguous" not in copied:
        copied["ambiguous"] = copied["ambigous"]

    copied.pop("rewrite_query", None)
    copied.pop("ambigous", None)
    return copied


def _build_glossary_chain(llm):
    prompt = ChatPromptTemplate.from_template(PROMPT_GLOSSARY)
    return ({
        "glossary_description": RunnablePassthrough() | itemgetter("glossary_description"),
        "messages": RunnablePassthrough() | itemgetter("messages"),
    } | prompt | llm)


def _build_router_chain(llm):
    prompt = ChatPromptTemplate.from_template(PROMPT_ROUTER)
    return ({
        "question": RunnablePassthrough() | itemgetter("question"),
        "rag_result": RunnablePassthrough() | itemgetter("rag_result"),
        "user_feedback": RunnablePassthrough() | itemgetter("user_feedback"),
    } | prompt | llm)


def _build_sql_chain(llm):
    prompt = ChatPromptTemplate.from_template(PROMPT_SQL_GENERATE)
    return ({
        "messages": RunnablePassthrough() | itemgetter("messages"),
        "glossary_refine": RunnablePassthrough() | itemgetter("glossary_refine"),
        "relevant_messages": RunnablePassthrough() | itemgetter("relevant_messages"),
        "relevant_fewshot": RunnablePassthrough() | itemgetter("relevant_fewshot"),
    } | prompt | llm)


def _maybe_generate_sql(llm, question: str, glossary_raw: str, router_json: Dict) -> str:
    if router_json.get("decision") != "SQL":
        return ""

    client = SchemaIngester(SchemaIngestConfig())
    relevant_schema = client.relevant_topic(question)
    relevant_fewshot = client.relevant_fewshot(question)
    response = _build_sql_chain(llm).invoke(
        {
            "messages": question,
            "glossary_refine": glossary_raw,
            "relevant_messages": relevant_schema,
            "relevant_fewshot": relevant_fewshot,
        }
    )
    return response.content.strip()


def run_as_is(question: str, llm) -> EvalResult:
    client = SchemaIngester(SchemaIngestConfig())
    glossary_ctx = client.relevant_glossary(question)
    schema_ctx = client.relevant_schema(question)
    merged_ctx = f"[GLOSSARY]\n{glossary_ctx}\n\n[SCHEMA]\n{schema_ctx}"

    glossary_response = _build_glossary_chain(llm).invoke(
        {"glossary_description": merged_ctx, "messages": question}
    )
    glossary_json = _with_alias_keys(_extract_glossary_json(glossary_response.content))

    router_response = _build_router_chain(llm).invoke(
        {
            "question": question,
            "rag_result": glossary_response.content,
            "user_feedback": "",
        }
    )
    router_json = _parse_router_json(router_response.content)
    generated_sql = _maybe_generate_sql(llm, question, glossary_response.content, router_json)

    return EvalResult(
        glossary_json=glossary_json,
        router_json=router_json,
        glossary_raw=glossary_response.content,
        sql=generated_sql,
    )


def _run_react_once(react_agent, query: str, mode: str) -> Tuple[str, str, int, int]:
    if mode == "glossary_only":
        directive = (
            "아래 query 기준으로 glossary_retriever_tool만 정확히 1회 호출하고 종료해. "
            "다른 tool은 호출하지 마."
        )
    elif mode == "schema_only":
        directive = (
            "아래 query 기준으로 schema_retriever_tool만 정확히 1회 호출하고 종료해. "
            "다른 tool은 호출하지 마."
        )
    else:
        directive = (
            "아래 query 기준으로 mode에 맞는 tool을 정확히 1회만 호출하고 종료해. "
            "추가 tool 호출은 금지해."
        )

    response = react_agent.invoke(
        {"messages": [("human", f"{directive}\n\nquery: {query}")]}
    )
    messages = response.get("messages", [])

    latest_glossary = ""
    latest_schema = ""
    glossary_calls = 0
    schema_calls = 0

    for msg in messages:
        if isinstance(msg, ToolMessage):
            tool_name = getattr(msg, "name", "") or ""
            if "glossary_retriever_tool" in tool_name:
                glossary_calls += 1
                latest_glossary = msg.content
            elif "schema_retriever_tool" in tool_name:
                schema_calls += 1
                latest_schema = msg.content
        elif isinstance(msg, AIMessage):
            continue

    return latest_glossary, latest_schema, glossary_calls, schema_calls


def _should_retry(
    llm, question: str, glossary_json: Dict, remaining_tool_budget: int
) -> Tuple[bool, str, str]:
    if remaining_tool_budget <= 0:
        return False, question, "glossary"

    judge_prompt = ChatPromptTemplate.from_template(
        """
너는 retriever 재호출 여부를 판단하는 evaluator야.

질문:
{question}

현재 glossary json:
{glossary_json}

규칙:
- unresolved 또는 ambiguous가 남아 있고, retriever 재호출로 줄어들 가능성이 있으면 recall=true
- 그렇지 않으면 recall=false
- recall=true일 때는 이번 1회 재호출에서 더 효과적인 tool 하나를 골라 tool에 넣어라.
- tool 값은 glossary 또는 schema 둘 중 하나만 허용.
- output은 반드시 JSON으로만

출력:
{{
  "recall": true/false,
  "query": "재호출에 사용할 query",
  "tool": "glossary 또는 schema"
}}
"""
    )
    response = (judge_prompt | llm).invoke(
        {"question": question, "glossary_json": json.dumps(glossary_json, ensure_ascii=False)}
    )

    try:
        parsed = json.loads(response.content.replace("```json", "").replace("```", "").strip())
        recall = bool(parsed.get("recall", False))
        query = parsed.get("query") or question
        tool_choice = parsed.get("tool") if parsed.get("tool") in {"glossary", "schema"} else "glossary"
        return recall, query, tool_choice
    except Exception:
        return False, question, "glossary"


def run_to_be(question: str, llm) -> EvalResult:
    react_agent = create_agent(
        model=llm,
        tools=[glossary_retriever_tool, schema_retriever_tool],
    )

    glossary_ctx = ""
    schema_ctx = ""

    g_ctx, _, init_g_calls, init_s_calls = _run_react_once(react_agent, question, mode="glossary_only")
    _, s_ctx, init_g2_calls, init_s2_calls = _run_react_once(react_agent, question, mode="schema_only")
    total_glossary_calls = init_g_calls + init_g2_calls
    total_schema_calls = init_s_calls + init_s2_calls
    if g_ctx:
        glossary_ctx = g_ctx
    if s_ctx:
        schema_ctx = s_ctx

    current_query = question
    remaining_tool_budget = 3
    final_glossary_json: Dict = {}
    final_glossary_raw = ""

    while True:
        merged_ctx = f"[GLOSSARY]\n{glossary_ctx}\n\n[SCHEMA]\n{schema_ctx}"
        glossary_response = _build_glossary_chain(llm).invoke(
            {"glossary_description": merged_ctx, "messages": current_query}
        )
        final_glossary_raw = glossary_response.content
        final_glossary_json = _with_alias_keys(_extract_glossary_json(glossary_response.content))

        should_retry, next_query, tool_choice = _should_retry(
            llm, current_query, final_glossary_json, remaining_tool_budget
        )
        if not should_retry:
            break

        mode = "glossary_only" if tool_choice == "glossary" else "schema_only"
        rg, rs, g_calls, s_calls = _run_react_once(react_agent, next_query, mode=mode)
        total_glossary_calls += g_calls
        total_schema_calls += s_calls
        consumed = g_calls + s_calls
        if consumed <= 0:
            break

        remaining_tool_budget -= min(consumed, remaining_tool_budget)
        used_idx = 3 - remaining_tool_budget
        if rg:
            glossary_ctx = f"{glossary_ctx}\n\n[RECALL_{used_idx}]\n{rg}".strip()
        if rs:
            schema_ctx = f"{schema_ctx}\n\n[RECALL_{used_idx}]\n{rs}".strip()
        current_query = next_query

    router_response = _build_router_chain(llm).invoke(
        {
            "question": current_query,
            "rag_result": final_glossary_raw,
            "user_feedback": "",
        }
    )
    router_json = _parse_router_json(router_response.content)
    generated_sql = _maybe_generate_sql(llm, current_query, final_glossary_raw, router_json)

    return EvalResult(
        glossary_json=final_glossary_json,
        router_json=router_json,
        glossary_raw=final_glossary_raw,
        sql=generated_sql,
        tool_calls_total=total_glossary_calls + total_schema_calls,
        glossary_tool_calls=total_glossary_calls,
        schema_tool_calls=total_schema_calls,
    )


def write_report(output_path: Path, questions: List[str], as_is: List[EvalResult], to_be: List[EvalResult]):
    lines: List[str] = []
    lines.append("# AS-IS vs TO-BE 비교 결과")
    lines.append("")

    for idx, question in enumerate(questions, start=1):
        lines.append(f"## Q{idx}")
        lines.append(f"- question: {question}")
        lines.append("")
        lines.append("### AS-IS")
        lines.append("glossary_json:")
        lines.append(json.dumps(as_is[idx - 1].glossary_json, ensure_ascii=False, indent=2))
        lines.append("")
        lines.append("router_json:")
        lines.append(json.dumps(as_is[idx - 1].router_json, ensure_ascii=False, indent=2))
        if as_is[idx - 1].sql:
            lines.append("")
            lines.append("generated_sql:")
            lines.append(as_is[idx - 1].sql)
        lines.append("")
        lines.append("### TO-BE")
        lines.append("glossary_json:")
        lines.append(json.dumps(to_be[idx - 1].glossary_json, ensure_ascii=False, indent=2))
        lines.append("")
        lines.append("router_json:")
        lines.append(json.dumps(to_be[idx - 1].router_json, ensure_ascii=False, indent=2))
        lines.append("")
        lines.append("tool_calls:")
        lines.append(
            json.dumps(
                {
                    "total": to_be[idx - 1].tool_calls_total,
                    "glossary_retriever_tool": to_be[idx - 1].glossary_tool_calls,
                    "schema_retriever_tool": to_be[idx - 1].schema_tool_calls,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        if to_be[idx - 1].sql:
            lines.append("")
            lines.append("generated_sql:")
            lines.append(to_be[idx - 1].sql)
        lines.append("\n---\n")

    output_path.write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="AS-IS/TO-BE glossary-router 비교 실행")
    parser.add_argument(
        "--question-file",
        default="question/q.txt",
        help="질문 세트 파일 경로",
    )
    parser.add_argument(
        "--output-file",
        default="question/as_is_to_be_compare.txt",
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

    as_is_results: List[EvalResult] = []
    to_be_results: List[EvalResult] = []

    for q in questions:
        as_is_results.append(run_as_is(q, llm))
        to_be_results.append(run_to_be(q, llm))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    write_report(output_path, questions, as_is_results, to_be_results)
    print(f"done: {output_path}")


if __name__ == "__main__":
    main()
