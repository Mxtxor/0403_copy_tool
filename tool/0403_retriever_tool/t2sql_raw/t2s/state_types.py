from typing import Annotated, Literal, Optional, List, Dict, Any
from typing_extensions import TypedDict, NotRequired
from langgraph.graph.message import add_messages
from pydantic import Field
#03월 31일 오후 11시 14분 확인


# 1. Topic 및 라우팅 판단을 위한 전용 State
class TopicAnalysisState(TypedDict):
    # 분석된 주제 (예: 'sales', 'inventory', 'user_info', 'unknown')
    topic: Optional[str]
    # 라우팅 결정 결과
    decision: Literal["clarification", "yes", "no"]
    # 판단 근거 (로그 확인용)
    reasoning: str


class SQLAnalysisState(TypedDict):
    # 대상 테이블 목록 (주제 분석에서 넘어온 값 활용 가능)
    target_tables: List[str]
    # 생성된 SQL 쿼리
    generated_query: Optional[str]
    # SQL 실행 결과 데이터 (리스트 형태 등)
    query_result: Optional[List[dict]]
    # SQL 실행 시 발생한 에러 메시지
    sql_error: Optional[str]
    # 결과 요약 (사용자에게 줄 답변)
    explanation: Optional[str]



class State(TypedDict):
    messages: Annotated[list, add_messages]
    question: str
    user_topic : str
    user_table : str
    select_table : str
    glossary_result:str
    router_input_text: NotRequired[str]
    glossary_json: NotRequired[Dict[str, object]]
    response: str
    router : str
    user_feedback : str
    sql_response :str
    csv_reponse :str
    # 주제 분석 결과
    topic_info: TopicAnalysisState
    # SQL 생성 및 실행 결과
    sql_info: SQLAnalysisState