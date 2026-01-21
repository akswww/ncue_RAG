import os
from typing_extensions import deprecated
from langchain_community.document_loaders import PyMuPDFLoader, PyPDFDirectoryLoader,TextLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_text_splitters import TokenTextSplitter
import tiktoken


enc = tiktoken.get_encoding("cl100k_base")

class PDFExtractor():
    """PDF Extractor 用來從 PDF 檔案中提取文字內容"""

    @staticmethod
    def read_newfile(files: list[str]):
        """根據傳來的新路徑提取文件內容

        Args:
            files (list[str]): 檔案路徑列表

        Returns:
             List[Document]: 讀取到的所有檔案內容
        """
        documents = []
        for file in files:
            filetype = os.path.splitext(file)[1].lower()
            try:
                if filetype == '.pdf':
                    loader = PyMuPDFLoader(file)
                    pdf_data = loader.load()
                    documents.extend(pdf_data)
                elif filetype == '.txt':
                    loader = TextLoader(file , encoding = 'utf-8')
                    txt_data = loader.load()
                    documents.extend(txt_data)
                else:
                    continue
            except Exception as e:
                print(f"Extracting from file {file} failed: {e}")
        text_splitter = RecursiveCharacterTextSplitter(
                chunk_size=500,
                chunk_overlap=100,
                is_separator_regex=True,
                separators=[
                    r"(?<=\.tw)\n",   # 優先：在 .tw 後切
                    r"\n\n",          # 次優先：段落
                    r"\n",            # 再次：換行
                    r"(?<=[。！？])", # 中文句號
                    r"(?<=[；，])",   # 中文標點
                    r" ",             # 空格
                    r"",              # 最後：逐字元
                ]
        )
        chunk = text_splitter.split_documents(documents)
        for c in chunk:
            file_name = os.path.basename(c.metadata.get("source", "unknown"))
            print("\33[32m"+"file_name:"+file_name+"\033[0m")
            if(file_name.endswith(".pdf")):
                c.page_content += f"\n\n 資料來源：{file_name} 頁碼：{c.metadata.get('page_number','未知')}"
            elif file_name[:4] == 'web_':
                    file_name = os.path.join("./filelist" , file_name)
                    with open(file_name, 'r', encoding='utf-8') as f:
                        first_line = f.readline().strip()
                    print("\33[32m"+"first_line:"+first_line+"\033[0m")
                    c.page_content += f"\n\n {first_line}"
            elif file_name.endswith(".txt") and file_name[:4] != 'web_':
                    c.page_content += f"\n\n 資料來源：{file_name}"          
        return chunk
    @staticmethod
    def extract(path: str):
        """根據路徑提取 PDF 文件內容

        Args:
            path (str): 檔案/資料夾路徑

        Returns:
            List[Document]: 讀取到的所有 PDF 檔案內容
        """

        try:
            documents = []
            for root, dirs, files in os.walk(path):
                for file in files:
                    file_name = os.path.join(root, file)
                    if file_name.lower().endswith(".pdf"):
                        loader = PyMuPDFLoader(file_name)
                        pdf_data = loader.load()
                        documents.extend(pdf_data)
                    elif file_name.lower().endswith(".txt"):
                        loader = TextLoader(file_name)
                        txt_data = loader.load()
                        documents.extend(txt_data)
                    else:
                        continue
            # docs = [d for d in documents if d.page_content and d.page_content.strip()]
            text_splitter = RecursiveCharacterTextSplitter(
                chunk_size=500,
                chunk_overlap=100,
                is_separator_regex=True,
                separators=[
                    r"(?<=\.tw)\n",   # 優先：在 .tw 後切
                    r"\n\n",          # 次優先：段落
                    r"\n",            # 再次：換行
                    r"(?<=[。！？])", # 中文句號
                    r"(?<=[；，])",   # 中文標點
                    r" ",             # 空格
                    r"",              # 最後：逐字元
                ]
            )
            chunk = text_splitter.split_documents(documents)
            # print("chunk length:", chunk)
            for c in chunk:
                file_name = os.path.basename(c.metadata.get("source", "unknown"))
                if(file_name.endswith(".pdf")):
                    c.page_content += f"\n\n 資料來源：{file_name} 頁碼：{c.metadata.get('page_number','未知')}"
                else:
                    c.page_content += f"\n\n 資料來源：{file_name}"
            return chunk
        except Exception as e:
            print(f"Extracting from PDF failed: {e}")
            return None
        
    def read_pdf(self,path):
        """讀檔案案或資料夾內容"""
        if os.path.isdir(path):
            loader = PyPDFDirectoryLoader(path)
            pdf_data = loader.load()
        elif os.path.isfile(path):
            loader = PyMuPDFLoader(path)
            pdf_data = loader.load()
        return "\n".join(d.page_content for d in pdf_data)
    
     
    def get_chumk(self, path, max_token, cover_token):
        """取得分段內容"""
        
        text = self.read_pdf(path=path)
        lines = text.splitlines()

        chumks = []
        curr_tokens = []
        token_total = max_token - cover_token
        for line in lines:
            line = line.strip()
            tokens = enc.encode(line)
            token_len  = len(tokens)
            if token_len >= max_token:
                if(curr_tokens):
                    chumks.append(enc.decode(curr_tokens))
                    curr_tokens = []
                    
                num_chunks = (token_len + token_total - 1) // token_total
                for i in range(num_chunks):
                    start = i * token_total
                    end = min(token_len, start + token_total)
                    chunk_tokens = tokens[start:end]
                    chumk_part = enc.decode(chunk_tokens)
                    if(i>0 and chumks):
                        prechumk = chumks[-1]
                        prechumk = prechumk[-cover_token:] if len(prechumk) > cover_token else prechumk
                        chumk_part = prechumk + chumk_part
                    
                    chumks.append(chumk_part)
                    curr_tokens = []
            elif len(curr_tokens) + token_len +1 <= token_total:
                curr_tokens.extend(tokens + enc.encode("\n"))
            else:
                if curr_tokens:
                    chumks.append(enc.decode(curr_tokens))
                if chumks:
                    prechumk = chumks[-1]
                    prechumk = prechumk[-cover_token:] if len(prechumk) > cover_token else prechumk
                    curr_tokens = enc.encode(prechumk) + tokens + enc.encode("\n")
                else:
                    curr_tokens = tokens
        if curr_tokens:
            chumks.append(enc.decode(curr_tokens))

        return chumks

