"""One Lambda function: serves the app and its API."""
import base64
import json
import logging
import math
import os
import pathlib
import re
import secrets
import threading
import time

import orders
import planner
from store import store

log = logging.getLogger()
HERE = pathlib.Path(__file__).parent
FILES = {"/": ("index.html", "text/html; charset=utf-8"),
         "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
         "/icon.png": ("icon.png", "image/png")}
ROUTE = re.compile(r"/api/plan/([A-Za-z0-9_-]{8,24})(?:/(clock|order|rate))?")
FAMILY = re.compile(r"[A-Za-z0-9-]{16,40}")
SHOWN = ("status", "step", "error", "plan", "clock", "orders")


class Bad(Exception):
    def __init__(self, status, code):
        self.status, self.code = status, code


def reply(status, body):
    return {"statusCode": status, "body": json.dumps(body),
            "headers": {"content-type": "application/json", "cache-control": "no-store"}}


def now_ms():
    return int(time.time() * 1000)


def number(v, low, high):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise Bad(400, "bad_request")
    return max(low, min(high, v))


def view(pid, row):
    return {"id": pid, "now": now_ms(), **{k: row.get(k) for k in SHOWN}}


def make_plan(b):
    """Save the request, start the agent in the background, and answer at once."""
    name, diet, family = b.get("movie"), b.get("diet", "veg"), b.get("family")
    if not isinstance(name, str) or not name.strip() or len(name) > 100 or diet not in planner.RANK:
        raise Bad(400, "bad_request")
    likes = b.get("likes") if isinstance(b.get("likes"), list) else []
    ask = {"name": name.strip(), "diet": diet,
           "temp": None if b.get("temp") is None else number(b["temp"], -50, 60),
           "likes": [k for k in likes[:20] if isinstance(k, str) and k in planner.SNACKS],
           "wishes": b["wishes"].strip()[:120] if isinstance(b.get("wishes"), str) else ""}
    family = family if isinstance(family, str) and FAMILY.fullmatch(family) else None
    pid = secrets.token_urlsafe(9)
    row = {"status": "thinking", "step": 0, "error": None, "plan": None, "ask": ask, "family": family,
           "clock": {"pos": 0, "playing": False, "speed": 1, "at": now_ms()}}
    if not os.environ.get("MODEL_ID"):
        row.update(plan=planner.sample(ask["name"], ask["temp"], diet, ask["likes"]), status="ready")
    store.create(pid, row)
    if row["status"] == "thinking":
        try:
            start_agent(pid)
        except Exception:
            log.exception("agent could not start")
            store.save(pid, plan=planner.sample(ask["name"], ask["temp"], diet, ask["likes"]), status="ready")
    return reply(200, view(pid, store.get(pid)))


def start_agent(pid):
    """On AWS the function calls itself in the background. On a laptop a thread does it."""
    if os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
        import boto3
        boto3.client("lambda").invoke(FunctionName=os.environ["AWS_LAMBDA_FUNCTION_NAME"], InvocationType="Event",
                                      Payload=json.dumps({"job": pid}))
    else:
        threading.Thread(target=think, args=(pid,), daemon=True).start()


def think(pid):
    row = store.get(pid)
    if not row or row["status"] != "thinking":
        return
    ask, error = row["ask"], None
    try:
        import agent
        taste = store.taste(row["family"]) if row["family"] else []
        step = lambda n: store.save(pid, step=n)
        try:
            plan = agent.plan_movie(**ask, taste=taste, step=step)
        except ValueError:  # the plan did not pass the checks, so let the agent try once more
            log.exception("plan rejected")
            plan = agent.plan_movie(**ask, taste=taste, step=step)
        error = None if plan else "unknown_movie"
    except Exception:
        log.exception("agent failed")
        plan = planner.sample(ask["name"], ask["temp"], ask["diet"], ask["likes"])
    if not plan:
        plan = planner.builtin(ask["name"], ask["temp"], ask["diet"], ask["likes"])
    store.save(pid, plan=plan, status="ready" if plan else "failed", error=None if plan else error)


def learn(row, event, food, beat, **more):
    if row["family"]:
        store.learn(row["family"], {"event": event, "food": food, "feeling": beat["emotion"], "celsius": row["ask"]["temp"], **more})


def change(pid, what, b):
    row = store.get(pid)
    if not row or not row["plan"]:
        raise Bad(404, "no_plan")
    length, beats = row["plan"]["len"], row["plan"]["beats"]
    if what == "clock":
        clock = {"pos": number(b.get("pos"), 0, length), "playing": b.get("playing") is True,
                 "speed": number(b.get("speed", 1), 1, 120), "at": now_ms()}
        store.save(pid, clock=clock, reset=b.get("reset") is True)
        return reply(200, view(pid, store.get(pid)))
    i = b.get("beat")
    if type(i) is not int or not 0 <= i < len(beats) or "options" not in beats[i]:
        raise Bad(400, "bad_request")
    beat, options = beats[i], beats[i]["options"]
    if what == "order":
        k, state = b.get("option", 0), b.get("state")
        if type(k) is not int or not 0 <= k < len(options) or state not in ("ordered", "skipped"):
            raise Bad(400, "bad_request")
        order = {"state": state, "option": k, "when": number(b.get("when", 0), 0, length)}
        if not store.claim(pid, str(i), order):
            return reply(409, view(pid, store.get(pid)))
        if state == "ordered":
            orders.place_order(options[k]["name"])
            learn(row, "ordered", options[k]["name"], beat, **({"chosen_over": options[0]["name"]} if k else {}))
        else:
            learn(row, "skipped", options[k]["name"], beat)
    else:
        done, loved = row["orders"].get(str(i)), b.get("loved")
        if not done or done["state"] != "ordered" or not isinstance(loved, bool):
            raise Bad(400, "bad_request")
        if store.claim(pid, f"r{i}", {"loved": loved}):
            learn(row, "loved" if loved else "disliked", options[done["option"]]["name"], beat)
    return reply(200, view(pid, store.get(pid)))


def handler(event, context=None):
    if "job" in event:  # our own background call
        return think(event["job"])
    method, path = event["requestContext"]["http"]["method"], event["rawPath"]
    try:
        if method == "GET" and path in FILES:
            name, kind = FILES[path]
            return {"statusCode": 200, "isBase64Encoded": True, "headers": {"content-type": kind},
                    "body": base64.b64encode((HERE / name).read_bytes()).decode()}
        m = ROUTE.fullmatch(path)
        if method == "GET" and m and not m[2]:
            row = store.get(m[1])
            return reply(200, view(m[1], row)) if row else reply(404, {"error": "no_plan"})
        if method == "POST" and (path == "/api/plan" or (m and m[2])):
            raw = event.get("body") or "{}"
            if event.get("isBase64Encoded"):
                raw = base64.b64decode(raw)
            if len(raw) > 4000:
                raise Bad(413, "too_big")
            try:
                body = json.loads(raw)
            except ValueError:
                raise Bad(400, "bad_request")
            if not isinstance(body, dict):
                raise Bad(400, "bad_request")
            return make_plan(body) if path == "/api/plan" else change(m[1], m[2], body)
        return reply(404, {"error": "not_found"})
    except Bad as e:
        return reply(e.status, {"error": e.code})
    except Exception:  # the app then carries on with its own sample data
        log.exception("request failed")
        return reply(500, {"error": "server"})
