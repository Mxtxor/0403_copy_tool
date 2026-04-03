from langgraph.graph import StateGraph, END
from langchain_core.messages import HumanMessage, AIMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnablePassthrough
from langgraph.types import Command
from typing_extensions import TypedDict
from langgraph.graph.message import add_messages
from langchain_core.messages import BaseMessage
from t2s.retriever import SchemaIngestConfig, SchemaIngester
from utils import load_aws, db_connection, redshift_connection
from t2s.prompt import PROMPT_SQL_GENERATE, PROMPT_FEEDBACK
from t2s.state_types import State
from operator import itemgetter
import pandas as pd
import uuid



llm = load_aws()
async def sql_generate(state:State):
    try:

        config = SchemaIngestConfig()
        client = SchemaIngester(config)
        cursor, conn = redshift_connection()
        prompt = ChatPromptTemplate.from_template(PROMPT_SQL_GENERATE)
        relevant_feature = client.relevant_topic(state['question'])
        relevant_fewshot = client.relevant_fewshot(state['question'])

        chain = {"messages": RunnablePassthrough() | itemgetter("messages"), "glossary_refine" : RunnablePassthrough() | itemgetter("glossary_refine"),
                 "relevant_messages" : RunnablePassthrough() | itemgetter("relevant_messages"),
                 "relevant_fewshot" : RunnablePassthrough() | itemgetter("relevant_fewshot")} | prompt | llm

        response = await chain.ainvoke({"messages":state['question'],"glossary_refine": state.get("glossary_result"),"relevant_messages":relevant_feature,
                                        "relevant_fewshot": relevant_fewshot})
        import pdb
        #pdb.set_trace()
        # [LOG] SQL 실행 직전 확인
        #print(f"[LOG][sql_generate] glossary_result: {state.get('glossary_result', '')[:100]}")
        #print(f"[LOG][sql_generate] generated SQL: {response.content[:300]}")
        cursor.execute(response.content)
        conn.commit()
        rows = cursor.fetchall()
        column_names = [desc[0] for desc in cursor.description]

        df = pd.DataFrame(rows, columns=column_names)
        unique_id = uuid.uuid4().hex[:8]
        df.to_csv(unique_id+'.csv',index=False)

        return {"messages":["성공적으로 생성되었습니다."],"response":"성공적으로 생성되었습니다.","sql_response":response.content, "csv_response":str(unique_id)+'.csv'}

    except Exception as e:

        print(e)

        #return Command(goto="feedback",update={"error":e})

    finally:
        if conn: conn.close()
        if cursor: cursor.close()



async def feedback(state:State):

    prompt = ChatPromptTemplate.from_template(PROMPT_FEEDBACK)

    chain = {"messages": RunnablePassthrough()} | prompt | llm

    response = await chain.ainvoke({"messages":state['messages'][-1].content})


    return {"feedback":response}