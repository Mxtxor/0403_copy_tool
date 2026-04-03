import argparse
import json
import uuid

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from t2s.retriever import (
    glossary_biz_retriever_tool,
    glossary_new_account_code_value_retriever_tool,
    glossary_new_account_term_retriever_tool,
    schema_retriever_tool,
)
from utils import load_aws


REACT_AGENT_SYSTEM_PROMPT = """
너는 Text-to-SQL 사전 분석을 수행하는 React agent다.

목표:
- 사용자 질문과 관련된 비즈니스 용어, 신규계정 표준용어, 신규계정 코드/값, 스키마를 tool로 확인한다.
- 필요한 경우 tool을 재호출해 근거를 보강한다.
- 최종적으로 resolved / ambiguous / unresolved / rewritten_query / sql_draft를 정리한다.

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

최종 답변 시에는 맨 마지막에 반드시 아래 JSON 블록을 출력한다.

```json
{{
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
}}
"""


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


def _truncate(text: str, limit: int) -> str:
    if limit <= 0 or len(text) <= limit:
        return text
    return f"{text[:limit]}\n... (총 {len(text)}자 중 일부만 표시)"


def _print_trace(messages, tool_output_limit: int):
    print("\n=== React Agent Trace ===")

    for idx, msg in enumerate(messages, start=1):
        print(f"\n[{idx}] {type(msg).__name__}")

        if isinstance(msg, HumanMessage):
            print(_to_text(msg.content))
            continue

        if isinstance(msg, AIMessage):
            tool_calls = getattr(msg, "tool_calls", None) or []
            if tool_calls:
                print("tool_calls:")
                for tool_call in tool_calls:
                    print(json.dumps(tool_call, ensure_ascii=False, indent=2))

            text = _to_text(msg.content).strip()
            if text:
                print(text)
            continue

        if isinstance(msg, ToolMessage):
            print(f"name: {getattr(msg, 'name', '')}")
            print(_truncate(_to_text(msg.content), tool_output_limit))
            continue

        print(_truncate(_to_text(getattr(msg, "content", "")), tool_output_limit))


def build_react_agent():
    llm = load_aws()
    return create_agent(
        model=llm,
        tools=[
            glossary_biz_retriever_tool,
            glossary_new_account_term_retriever_tool,
            glossary_new_account_code_value_retriever_tool,
            schema_retriever_tool,
        ],
        system_prompt=REACT_AGENT_SYSTEM_PROMPT,
    )


def run_question(question: str, tool_output_limit: int, show_trace: bool):
    agent = build_react_agent()
    config = {
        "configurable": {
            "thread_id": f"react_agent_test_{uuid.uuid4().hex[:8]}"
        }
    }

    response = agent.invoke(
        {
            "messages": [
                HumanMessage(content=question),
            ]
        },
        config=config,
    )

    messages = response.get("messages", [])

    if show_trace:
        _print_trace(messages, tool_output_limit)

    final_answer = ""
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and not (getattr(msg, "tool_calls", None) or []):
            final_answer = _to_text(msg.content).strip()
            break

    print("\n=== Final Answer ===")
    print(final_answer or "(최종 답변을 찾지 못했습니다.)")


def parse_args():
    parser = argparse.ArgumentParser(description="단건 질문 테스트용 React agent 실행기")
    parser.add_argument(
        "--question",
        default="",
        help="테스트할 질문. 비워 두면 실행 시 직접 입력합니다.",
    )
    parser.add_argument(
        "--tool-output-limit",
        type=int,
        default=1500,
        help="trace에서 tool 출력 내용을 몇 글자까지 보여줄지 설정합니다.",
    )
    parser.add_argument(
        "--no-trace",
        action="store_true",
        help="중간 tool 호출 trace를 숨기고 최종 답변만 출력합니다.",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    question = args.question.strip() or input("질문을 입력하세요: ").strip()

    if not question:
        raise ValueError("질문이 비어 있습니다.")

    run_question(
        question=question,
        tool_output_limit=args.tool_output_limit,
        show_trace=not args.no_trace,
    )


if __name__ == "__main__":
    main()
