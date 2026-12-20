# Binge Bite

**Your movie plans its own hot snacks.**

It is a cold night. The whole family is under one rajai (quilt), and nobody wants to get up and miss a scene. Type the movie's name. An AI agent reads the film's story, feels its way through each scene, and suggests food that fits the emotion, the weather and your family. It asks you to order 35 minutes early, so the food arrives with the scene.

Live app: https://hariharan-1828.github.io/binge-bite/src/index.html

## What it does

- **Reads the story.** The agent searches Wikipedia, opens the right film and reads its plot and running time.
- **Understands feelings.** Not just "sad", but "homesick" or "nervous hope". The quilt on screen folds into hills for each one.
- **Invents the food.** There is no fixed menu. For each big moment the agent thinks of up to 4 dishes, ranks them, and says why its top pick fits the feeling.
- **Learns your taste.** It remembers what you ordered, skipped, loved or disliked, and which dish you chose over its top pick. The next plan uses this.
- **Knows tonight.** It uses the real temperature, Veg or Jain, and your own words, such as "spicy, no peanuts".
- **Uses two phones.** Send the link to the kitchen phone. Both follow the same movie clock and orders.
- **Follows the order.** After you order, the ticket moves through Order received, Being cooked, On its way and It's here, then asks if you loved it. These steps are simulated today. "Find this dish near you" opens Google Maps for a real order.
- **Asks first.** Nothing is ordered until a person taps "Order it".

## How it uses AWS

This is the design in `template.yaml` and `src/`. See "What is not real yet" for what has run so far.

```
Phone --> API Gateway --> Lambda --> DynamoDB (plans, movie clock, orders, taste)
                            |
                            +--> Lambda (background) --> Strands Agent --> Amazon Bedrock (Nova 2 Lite)
                                                             |
                                                             +--> search_movie, read_movie (Wikipedia)
                                                             +--> family_tonight (weather, food rule, wishes, taste history)
```

| AWS piece | Its job |
|---|---|
| **Strands Agents** (open source) | Runs the agent. It decides what to look up, then returns a structured plan |
| **Amazon Bedrock** | The model that understands the story, the feelings and the food |
| **AWS Lambda** | Serves the app and API, and runs the agent in the background |
| **Amazon DynamoDB** | Remembers each family's taste and keeps phones in sync. A conditional write makes only the first tap count |
| **Amazon API Gateway** | Public HTTPS link, with a request limit |
| **AWS SAM** (open source) | Deploys everything with one command |

**Where rules are used, and why.** The AI chooses the feelings and the food. Plain code in `src/planner.py` does two things only: it works out the order times, and it removes any dish that breaks the Veg or Jain choice. A family's food rule should not depend on an AI being right.

**If something fails, the movie night goes on.** If the AI agent, AWS or the network does not answer, the app carries on with sample data. The screen says "Sample plan" (or "Built-in plan" for our eight stored movies), so it never pretends that AI made it.

## Run it on a laptop

You need Python 3.10 or newer.

```
python local.py
```

Open http://localhost:8000. Eight built-in movies work with no account and no internet (the temperature needs internet).

To plan other movies, turn on the agent:

```
pip install -r requirements.txt
```

Copy `.env.example` to `.env`, fill it in, and run `python local.py` again.

## Deploy to AWS

The easiest way is AWS CloudShell, inside the AWS console. There is nothing to install and no key to copy.

1. Choose the **Mumbai (ap-south-1)** region and open CloudShell.
2. Choose Actions, then Upload file, and pick `binge-bite.zip`.
3. Run:

```
unzip -o binge-bite.zip && cd binge-bite
python3 package.py
sam deploy --stack-name binge-bite --region ap-south-1 --resolve-s3 --capabilities CAPABILITY_IAM --no-confirm-changeset
```

The link to your app is printed at the end as **AppUrl**.

To delete everything later: `sam delete --stack-name binge-bite --region ap-south-1`

The agent can take up to a minute per movie. If it fails, read the error with `sam logs --stack-name binge-bite --region ap-south-1`. The built-in movies keep working.

## Test

```
pip install -r requirements.txt pytest "moto[dynamodb]"
python -m pytest
```

## What is not real yet

- The public demo runs on GitHub Pages with built-in and sample plans. The AWS template is written and validated, but not deployed yet, because our new AWS account is still being verified.
- The agent is tested with a stand-in model. It has not been confirmed with a live Bedrock model yet.
- Orders are practice orders. A real food service plugs into `src/orders.py`.
- Scene times are estimates. Use the -1 min and +1 min buttons to match your screen.
- The agent can be wrong about a film. It works best for films with a Wikipedia story section.
- The order alert appears while the app is open on at least one phone.
- The Veg and Jain check reads the dish name and the ingredients that the AI lists. Always check ingredients and allergies with the restaurant.
- Taste is saved under a random family code on your phone, with no name or phone number, and is deleted after 180 days without use.

## Credits

Film stories from [Wikipedia](https://en.wikipedia.org/) (CC BY-SA). Weather from [Open-Meteo](https://open-meteo.com/) (CC BY 4.0). Fonts: Rozha One and Mukta (SIL Open Font License). All pictures are original illustrations made for this project. They are not official film artwork. "The Last Blanket" is our own short story.
