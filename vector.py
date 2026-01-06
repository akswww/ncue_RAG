import os
from langchain_community.vectorstores import FAISS
from langchain_community.embeddings import HuggingFaceEmbeddings
class RAGVectorDB:
    def __init__(self, texts, embedding_model):
        """建立或載入 FAISS 向量資料庫"""
        self.texts = texts
        self.embedding_model = embedding_model
        self.vector_store = None

        if(embedding_model is None):
            self.embedding_model = HuggingFaceEmbeddings(model_name="BAAI/bge-m3")

        # 若存在已存檔的向量資料庫 → 直接載入
        if os.path.exists("faiss_index"):
            print("🔹 已存在 FAISS 向量資料庫，直接載入...")
            self.vector_store = FAISS.load_local(
                "faiss_index", self.embedding_model, allow_dangerous_deserialization=True
            )
        else:
            print("🆕 建立新的 FAISS 向量資料庫...")
            # 建立新向量庫
            if isinstance(self.texts, str):
                self.vector_store = FAISS.from_texts([self.texts], embedding=self.embedding_model)
            elif isinstance(self.texts, list):
                self.vector_store = FAISS.from_documents(self.texts, embedding=self.embedding_model)
            else:
                raise ValueError("texts 必須是 str 或 list[str]")
            # 儲存索引
            self.vector_store.save_local("faiss_index")

    def save(self, path="faiss_index"):
        """儲存向量索引"""
        self.vector_store.save_local(path)
        print(f"✅ 向量資料庫已儲存到：{path}")
    
    def delete_index(self, filename):
        """刪除指定的向量索引檔案"""
        if not self.vector_store:
            return "向量資料庫還沒載入"
        documents = self.vector_store.docstore._dict
        ids_delete = []
        for doc_id, doc in documents.items():
            source = doc.metadata.get("source", "")
            # print("source:", source)
            if source.endswith(filename):
                ids_delete.append(doc_id)
            
        if ids_delete:
            self.vector_store.delete(ids = ids_delete)
            self.vector_store.save_local("faiss_index")
            print(f"成功刪除 {filename}，共移除 {len(ids_delete)} 個片段")
        else:
            print(f"找不到對應的文件：{filename}")

    def retrieve(self, query, k=3):
        """根據查詢文字檢索最相似的文本"""
        if not self.vector_store:
            raise ValueError("請先建立或載入向量資料庫")
        retriever = self.vector_store.as_retriever(search_kwargs={"k": k})
        results = retriever.get_relevant_documents(query)
        return [r.page_content for r in results]
