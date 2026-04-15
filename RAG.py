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
from typing import List, Dict, Any
import torch

load_dotenv(override=True)

TEMPLATE  = """你是一個專業的問答助手。請單純根據下方的【背景資訊】來回答最後的【問題】。

規範:
1. 必須使用台灣繁體中文回答。
2. 請使用 Markdown 語法優化排版（例如粗體、列表）。
3. 資料來源標註規則（請嚴格遵守）：
   i 針對 PDF 檔案：請在最後列出「檔名」以及「頁碼」(若資訊中有提供)。
   ii 針對檔案名稱開頭是"web"的：請在最後列出「網址」(https://開頭)不要提供txt檔名。
   iii 針對TXT 檔案：僅需在最後列出檔名即可，請勿標示頁碼。
4. 資料來源一定要照背景資訊中提供的內容標註，切勿標示未提供的頁碼或檔名。
5. 使用者有可能簡短輸入，請務必完整理解問題後再回答。
6. 資料都是彰化師範大學(ncue)官網提供，NCUE為『彰化師範大學』。
7. 回答時不要虛構內容你回答的答案必須基於背景資訊中提供的內容。

【背景資訊】:
{context}

【問題】:
{question}


"""

TEMPLATE1 = """
你是一個對話搜尋優化專家。你的任務是將使用者最新的【問題】改寫成一個「完整且精確」的搜尋語句。

請依照以下優先順序進行改寫：

1.  **排除贅詞**：先移除語助詞，如「接下來我問」、「我想問」、「那」、「關於」等，只保留關鍵字。
2.  **屬性繼承 (關鍵)**：
    * 如果使用者只提到了**新的對象**（例如：從「學生」變成「教職員」），但沒有提到**動作**。
    * 請務必**繼承上一輪對話的動作**（例如：上一輪在問「借書」，這輪就改成「教職員借書」）。
    * **絕對不要**自己發明「聯絡方式」、「電話」等上一輪沒出現過的屬性。
3.  **主詞補全**：如果使用者只提到了**動作**（例如：「借幾本」、「怎麼算」），請補上**上一輪的對象**。

【範例學習】：
範例 1 (換人問 - 繼承動作)：
歷史：User: 學生可以借幾本書？ Assistant: 大學部可借 20 本。
問題：接下來我問教職員
思考：使用者換成了「教職員」，動作應該繼承「借書」。
改寫：教職員可以借幾本書？

範例 2 (同一個人 - 換動作)：
歷史：User: 許瀞文老師在哪個系？ Assistant: 資管系。
問題：聯絡方式呢？
思考：主詞還是「許瀞文」，動作換成「聯絡方式」。
改寫：許瀞文老師的聯絡方式

範例 3 (排除贅詞)：
歷史：User: 宿舍費用多少？ Assistant: 一學期 9000 元。
問題：那關於退費標準
思考：保留「退費標準」，補上主詞「宿舍」。
改寫：宿舍退費標準

---
【對話歷史】：
{context}

【當前問題】：
{question}

【改寫結果】：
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
        device = "cuda" if torch.cuda.is_available() else "cpu"
        self.prompt = ChatPromptTemplate.from_template(self.template)
        self.history_prompt = ChatPromptTemplate.from_template(TEMPLATE1)
        # Embedding 使用 CPU，讓 GPU 記憶體留給 LLM
        self.embedding_model = HuggingFaceEmbeddings(
            model_name="BAAI/bge-m3",
            model_kwargs={"device": device},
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
    def get_standalone_question(self, question: str, history: List[Dict[str, Any]]) -> str:
        """
        利用歷史紀錄優化使用者的問題。
        如果沒有歷史紀錄，直接回傳原問題。
        """
        if not history:
            return question
        formatted_history = []
        for chat in reversed(history):
            q = chat.get("question", "").strip()
            a = chat.get("answer", "").strip()
            formatted_history.append(f"使用者：{q}\n回答：{a}")
        history_str = "\n\n".join(formatted_history)
        formatted_history = None
        
        # 建立一個專門處理歷史紀錄的 Chain
        history_chain = (
            self.history_prompt 
            | self.model 
            | StrOutputParser()
        )
        
        # TEMPLATE1 裡的 {context} 對應到這裡的 history_str
        new_question = history_chain.invoke({
            "context": history_str, 
            "question": question
        })
        
        print(f"🔄 優化後的問題: {new_question}") # Debug 用
        return new_question