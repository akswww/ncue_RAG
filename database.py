import mysql.connector
from mysql.connector import pooling
from typing import Optional, List, Dict, Any, Tuple
from contextlib import contextmanager
import os

class SQL:
    def __init__(self):
        # 使用連線池，自動管理連線生命週期
        self._pool = pooling.MySQLConnectionPool(
            pool_name="rag_pool",
            pool_size=32,              # 連線池大小
            pool_reset_session=True,  # 每次取得連線時重置 session
            host="mysql",
            user="E107",
            password='123',
            autocommit=True
        )
        
        self._init_database()
        self._init_table()
    
    @contextmanager
    def _get_connection(self):
        """從連線池取得連線，用完自動歸還"""
        conn = self._pool.get_connection()
        cur = conn.cursor()
        cur.execute("USE rag_db")
        cur.close()
        try:
            yield conn
        finally:
            conn.close()  # 歸還到連線池，而非真正關閉
    
    def _init_database(self):
        """檢查 db 是否存在，不存在則建立"""
        conn = self._pool.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("SHOW DATABASES LIKE 'rag_db'")
                if cur.fetchone() is None:
                    cur.execute("CREATE DATABASE rag_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
                    print("資料庫 rag_db 已建立")
                else:
                    print("資料庫 rag_db 已存在")
        finally:
            conn.close()
    
    def _init_table(self):
        """檢查表是否存在，不存在則建立"""
        with self._get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SHOW TABLES LIKE 'qa_table'")
                if cur.fetchone() is None:
                    cur.execute("""
                        CREATE TABLE qa_table ( 
                            id INT NOT NULL PRIMARY KEY AUTO_INCREMENT COMMENT '編號',
                            create_time DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '建立時間',
                            question TEXT NOT NULL COMMENT '問題欄位',
                            answer TEXT NOT NULL COMMENT '回答欄位'
                        ) COMMENT '問答資料表'
                    """)
                    print("表格 qa_table 已建立")
                else:
                    print("表格 qa_table 已存在")
    
    def add_qa(self, question: str, answer: str) -> str:
        """新增一筆，回傳 id + question"""
        sql = "INSERT INTO qa_table (question, answer) VALUES (%s, %s)"
        with self._get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (question, answer))
                return str(cur.lastrowid) + "  " + question
        
    def get_by_id(self, qa_id: int) -> Optional[Dict[str, Any]]:
        """用 id 查一筆（dict 形式），找不到回傳 None"""
        sql = "SELECT id, create_time, question, answer FROM qa_table WHERE id=%s"
        with self._get_connection() as conn:
            with conn.cursor(dictionary=True) as cur:
                cur.execute(sql, (qa_id,))
                return cur.fetchone()

    def search_keyword(self, keyword: str, limit: int = 50) -> List[Dict[str, Any]]:
        """依關鍵字搜尋 question/answer（LIKE）"""
        like = f"%{keyword}%"
        sql = """
        SELECT id, create_time, question, answer
        FROM qa_table
        WHERE question LIKE %s OR answer LIKE %s
        ORDER BY id DESC
        LIMIT %s
        """
        with self._get_connection() as conn:
            with conn.cursor(dictionary=True) as cur:
                cur.execute(sql, (like, like, limit))
                return cur.fetchall()

    def update_qa(self, qa_id: int, question: str, answer: str) -> int:
        """更新一筆，回傳影響筆數"""
        sql = "UPDATE qa_table SET question=%s, answer=%s WHERE id=%s"
        with self._get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (question, answer, qa_id))
                return cur.rowcount

    def delete_by_id(self, qa_id: int) -> int:
        """刪除一筆，回傳刪除筆數（0 或 1）"""
        sql = "DELETE FROM qa_table WHERE id=%s"
        with self._get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (qa_id,))
                return cur.rowcount

    def list_all(self) -> List[Dict[str, Any]]:
        """列出所有資料"""
        sql = "SELECT id, question FROM qa_table ORDER BY id"
        with self._get_connection() as conn:
            with conn.cursor(dictionary=True) as cur:
                cur.execute(sql)
                return cur.fetchall()