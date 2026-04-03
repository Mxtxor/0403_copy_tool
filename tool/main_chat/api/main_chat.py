from dotenv import load_dotenv
import os
load_dotenv()

from fastapi import APIRouter, Query, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from operator import itemgetter
from agent import load_graph
import uuid
from datetime import datetime
import time
from utils import db_connection, get_s3_client, redshift_connection
import pandas as pd
import json
from typing import Optional
import numpy as np
from langchain_core.messages import HumanMessage, AIMessage

"""
04월 03일 오후 4시 5분
병주 님이 스레드 고쳤다고 (멀티턴) 하셔서 집에 가서 코드 뜯어봐야함
"""

S3_BUCKET_NAME ='skix-dp-p-s3-t2sql'

class ChatMessage(BaseModel):
    prompt: str
    topic :str
    user_id: str
    conversation_id : Optional[str] = None



class SqlExecuteMessage(BaseModel):

    user_id:str
    conversation_id :Optional[str] = None
    sql: str

class ReactionMessage(BaseModel):
    user_id: str
    conversation_id :str
    message_id : Optional[str] = None
    reaction : Optional[str] = None

class Search(BaseModel):

    user_id: str
    conversation_id: Optional[str] = None
    message_id : Optional[str] = None


class S3MCPError(Exception):
    """S3 MCP 전용 예외 클래스"""
    pass


router = APIRouter(prefix="/dashboard")


