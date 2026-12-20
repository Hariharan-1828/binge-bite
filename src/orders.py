"""Where a real food-ordering service plugs in.

Today every order is a practice order: it is recorded, nothing is bought.
To add a real service, call it inside place_order and return its order id.
place_order runs only after a person taps "Order it", and only once per snack.
"""


def place_order(snack_name):
    return {"provider": "practice"}
