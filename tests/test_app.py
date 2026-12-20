import json
import pathlib
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

SRC = pathlib.Path(__file__).parents[1] / "src"
sys.path[:0] = [str(SRC), str(pathlib.Path(__file__).parent)]
import agent
import app
import movies
import planner
import store
from fake_model import Fake, answer, beat, food

FAMILY = "abcdef0123456789abcd"


def call(method, path, body=None):
    r = app.handler({"rawPath": path, "requestContext": {"http": {"method": method}},
                     "body": body if isinstance(body, str) else json.dumps(body or {})})
    return r["statusCode"], json.loads(r["body"])


@pytest.fixture(params=["memory", "dynamo"])
def db(request, monkeypatch):
    monkeypatch.delenv("MODEL_ID", raising=False)
    if request.param == "memory":
        monkeypatch.setattr(app, "store", store.Memory())
        yield
        return
    import boto3
    from moto import mock_aws
    for k, v in {"AWS_DEFAULT_REGION": "ap-south-1", "AWS_ACCESS_KEY_ID": "x", "AWS_SECRET_ACCESS_KEY": "x"}.items():
        monkeypatch.setenv(k, v)
    with mock_aws():
        boto3.client("dynamodb").create_table(
            TableName="t", BillingMode="PAY_PER_REQUEST", KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}])
        monkeypatch.setattr(app, "store", store.Dynamo("t"))
        yield


def new(movie="Home Alone", **kw):
    return call("POST", "/api/plan", {"movie": movie, "temp": 9, "diet": "veg", "family": FAMILY, **kw})


def first_stop(d):
    return next(i for i, b in enumerate(d["plan"]["beats"]) if "options" in b)


def test_order_rate_learn_and_replay(db):
    status, d = new()
    assert status == 200 and d["status"] == "ready" and "family" not in d and "ask" not in d
    i, url = first_stop(d), "/api/plan/" + d["id"]
    assert len(d["plan"]["beats"][i]["options"]) == 4
    assert call("POST", url + "/rate", {"beat": i, "loved": True})[0] == 400
    assert call("POST", url + "/order", {"beat": i, "option": 2, "state": "ordered", "when": 12.5})[0] == 200
    status, again = call("POST", url + "/order", {"beat": i, "state": "skipped"})
    assert status == 409 and again["orders"][str(i)]["option"] == 2
    for _ in range(2):
        assert call("POST", url + "/rate", {"beat": i, "loved": True})[1]["orders"][f"r{i}"] == {"loved": True}
    names = [o["name"] for o in d["plan"]["beats"][i]["options"]]
    taste = app.store.taste(FAMILY)
    assert [(t["event"], t["food"]) for t in taste] == [("ordered", names[2]), ("loved", names[2])]
    assert taste[0]["chosen_over"] == names[0] and taste[0]["celsius"] == 9
    assert call("POST", url + "/clock", {"pos": 40.5, "playing": True, "speed": 2})[1]["clock"]["pos"] == 40.5
    assert call("POST", url + "/clock", {"pos": 0, "reset": True})[1]["orders"] == {}


def test_bad_requests(db):
    d = new()[1]
    url, i = "/api/plan/" + d["id"], first_stop(d)
    assert new("Dune")[1]["plan"]["source"] == "sample" and new("Dune")[1]["plan"]["title"] == "Dune"
    assert new("")[0] == new("x" * 101)[0] == new(diet="meat")[0] == new(temp="hot")[0] == 400
    assert new(family="taste#x", wishes=5, likes="no")[0] == 200
    assert call("POST", "/api/plan", "not json")[0] == call("POST", "/api/plan", "[]")[0] == 400
    for bad in ({"beat": 0, "state": "ordered"}, {"beat": 999, "state": "ordered"}, {"beat": i, "option": 9, "state": "ordered"}, {"beat": i, "state": "x"}):
        assert call("POST", url + "/order", bad)[0] == 400
    assert call("POST", url + "/clock", '{"pos": NaN}')[0] == 400
    assert call("GET", "/api/plan/doesnotexist")[0] == call("GET", "/../app.py")[0] == 404
    assert call("POST", "/api/plan/doesnotexist/clock", {"pos": 0})[0] == 404


