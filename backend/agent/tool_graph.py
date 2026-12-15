"""LangGraph plans bounded rounds; LangChain validates each registered tool call."""
import json
from typing import TypedDict

from langchain_core.tools import StructuredTool, create_schema_from_function
from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph.graph import END, START, StateGraph

from agent.agent_prompt import SYSTEM_PROMPT
from config import settings
from mcp.agentserver import TOOL_REGISTRY
from services.intent import GROUPS
from utils.llm import completion


class State(TypedDict):
    messages: list
    pending: list
    rounds: int
    answer: str


def build_tool(name, dispatch):
    fn = TOOL_REGISTRY[name]
    schema = create_schema_from_function(name, fn)

    def execute(**args):
        return dispatch(name, args)

    return StructuredTool.from_function(func=execute, name=name, args_schema=schema,
                                        description=fn.__doc__ or name)


def run(question, label, trace, dispatch, max_rounds):
    allowed = GROUPS.get(label, tuple(TOOL_REGISTRY))
    tools = {name: build_tool(name, dispatch) for name in allowed}
    specs = [convert_to_openai_tool(tool) for tool in tools.values()]
    prompt = SYSTEM_PROMPT.format(tools="\n".join(f"- {n}：{t.description}" for n, t in tools.items()))

    def plan(state):
        final = state["rounds"] >= max_rounds
        message = completion(model=settings.LLM_MODEL, messages=state["messages"],
                             temperature=settings.LLM_TEMPERATURE,
                             **({} if final else {"tools": specs})).choices[0].message
        calls = getattr(message, "tool_calls", None) or []
        if not calls or final:
            answer = (message.content or "").strip() or "模型未返回内容"
            if label in GROUPS and not trace:
                answer = "未取得实时数据，请补充查询条件后重试。"
            return {"answer": answer, "pending": []}
        if len(calls) > 9:
            raise ValueError("单轮请求工具过多")
        pending = []
        for call in calls:
            if call.function.name not in tools:
                raise ValueError("本次意图不允许调用该工具")
            args = json.loads(call.function.arguments or "{}")
            if not isinstance(args, dict):
                raise ValueError("工具参数必须为对象")
            pending.append({"id": call.id, "type": "function",
                            "function": {"name": call.function.name, "arguments": json.dumps(args)}})
        assistant = {"role": "assistant", "content": message.content or "", "tool_calls": pending}
        return {"messages": state["messages"] + [assistant], "pending": pending}

    def execute(state):
        results = []
        for item in state["pending"]:
            name = item["function"]["name"]
            args = json.loads(item["function"]["arguments"])
            result = tools[name].invoke(args)
            trace.append({"tool": name, "arguments": args, "result": result})
            results.append({"role": "tool", "tool_call_id": item["id"],
                            "content": json.dumps(result, ensure_ascii=False, default=str)})
        return {"messages": state["messages"] + results, "rounds": state["rounds"] + 1}

    graph = StateGraph(State)
    graph.add_node("plan", plan)
    graph.add_node("execute", execute)
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", lambda s: "execute" if s["pending"] else END)
    graph.add_edge("execute", "plan")
    messages = [{"role": "system", "content": prompt}, {"role": "user", "content": question}]
    result = graph.compile().invoke({"messages": messages, "rounds": 0, "answer": "", "pending": []},
                                    {"recursion_limit": 2 * max_rounds + 4})
    return result["answer"]
