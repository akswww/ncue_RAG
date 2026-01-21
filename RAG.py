import os
from dotenv import load_dotenv
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnablePassthrough
from langchain_core.output_parsers import StrOutputParser
from langchain_community.chat_models import ChatOllama
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS 
from langchain_classic.retrievers import EnsembleRetriever
from langchain_community.retrievers import BM25Retriever

load_dotenv(override=True)

TEMPLATE  = """請根據以下提供的【背景資訊】來回答最後的【問題】。
如果不確定答案，請直接說不知道，不要虛構內容。

【背景資訊】:
{context}

【問題】:
{question}

【回答要求】:
1. 必須使用台灣繁體中文回答。
2. 請使用 Markdown 語法優化排版（例如粗體、列表）。
3. 資料來源標註規則（請嚴格遵守）：
   i 針對 PDF 檔案：請在最後列出「檔名」以及「頁碼」(若資訊中有提供)。
   ii 針對檔案名稱開頭是"web"的：請在最後列出「網址」(https://開頭)不要提供txt檔名。
   iii 針對TXT 檔案：僅需在最後列出檔名即可，請勿標示頁碼。
4. 資料來源一定要照背景資訊中提供的內容標註，切勿標示未提供的頁碼或檔名。
5. 使用者有可能簡短輸入，請務必完整理解問題後再回答。
6. 資料都是彰化師範大學(ncue)官網提供，NCUE為『彰化師範大學』。
"""
def runnydocker():
    return os.path.exists("/.dockerenv")

class RAG():
    """RAG 選擇性模型與向量模型與給LLM用的Prompt"""

    def __init__(
        self,
        model_name: str = "gpt-oss:20b",
        template: str = TEMPLATE,
        top_k: int = 5,
    ):
        self.template = template
        self.top_k = top_k
        self.model_name = model_name
        
        self.prompt = ChatPromptTemplate.from_template(self.template)

        # Embedding 使用 CPU，讓 GPU 記憶體留給 LLM
        self.embedding_model = HuggingFaceEmbeddings(
            model_name="BAAI/bge-m3",
            model_kwargs={"device": "cuda"},
            encode_kwargs={"normalize_embeddings": True}
        )
        
        # 初始化這些屬性，避免 reload 時報錯
        self.vector_store = None
        self.retriever = None
        self.retriever_combine = None
        self.bm25_retriever = None

        if runnydocker():
            base_url = "http://ollama:11434"
        else:
            base_url = "http://localhost:11434"
            
        self.model = ChatOllama(model=model_name, base_url=base_url)
        #self.reload_vector_store()
        

    def reload_vector_store(self):
        """重新載入向量資料庫與檢索器"""
        
        
        if os.path.exists("./faiss_index"):
            self.vector_store = FAISS.load_local(
                "./faiss_index", 
                self.embedding_model, 
                allow_dangerous_deserialization=True
            )
            
            # 取得文件數量，決定是否使用 BM25
            doc_count = len(self.vector_store.docstore._dict)
            print(f"📊 向量資料庫文件數量: {doc_count}")
            
            self.retriever = self.vector_store.as_retriever(
                search_kwargs={"k": self.top_k}
            )
            
            docs = list(self.vector_store.docstore._dict.values())
            self.bm25_retriever = BM25Retriever.from_documents(
                    docs,
                    k = 5
                )
               
            self.retriever_combine = EnsembleRetriever(
                            retrievers=[self.bm25_retriever, self.retriever],
                            weights=[0.5, 0.5]
                  )
        else:
            self.bm25_retriever = None
            self.retriever = None
            self.retriever_combine = None

        if self.retriever:
            self.chain = (
                {
                    "context": self.retriever_combine,
                    "question": RunnablePassthrough()
                }
                | self.prompt
                | self.model
                | StrOutputParser()
            )
        else:
            self.chain = None