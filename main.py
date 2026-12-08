from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain.agents import create_agent

from langgraph.checkpoint.memory import InMemorySaver

from tools import (
    calculator,
    get_weather,
    wikipedia_search,
    web_search,
    read_text_file
)


# Load environment variables
load_dotenv()


# Initialize Gemini
model = init_chat_model(
    model="gemini-3.5-flash-lite",
    model_provider="google_genai"
)


# Register all tools
tools = [
    calculator,
    get_weather,
    wikipedia_search,
    web_search,
    read_text_file
]


# Enable conversation memory
memory = InMemorySaver()


# Create agent
agent = create_agent(
    model=model,
    tools=tools,
    checkpointer=memory,
    system_prompt="""
    You are a helpful AI assistant.

    RULES:

    1. Use calculator for mathematical calculations.

    2. Use get_weather for current weather questions.

    3. Use wikipedia_search for general knowledge
       and encyclopedia information.

    4. Use web_search for recent information.

    5. Use read_text_file when the user asks
       about a text file in the files folder.

    6. Give clear and simple answers.

    7. Use previous conversation context
       when answering follow-up questions.
    """
)


# Conversation configuration
config = {
    "configurable": {
        "thread_id": "my-first-ai-agent"
    }
}


# Terminal interface
print("\n================================")
print("       MY AI AGENT")
print("================================")

print("Tools: Calculator, Weather, Wikipedia,")
print("       Web Search, File Reader, Memory")

print("\nType 'exit' to stop.\n")


while True:

    user_input = input("You: ")

    if user_input.lower() == "exit":
        print("AI Agent stopped!")
        break

    try:

        response = agent.invoke(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": user_input
                    }
                ]
            },
            config=config
        )

        final_message = response["messages"][-1]

        # Extract readable text
        content = final_message.content

        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") == "text":
                    print("\nAI:", block["text"])
        else:
            print("\nAI:", content)

    except Exception as error:
        print("\nError:", error)