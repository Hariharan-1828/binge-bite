"""Plans, the movie clock, orders and each family's taste. DynamoDB on AWS, memory on a laptop."""
import copy
import json
import os
import threading
import time

DAY = 24 * 3600


class Memory:
    def __init__(self):
        self.rows, self.tastes, self.lock = {}, {}, threading.Lock()

    def create(self, pid, row):
        with self.lock:
            self.rows[pid] = {**copy.deepcopy(row), "orders": {}}

    def get(self, pid):
        with self.lock:
            return copy.deepcopy(self.rows.get(pid))

    def save(self, pid, reset=False, **fields):
        with self.lock:
            self.rows[pid].update(copy.deepcopy(fields))
            if reset:
                self.rows[pid]["orders"] = {}

    def claim(self, pid, key, value):
        with self.lock:
            if key in self.rows[pid]["orders"]:
                return False
            self.rows[pid]["orders"][key] = value
            return True

    def taste(self, family):
        with self.lock:
            return list(self.tastes.get(family, []))

    def learn(self, family, event):
        with self.lock:
            self.tastes.setdefault(family, []).append(event)


class Dynamo:
    def __init__(self, table):
        import boto3
        self.t = boto3.resource("dynamodb").Table(table)

    def create(self, pid, row):
        self.t.put_item(Item={"id": pid, "orders": {}, "expires": int(time.time()) + 2 * DAY,
                              **{k: json.dumps(v) for k, v in row.items()}})

    def get(self, pid):
        r = self.t.get_item(Key={"id": pid}, ConsistentRead=True).get("Item")
        if not r or "clock" not in r:
            return None
        row = {k: json.loads(v) for k, v in r.items() if k not in ("id", "orders", "expires")}
        return {**row, "orders": {k: json.loads(v) for k, v in r["orders"].items()}}

    def save(self, pid, reset=False, **fields):
        names = {f"#{i}": k for i, k in enumerate(fields)}
        values = {f":{i}": json.dumps(v) for i, v in enumerate(fields.values())}
        sets = [f"#{i} = :{i}" for i in range(len(fields))]
        if reset:
            names["#o"], values[":o"] = "orders", {}
            sets.append("#o = :o")
        self.t.update_item(Key={"id": pid}, UpdateExpression="SET " + ", ".join(sets), ConditionExpression="attribute_exists(id)",
                           ExpressionAttributeNames=names, ExpressionAttributeValues=values)

    def claim(self, pid, key, value):
        """Conditional write: if two people tap at once, only the first tap counts."""
        try:
            self.t.update_item(Key={"id": pid}, UpdateExpression="SET orders.#k = :v",
                               ConditionExpression="attribute_exists(id) AND attribute_not_exists(orders.#k)",
                               ExpressionAttributeNames={"#k": key}, ExpressionAttributeValues={":v": json.dumps(value)})
            return True
        except self.t.meta.client.exceptions.ConditionalCheckFailedException:
            return False

    def taste(self, family):
        r = self.t.get_item(Key={"id": "taste#" + family}).get("Item")
        return [json.loads(e) for e in r["events"]] if r else []

    def learn(self, family, event):
        self.t.update_item(Key={"id": "taste#" + family},
                           UpdateExpression="SET events = list_append(if_not_exists(events, :none), :e), expires = :x",
                           ExpressionAttributeValues={":none": [], ":e": [json.dumps(event)], ":x": int(time.time()) + 180 * DAY})


store = Dynamo(os.environ["TABLE"]) if os.environ.get("TABLE") else Memory()
