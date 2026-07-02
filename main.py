import os
from flask import Flask, request, render_template, abort, jsonify, send_from_directory, Response, stream_with_context
from RAG import RAG
from pdf import PDFExtractor
from vector import RAGVectorDB
from langchain_community.embeddings import HuggingFaceEmbeddings
import shutil
from langchain_community.vectorstores import FAISS          
import torch
import requests
import hashlib
import json
from bs4 import BeautifulSoup


from linebot.v3 import (
    WebhookHandler
)
from linebot.v3.exceptions import (
    InvalidSignatureError
)
from linebot.v3.messaging import (
    Configuration,
    ApiClient,
    MessagingApi,
    MessagingApiBlob,
    ReplyMessageRequest,
    TextMessage,
    Emoji,
    VideoMessage,
    AudioMessage,
    ImageMessage,
    StickerMessage,
    LocationMessage,
    
)
from linebot.v3.webhooks import (
    MessageEvent,
    TextMessageContent,
    FileMessageContent
)
from database import SQL
import gc

app = Flask(__name__)
app.config["ENV"] = "development"
app.config["DEBUG"] = False
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024
app.config["ALLOWED_EXTENSIONS"] = [".pdf", ".txt"]
configuration = Configuration(access_token='WyN8y9WoPBoD3xA7fNQlvI2i2HoTID3ijsuL2FveaMaX9vCIUMtGd8590BTPH76b2GmXZOH8lK3P9kNr6gIZM5JRirCoIhZlxjgKE1gxW9fB7OWdUdlkg0jvVQjtr6oyy84c+LUXdcyXg5YvyCZPOAdB04t89/1O/w1cDnyilFU=')
handler = WebhookHandler('f66dcd3fbe7b4e6b6b38a3bb20f270d1')
pending_files = []
sql = SQL()       


if os.path.exists("./faiss_index"):
    rag = RAG()
    rag.reload_vector_store()
    vectordb = RAGVectorDB(texts="", embedding_model=rag.embedding_model)
else:
    texts = PDFExtractor.extract("./filelist")
    rag = RAG()
    vectordb = RAGVectorDB(texts=texts, embedding_model=rag.embedding_model)
    del texts  # 立即釋放 texts
    gc.collect()
    rag.reload_vector_store()

def allowed_file(filename):
    ext = "." + filename.rsplit('.', 1)[1].lower()
    return ext in app.config["ALLOWED_EXTENSIONS"]


@app.route("/")
def index():
    return render_template("index.html")

@app.route("/extractweb", methods=["POST"])
def extract_web():
    """
    從網頁提取內容並加入向量資料庫（整頁文字全部讀進來）
    """
    url = request.form.get("url")
    if not url:
        return "URL is required."

    try:
        resp = requests.get(url, timeout=20)
    except Exception as e:
        return f"Failed to retrieve the webpage: {e}"

    if resp.status_code != 200:
        return f"Failed to retrieve the webpage. HTTP {resp.status_code}"

    html = resp.text

    # 1. 用 BeautifulSoup 解析整個 HTML
    soup = BeautifulSoup(html, "lxml")

    # 2. 移除 script / style / noscript 等沒用的 tag
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    # 3. 只取 <body> 裡的文字（如果沒有 body，就整個 soup）
    body = soup.body if soup.body else soup

    # 用換行分隔，strip=True 去掉前後空白
    full_text = body.get_text("\n", strip=True)
    lines = [line for line in (l.strip() for l in full_text.splitlines()) if line]
    full_text_clean = "\n".join(lines)
    url_hash = hashlib.md5(url.encode("utf-8")).hexdigest()
    filename = f"web_{url_hash}.txt"
    if os.path.exists(f"./filelist/{filename}"):
        vectordb.delete_index(filename)
        rag.reload_vector_store()
        
    filepath = os.path.join("./filelist", filename)
    pending_files.append(filename)

    with open(filepath, "w", encoding="utf-8") as f:
        f.write(f"來源網址: {url}\n")
        f.write(full_text_clean)

    return full_text_clean

@app.route("/updatefile", methods=["POST"])
def upload_file():
    """
    上傳檔案到 filelist 資料夾
    """
    file = request.files.get("file")

    if not file:
        return "No file received"

    if not allowed_file(file.filename):
        return "Incorrect file format"

    os.makedirs("./filelist", exist_ok=True)
    if os.path.exists("./filelist/" + file.filename):

        vectordb.delete_index(file.filename)
        os.remove("./filelist/" + file.filename)
        rag.reload_vector_store()
    file.save(os.path.join("./filelist", file.filename))
    if file.filename not in pending_files:
        pending_files.append(file.filename)
    return "File uploaded successfully"


