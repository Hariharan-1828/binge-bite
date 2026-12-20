"""Checks the agent's plan, and holds the backup plans used when the agent is off.

The agent chooses feelings and food. This file only makes sure that the plan is usable
(times inside the film, order times worked out) and that no dish breaks the Veg or Jain rule.
"""
import json
import pathlib
import re

DATA = json.loads((pathlib.Path(__file__).parent / "data.json").read_text("utf-8"))
SNACKS, RANK, MOVIES = DATA["snacks"], DATA["diet_rank"], DATA["movies"]
MOODS = ("funny", "scary", "sad", "romantic", "tense", "joyful")
ICONS = ("mug", "chai", "bowl", "corn", "plate", "cake", "kulfi", "nut", "halwa", "noodles", "momo", "toast")
FEEL = {"joyful": "happy"}
DELIVERY_MIN = 35
MAX_STOPS = 4

NOT_VEG = r"chicken|mutton|lamb|goat|beef|pork|bacon|ham|salami|pepperoni|sausages?|keema|meat|fish|tuna|salmon|prawns?|shrimps?|crab|anchov\w+|eggs?|omelettes?|gelatine?"
NOT_JAIN = NOT_VEG + r"|onions?|garlic|potato(?:es)?|aloo|carrots?|gajar|ginger|adrak|radish(?:es)?|mooli|beet(?:root|s)?|turnips?|yam|leeks?|shallots?|spring onions?|mushrooms?|honey|peanuts?|moongphali"
BREAKS = {"any": None, "veg": re.compile(rf"\b(?:{NOT_VEG})\b", re.I), "jain": re.compile(rf"\b(?:{NOT_JAIN})\b", re.I)}
WITHOUT = re.compile(r"\b(?:no|without|non)[ -]+\w+|\b\w+[ -]free\b|\beggless\b", re.I)


def allowed(food, diet):
    rule = BREAKS[diet]
    text = " ; ".join([food["name"], *food.get("ingredients", [])])
    return not (rule and rule.search(WITHOUT.sub(" ", text)))


def lead_for(length):
    return 0.5 if length < 10 else DELIVERY_MIN


def finish(title, length, beats, source):
    """beats: at, mood, emotion, power, note, options. Adds order times and drops what cannot be used."""
    lead, clean = lead_for(length), []
    for b in sorted(beats, key=lambda b: b["at"]):
        if not 0 < b["at"] < length or b["mood"] not in MOODS:
            continue
        if clean and b["at"] - clean[-1]["at"] < length * 0.01:
            continue
        clean.append({"at": round(b["at"], 2), "mood": b["mood"], "emotion": b["emotion"].strip()[:24] or b["mood"],
                      "power": max(1, min(10, b["power"])), "note": b["note"].strip()[:70], "options": b["options"]})
    best = sorted((b for b in clean if b["options"]), key=lambda b: -b["power"])[:MAX_STOPS]
    if len(clean) < 4 or not best:
        raise ValueError("the plan has too few usable scenes")
    for b in clean:
        if any(b is s for s in best):
            b["by"] = round(max(0, b["at"] - lead), 2)
        else:
            del b["options"]
    return {"title": title.strip()[:100], "len": length, "lead": lead, "beats": clean, "source": source}


def from_agent(out, diet):
    length = out["runtime_minutes"]
    if not 1 <= length <= 400:
        raise ValueError("bad running time")
    seen, beats = set(), []
    for b in sorted(out["beats"], key=lambda b: -b["power"]):
        options = []
        for f in b["food_options"]:
            key = f["name"].strip().lower()
            if not key or key in seen or not allowed(f, diet) or len(options) == 4:
                continue
            seen.add(key)
            options.append({"name": f["name"].strip()[:40], "why": f["why"].strip()[:140], "icon": "i-" + f["icon"],
                            "has": ", ".join(i.strip() for i in f["ingredients"][:6])[:110]})
        beats.append({**b, "at": b["minute"], "options": options})
    return finish(out["title"], length, beats, "agent")


# ---- Backup plans for when the AI agent is off. Simple matching, always labelled as built-in.
def menu(temp, diet):
    t = 10 if temp is None else temp
    return {k: s for k, s in SNACKS.items() if RANK[s["diet"]] >= RANK[diet] and s["min"] <= t <= s["max"]}


def backup(title, m, source, temp, diet, likes):
    foods, used, beats = menu(temp, diet), set(), []
    for at, mood, power, *rest in m["beats"]:
        note, stop, options = (rest + ["", 0])[0], len(rest) > 1 and rest[1], []
        if stop:
            def score(k):
                fits = foods[k]["moods"]
                return (fits.index(mood) if mood in fits else 9) + (20 if k in used else 0) - (5 if k in likes else 0)
            ranked = sorted(foods, key=score)[:4]
            used.add(ranked[0])
            options = [{"name": foods[k]["name"], "icon": foods[k]["icon"], "why": DATA["why"][mood]} for k in ranked]
        beats.append({"at": at, "mood": mood, "emotion": FEEL.get(mood, mood), "power": power, "note": note, "options": options})
    return finish(title, m["len"], beats, source)


def builtin(name, temp, diet, likes=()):
    m = MOVIES.get(name.strip().lower())
    return backup(m["title"], m, "builtin", temp, diet, likes) if m else None


def sample(name, temp, diet, likes=()):
    """Example scenes for any name, so the app keeps working without the AI. Always labelled as a sample."""
    return builtin(name, temp, diet, likes) or backup(name, DATA["sample"], "sample", temp, diet, likes)