@router.post("/api/chat")
async def chat(message: ChatMessage):

    try:
        # 1. 초기 설정 (S3, DB, 세션 ID)
        s3 = get_s3_client()
        cursor, conn = db_connection()
        graph, conn_sqlite = await load_graph()

        conversation_id = str(message.conversation_id) if message.conversation_id else str(uuid.uuid4())
        config = {"configurable": {"thread_id": conversation_id}}
        message_id = str(uuid.uuid4())

        # [내부 함수] DB 저장 로직 (INSERT ON DUPLICATE KEY UPDATE 활용)
        def save_chat_to_db(turn_data):
            # 💡 %s 개수: INSERT에 4개 + UPDATE에 1개 = 총 5개
            sql = """
                INSERT INTO DSP_T2S_CHTB_TLK_CNTX (
                    USER_ID,
                    CHTB_TLK_ID,
                    CHTB_TLK_NM,
                    CHTB_TLK_CNTT
                ) VALUES (%s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    CHTB_TLK_CNTT = JSON_ARRAY_APPEND(CHTB_TLK_CNTT, '$', JSON_EXTRACT(%s, '$')),
                    UPD_DTM = CURRENT_TIMESTAMP
            """

            # 신규일 때는 배열([{}])로, 업데이트일 때는 객체({})로 변환

            insert_json = json.dumps([turn_data], ensure_ascii=False)
            update_json = json.dumps(turn_data, ensure_ascii=False)

            # CHTB_TLK_NM (대화명) 설정: 프롬프트 앞 20자
            title = message.prompt[:14] if message.prompt else "새로운 대화"

            # 💡 전달하는 변수도 정확히 5개!
            cursor.execute(sql, (
                message.user_id,             # 1번째 %s (USER_ID)
                conversation_id,             # 2번째 %s (CHTB_TLK_ID)
                title,                       # 3번째 %s (CHTB_TLK_NM)
                insert_json,                 # 4번째 %s (CHTB_TLK_CNTT 신규 저장)
                update_json                  # 5번째 %s (ON DUPLICATE KEY 업데이트용)
            ))

        # 2. 이전 상태 확인 (LangGraph)
        state_snapshot = await graph.aget_state(config)

        # 3. Graph 실행 (중단 상태면 재개, 아니면 신규 실행)

        if state_snapshot.next:
            # 중단된 노드에 유저 입력을 피드백으로 주입하고 재개
            current_node = state_snapshot.next[0]
            if current_node == "table_router":
                await graph.aupdate_state(
                    config,
                    {"user_table":message.prompt}
                )

            if current_node == "clarification":
                await graph.aupdate_state(
                    config,
                    {"user_feedback": message.prompt},
                    as_node=current_node
                )

            response = await graph.ainvoke(None, config)

        else:
            # 신규 질문 시작

            state = {"messages":[HumanMessage(content=message.prompt)],"question":message.prompt,'user_feedback':'','user_topic':message.topic,'response':'',
            'sql_response':"답변 할 수 없습니다."}


            response = await graph.ainvoke(state, config)

        # 4. 실행 후 상태 다시 확인 (인터럽트 여부)


        new_snapshot = await graph.aget_state(config)

        # 5. 인터럽트 발생 시 처리 (AI가 추가 질문을 던지며 대기하는 상태)
        if new_snapshot.next:

            last_ai_msg = new_snapshot.values.get("response", [])
            #last_ai_msg = all_msgs[-1].content if all_msgs else "추가 정보가 필요합니다."

            pending_content = {
                "messages": [
                    {
                        "id": str(message_id),
                        "role": "user",
                        "content": message.prompt,
                    },
                    {
                        "id": str(message_id),
                        "role": "assistant",
                        "content": last_ai_msg,
                    }
                ],
                "response_sql": "상태처리중",
                "response_csv": "",
                "metadata": [
                    {
                        "s3_key": "",
                        "created_at": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                        "csv_download_at": None
                    }
                ]
            }

            # DB에 현재 턴 (대기 상태) 저장
            save_chat_to_db(pending_content)
            conn.commit()

            return {"status": "success",
                    "content": {
                        "response": last_ai_msg,
                        "response_sql": "상태처리중",
                        "response_scv": ""
                    },
                    "s3_key":"",
                    "message_id": message_id,
                    "conversation_id":conversation_id}

        json_like = []
        s3_key = ""

        all_msgs = response['response']

        if response.get('csv_response'):

            today = datetime.now().strftime("%Y%m%d")
            s3_key = f"users/{message.user_id}/{today}/{response['csv_response']}"

            # Pandas 읽기 및 JSON 변환
            df = pd.read_csv(response['csv_response'])
            json_like = df.replace(np.nan, None)
            json_like = json_like.to_dict(orient='records')


            # S3 업로드
            s3.upload_file(response['csv_response'], S3_BUCKET_NAME, f'raw-data/{s3_key}')

        # 최종 응답 데이터 구성
        final_content = {
            "messages": [
                {
                    "id": str(message_id),
                    "role": "user",
                    "content": message.prompt,
                },
                {
                    "id": f"{str(message_id)}_ai",
                    "role": "assistant",
                    "content": all_msgs,
                }
            ],
            "sql_response": response['sql_response'],
            "csv_response": json_like,
            "metadata": [
                {
                    "s3_key": s3_key,
                    "created_at": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                    "csv_download_at": None
                }
            ]
        }

        # DB에 현재 턴 (완료 상태) 저장

        save_chat_to_db(final_content)
        conn.commit()
        state = {"question":"","user_feedback":"","user_topic":"","response":"","sql_response":""}    ########## 이 코드 참조 --> 멀티턴안됨
        return {"status":"success",
                "content":{
                    "response": response['response'],
                    "response_sql": response['sql_response'],
                    "response_csv": json_like
                },
                "s3_key":s3_key,
                "message_id": message_id,
                "conversation_id":conversation_id}
    except Exception as e:
        print(f"Chat API Error: {e}")
        if conn:
            conn.rollback()
        return {
            "status": "fail",
            "content": {"response": "서버 처리 중 오류가 발생했습니다.", "error_detail": str(e)}
        }

    finally:
        # 7. 자원 해제 (안전하게 닫기)
        if cursor:
            cursor.close()
        if conn:
            conn.close()
        if conn_sqlite :
            try:
                await conn_sqlite.close()
                # print("SQLite connection closed.")
            except Exception as e:
                print(f"Error closing SQLite: {e}")


