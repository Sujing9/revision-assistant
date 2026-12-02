import argparse
from datetime import datetime
import json
import os
import re
from pathlib import Path
import sqlite3
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent


def execute(db, tool, args, state):
    if tool == "rank" and not args:
        return db.execute("""
            SELECT name, COUNT(attempts.id) FROM topics
            LEFT JOIN attempts ON topics.id=topic_id AND correct=0
            GROUP BY topics.id ORDER BY COUNT(attempts.id) DESC, topics.id
        """).fetchall()
    if tool in ("recent", "note") and set(args) == {"topic"}:
        topic = args["topic"]
        if not isinstance(topic, str) or not db.execute(
            "SELECT 1 FROM topics WHERE name=?", (topic,)
        ).fetchone():
            raise ValueError("Unknown topic")
        if tool == "recent":
            return db.execute("""
                SELECT question FROM attempts JOIN topics ON topics.id=topic_id
                WHERE name=? AND correct=0 ORDER BY attempts.id DESC LIMIT 2
            """, (topic,)).fetchall()
        source = f"documents/{topic}.md"
        duration, exercise = (ROOT / source).read_text(encoding="utf-8").splitlines()
        return {"topic": topic, "minutes": int(duration), "exercise": exercise, "source": source}
    if tool == "plan" and set(args) in ({"minutes"}, {"minutes", "all_topics"}):
        budget = args["minutes"]
        if type(budget) is not int or budget <= 0:
            raise ValueError("Budget must be a positive integer")
        if "rank" not in state:
            raise ValueError("Call rank first")
        selected = []
        remaining = budget
        for topic, count in (state["rank"] if args.get("all_topics") is True else state["rank"][:2]):
            if topic not in state:
                raise ValueError(f"Retrieve the note for {topic} first")
            note = state[topic]
            if note["minutes"] <= remaining:
                selected.append({**note, "wrong_count": count})
                remaining -= note["minutes"]
        return {"items": selected, "total_minutes": budget - remaining}
    raise ValueError("Invalid tool or arguments")


