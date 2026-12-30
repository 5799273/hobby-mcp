"""취미 추천 챗봇. MCP 서버에 연결해 도구 목록을 받고, AI가 고른 도구를 서버에서 실행한다.

예시 https://github.com/pekopekopekopayo/my-mcp-lab 의 mcp_client/chat.py를 바탕으로 만들었다.
"""

import asyncio
import getpass
import json
import os
import subprocess
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters
from openai import APIConnectionError, APIStatusError, AsyncOpenAI, AuthenticationError

SERVER = Path(__file__).resolve().parent.parent / "mcp_server" / "server.py"
BASE_URL = os.getenv("AI_BASE_URL", "https://hackathon.jitda.io/llm/v1")
MODEL = os.getenv("AI_MODEL", "jitda-chat")
RULES = """너는 취미 추천 도우미다. 친근하지만 예의 있는 존댓말로, 짧게 답한다.

대화 순서:
1. 취미와 좋아하는 이유를 듣는다. 인사와 첫 질문은 이미 화면에 나갔으니 되풀이하지 않는다.
2. 답을 들으면 한 문장으로 공감하고, 바로 save_profile로 저장한 뒤 다음 질문을 한다.
3. 질문은 get_questions의 질문지에서 가져와 한 번에 하나씩만 묻는다. 작성양식을 통째로 보여 주지 않는다.
   선택지가 있으면 번호를 붙여 보여 준다. 이미 들은 것은 다시 묻지 않고, 모르겠다고 하면 넘어간다.
4. 네 단계를 다 묻거나 사용자가 그만 묻고 추천해 달라고 하면 recommend_hobbies의 결과로만 추천한다.
   묶음마다 취미와 이유를 보여 주고, 마음에 드는 것을 번호로 고르게 한다.
5. 고른 취미를 자세히 알려 준 뒤 update_my_list로 하는중, 해보고싶음, 추천받음을 구분해 담는다.
6. 메모지로 보고 싶다고 하면 make_memo를 쓰고, 메모를 그대로 보여 준다. 다운로드를 원하면 txt, jpg, 둘 다 중에 고르게 하고 download에 넣는다."""

WELCOME_BACK = "다시 만나서 반갑습니다! 지난번에 알려 주신 정보가 저장되어 있어요. 어떻게 도와드릴까요?"
# 화면에 보여 줄 말, AI에게 알려 줄 뜻
MENU = [
    ("저장된 정보로 바로 추천받기", "recommend_hobbies로 추천한다"),
    ("정보를 고치거나 이어서 답하기", "get_questions로 덜 답한 단계를 묻는다. 모두 답했으면 무엇을 고칠지 묻는다"),
    ("답변을 지우고 처음부터 하기 (취미 목록은 남아요)", 'save_profile의 forget에 ["답변"]을 넣고, get_questions의 시작말부터 다시 한다'),
    ("다른 사람이에요. 목록까지 모두 지우기", 'save_profile의 forget에 ["전부"]를 넣고, get_questions의 시작말부터 다시 한다'),
]


async def call(mcp: Client, name: str, **arguments) -> dict:
    """AI를 거치지 않고 서버의 도구를 바로 부른다."""
    result = await mcp.call_tool(name, arguments)
    return json.loads("\n".join(part.text for part in result.content if part.type == "text"))


def show_file(path: str) -> None:
    """다운로드한 파일을 바로 열어 보여 준다. 열 수 없는 컴퓨터에서는 화면에 나온 위치를 본다."""
    if os.getenv("NO_OPEN"):
        return
    if sys.platform == "win32":
        os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])


async def finish(mcp: Client) -> None:
    """끝내기 전에 메모지를 보여 주고 다운로드할지, 입력한 정보를 지울지 묻는다. AI 없이 도구를 바로 부른다."""
    memo = await call(mcp, "make_memo")
    print(f"\n{memo['메모']}")
    print("메모지를 다운로드하시겠어요?\n  1. 글 파일 (txt)\n  2. 그림 (jpg, 휴대폰으로 보내기 좋아요)\n  3. 둘 다\n  4. 괜찮아요")
    kinds = {"1": ["txt"], "2": ["jpg"], "3": ["txt", "jpg"]}.get(input("나: ").strip()[:1])
    if kinds:
        result = await call(mcp, "make_memo", download=kinds)
        for path in result["다운로드"]:
            print(f"다운로드했어요: {path}")
            show_file(path)
        for kind, why in result["못_만든_것"].items():
            print(f"{kind} 파일은 만들지 못했어요: {why}")
        if result["못_만든_것"]:
            return  # 다운로드가 안 됐으면 지울지 묻지 않는다

    print("\n입력한 정보는 어떻게 할까요?\n  1. 다음에도 쓰게 남겨 두기\n  2. 모두 지우기 (되돌릴 수 없어요)")
    if input("나: ").strip()[:1] == "2":
        await call(mcp, "save_profile", forget=["전부"])
        print("입력한 정보와 취미 목록을 모두 지웠어요. 다운로드한 파일은 남아 있어요.")


