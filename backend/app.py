import os
from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from flask import Flask, jsonify, request
from pymongo import MongoClient, ReturnDocument
from pymongo.errors import PyMongoError

app = Flask(__name__)

# Compose and Kubernetes both set MONGO_URI=mongodb://mongodb:27017/taskdb
MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017/taskdb")
client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)
tasks = client.get_default_database()["tasks"]


def to_json(doc):
    return {
        "id": str(doc["_id"]),
        "title": doc["title"],
        "done": doc.get("done", False),
        "created": doc["created"].isoformat(),
    }


def parse_id(value):
    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        return None


@app.errorhandler(PyMongoError)
def database_down(_err):
    return jsonify(error="database unavailable"), 503


@app.get("/api/health")
def health():
    client.admin.command("ping")  # raises PyMongoError -> 503 if MongoDB is unreachable
    return jsonify(status="ok")


@app.get("/api/tasks")
def list_tasks():
    return jsonify([to_json(t) for t in tasks.find().sort("created", -1)])


@app.post("/api/tasks")
def create_task():
    data = request.get_json(silent=True) or {}
    title = str(data.get("title", "")).strip()
    if not title:
        return jsonify(error="title is required"), 400
    doc = {"title": title[:200], "done": False, "created": datetime.now(timezone.utc)}
    doc["_id"] = tasks.insert_one(doc).inserted_id
    return jsonify(to_json(doc)), 201


@app.put("/api/tasks/<task_id>")
def update_task(task_id):
    oid = parse_id(task_id)
    data = request.get_json(silent=True) or {}
    if oid is None or "done" not in data:
        return jsonify(error="send {\"done\": true|false} to a valid task id"), 400
    doc = tasks.find_one_and_update(
        {"_id": oid},
        {"$set": {"done": bool(data["done"])}},
        return_document=ReturnDocument.AFTER,
    )
    if doc is None:
        return jsonify(error="task not found"), 404
    return jsonify(to_json(doc))


@app.delete("/api/tasks/<task_id>")
def delete_task(task_id):
    oid = parse_id(task_id)
    if oid is None:
        return jsonify(error="invalid task id"), 400
    if tasks.delete_one({"_id": oid}).deleted_count == 0:
        return jsonify(error="task not found"), 404
    return "", 204
