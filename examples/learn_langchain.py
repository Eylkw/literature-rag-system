import os
from dotenv import load_dotenv

# 加载项目 .env 里的 DashScope 配置
load_dotenv()

# ========== LangSmith 监控（可选）==========
os.environ["LANGSMITH_TRACING"] = "true"
os.environ["LANGSMITH_PROJECT"] = "firstLangChainDemo"
os.environ["LANGSMITH_API_KEY"] = os.getenv("LANGSMITH_API_KEY", "")

# ========== 第二步：访问大模型 ==========
# 视频里用 init_chat_model，新版 LangChain 更推荐用 ChatOpenAI，效果一样
from langchain_openai import ChatOpenAI

model = ChatOpenAI(
    model="deepseek-v4-flash-0731",
    api_key=os.getenv("OPENAI_API_KEY"),
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
    temperature=0,
)

response = model.invoke("你是谁？")
print("模型回答:", response.content)
