from langgraph.graph import StateGraph, END
from langchain_core.messages import HumanMessage, AIMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnablePassthrough
from langchain_core.output_parsers import StrOutputParser
from langgraph.types import Command
from t2s.retriever import SchemaIngestConfig, SchemaIngester
from t2s.state_types import State
from utils import load_aws
from t2s.prompt import PROMPT_GUARDRAIL, PROMPT_ENTRY, PROMPT_TOPIC_ROUTER, PROMPT_GLOSSARY
from operator import itemgetter
import json
import re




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


    # 실제로는 LLM 호출 결과가 들어갑니다.
    return {"messages":[response.content], "topic_info":{"topic":response.content}}


async def glossary(state:State):

    config = SchemaIngestConfig()
    client = SchemaIngester(config)

    relevant_feature = client.relevant_glossary(state['question'])
    import pdb
    pdb.set_trace()
    prompt = ChatPromptTemplate.from_template(PROMPT_GLOSSARY)
    chain = ({
        "glossary_description": RunnablePassthrough() | itemgetter("glossary_description"),
        "messages": RunnablePassthrough() | itemgetter("messages")} | prompt | llm)

    response = await chain.ainvoke({"glossary_description":relevant_feature,
                                    "messages":state['question']})
    glossary_json = _extract_glossary_json(response.content)

    print(f"[LOG][글로서리] glossary_json: {glossary_json}")
    print(f"[LOG][glossary] glossary_result: {response.content[:200]}")  # [LOG]
    return {
        "messages":[response.content],
        "glossary_result":response.content,
        "glossary_json":glossary_json,
    }


async def topic_router(state:State):

    ######### 수정해야함.
    # prompt = ChatPromptTemplate.from_template(PROMPT_TOPIC_ROUTER)

    # chain = {"messages":RunnablePassthrough() | itemgetter("messages")} | prompt | llm

    # response = await chain.ainvoke({"messages":state.get('user_feedback')})

    if state.get('user_topic') == state['topic_info'].get('topic'):

        return "glossary"

    else:

        return "analyze_topic_node"



# 2. Human Feedback 노드 (사실상 플레이스홀더)
async def human_feedback_node(state: State):
    """
    이 노드는 실제로 코드가 실행되는 것이 아니라,
    Graph가 interrupt되어 멈춘 사이 사람이 입력한 데이터를 기다리는 지점입니다.
    """
    return state