@router.post("/api/search")
async def search(messages: Search):

    try:
        cursor, conn = db_connection()

        # 1. 단일 테이블에서 데이터 전체 조회 (JOIN 없음)
        query = """
            SELECT SJCT_ARE_CLS_NM, TBL_NM, COL_SEQ, COL_NM, COL_DSCR_CNTT, SAMP_DATA_VAL
            FROM DSP_T2S_CHTB_TLK_SCHEMA_M
            ORDER BY SJCT_ARE_CLS_NM, TBL_NM, COL_SEQ;
        """

        cursor.execute(query)
        conn.commit()
        rows = cursor.fetchall()

        columns = [col[0] for col in cursor.description]
        rows = [dict(zip(columns, row)) for row in rows]



        # 2. 트리 구조(Nested JSON)로 조립하기
        tree_dict = {}

        for row in rows:
            t_id = row['SJCT_ARE_CLS_NM']
            tb_id = row['TBL_NM']

            # [Level 1] 스키마(Topic) 그룹 생성
            if t_id not in tree_dict:
                tree_dict[t_id] = {
                    "id": t_id,
                    "name": row['SJCT_ARE_CLS_NM'],
                    "type": "topic",
                    "children": {} # 테이블 조회를 빠르게 하기 위해 임시 딕셔너리 사용
                }

            # [Level 2] 테이블 그룹 생성
            # 데이터가 비어있지 않은지 방어 로직 추가
            if tb_id:
                if tb_id not in tree_dict[t_id]["children"]:
                    tree_dict[t_id]["children"][tb_id] = {
                        "id": tb_id,
                        "name": row['TBL_NM'],
                        "type": "table",
                        "children": []  # 컬럼이 들어갈 리스트
                    }

            # [Level 3] 컬럼 데이터 추가
            c_id = row['COL_NM']
            if c_id:
                if row['SAMP_DATA_VAL'] is None:

                    tree_dict[t_id]["children"][tb_id]["children"].append({
                        "id": c_id,
                        "name": row['COL_NM'],
                        "type": "column",
                        "description": row['COL_DSCR_CNTT'] or f"{row['COL_NM']} 설명이 없습니다.",
                        "sample_data" : row['SAMP_DATA_VAL'] or f"{row['COL_NM']} 샘플데이터가 없습니다."
                    })
                else:
                    tree_dict[t_id]["children"][tb_id]["children"].append({
                        "id": c_id,
                        "name": row['COL_NM'],
                        "type": "column",
                        "description": row['COL_DSCR_CNTT'] or f"{row['COL_NM']} 설명이 없습니다.",
                        "sample_data" : row['SAMP_DATA_VAL'].split(',') or f"{row['COL_NM']} 샘플데이터가 없습니다."
                    })

        # 3. 프론트엔드 전송을 위해 자식 딕셔너리들을 리스트(Array)로 변환
        result_tree = []
        for t_data in tree_dict.values():
            t_data["children"] = list(t_data["children"].values())
            result_tree.append(t_data)

        # 최종 응답
        return {"status": "success", "data": result_tree}

    except Exception as e:

        conn.rollback()
        print(e)
        return {"status": "fail"}

    finally:

        if 'cursor' in locals():
            cursor.close()
        if 'conn' in locals():
            conn.close()



@router.post("/api/execute_sql")
async def execute_sql(messages:SqlExecuteMessage) :

    try:


        cursor,conn = redshift_connection()
        cursor_rds, conn_rds = db_connection()
        s3 = get_s3_client()
        today = datetime.now().strftime("%Y%m%d")
        # sql_msg = """ INSERT INTO messages (id, ) VALUES (%s, %s) """

        # unique_id = uuid.uuid4().hex[:8]
        # cursor_rds.execute(sql_msg,(unique_id,messages.sql))
        # conn_rds.commit()

        cursor.execute(messages.sql)
        conn.commit()
        unique_id = uuid.uuid4().hex[:8]
        rows = cursor.fetchall()
        s3_key = f"users/{messages.user_id}/{today}/{unique_id}.csv"

        column_names = [desc[0] for desc in cursor.description]
        df = pd.DataFrame(rows, columns=column_names)
        time.sleep(0.1)
        df.to_csv(unique_id+'.csv',index=False)
        json_like = df.to_dict(orient='records')
        url = s3.generate_presigned_url(
            'get_object',
            Params={'Bucket': S3_BUCKET_NAME, 'Key': os.path.join('raw-data',s3_key)},
            ExpiresIn=3600
        )
        # s3.upload_file(unique_id +'.csv', S3_BUCKET_NAME, f'raw-data/{s3_key}')
        os.remove(f"{unique_id}"+'.csv')

        return {"status": "success",
                "content":{"csv_response":json_like},
                "url":url,
                "s3_key":s3_key}
    except Exception as e:
        print(e)
        conn.rollback()
        return {"status": "fail",
                "content":{
                    "response": e
                }}

    finally:

        if 'cursor' in locals():
            cursor.close()
        if 'conn' in locals():
            conn.close()
        # if cursor_rds:
        #     cursor_rds.close()
        # if conn_rds:
        #     conn_rds.close()



