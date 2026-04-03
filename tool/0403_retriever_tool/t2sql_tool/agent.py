from langgraph.graph import StateGraph, END
from langchain_core.messages import HumanMessage, AIMessage
from langchain.agents import create_agent
from langgraph.types import RetryPolicy
from typing_extensions import TypedDict
from utils import load_aws, db_connection, redshift_connection
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnablePassthrough
from langchain_core.output_parsers import StrOutputParser
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command
from operator import itemgetter
import asyncio
import pandas as pd
import uuid
import aiosqlite
from t2s.state_types import State #두장
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from t2s.topic_decision_graph import analyze_topic_node, human_feedback_node, glossary,topic_router, guardrail
from t2s.router_graph import router, prev_clari, clari, prev_router #이거는 있음
from t2s.text2sql_graph import sql_generate, feedback #두장


llm = load_aws()


retry_policy = RetryPolicy(
    max_attempts=3,
    initial_interval=2,
    max_interval=10,
    backoff_factor=2,
)


graph_builder = StateGraph(State)
graph_builder.add_node("guardrail",guardrail)
graph_builder.add_node("analyze_topic_node",analyze_topic_node)
graph_builder.add_node("human_feedback_node",human_feedback_node)
graph_builder.add_node("glossary", glossary)
graph_builder.add_node("prev_router",prev_router)
graph_builder.add_node("prev_clari",prev_clari)
graph_builder.add_node("clarification",clari,retry_policy=retry_policy)
graph_builder.add_node("sql_generate",sql_generate)
graph_builder.add_node("feedback",feedback,retry_policy=retry_policy)



graph_builder.add_edge("guardrail","analyze_topic_node")
graph_builder.add_conditional_edges("analyze_topic_node",topic_router,{"glossary":"glossary",
                                                                     "analyze_topic_node":END})



graph_builder.add_edge("glossary", "prev_router")
graph_builder.add_conditional_edges("prev_router", router,{"sql_generate":"sql_generate", 
                                                            "prev_clari": "prev_clari",
                                                           "END":END})

graph_builder.add_edge("prev_clari","clarification")
graph_builder.add_edge("clarification","prev_router")
# graph_builder.add_edge("sql_generate","feedback")
graph_builder = graph_builder.set_entry_point("guardrail")


async def load_graph():

    db_path = "checkpoints.db"
    conn = await aiosqlite.connect(db_path,check_same_thread=False)
    memory = AsyncSqliteSaver(conn)
    graph = graph_builder.compile(checkpointer=memory,
                                  interrupt_after=["prev_clari"])
    return graph,conn


async def main():
    graph, conn = await load_graph()
    Input = "25년 분기별 신규계정수 추이 집계"
    state = State({'user_topic':'신규계정', 'question':Input,'user_feedback':'','messages':HumanMessage(content=Input)})
    config = {
        "configurable": {
            "thread_id": "user_42_session_12122"
        }
    }

    response = await graph.ainvoke(state,config)
    try:
        while True:
            # 2. 현재 상태 확인 (어디서 멈췄는지, 끝났는지)
            state_snapshot = await graph.aget_state(config)

            # 다음에 실행할 노드가 없다면 그래프 종료
            if not state_snapshot.next:
                print("\n[시스템] 그래프 실행 완료.")
                print("최종 결과:", state_snapshot.values.get("messages"))

                break

            # 3. Interrupt 발생 시 (next에 노드 이름이 있을 때)
            current_node = state_snapshot.next[0]
            print(f"\n--- [중단점: {current_node}] ---")

            # 현재까지의 메시지 출력
            last_msg = state_snapshot.values.get("messages")
            print(f"시스템 메시지: {last_msg[-1].content}")

            # 4. 사용자 입력 받기 (동기 input을 비동기에서 쓸 때 주의)
            user_answer = input(f"[{current_node}] 노드 답변 입력: ")

            # 5. 상태 업데이트
            # 유저가 준 답변을 state에 반영 (as_node를 현재 노드로 지정)
            await graph.aupdate_state(
                config,
                {"user_feedback": user_answer},
                as_node=current_node
            )

            # 6. 재개 (None을 넣어 멈춘 지점부터 다시 가라고 명령)
            print(f"[시스템] {current_node} 이후 단계 재개 중...")
            await graph.ainvoke(None, config)
    finally:
        # 2. [핵심] break 이후 반드시 커넥션을 닫아줘야 터미널로 정상 복귀합니다.
        print("[시스템] DB 커넥션을 닫는 중...")
        await conn.close()
        print("[시스템] 종료 완료.")


if __name__ == "__main__":

    response = asyncio.run(main())
    print(response)