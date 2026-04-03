from langchain_aws import ChatBedrockConverse, BedrockEmbeddings, BedrockRerank
import pymysql
import json
import boto3
import redshift_connector
def load_aws():
    bedrock_client = boto3.client(
        service_name="bedrock-runtime",
        region_name="ap-northeast-2",
        endpoint_url="https://vpce-095df641fa2ee614e-vzbvefgu.bedrock-runtime.ap-northeast-2.vpce.amazonaws.com"
    )
    llm = ChatBedrockConverse(model="global.anthropic.claude-sonnet-4-6",
        region_name='ap-northeast-2',
        client=bedrock_client,
        temperature=0)

    return llm

def load_embedding_model():

    bedrock_client = boto3.client(
        service_name="bedrock-runtime",
        region_name="ap-northeast-2",
        endpoint_url="https://vpce-095df641fa2ee614e-vzbvefgu.bedrock-runtime.ap-northeast-2.vpce.amazonaws.com"
    )
    embeddings = BedrockEmbeddings(
        region_name='ap-northeast-2',
        model_id = "amazon.titan-embed-text-v2:0",
        client=bedrock_client)
    return embeddings



def db_connection():

    conn = pymysql.connect(host="skmg-ap-d-db-dspotal.cna6ytdaivtz.ap-northeast-2.rds.amazonaws.com",user="admin",password="SkAdmin12#$",database="dsportal")
    cursor = conn.cursor()
    print("통신성공")
    return cursor, conn


def redshift_connection():
    conn = redshift_connector.connect(
        host='skmg-ap-p-redshift-cluster.cy4ojrl3iiak.ap-northeast-2.redshift.amazonaws.com',
        database='skmdatalake',
        user='mp2601030',
        password='Qwer1234!',
        port=5439 # Redshift 기본 포트
    )

    # 2. 커서 생성 및 쿼리 실행
    cursor = conn.cursor()
    print("Redshift 통신성공")

    return cursor, conn

def get_s3_client():

    session = boto3.client('s3',
    region_name='ap-northeast-2',
    )

    # s3_client = session.client('s3')
    try:

        return session
    finally:
        # boto3 client는 명시적 close가 필수능 아니지만,
        # 세션 관리를 위해 구조를 잡아두는 것이 좋습니다.
        pass

def load_rerank_model(n=3):

    bedrock_client = boto3.client(
        service_name="bedrock-runtime",
        region_name="ap-northeast-1",
        endpoint_url="https://vpce-095df641fa2ee614e-vzbvefgu.bedrock-runtime.ap-northeast-2.vpce.amazonaws.com"
    )
    compressor = BedrockRerank(
        client=bedrock_client,
        region_name='ap-northeast-1',
        model_arn = "cohere.rerank-v3-5:0",
        top_n=n
    )

    return compressor

if __name__ == "__main__":
    redshift_connection()