"""A scripted model in place of Bedrock, so the real Strands agent loop runs without an AWS account."""
import asyncio
import json

from strands.models import Model


class Fake(Model):
    def __init__(self, answer, page="Some Film", pause=0):
        self.answer, self.seen, self.pause = answer, [], pause
        self.script = [[("search_movie", {"query": page + " film"})],
                       [("read_movie", {"page": page}), ("family_tonight", {})]]

    def update_config(self, **k): pass
    def get_config(self): return {}
    async def structured_output(self, *a, **k): yield {}

    async def stream(self, messages, tool_specs=None, system_prompt=None, **k):
        self.seen.append(json.dumps(messages[-1]))
        await asyncio.sleep(self.pause)
        turn = len(self.seen) - 1
        calls = self.script[turn] if turn < len(self.script) else [("MoviePlan", self.answer)]
        yield {"messageStart": {"role": "assistant"}}
        for n, (name, args) in enumerate(calls):
            yield {"contentBlockStart": {"start": {"toolUse": {"name": name, "toolUseId": f"t{turn}-{n}"}}}}
            yield {"contentBlockDelta": {"delta": {"toolUse": {"input": json.dumps(args)}}}}
            yield {"contentBlockStop": {}}
        yield {"messageStop": {"stopReason": "tool_use"}}


def food(name, *ingredients, icon="bowl", why="It feels like a hug."):
    return {"name": name, "why": why, "ingredients": list(ingredients), "icon": icon}


def beat(minute, emotion="heartbroken", mood="sad", power=8, foods=()):
    return {"minute": minute, "emotion": emotion, "mood": mood, "power": power, "note": "a quiet scene", "food_options": list(foods)}


def answer(beats, known=True, title="Some Film", runtime=120):
    return {"known": known, "title": title, "runtime_minutes": runtime, "beats": beats}
