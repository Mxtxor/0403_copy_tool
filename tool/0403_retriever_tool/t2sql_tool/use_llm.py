from utils import load_aws
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnablePassthrough
import pandas as pd
from operator import itemgetter
import docx

file = pd.read_excel("./01.렌탈멤버십채널별집계_매핑정의서_v0.1_20260304.xlsx")
llm = load_aws()

prompt_template = """### 역할
너는 데이터 프로파일링 전문가이다. 주어진 테이블의 스키마와 샘플 데이터를 대조하여, 이 데이터가 가진 기술적/비즈니스적 특징과 주의사항을 상세히 분석하라.

### 입력 정보
- [테이블정보]: "{file_information}"

### 분석 지침 (다음 5가지 항목을 필수로 확인하라)

1. [시간적 범위 및 연속성]:
    - 데이터가 기록된 기간 (시작일~종료일)은 언제인가?
    - 시간 데이터의 단위는 무엇인가? (예: 초 단위 로그, 일 단위 집계, 연도별 데이터 등)

2. [값의 분포 및 카테고리]:
    - 수치형 데이터 (금액, 수량 등)의 대략적인 범위(최소/최대)와 이상치 존재 여부는?
    - 범주형 데이터 (상태값, 유형코드 등)에 어떤 종류의 값이 들어있는가?

3. [관계 및 연결성]:
    - 다른 테이블과 연결될 수 있는 연결 고리(ID 컬럼)는 무엇이며, 어떤 정보를 참조하는가?


### 출력 형식
- 📅 **시공간적 특징**:


입력: {messages}
"""

prompt = ChatPromptTemplate.from_template(prompt_template)

chain = {"file_information": RunnablePassthrough() | itemgetter("file_information"),
         "messages" : RunnablePassthrough() | itemgetter("messages")} | prompt | llm | StrOutputParser()

user_input = "테이블 정보 요약해줘"
response = chain.invoke({"file_information":file,"messages":user_input})
import pdb
pdb.set_trace()