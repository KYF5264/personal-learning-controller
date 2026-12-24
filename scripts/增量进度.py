"""一个快速对话一个数据库。调用者沿用原对话写锁，缓存不跨进程共享。"""
from contextlib import closing
import json
import os
import sqlite3
from tempfile import NamedTemporaryFile
from uuid import uuid4

MAPS = {"阶段记录", "单元进度", "作答", "作答分项", "掌握状态", "缺依据"}
_snapshot = None


def clone_json(value):
    # 数据库只存 JSON 树，容器隔离，字符串和数字可直接复用。
    if type(value) is dict:
        return {k: clone_json(v) for k, v in value.items()}
    if type(value) is list:
        return [clone_json(v) for v in value]
    return value


def rows(state):
    for field, value in state.items():
        if field in MAPS and isinstance(value, dict):
            yield (field, ""), {}
            for key, item in value.items():
                yield (field, ":" + key), item
        else:
            yield (field, ""), value


def same(a, b):
    # Python 的 True == 1，但验收检查要求保留 JSON 的精确类型和顺序。
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return list(a) == list(b) and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def load(db, path):
    global _snapshot
    db.execute("BEGIN")
    token, = db.execute("SELECT token FROM revision").fetchone()
    if _snapshot and _snapshot[:2] == (path, token):
        return _snapshot[2]
    state = {}
    for field, key, value in db.execute("SELECT field,k,v FROM entries ORDER BY rowid"):
        if key:
            state[field][key[1:]] = json.loads(value)
        else:
            state[field] = json.loads(value)
    _snapshot = path, token, state
    return state


def read(path):
    try:
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
            return clone_json(load(db, path))
    except sqlite3.Error as error:
        raise ValueError(f"读取进度失败：{error}") from error


def write(path, state):
    global _snapshot
    temp = None
    try:
        if not path.exists():
            with NamedTemporaryFile(dir=path.parent, delete=False) as f:
                temp = f.name
        with closing(sqlite3.connect(temp or path)) as db, db:
            if temp:
                db.execute("CREATE TABLE revision(token TEXT)")
                db.execute("CREATE TABLE entries(field TEXT,k TEXT,v TEXT,PRIMARY KEY(field,k))")
                db.execute("INSERT INTO revision VALUES ('')")
                previous = {}
            else:
                previous = load(db, path)
            old = dict(rows(previous))
            changes = []
            for key, value in rows(state):
                prior = old.pop(key, object())
                if not same(prior, value):
                    changes.append((*key, json.dumps(value, ensure_ascii=False, allow_nan=False)))
            db.executemany("DELETE FROM entries WHERE field=? AND k=?", old.keys())
            db.executemany("INSERT INTO entries VALUES (?,?,?) ON CONFLICT(field,k) DO UPDATE SET v=excluded.v", changes)
            token = uuid4().hex
            db.execute("UPDATE revision SET token=?", (token,))
        if temp:
            os.replace(temp, path)
            temp = None
        _snapshot = path, token, clone_json(state)
    except sqlite3.Error as error:
        raise ValueError(f"保存进度失败：{error}") from error
    finally:
        if temp and os.path.exists(temp):
            os.unlink(temp)