def test_storage_failure_gives_a_clean_error(monkeypatch):
    class Broken:
        def __getattr__(self, n): raise OSError("no table")
    monkeypatch.delenv("MODEL_ID", raising=False)
    monkeypatch.setattr(app, "store", Broken())
    assert new()[0] == 500


def test_two_people_tap_at_once(monkeypatch):
    monkeypatch.delenv("MODEL_ID", raising=False)
    monkeypatch.setattr(app, "store", store.Memory())
    d = new()[1]
    body = {"beat": first_stop(d), "state": "ordered", "when": 1}
    with ThreadPoolExecutor(20) as pool:
        codes = list(pool.map(lambda _: call("POST", f"/api/plan/{d['id']}/order", body)[0], range(50)))
    assert codes.count(200) == 1 and codes.count(409) == 49


SOUP = [food("Chicken soup", "chicken"), food("Tomato shorba", "tomato", "garlic"), food("Kesar badam milk", "milk", "saffron"),
        food("Moong dal halwa", "moong dal", "ghee")]


def test_agent_reads_story_and_history_and_invents_food(monkeypatch):
    monkeypatch.setattr(movies, "search", lambda q: [{"page": "Some Film", "about": "a film"}])
    monkeypatch.setattr(movies, "read", lambda p: {"page": p, "url": "https://en.wikipedia.org/wiki/Some_Film", "runtime_minutes": 120, "story": "A LONELY BOY"})
    model = Fake(answer([beat(100, foods=SOUP), beat(10), beat(50, foods=[food("Eggless brownie", "cocoa", icon="cake"), food("Moong dal halwa", "ghee")], power=5), beat(30), beat(500)]))
    steps = []
    plan = agent.plan_movie("some film", 9, "jain", ["choco"], "no nuts", [{"event": "loved", "food": "Masala Maggi"}], steps.append, model)
    told = model.seen[2]
    assert "A LONELY BOY" in told and "Masala Maggi" in told and "no nuts" in told and "Hot chocolate" in told
    assert steps == [1, 2] and plan["source"] == "agent" and plan["read_from"]["url"].endswith("Some_Film")
    assert [b["at"] for b in plan["beats"]] == [10, 30, 50, 100]
    assert [o["name"] for o in plan["beats"][3]["options"]] == ["Kesar badam milk", "Moong dal halwa"]  # Jain rule held
    assert [o["name"] for o in plan["beats"][2]["options"]] == ["Eggless brownie"]  # no repeats
    assert plan["beats"][3]["by"] == 65 and plan["beats"][3]["emotion"] == "heartbroken"


def test_agent_works_when_wikipedia_is_down_and_admits_unknown(monkeypatch):
    def down(*a): raise OSError("no network")
    monkeypatch.setattr(movies, "search", down)
    monkeypatch.setattr(movies, "read", down)
    good = Fake(answer([beat(m, foods=SOUP if m == 90 else ()) for m in (10, 40, 60, 90)]))
    assert agent.plan_movie("some film", None, "any", model=good)["beats"][3]["options"][0]["name"] == "Chicken soup"
    assert agent.plan_movie("zzz", 9, "veg", model=Fake(answer([], known=False))) is None


def test_our_own_film_is_planned_by_the_agent_too():
    model = Fake(answer([beat(m, foods=SOUP if m == 1.8 else ()) for m in (.2, .8, 1.3, 1.8)], runtime=3), page="The Last Blanket")
    plan = agent.plan_movie("The Last Blanket", 9, "veg", model=model)
    assert "night watchman" in model.seen[2] and plan["lead"] == .5 and plan["beats"][3]["by"] == 1.3


def wait(d):
    for _ in range(100):
        d = call("GET", "/api/plan/" + d["id"])[1]
        if d["status"] != "thinking":
            return d
        time.sleep(.02)