def run(prompt, db, config, model, record):
    messages = [
        {"role": "system", "content": (
            'Return JSON only. Request tools using {"tool":"name","args":{}}. '
            'rank takes no arguments and returns all topics. recent and note take topic. '
            'rank sorts by descending error count and ascending topic ID for ties. '
            'plan takes integer minutes. First call rank and note for each of the two highest-ranked topics. '
            'Ask for a budget if missing. Return {"answer":"English answer","values":{},"sources":[]} when done. '
            'Use tool results and cite the paths returned by the tools.'
        )},
        {"role": "user", "content": prompt},
    ]
    state = {}
    prompt = prompt.lower()
    duration = re.search(r"(-?\d+)\s*(?i:minutes?|mins?)\b", prompt)
    planning = any(word in prompt for word in ("plan", "complete", "budget", "minutes to revise"))
    budget = int(duration[1]) if duration and planning else None
    required_tool = (
        "recent" if "recent" in prompt and "wrong" in prompt else
        "note" if "notes" in prompt and not planning else
        "rank" if "most wrong answers" in prompt and not planning else None
    )
    if required_tool:
        messages[0]["content"] += (
            f" Use the {required_tool} tool before answering. "
            "Answer the query using its tool results. No duration is needed."
        )
    if budget is not None:
        messages[0]["content"] += " Complete plan successfully before giving the final answer."
    failures = 0
    for call in range(1, config["max_calls"] + 1):
        record("model_call", call=call)
        try:
            raw = model(messages)
        except (OSError, KeyError, ValueError, IndexError) as error:
            failures += 1
            record("api_error", error=str(error))
            if failures > config["retries"]:
                raise RuntimeError("API call failed") from error
            continue
        failures = 0
        messages.append({"role": "assistant", "content": raw or ""})
        try:
            reply = json.loads(raw)
            if not isinstance(reply, dict):
                raise ValueError("Return a JSON object")
            if set(reply) == {"answer", "values", "sources"}:
                if required_tool and required_tool not in state:
                    raise ValueError(f"Complete {required_tool} before answering")
                if budget is not None and "plan" not in state:
                    raise ValueError("Complete plan before giving the final answer")
                if "plan" in state:
                    reply["values"] = state["plan"]
                    reply["sources"] = [item["source"] for item in state["plan"]["items"]]
                sources = reply["sources"]
                known = {v["source"] for v in state.values() if isinstance(v, dict) and "source" in v}
                if (isinstance(reply["answer"], str) and reply["answer"].strip()
                    and isinstance(reply["values"], dict) and isinstance(sources, list)
                    and all(isinstance(s, str) and s in known for s in sources)):
                    record("final", result=reply)
                    return reply
                raise ValueError("Invalid result format or citations")
            tool, args = reply.get("tool"), reply.get("args")
            if not isinstance(tool, str) or not isinstance(args, dict):
                raise ValueError("Invalid tool request")
            record("tool_call", tool=tool, args=args)
            if tool == "plan" and budget is not None and args != {"minutes": budget}:
                raise ValueError(f"plan must use the requested {budget} minutes")
            result = execute(db, tool, args, state)
            if tool == "note":
                state["note"] = result
            slot = args["topic"] if tool == "note" else tool
            state[slot] = result
            record("tool_result", state_key=slot, result=result)
            feedback = {"result": result}
        except (TypeError, ValueError, OSError, sqlite3.Error) as error:
            record("invalid_step", error=str(error))
            feedback = {"error": str(error)}
        messages.append({"role": "user", "content": "Tool feedback: " + json.dumps(feedback, ensure_ascii=False)})
    def recover(tool, args, slot):
        if slot not in state:
            record("tool_call", tool=tool, args=args)
            state[slot] = execute(db, tool, args, state)
            record("tool_result", state_key=slot, result=state[slot])
        return state[slot]

    if required_tool == "rank":
        rows = recover("rank", {}, "rank")[:2]
        result = {"answer": "; ".join(f"{topic}: {count} wrong answers" for topic, count in rows),
                  "values": {"ranking": rows}, "sources": []}
    elif budget is not None and budget > 0:
        rows = recover("rank", {}, "rank")
        for topic, _ in rows[:2]:
            recover("note", {"topic": topic}, topic)
        plan = recover("plan", {"minutes": budget}, "plan")
        items = plan["items"]
        answer = "; ".join(
            f"{item['topic']} ({item['wrong_count']} wrong answers, {item['minutes']} minutes): {item['exercise']}"
            for item in items
        )
        result = {"answer": f"{answer} Total: {plan['total_minutes']} minutes." if items else
                            f"No eligible exercise fits in {budget} minutes.",
                  "values": plan, "sources": [item["source"] for item in items]}
    else:
        raise RuntimeError("Model call limit reached")
    record("final", result=result, mode="tool_fallback")
    return result


