import sqlite_utils
from pathlib import Path
from datetime import datetime

DB_PATH = Path("splitter.db")

def init_db():
    db = sqlite_utils.Database(DB_PATH)
    
    # Documents table
    if "documents" not in db.table_names():
        db["documents"].create({
            "id": int,
            "filename": str,
            "upload_time": str,
            "method": str,
            "model": str,
            "status": str,
        }, pk="id")
        
    # Chapters table
    if "chapters" not in db.table_names():
        db["chapters"].create({
            "id": int,
            "document_id": int,
            "title": str,
            "content": str, # Markdown content
            "start_page": int, # PDF page index
            "file_path": str, # Path to generated PDF
        }, pk="id", foreign_keys=[("document_id", "documents", "id")])
        
    return db

def save_document(filename, method, model):
    db = init_db()
    return db["documents"].insert({
        "filename": filename,
        "upload_time": datetime.now().isoformat(),
        "method": method,
        "model": model,
        "status": "processing"
    }).last_pk

def update_document_status(doc_id, status):
    db = init_db()
    db["documents"].update(doc_id, {"status": status})

def save_chapter(doc_id, title, content, start_page, file_path):
    db = init_db()
    db["chapters"].insert({
        "document_id": doc_id,
        "title": title,
        "content": content,
        "start_page": start_page,
        "file_path": str(file_path)
    })