def test_background_agent(db, monkeypatch):
    monkeypatch.setenv("MODEL_ID", "x")
    good, tries = planner.builtin("home alone", 9, "veg"), []
    go = threading.Event()

    def flaky(**k):
        go.wait(5)
        tries.append(k)
        if len(tries) == 1:
            raise ValueError("bad plan")
        k["step"](2)
        return {**good, "source": "agent"}
    monkeypatch.setattr(agent, "plan_movie", flaky)
    d = new("Dune", wishes=" spicy ")[1]
    assert d["status"] == "thinking" and d["plan"] is None
    go.set()
    d = wait(d)
    assert d["status"] == "ready" and d["plan"]["source"] == "agent" and len(tries) == 2 and tries[0]["wishes"] == "spicy"
    monkeypatch.setattr(agent, "plan_movie", lambda **k: None)
    assert wait(new("Dune")[1])["error"] == "unknown_movie"

    def down(**k): raise RuntimeError("bedrock down")
    monkeypatch.setattr(agent, "plan_movie", down)
    d = wait(new("Dune")[1])
    assert d["status"] == "ready" and d["plan"]["source"] == "sample"

    def no_start(pid): raise RuntimeError("cannot invoke")
    with monkeypatch.context() as m:
        m.setattr(app, "start_agent", no_start)
        assert new("Dune")[1]["plan"]["source"] == "sample"
    assert wait(new("Home Alone")[1])["plan"]["source"] == "builtin"


def test_lambda_calls_itself(monkeypatch):
    import boto3
    sent = []
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "f")
    monkeypatch.setenv("MODEL_ID", "x")
    monkeypatch.setattr(app, "store", store.Memory())
    monkeypatch.setattr(boto3, "client", lambda n: type("C", (), {"invoke": lambda self, **k: sent.append(k)})())
    monkeypatch.setattr(agent, "plan_movie", lambda **k: None)
    d = new("Dune")[1]
    app.handler(json.loads(sent[0]["Payload"]))
    assert sent[0]["InvocationType"] == "Event" and call("GET", "/api/plan/" + d["id"])[1]["status"] == "failed"


@pytest.mark.parametrize("diet,name,ingredients,ok", [
    ("veg", "Egg roll", [], False), ("veg", "Eggless cake", ["flour"], True), ("veg", "Egg-free cake", [], True), ("veg", "Hot chocolate", ["marshmallow", "gelatin"], False),
    ("veg", "Aloo tikki", ["potato"], True), ("jain", "Aloo tikki", [], False), ("jain", "Pav bhaji", ["tomato", "no onion", "no garlic"], True),
    ("jain", "Adrak chai", [], False), ("any", "Chicken soup", ["chicken"], True), ("veg", "Shammi", ["minced meat"], False)])
def test_food_rule(diet, name, ingredients, ok):
    assert planner.allowed({"name": name, "ingredients": ingredients}, diet) is ok


def test_reading_wikipedia_pages(monkeypatch):
    text = "Intro.\n\n\n== Synopsis ==\n" + "A boy is left alone. " * 20 + "\n\n=== Later ===\nMore.\n\n\n== Cast ==\nPeople"
    wiki = "{{Infobox film\n| runtime = 103 minutes<ref>x</ref>\n| country = US"
    page = {"title": "Home Alone", "extract": text, "fullurl": "https://en.wikipedia.org/wiki/Home_Alone", "revisions": [{"slots": {"main": {"content": wiki}}}]}
    monkeypatch.setattr(movies, "ask", lambda **k: {"query": {"pages": [page]}})
    got = movies.read("Home Alone")
    assert got["runtime_minutes"] == 103 and got["story"].startswith("A boy") and "More." in got["story"] and "People" not in got["story"]
    assert movies.runtime_of("| runtime = {{Plainlist|\n* 170 minutes\n* 160 minutes}}") == 170
    assert movies.runtime_of("| runtime = {{duration|m=95}}") == 95 and movies.runtime_of("nothing") is None


def test_backup_plans_follow_food_rule():
    for movie in [*planner.MOVIES, "Any Film"]:
        for diet in planner.RANK:
            for temp in (None, -50, 9, 24, 25, 60):
                ok = {s["name"] for s in planner.menu(temp, diet).values()}
                names = [o["name"] for b in planner.sample(movie, temp, diet)["beats"] for o in b.get("options", [])]
                assert names and set(names) <= ok


def test_screen_and_server_share_the_same_data():
    html = (SRC / "index.html").read_text("utf-8")
    for s in planner.SNACKS.values():
        assert f"['{s['name']}','{s['icon']}','{s['diet']}'" in html
    for i in planner.ICONS:
        assert f'id="i-{i}"' in html
    for m in planner.MOVIES.values():
        assert f"title:'{m['title']}',len:{m['len']}" in html