@router.get("/api/csv_download")
async def download_csv(conversation_id: str = Query(...)):

    try:
        cursor, conn = db_connection()
        time.sleep(0.1)

        print(conversation_id)
        s3 = get_s3_client()
        sql_msg = """ SELECT
            SUBSTRING_INDEX(
                SUBSTRING_INDEX(CHTB_TLK_CNTT, '"s3_key":', -1),
                '"', 2
            ) AS raw_value
        FROM DSP_T2S_CHTB_TLK_CNTX
        WHERE CHTB_TLK_ID = %s
        """
        cursor.execute(sql_msg,(conversation_id, ))
        conn.commit()
        import pdb
        pdb.set_trace()
        s3_key = cursor.fetchone()

        url = s3.generate_presigned_url(
            'get_object',
            Params={'Bucket': S3_BUCKET_NAME, 'Key': os.path.join('raw-data',"users/Magicbox/20260401/3bd29245.csv")},
            ExpiresIn=3600
        )
        today = datetime.now().strftime("%Y%m%d")
        # sql_msg = """INSERT INTO messages(id, csv_download_at) VALUES (%s, %s)"""
        # cursor.execute(sql_msg,(unique_id,today))
        print(url)
        print("🚀 다운로드 완료!")

        return {"status":"success",
                "content":{
                    "name": os.path.basename(conversation_id),
                    "url":url
                }}

    except Exception as e:

        print(e)
        conn.rollback()
        return {"status":"fail",
                "content":{
                    "url": e
                }}

    finally:

        if 'cursor' in locals():
            cursor.close()
        if 'conn' in locals():
            conn.close()



@router.post("/api/reaction")
async def reaction(messages: ReactionMessage):

    try:
        cursor, conn = db_connection()

        if messages.reaction is None:
            cursor.execute(
                "DELETE FROM DSP_T2S_CHTB_TLK_REAC_CNTX WHERE MSG_ID =%s AND USER_ID=%s AND CHTB_TLK_ID = %s ",
                (messages.message_id, messages.user_id, messages.conversation_id)
            )
            conn.commit()
            return {"status": "success"}
        if messages.reaction == "up":
            reaction = 1
        if messages.reaction == "down":
            reaction = 0
        sql_msg = """INSERT INTO DSP_T2S_CHTB_TLK_REAC_CNTX (MSG_ID, CHTB_TLK_ID, USER_ID, MSG_REAC_STS, RGST_DTM) VALUES (%s, %s, %s, %s, %s)"""
        today = datetime.now().strftime("%Y%m%d")

        cursor.execute(sql_msg,(messages.message_id, messages.conversation_id, messages.user_id, reaction, today, ))
        conn.commit()

        return {"status": "success"}
    except Exception as e:
        print(e)
        conn.rollback()
        return {"status": "fail"}
    finally:
        if conn: conn.close()


class FavoriteMessage(BaseModel):
    user_id: str
    conversation_id: str

@router.post("/api/favorite/on")
async def favorite_on(messages: FavoriteMessage):
    try:
        cursor, conn = db_connection()
        # 1. 존재하는 세션인지 확인하는 거
        sql_select = "SELECT USER_ID FROM DSP_T2S_CHTB_TLK_CNTX WHERE CHTB_TLK_ID = %s AND USER_ID = %s"
        cursor.execute(sql_select, (messages.conversation_id, messages.user_id))
        result = cursor.fetchone()

        if not result:
            return JSONResponse(status_code=404, content={"status": "fail", "message": "Session not found"})

        # 2. 즐겨찾기 설정
        sql_update = """
            UPDATE DSP_T2S_CHTB_TLK_CNTX
            SET BKMR_STS = TRUE, BKMR_RGST_DTM = NOW()
            WHERE CHTB_TLK_ID = %s AND USER_ID = %s
        """
        cursor.execute(sql_update, (messages.conversation_id, messages.user_id))

        conn.commit()
        return {"status": "success", "message": "Favorite added"}

    except Exception as e:
        print(f"Error in favorite_on: {e}")
        if 'conn' in locals() and conn:
            conn.rollback()
        return {"status": "fail", "message": str(e)}
    finally:
        if 'cursor' in locals() and cursor: cursor.close()
        if 'conn' in locals() and conn: conn.close()