@app.route("/createdb", methods=["GET"])
def create_db():
    """
    建立向量資料庫
    """

    global pending_files
    if not os.path.isdir("filelist"):
        return "No files uploaded"
    filelist = []

    if os.path.exists("./faiss_index") and pending_files:
        
        for filename in pending_files:
            filepath = os.path.join("./filelist", filename)
            filelist.append(filepath)
        print("filelist:", filelist)
        
        pdftest = PDFExtractor()
        newtexts = pdftest.read_newfile(files = filelist)
        print("newtexts:", newtexts)

        vectordb.vector_store.add_documents(newtexts)
        vectordb.save("./faiss_index")
        del newtexts
        del pdftest
        filelist = []
        pending_files = []
        # 同步兩個物件
        rag.reload_vector_store()
        torch.cuda.empty_cache()
    return "Vector database created successfully"


@app.route("/question", methods=["POST"])
def question_api():
    """
    根據使用者提問，回傳 RAG 答案
    """
    
    question = request.form.get("question")
    user_id = request.form.get("user_id")
    
    if not question:
        return "Question is required."
    if(question == "!check"):
        data = sql.list_all()
        return jsonify({"type": "list", "items": data})
    elif (question == "!filelist"):
        folder_path = "./filelist"
        files = os.listdir(folder_path)
        return jsonify({"type": "file", "items": files})
    else:
        original_question = question
        history = sql.get_history_by_user(user_id)
        if history: 
            question = rag.get_standalone_question(question, history)
        answer = rag.chain.invoke(question)
        sql.add_qa(question, answer)
        sql.add_history(user_id, "web", original_question, answer)
    return answer


@app.route("/question_stream", methods=["POST"])
def question_stream():
    """
    Streaming 版本的問答 API，使用 SSE 逐字回傳 vLLM 的輸出
    """
    question = request.form.get("question")
    user_id = request.form.get("user_id")

    if not question:
        return "Question is required.", 400
    if not rag.chain:
        return "向量資料庫尚未建立。", 503

    original_question = question
    history = sql.get_history_by_user(user_id)
    if history:
        question = rag.get_standalone_question(question, history)

    def generate(q, orig_q, uid):
        full_answer = ""
        try:
            for chunk in rag.chain.stream(q):
                if chunk:
                    full_answer += chunk
                    yield f"data: {json.dumps(chunk)}\n\n"
        except Exception as e:
            yield f"data: {json.dumps('[ERROR] ' + str(e))}\n\n"
        finally:
            if full_answer:
                sql.add_qa(q, full_answer)
                sql.add_history(uid, "web", orig_q, full_answer)
            yield "data: [DONE]\n\n"

    return Response(
        stream_with_context(generate(question, original_question, user_id)),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.route("/search_id", methods=["POST"])
def search_id():
    """
    根據 id 查詢詳細資料
    """
    qa_id = request.form.get("id")
    if not qa_id:
        return "ID is required."
    result = sql.get_by_id(int(qa_id))
    if result:
        return f"**問題：** {result['question']}\n\n**答案：** {result['answer']}"
    return "找不到該筆資料"

@app.route("/preview", methods=["GET"])
def preview_file():
    """
    預覽 filelist 資料夾中的檔案（不下載）
    """
    filename = request.args.get("filename")
    if not filename:
        return "Filename is required.", 400
    folder_path = "./filelist"
    # 安全檢查：防止路徑遍歷攻擊
    safe_filename = os.path.basename(filename)
    file_path = os.path.join(folder_path, safe_filename)
    if not os.path.exists(file_path):
        return "File not found.", 404
    return send_from_directory(folder_path, safe_filename, as_attachment=False)


# ======================== LINE BOT ========================
@app.route("/callback", methods=['POST'])
def callback():
    signature = request.headers['X-Line-Signature']
    body = request.get_data(as_text=True)
    try:
        handler.handle(body, signature)
    except InvalidSignatureError:
        abort(400)
    return 'OK'

@handler.add(MessageEvent, message=TextMessageContent)
def handle_message(event):
    """處理line 傳來的文字訊息"""
    with ApiClient(configuration) as api_client:
        line_bot_api = MessagingApi(api_client)
        answer = rag.chain.invoke(event.message.text)
        line_bot_api.reply_message_with_http_info(
            ReplyMessageRequest(
                reply_token=event.reply_token,
                messages=[TextMessage(text=answer)]
            )
        )
@handler.add(MessageEvent, message=FileMessageContent)
def handle_file_message(event):
    """處理line 傳來的檔案訊息"""
    message_id = event.message.id
    filename = event.message.file_name
    save_dir = "./filelist"
    save_path = os.path.join(save_dir, filename)
    with ApiClient(configuration) as api_client:
        line_bot_blob = MessagingApiBlob(api_client)
        line_bot_api = MessagingApi(api_client)
        file_content = line_bot_blob.get_message_content(message_id)
        with open(save_path, 'wb') as fd:
                fd.write(file_content)
        pending_files.append(filename)
        line_bot_api.reply_message_with_http_info(
            ReplyMessageRequest(
                reply_token=event.reply_token,
                messages=[TextMessage(text="檔案已收到並儲存。")]
            )
        )
        
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, threaded=True)
