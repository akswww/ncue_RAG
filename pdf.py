import os
import json
from typing_extensions import deprecated
from langchain_community.document_loaders import PyMuPDFLoader, PyPDFDirectoryLoader,TextLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_text_splitters import TokenTextSplitter
from langchain_community.chat_models import ChatOllama
from langchain_core.documents import Document
import tiktoken


enc = tiktoken.get_encoding("cl100k_base")

GROUP_NAMES = ["採編暨綜合業務組", "讀者服務組", "網路與資訊系統管理組", "系統開發組"]


def _split_by_group_headers(full_text: str, min_section_len: int = 500) -> list[tuple[str, str]]:
    """依組別標題把文字切成 (組別名, 該組文字) list。
    只比對獨立成一行的組別名稱，避免「讀者服務組館員輪流」這類子字串誤觸發。
    相同組別的多段自動合併。
    """
    lines = full_text.splitlines()
    all_positions = []
    pos = 0
    for line in lines:
        stripped = line.strip()
        if stripped in GROUP_NAMES:
            all_positions.append((pos, stripped))
        pos += len(line) + 1
    all_positions.sort()

    raw_sections = []
    for i, (start, name) in enumerate(all_positions):
        end = all_positions[i + 1][0] if i + 1 < len(all_positions) else len(full_text)
        section_text = full_text[start:end]
        if len(section_text) >= min_section_len:
            raw_sections.append((name, section_text))

    # 合併相同組別的多段（避免同一組被切成兩段導致計算錯誤）
    merged: dict[str, str] = {}
    for name, text in raw_sections:
        merged[name] = merged.get(name, "") + "\n" + text

    return list(merged.items())


JOB_TITLES = {"組長", "專員", "組員", "辦事員", "行政組員", "專案助理", "專案行政組員",
              "門禁人員", "資料管理師", "技術員", "技士", "圖資長"}


def _parse_members_by_regex(text: str) -> list[str]:
    """職稱在一行、之後是姓名的固定格式，直接解析，不依賴 LLM。
    跳過空白行，避免職稱和姓名之間有空行時漏抓。
    """
    lines = [l.strip() for l in text.splitlines()]
    members = []
    i = 0
    while i < len(lines):
        if lines[i] in JOB_TITLES:
            j = i + 1
            while j < len(lines) and lines[j] == "":
                j += 1
            if j < len(lines):
                name = lines[j]
                if name and name not in JOB_TITLES and name not in members:
                    members.append(name)
            i = j + 1
        else:
            i += 1
    return members


def extract_group_summaries(documents: list, source_hint: str = "", model_name: str = "gpt-oss:20b") -> list[Document]:
    """
    從文件中抽取「組別 → 成員」結構，產生彙整用的 summary chunk。
    依組別標題切段後用 regex 解析，100% 準確不漏人。
    """
    full_text = "\n".join(d.page_content for d in documents)
    if not full_text.strip():
        return []

    sections = _split_by_group_headers(full_text)
    if not sections:
        return []

    summary_chunks = []
    for group_name, section_text in sections:
        print(f"\033[33m[DEBUG] {group_name} 段落行列表:\033[0m")
        print([l.strip() for l in section_text.splitlines() if l.strip()])
        members = _parse_members_by_regex(section_text)
        if not members:
            continue
        content = f"{group_name} 共有 {len(members)} 名成員：{'、'.join(members)}"
        if source_hint:
            content += f"\n\n {source_hint}"
        summary_chunks.append(Document(
            page_content=content,
            metadata={"source": source_hint, "type": "group_summary", "group": group_name}
        ))
        print(f"\033[36m[摘要chunk] {content}\033[0m")

    return summary_chunks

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
        summary_chunks = []
        for file in files:
            filetype = os.path.splitext(file)[1].lower()
            try:
                if filetype == '.pdf':
                    loader = PyMuPDFLoader(file)
                    pdf_data = loader.load()
                    documents.extend(pdf_data)
                elif filetype == '.txt':
                    loader = TextLoader(file, encoding='utf-8')
                    txt_data = loader.load()
                    documents.extend(txt_data)
                    base = os.path.basename(file)
                    if base[:4] == 'web_':
                        filelist_path = os.path.join("./filelist", base)
                        with open(filelist_path, 'r', encoding='utf-8') as f:
                            source_hint = f.readline().strip()
                        summary_chunks.extend(extract_group_summaries(txt_data, source_hint=source_hint))
                else:
                    continue
            except Exception as e:
                print(f"Extracting from file {file} failed: {e}")
        text_splitter = RecursiveCharacterTextSplitter(
                chunk_size=500,
                chunk_overlap=100,
                is_separator_regex=True,
                separators=[
                    r"(?<=\.tw)\n",
                    r"\n\n",
                    r"\n",
                    r"(?<=[。！？])",
                    r"(?<=[；，])",
                    r" ",
                    r"",
                ]
        )
        chunk = text_splitter.split_documents(documents)
        for c in chunk:
            file_name = os.path.basename(c.metadata.get("source", "unknown"))
            print("\33[32m"+"file_name:"+file_name+"\033[0m")
            if file_name.endswith(".pdf"):
                c.page_content += f"\n\n 資料來源：{file_name} 頁碼：{c.metadata.get('page_number','未知')}"
            elif file_name[:4] == 'web_':
                filelist_path = os.path.join("./filelist", file_name)
                with open(filelist_path, 'r', encoding='utf-8') as f:
                    first_line = f.readline().strip()
                print("\33[32m"+"first_line:"+first_line+"\033[0m")
                c.page_content += f"\n\n {first_line}"
            elif file_name.endswith(".txt"):
                c.page_content += f"\n\n 資料來源：{file_name}"

        chunk.extend(summary_chunks)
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