def run_workflow(prompt, db, config, model, record):
    """Use the model to identify the task, then execute validated tools in order."""
    topics = [name for name, in db.execute("SELECT name FROM topics ORDER BY id")]
    messages = [
        {"role": "system", "content": (
            'Return JSON only. intent must be rank, recent, note, plan or clarify. '
            'rank counts errors per topic; recent lists actual questions for a named topic. '
            'A request for the two topics with the most wrong answers is rank unless it asks for a plan or exercises. '
            'For recent and note, return topic. For plan, return integer minutes and scope. '
            'Use scope top2 only when the user explicitly limits revision to the two topics with the most errors. Otherwise use all. '
            'Use clarify if a plan request has no duration. '
            'Use note for requests about an exercise in the notes. Copy the exact topic name. Available topics: ' + ", ".join(topics)
        )},
        {"role": "user", "content": prompt},
    ]
    for call in range(1, min(config["max_calls"], config["retries"] + 1) + 1):
        record("model_call", call=call)
        try:
            request = json.loads(model(messages))
            intent = request.get("intent")
            if intent not in ("rank", "recent", "note", "plan", "clarify"):
                raise ValueError("Unknown intent")
            if intent in ("recent", "note") and request.get("topic") not in topics:
                raise ValueError("A valid topic is required")
            if intent == "plan":
                minutes = request.get("minutes")
                if type(minutes) is not int or minutes <= 0 or request.get("scope") not in ("top2", "all"):
                    raise ValueError("A valid budget and scope are required")
                literal = re.search(r"(-?\d+)\s*(?i:minutes?|mins?)\b", prompt)
                if literal and minutes != int(literal[1]):
                    raise ValueError("Budget does not match the request")
            query = prompt.lower()
            explicit_ranking = (
                "topics" in query and "most wrong answers" in query
                and not any(word in query for word in ("plan", "revision", "revise", "exercise", "minutes"))
            )
            timed_action = re.search(r"(-?\d+)\s*(?i:minutes?|mins?)\b", prompt)
            if timed_action and int(timed_action[1]) > 0 and any(
                word in query for word in ("exercise", "revision", "revise", "plan")
            ) and intent != "plan":
                raise ValueError("This timed revision request requires plan with its budget.")
            if explicit_ranking and intent != "rank":
                raise ValueError("This request asks for topic error counts; use rank.")
            record("intent", result=request)
            break
        except (ValueError, TypeError, AttributeError, OSError, KeyError, IndexError) as error:
            record("invalid_step", error=str(error))
            messages.append({"role": "user", "content": "Correct the JSON: " + str(error)})
    else:
        raise RuntimeError("Unable to classify the request. Specify a topic or budget in minutes.")

    def tool(name, args, state=None):
        record("tool_call", tool=name, args=args)
        result = execute(db, name, args, {} if state is None else state)
        record("tool_result", state_key=name, result=result)
        return result

    sources = []
    if intent == "rank":
        rows = tool("rank", {})[:2]
        answer = "; ".join(f"{topic}: {count} wrong answers" for topic, count in rows)
        values = {"ranking": rows}
    elif intent == "recent":
        rows = tool("recent", {"topic": request["topic"]})
        values = {"questions": [question for question, in rows]}
        answer = ", ".join(values["questions"]) or "There are no incorrect attempts for this topic."
    elif intent == "note":
        values = tool("note", {"topic": request["topic"]})
        answer = f"{values['exercise']} Estimated duration: {values['minutes']} minutes."
        sources = [values["source"]]
    elif intent == "plan":
        rank = tool("rank", {})
        scope = request["scope"]
        candidates = rank[:2] if scope == "top2" else rank
        candidates = [(topic, count) for topic, count in candidates if count > 0]
        state = {"rank": candidates}
        for topic, _ in candidates:
            state[topic] = tool("note", {"topic": topic})
        values = tool("plan", {"minutes": minutes, "all_topics": scope == "all"}, state)
        items = values["items"]
        answer = "; ".join(
            f"{item['topic']} ({item['wrong_count']} wrong answers, {item['minutes']} minutes): {item['exercise']}"
            for item in items
        )
        answer = f"{answer} Total: {values['total_minutes']} minutes." if items else f"No eligible exercise fits in {minutes} minutes."
        sources = [item["source"] for item in items]
    else:
        if any(word in prompt.lower() for word in ("notes", "exercise")):
            answer = "Please specify a supported topic: " + ", ".join(topics) + "."
        else:
            answer = "How many minutes do you have to revise? Please give a positive duration."
        values = {}
    result = {"answer": answer, "values": values, "sources": sources}
    record("final", result=result)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--case-id", default="manual")
    parser.add_argument("--workflow", choices=("ordered", "baseline"), default="ordered")
    args = parser.parse_args()
    key = os.getenv("DEEPSEEK_API_KEY")
    if not key:
        parser.exit(2, "Set the DEEPSEEK_API_KEY environment variable first.\n")
    config = json.loads((ROOT / "config.json").read_text())

    def model(messages):
        payload = {name: config[name] for name in ("model", "thinking", "max_tokens")}
        payload.update(messages=messages, response_format={"type": "json_object"})
        request = Request("https://api.deepseek.com/chat/completions",
                          data=json.dumps(payload).encode(),
                          headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        with urlopen(request, timeout=config["timeout"]) as response:
            return json.load(response)["choices"][0]["message"]["content"]

    def record(event, **fields):
        (ROOT / "results").mkdir(exist_ok=True)
        with (ROOT / "results/traces.jsonl").open("a", encoding="utf-8") as output:
            output.write(json.dumps(dict(case_id=args.case_id, event=event, **fields), ensure_ascii=False) + "\n")

    record("start", input=args.input, config=config, date=datetime.now().astimezone().isoformat())
    with sqlite3.connect(":memory:") as db:
        db.executescript((ROOT / "data/schema.sql").read_text())
        try:
            runner = run_workflow if args.workflow == "ordered" else run
            result = runner(args.input, db, config, model, record)
        except RuntimeError as error:
            record("stop", error=str(error))
            parser.exit(1, str(error) + "\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