@router.post("/api/favorite/off")
async def favorite_off(messages: FavoriteMessage):
    try:
        cursor, conn = db_connection()
        # 1. 존재하는 세션인지 확인하는 거
        sql_select = "SELECT USER_ID FROM DSP_T2S_CHTB_TLK_CNTX WHERE CHTB_TLK_ID = %s AND USER_ID = %s"
        cursor.execute(sql_select, (messages.conversation_id, messages.user_id))
        result = cursor.fetchone()

        if not result:
            return JSONResponse(status_code=404, content={"status": "fail", "message": "Session not found"})

        # 2. 즐겨찾기 해제
        sql_update = """
            UPDATE DSP_T2S_CHTB_TLK_CNTX
            SET BKMR_STS = FALSE, BKMR_RGST_DTM = NULL
            WHERE CHTB_TLK_ID = %s AND USER_ID = %s
        """
        cursor.execute(sql_update, (messages.conversation_id, messages.user_id))

        conn.commit()
        return {"status": "success", "message": "Favorite removed"}

    except Exception as e:
        print(f"Error in favorite_off: {e}")
        if 'conn' in locals() and conn:
            conn.rollback()
        return {"status": "fail", "message": str(e)}
    finally:
        if 'cursor' in locals() and cursor: cursor.close()
        if 'conn' in locals() and conn: conn.close()



@router.get("/history/title")
async def get_title(user_id: str = Query(...)):

    try:

        cursor, conn = db_connection()
        sql_conv = """
            SELECT CHTB_TLK_ID, CHTB_TLK_NM, BKMR_STS FROM DSP_T2S_CHTB_TLK_CNTX
            WHERE USER_ID = %s
            ORDER BY BKMR_STS DESC, RGST_DTM DESC
        """
        cursor.execute(sql_conv, (user_id,))

        conn.commit()
        conversations_list = cursor.fetchall()
        json_data = []

        for i in range(len(conversations_list)):
            json_file = {
                'id': conversations_list[i][0],
                'title': conversations_list[i][1],
                'favorite': bool(conversations_list[i][2])
            }
            json_data.append(json_file)


        return {"status":"success",
                "content":json_data}


    except Exception as e:
        print(e)
        return None
    finally :
        if cursor: cursor.close()
        if conn: conn.close()

@router.get("/history/session")
async def get_session(user_id: str = Query(...),
                      session_id: str= Query(...)):

    try:
        cursor, conn = db_connection()
        sql_conv = """
            SELECT CHTB_TLK_CNTT FROM DSP_T2S_CHTB_TLK_CNTX
            WHERE CHTB_TLK_ID = %s AND USER_ID = %s
        """

        cursor.execute(sql_conv, (session_id, user_id, ))

        conn.commit()
        conversations_list = cursor.fetchall()

        if isinstance(conversations_list, tuple):
            conversations_list = conversations_list[0]
        data = json.loads(conversations_list[0])

        return {"status":"success",
                "content":data}

    except Exception as e:
        print(e)
        return None
    finally :
        if cursor: cursor.close()
        if conn: conn.close()

@router.delete("/history/delete_session")
async def delete_session(conversation_id :str = Query(...)):

    try:

        cursor,conn = db_connection()
        sql = "DELETE FROM DSP_T2S_CHTB_TLK_CNTX WHERE CHTB_TLK_ID = %s"
        cursor.execute(sql, (conversation_id,))
        if cursor.rowcount == 0:
            # 삭제할 대상이 없었다면 404 에러 반환
            return JSONResponse(
                status_code=status.HTTP_404_NOT_FOUND,
                content={"message": "Session ID not found", "conversation_id": conv_id}
            )
        conn.commit()
        return {
            "status":"success"
        }
    except Exception as e:
        print(e)
        if conn: conn.rollback()


    finally:
        if cursor: cursor.close()
        if conn: conn.close()