from langgraph.graph import StateGraph, END
from langchain_core.messages import HumanMessage, AIMessage
from langchain.agents import create_agent
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnablePassthrough
from langchain_core.output_parsers import StrOutputParser
from langgraph.types import Command
from t2s.retriever import SchemaIngestConfig, SchemaIngester
from t2s.retriever_tool import build_glossary_tools_for_topic
from t2s.state_types import State
from utils import load_aws
from t2s.prompt import (
    PROMPT_GUARDRAIL,
    PROMPT_ENTRY,
    PROMPT_TOPIC_ROUTER,
    PROMPT_GLOSSARY,
    PROMPT_GLOSSARY_REACT,
    PROMPT_TABLE_ENTRY,
    PROMPT_TABLE_ROUTER,
)
from operator import itemgetter
import json
import re
#03월 31일 오후 10시 47분 확인



llm = load_aws()


def _empty_glossary_json():
    return {
        "resolved": [],
        "ambiguous": [],
        "unresolved": [],
        "rewritten_query": "",
    }


def _extract_glossary_json(response_text: str):
    fenced_match = re.search(r"```json\s*(.*?)\s*```", response_text, re.DOTALL)
    json_text = fenced_match.group(1) if fenced_match else None

    if json_text is None:
        start = response_text.find("{")
        end = response_text.rfind("}")
        if start != -1 and end != -1 and start < end:
            json_text = response_text[start:end + 1]

    if json_text is None:
        return _empty_glossary_json()

    try:
        return json.loads(json_text)
    except json.JSONDecodeError:
        return _empty_glossary_json()


def _get_final_ai_text(messages: list) -> str:
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and not (getattr(msg, "tool_calls", None) or []):
            content = msg.content
            if isinstance(content, str):
                return content.strip()
            if isinstance(content, list):
                text_parts = []
                for item in content:
                    if isinstance(item, dict) and item.get("type") == "text":
                        text_parts.append(str(item.get("text", "")))
                    else:
                        text_parts.append(str(item))
                return "\n".join(part for part in text_parts if part).strip()
            return str(content).strip()
    return ""


async def guardrail(state:State):

    prompt = ChatPromptTemplate.from_template(PROMPT_GUARDRAIL)

    chain = {"messages":RunnablePassthrough() | itemgetter("messages")} | prompt | llm


    response = await chain.ainvoke({"messages":state['question']})

    return {'messages': [response.content]}





# 1. Topic 분석 노드 (EntryPoint)
async def analyze_topic_node(state: State):
    # LLM이 주제와 결정을 내리는 로직 (앞서 구현한 내용)
    # 결과 예시: {"topic_info": {"topic": "매출", "decision": "yes", "reasoning": "..."}}

    config = SchemaIngestConfig()
    client = SchemaIngester(config)
    relevant_documents = client.relevant_topic(state['question'])



    prompt = ChatPromptTemplate.from_template(PROMPT_ENTRY)

    chain = {"messages":RunnablePassthrough() | itemgetter("messages"),
             "relevant_documents": RunnablePassthrough() | itemgetter("relevant_documents")} | prompt | llm

    response = await chain.ainvoke({"messages":state['question'],"relevant_documents": relevant_documents})
    re = str(response.content)

    # 실제로는 LLM 호출 결과가 들어갑니다.
    return {"messages":[re], "topic_info":{"topic":re}}


async def analyze_table_node(state:State):

    config = SchemaIngestConfig()
    client = SchemaIngester(config)

    relevant_documents = client.relevant_table(state.get("topic_info")['topic'])
    prompt = ChatPromptTemplate.from_template(PROMPT_TABLE_ENTRY)

    chain = {"relevant_documents": RunnablePassthrough() | itemgetter("relevant_table")} | prompt | llm

    response = await chain.ainvoke({"relevant_table":relevant_documents})

    #실제로는 LLM 호출 결과가 들어갑니다.
    return {"messages":[response.content], "response":response.content}

async def glossary(state:State):
    topic = state["topic_info"]["topic"]
    glossary_tools = build_glossary_tools_for_topic(topic)
    agent = create_agent(
        model=llm,
        tools=glossary_tools,
        system_prompt=PROMPT_GLOSSARY_REACT,
    )

    response = await agent.ainvoke(
        {"messages": [HumanMessage(content=state["question"])]},
    )

    final_text = _get_final_ai_text(response.get("messages", []))
    glossary_json = _extract_glossary_json(final_text)

    print(f"[LOG][글로서리] glossary_json: {glossary_json}")
    print(f"[LOG][glossary] glossary_result: {final_text[:200]}")  # [LOG]
    return {
        "messages":[final_text],
        "glossary_result":final_text,
        "glossary_json":glossary_json,
    }


async def topic_router(state:State):

    ######### 수정해야함.
    # prompt = ChatPromptTemplate.from_template(PROMPT_TOPIC_ROUTER)

    # chain = {"messages":RunnablePassthrough() | itemgetter("messages")} | prompt | llm

    # response = await chain.ainvoke({"messages":state.get('user_feedback')})

    if state.get('user_topic') == state['topic_info'].get('topic'):

        return "analyze_table_node"

    else:

        return "END"

async def guardrail_router(state:State):

    if state.get('messages')[-1].content == "YES":
        return "analyze_topic_node"
    else:
        return "NO"

async def table_router(state:State):
    prompt = ChatPromptTemplate.from_template(PROMPT_TABLE_ROUTER)
    chain = ({
        "messages": RunnablePassthrough() | itemgetter("messages"),
        "relevant_documents": RunnablePassthrough() | itemgetter("relevant_documents")} | prompt | llm)

    response = await chain.ainvoke({"messages":state['user_table'],"relevant_documents": state['messages'][-1].content})

    table_router_json = _extract_glossary_json(response.content)
    print(f"[LOG][글로서리] table_router_json: {table_router_json}")
    return {"select_table":table_router_json['select_table']}


# 2. Human Feedback 노드 (사실상 플레이스홀더)
async def human_feedback_node(state: State):
    """
    이 노드는 실제로 코드가 실행되는 것이 아니라,
    Graph가 interrupt되어 멈춘 사이 사람이 입력한 데이터를 기다리는 지점입니다.
    """
    return state