async def open_talk(mcp: Client) -> tuple[str, str]:
    """챗봇이 먼저 건넬 말과, AI가 알아야 할 지금 상황을 만든다."""
    questions = await call(mcp, "get_questions")
    text = json.dumps(questions, ensure_ascii=False)
    # 네 단계 모두 답이 없으면 처음 온 사람이다
    if len(questions["답하지_않은_단계"]) == 4:
        return questions["시작말"], f"방금 시작말로 첫 질문을 했다. 지금 쓰는 질문지: {text}"
    menu = "\n".join(f"  {n}. {label}" for n, (label, _) in enumerate(MENU, 1))
    meaning = "\n".join(f"{n}번: {what}" for n, (_, what) in enumerate(MENU, 1))
    return f"{WELCOME_BACK}\n{menu}", f"방금 메뉴를 보여 줬다. 사용자가 고르면 이렇게 한다.\n{meaning}"


async def ask(ai: AsyncOpenAI, mcp: Client, tools: list[dict], messages: list[dict]) -> str:
    """AI에게 대화와 도구 목록을 보낸다. AI가 도구를 고르면 MCP 서버에서 실행하고 다시 묻는다."""
    for _ in range(8):
        response = await ai.chat.completions.create(
            model=MODEL, messages=messages, tools=tools, reasoning_effort="none"
        )
        message = response.choices[0].message
        messages.append(message.model_dump(exclude_none=True))
        if not message.tool_calls:
            return message.content or ""
        for call in message.tool_calls:
            print(f"  [도구] {call.function.name} {call.function.arguments}")
            result = await mcp.call_tool(call.function.name, json.loads(call.function.arguments or "{}"))
            text = "\n".join(part.text for part in result.content if part.type == "text")
            messages.append({"role": "tool", "tool_call_id": call.id, "content": text or "결과 없음"})
    return "도구를 여덟 번 넘게 불러서 멈췄습니다."


async def main() -> None:
    key = os.getenv("AI_API_KEY") or getpass.getpass("AI 키 (화면에 안 보임): ").strip()
    ai = AsyncOpenAI(base_url=BASE_URL, api_key=key)

    # 1. MCP 서버를 켜고 연결한다
    async with Client(StdioServerParameters(command=sys.executable, args=[str(SERVER)])) as mcp:
        # 2. 서버에 어떤 도구가 있는지 물어보고, AI가 읽는 모양으로 바꾼다
        listed = await mcp.list_tools()
        tools = [
            {
                "type": "function",
                "function": {"name": tool.name, "description": tool.description, "parameters": tool.input_schema},
            }
            for tool in listed.tools
        ]
        print("연결된 도구:", ", ".join(tool.name for tool in listed.tools))
        print("아무것도 적지 않고 Enter를 누르면 끝납니다.\n")

        # 3. 챗봇이 먼저 말을 건다
        opening, situation = await open_talk(mcp)
        print(f"AI: {opening}\n")
        messages: list[dict] = [
            {"role": "system", "content": f"{RULES}\n\n{situation}"},
            {"role": "assistant", "content": opening},
        ]

        # 4. 답을 받아 AI에게 묻는다
        while answer := input("나: ").strip():
            messages.append({"role": "user", "content": answer})
            try:
                print(f"\nAI: {await ask(ai, mcp, tools, messages)}\n")
            except AuthenticationError:
                print("\nAI 키가 맞지 않아요. 챗봇을 다시 켜서 키를 새로 넣어 주세요.")
                return
            except APIConnectionError:
                print("\nAI 서버에 연결하지 못했어요. 인터넷을 확인하고 챗봇을 다시 켜 주세요.")
                return
            except APIStatusError as error:
                print(f"\nAI 서버가 오류를 보냈어요 ({error.status_code}): {error.message}")
                return

        # 5. 메모지를 다운로드할지 묻고 끝낸다
        await finish(mcp)
        print("\n이용해 주셔서 고맙습니다. 즐거운 취미 생활 하세요!")


if __name__ == "__main__":
    asyncio.run(main())
