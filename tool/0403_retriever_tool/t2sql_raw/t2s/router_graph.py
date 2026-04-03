from langgraph.graph import StateGraph, END
from langchain_core.messages import HumanMessage, AIMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnablePassthrough
from langchain_core.output_parsers import StrOutputParser
from langgraph.types import Command
from typing_extensions import TypedDict
from langgraph.graph.message import add_messages
from langchain_core.messages import BaseMessage
from t2s.prompt import PROMPT_ROUTER, PROMPT_CLARIFICATION
from utils import load_aws
from t2s.state_types import State
from operator import itemgetter
import json
# 03월 31일 오후 11시 15분 확인


llm = load_aws()


async def prev_router(state:State):

    prompt = ChatPromptTemplate.from_template(PROMPT_ROUTER)

    chain = {"question": RunnablePassthrough() | itemgetter("question"),
             "rag_result": RunnablePassthrough() | itemgetter("glossary_result"),
             "user_feedback": RunnablePassthrough() | itemgetter("user_feedback")} | prompt | llm


    response = await chain.ainvoke({"question":state.get("question"),
                                    "glossary_result" : state['glossary_result'],
                                    "user_feedback":state['user_feedback']})


    clean_data = response.content.replace("```json", "").replace("```", "").strip()
    try:
        # 2.json 파싱
        parsed_json = json.loads(clean_data)
        print(f"[LOG][prev_router] router decision: {parsed_json}")  # [LOG]
        return {"messages": [response.content], "router": parsed_json, "response":parsed_json['reason']}  # P-3: return 추가
    except json.JSONDecodeError as e:
        print(f"JSON 파싱 실패: {e}")
    return {"messages":[response.content],"router":parsed_json, "response":parsed_json['reason']}

async def router(state:State):


    #state['router'] = "SQL"
    if state.get("router")['decision']== "SQL":

        return "sql_generate"

    elif state.get("router")['decision'] == "NO":

        #return Command(goto=END,update={"message":[state['router']['reason']]})
        return "END"

    elif state.get("router")['decision'] == "CLARI":

        return "prev_clari"

async def prev_clari(state:State):



    return

async def clari(state:State):

    prompt = ChatPromptTemplate.from_template(PROMPT_CLARIFICATION)

    chain = {"messages": RunnablePassthrough() | itemgetter("messages")} | prompt | llm | StrOutputParser()

    response = await chain.ainvoke({"messages":state.get("messages")[-1]})

    #response = await chain.ainvoke()


    return Command(goto="router",update={"user_feedback":state.get("user_feedback")})
